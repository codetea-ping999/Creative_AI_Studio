"""3D generator: text prompt -> GLB mesh + PNG preview.

Phase 1 of ``docs/creative-3d-roadmap.md``. The only runtime today is the
procedural one (no weights); a learned image-to-3D runtime (Phase 4) will be
added behind the same ``ModelService`` lookup without changing this result
contract.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any

from core.jobs.context import GenerationCancelled
from core.model3d import write_glb
from core.models import ModelService
from core.quality import evaluate_model3d_output
from core.schemas import GenerationRequest, GenerationResult
from generators.base import BaseGenerator
from generators.common import safe_is_cancelled

from .procedural import (
    DETAIL_SEGMENTS,
    SHAPES,
    build_mesh,
    choose_material,
    choose_shape,
    render_preview,
)

if TYPE_CHECKING:
    from core.jobs.context import GenerationContext

MODEL3D_OUTPUT_FORMATS = frozenset({"glb"})
_CANCELLATION_POLL_SECONDS = 0.1
_GENERATOR_LABEL = "Creative AI Studio procedural-mesh"
_MIN_SIZE_M = 0.05
_MAX_SIZE_M = 50.0
_MIN_PREVIEW_SIZE = 64
_MAX_PREVIEW_SIZE = 2048
_DEFAULT_PREVIEW_SIZE = 512


def _coerce_size(value: Any) -> float:
    if isinstance(value, bool):
        raise ValueError("size_m must be a number.")
    try:
        size = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("size_m must be a number.") from exc
    if not _MIN_SIZE_M <= size <= _MAX_SIZE_M:
        raise ValueError(f"size_m must be between {_MIN_SIZE_M} and {_MAX_SIZE_M} metres.")
    return size


def _coerce_preview_size(value: Any) -> int:
    # render_preview allocates (2 * size)^2 canvases, so an unchecked value
    # can exhaust memory; accept only whole numbers in a bounded range.
    message = "preview_size must be an integer."
    if isinstance(value, bool):
        raise ValueError(message)
    if isinstance(value, float):
        if not value.is_integer():
            raise ValueError(message)
        size = int(value)
    else:
        try:
            size = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(message) from exc
    if not _MIN_PREVIEW_SIZE <= size <= _MAX_PREVIEW_SIZE:
        raise ValueError(
            f"preview_size must be between {_MIN_PREVIEW_SIZE} and {_MAX_PREVIEW_SIZE} pixels."
        )
    return size


class Model3DGenerator(BaseGenerator):
    """Generate a 3D asset (GLB) with a still preview."""

    def __init__(
        self,
        model_service: ModelService,
        output_dir: str | Path = "outputs/models3d",
        *,
        task_type: str = "text-to-3d",
    ) -> None:
        self.output_dir = Path(output_dir)
        self.model_service = model_service
        self.task_type = task_type

    def validate_request(self, request: GenerationRequest) -> None:
        if request.media_type != "3d":
            raise ValueError("Model3DGenerator only supports 3d requests.")
        if not request.prompt.strip():
            raise ValueError("3D prompt must not be empty.")
        if request.output_format and request.output_format.lower() not in MODEL3D_OUTPUT_FORMATS:
            raise ValueError("3D generation supports glb output only.")
        shape = request.params.get("shape")
        if shape not in (None, "", "auto") and shape not in SHAPES:
            raise ValueError(f"shape must be one of auto, {', '.join(SHAPES)}.")
        detail = request.params.get("detail")
        if detail not in (None, "") and detail not in DETAIL_SEGMENTS:
            raise ValueError(f"detail must be one of {', '.join(DETAIL_SEGMENTS)}.")
        if "size_m" in request.params:
            _coerce_size(request.params["size_m"])
        if "preview_size" in request.params:
            _coerce_preview_size(request.params["preview_size"])

    def prepare(self, request: GenerationRequest) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def generate(
        self,
        request: GenerationRequest,
        context: "GenerationContext | None" = None,
    ) -> GenerationResult:
        requested_model_id = request.model_id.strip() or None

        # The procedural runtime is a plain description of defaults: nothing
        # inside the lease mutates it or runs inference, so read what is
        # needed and release it before building, writing or scoring anything.
        # A probe failure is captured and raised only after the lease exits so
        # bookkeeping I/O never marks a healthy runtime INVALID.
        with self._acquire_runtime(requested_model_id, context) as handle:
            manifest = handle.manifest
            runtime_obj = handle.runtime
            runtime_type = type(runtime_obj).__name__
            cancelled, probe_error = safe_is_cancelled(context)
        if probe_error is not None:
            raise probe_error
        if cancelled:
            raise GenerationCancelled()
        if not (isinstance(runtime_obj, dict) and runtime_obj.get("procedural_mesh")):
            raise ValueError(
                f"3D model {manifest.public_model_id!r} has no runtime this generator can drive."
            )

        params: dict[str, Any] = {**manifest.default_params, **request.params}
        requested_shape = params.get("shape")
        shape = choose_shape(
            request.prompt,
            request.seed,
            None if requested_shape in (None, "", "auto") else str(requested_shape),
        )
        detail = str(params.get("detail") or "medium")
        if detail not in DETAIL_SEGMENTS:
            raise ValueError(f"detail must be one of {', '.join(DETAIL_SEGMENTS)}.")
        size_m = _coerce_size(params.get("size_m", 1.0))
        preview_size = _coerce_preview_size(params.get("preview_size", _DEFAULT_PREVIEW_SIZE))
        base_color, metallic, roughness = choose_material(request.prompt, request.seed)

        mesh = build_mesh(
            shape,
            segments=DETAIL_SEGMENTS[detail],
            size=size_m,
            base_color=base_color,
            metallic=metallic,
            roughness=roughness,
        )
        output_id = uuid.uuid4().hex
        glb_path = self.output_dir / f"{output_id}.glb"
        preview_path = self.output_dir / f"{output_id}_preview.png"
        try:
            write_glb(mesh, glb_path, generator=_GENERATOR_LABEL)
            if context is not None:
                context.report_progress(0.6)
            render_preview(mesh, size=preview_size).save(preview_path, format="PNG")
            late_cancelled, late_probe_error = safe_is_cancelled(context)
            if late_probe_error is not None:
                raise late_probe_error
            if late_cancelled:
                raise GenerationCancelled()
            quality_report, model3d_metadata = evaluate_model3d_output(glb_path)
        except BaseException:
            glb_path.unlink(missing_ok=True)
            preview_path.unlink(missing_ok=True)
            raise

        effective_params = {
            **params,
            "shape": shape,
            "detail": detail,
            "size_m": size_m,
        }
        return GenerationResult(
            job_id=output_id,
            status="succeeded",
            outputs=[str(glb_path)],
            previews=[str(preview_path)],
            metadata={
                "stub": False,
                "generator": self.__class__.__name__,
                "media_type": request.media_type,
                "task_type": self.task_type,
                "prompt": request.prompt,
                "negative_prompt": request.negative_prompt,
                "requested_model_id": requested_model_id,
                "model_id": manifest.public_model_id,
                "manifest_id": manifest.id,
                "model_display_name": manifest.display_name,
                "model_runtime": manifest.runtime,
                "model_provider": manifest.provider,
                "loader": manifest.loader,
                "runtime_type": runtime_type,
                "output_format": "glb",
                "default_params": dict(manifest.default_params),
                "params": effective_params,
                "seed": request.seed,
                "model3d": model3d_metadata,
                "provenance": {
                    "source": "procedural",
                    "runtime": manifest.runtime,
                    "shape": shape,
                    "detail": detail,
                    "seed": request.seed,
                    "pipeline": ["procedural_mesh", "glb_export", "preview_render"],
                },
                "quality_report": quality_report,
            },
            error_message=None,
        )

    def _acquire_runtime(self, model_id: str | None, context: "GenerationContext | None") -> Any:
        if context is None:
            return self.model_service.acquire_runtime(
                model_id, media_type="3d", task_type=self.task_type
            )
        return self.model_service.acquire_runtime(
            model_id,
            media_type="3d",
            task_type=self.task_type,
            wait_checkpoint=context.raise_if_cancelled,
            poll_interval=_CANCELLATION_POLL_SECONDS,
        )

    def cleanup(self, request: GenerationRequest) -> None:
        return None


__all__ = ["MODEL3D_OUTPUT_FORMATS", "Model3DGenerator"]
