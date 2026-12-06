"""Local CogVideoX-2B adapter for the learned video runtime contract."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any
from uuid import uuid4


_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from core.model_readiness import missing_diffusers_files


def load_runtime(manifest: dict[str, Any]) -> dict[str, Any]:
    """Load a local Diffusers CogVideoX pipeline without downloading weights."""

    defaults = dict(manifest.get("default_params", {}))
    pipeline_path = _resolve_pipeline_path(defaults.get("pipeline_path"))
    # Same requirement set /models reports, so the adapter never fails on a
    # file the API just called ready.
    missing = missing_diffusers_files(pipeline_path)
    if missing:
        raise FileNotFoundError(
            f"CogVideoX model files are missing under {pipeline_path}: "
            + ", ".join(missing)
            + ". Place THUDM/CogVideoX-2b Diffusers weights at that path."
        )

    try:
        import torch
        from diffusers import CogVideoXPipeline
        from diffusers.utils import export_to_video
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "CogVideoX requires torch, diffusers, transformers, accelerate, and imageio-ffmpeg."
        ) from exc

    requested_device = str(defaults.get("device", "auto"))
    device = _resolve_device(torch, requested_device)
    dtype = _resolve_dtype(torch, str(defaults.get("dtype", "float16")), device)
    pipeline = CogVideoXPipeline.from_pretrained(
        str(pipeline_path),
        torch_dtype=dtype,
        local_files_only=True,
    )
    if hasattr(pipeline, "vae"):
        pipeline.vae.enable_tiling()
        pipeline.vae.enable_slicing()

    if device == "mps":
        # Must run before the move: pipeline.to("mps") itself raises on the
        # first float64 tensor it meets.
        _cast_module_float64_buffers_to_float32(torch, pipeline)
    try:
        pipeline.to(device)
    except (RuntimeError, NotImplementedError, TypeError) as exc:
        if isinstance(exc, TypeError) and not _is_mps_float64_error(exc):
            raise
        device = "cpu"
        # The weights were loaded in the accelerator dtype (float16 by
        # default), which diffusers cannot run on CPU.
        dtype = torch.float32
        pipeline.to(device, dtype)
    if device == "mps":
        _cast_scheduler_float64_to_float32(torch, pipeline)
        _use_query_chunked_attention_on_mps(pipeline)

    def renderer(**kwargs: Any) -> dict[str, Any]:
        output_dir = Path(kwargs.pop("output_dir"))
        output_format = str(kwargs.pop("output_format", "mp4")).lower()
        if output_format != "mp4":
            raise ValueError("CogVideoX pilot supports mp4 output only.")
        seed = kwargs.pop("seed", None)
        raise_if_cancelled = kwargs.pop("raise_if_cancelled", None)
        generation_kwargs = _normalize_generation_kwargs(kwargs)
        generator_device = "cpu" if device == "mps" else device
        if seed is not None:
            generation_kwargs["generator"] = torch.Generator(device=generator_device).manual_seed(
                int(seed)
            )
        if raise_if_cancelled is not None and _pipeline_accepts_step_callback(pipeline):
            # Stops inference between denoising steps rather than waiting for
            # all of them: GenerationCancelled raised here propagates straight
            # out of pipeline(...) (it is a plain Exception, not one of the
            # RuntimeError/NotImplementedError/MPS-float64 TypeError types the
            # MPS fallback below retries on), through renderer(), and up to
            # JobRunner, which treats it as a successful cancellation rather
            # than a failure.
            def _on_step_end(pipe, step_index, timestep, callback_kwargs):
                raise_if_cancelled()
                return callback_kwargs

            generation_kwargs["callback_on_step_end"] = _on_step_end

        try:
            result = pipeline(**generation_kwargs)
        except (RuntimeError, NotImplementedError, TypeError) as exc:
            if device != "mps":
                raise
            if isinstance(exc, TypeError) and not _is_mps_float64_error(exc):
                raise
            pipeline.to("cpu", torch.float32)
            generation_kwargs.pop("generator", None)
            if seed is not None:
                generation_kwargs["generator"] = torch.Generator(device="cpu").manual_seed(
                    int(seed)
                )
            result = pipeline(**generation_kwargs)
            runtime_device = "cpu"
            fallback_reason = str(exc)
        else:
            runtime_device = device
            fallback_reason = None

        frames = result.frames[0]
        output_dir.mkdir(parents=True, exist_ok=True)
        output_id = f"vid_{uuid4().hex}"
        output_path = output_dir / f"{output_id}.mp4"
        fps = max(1, int(kwargs.get("fps", defaults.get("fps", 8))))
        export_to_video(frames, str(output_path), fps=fps)
        metadata = {
            "pipeline_id": defaults.get("pipeline_id", "THUDM/CogVideoX-2b"),
            "pipeline_path": str(pipeline_path),
            "pipeline_class": type(pipeline).__name__,
            "device": runtime_device,
            "dtype": "float32" if runtime_device == "cpu" else str(dtype).removeprefix("torch."),
            "frame_count": len(frames),
            "fps": fps,
        }
        if fallback_reason is not None:
            metadata["cpu_fallback_reason"] = fallback_reason
        return {
            "output_id": output_id,
            "output_path": str(output_path),
            "preview_paths": [str(output_path)],
            "output_format": "mp4",
            "metadata": metadata,
        }

    return {
        "runtime_adapter": "learned_text_to_video",
        "pipeline": pipeline,
        "renderer": renderer,
        "device": device,
        "dtype": str(dtype).removeprefix("torch."),
    }


def _resolve_pipeline_path(value: object) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("default_params.pipeline_path is required for CogVideoX.")
    candidate = Path(value).expanduser()
    return candidate.resolve() if candidate.is_absolute() else (_REPO_ROOT / candidate).resolve()


def _resolve_device(torch: Any, requested: str) -> str:
    if requested != "auto":
        return requested
    if torch.cuda.is_available():
        return "cuda"
    if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def _resolve_dtype(torch: Any, requested: str, device: str) -> Any:
    if device == "cpu":
        return torch.float32
    return {
        "float16": torch.float16,
        "fp16": torch.float16,
        "bfloat16": torch.bfloat16,
        "bf16": torch.bfloat16,
        "float32": torch.float32,
        "fp32": torch.float32,
    }.get(requested.lower(), torch.float16)


def _is_mps_float64_error(exc: BaseException) -> bool:
    # PyTorch reports MPS's missing float64 support as a TypeError ("Cannot
    # convert a MPS Tensor to float64 dtype ..."). Other TypeErrors are real
    # bugs and must not be masked by the CPU retry.
    message = str(exc)
    return "MPS" in message and "float64" in message


def _cast_module_float64_buffers_to_float32(torch: Any, pipeline: Any) -> None:
    """Make the pipeline's model components movable to MPS.

    ``from_pretrained(torch_dtype=...)`` does not cast every buffer. With
    diffusers 0.37, CogVideoX-2b's transformer keeps its sin-cos
    ``patch_embed.pos_embedding`` buffer in float64, so ``pipeline.to("mps")``
    raises before any generation starts. float32 holds those values well
    beyond the precision the float16 activations use.
    """

    float64 = getattr(torch, "float64", None)
    if float64 is None:
        return
    components = getattr(pipeline, "components", None)
    if not isinstance(components, dict):
        components = {
            name: getattr(pipeline, name, None) for name in ("text_encoder", "transformer", "vae")
        }
    for component in components.values():
        modules = getattr(component, "modules", None)
        if not callable(modules):
            continue
        for module in modules():
            buffers = getattr(module, "_buffers", None)
            if not isinstance(buffers, dict):
                continue
            for name, buffer in list(buffers.items()):
                if buffer is not None and getattr(buffer, "dtype", None) == float64:
                    buffers[name] = buffer.to(torch.float32)


# Upper bound for one attention-score block on MPS. Metal aborts the whole
# process (an assertion, not a Python exception) when a single buffer is too
# large, so the CPU retry cannot catch it.
_MPS_ATTENTION_CHUNK_BYTES = 2 * 1024**3


def _use_query_chunked_attention_on_mps(pipeline: Any) -> bool:
    """Swap CogVideoX attention for a query-chunked equivalent on MPS.

    At the default 720x480 / 49 frames the transformer attends over ~17.8k
    tokens. PyTorch's MPS scaled_dot_product_attention materialises the full
    score matrix for every head and both CFG branches (~76 GB on an M1 Max),
    and Metal kills the process. Splitting the query axis gives the same
    result with each block capped at ``_MPS_ATTENTION_CHUNK_BYTES``.
    Returns False, changing nothing, when the pipeline is not the stock
    CogVideoX processor layout this replacement was written against.
    """

    transformer = getattr(pipeline, "transformer", None)
    processors = getattr(transformer, "attn_processors", None)
    if not isinstance(processors, dict) or not processors:
        return False
    try:
        import torch
        import torch.nn.functional as F
        from diffusers.models.attention_processor import CogVideoXAttnProcessor2_0
        from diffusers.models.embeddings import apply_rotary_emb
    except ImportError:
        return False
    if not all(type(proc) is CogVideoXAttnProcessor2_0 for proc in processors.values()):
        return False

    def chunked_sdpa(query: Any, key: Any, value: Any, attention_mask: Any) -> Any:
        batch, heads, q_len, _ = query.shape
        k_len = key.shape[-2]
        # float32 bytes per score element covers the softmax intermediate.
        chunk = max(1, _MPS_ATTENTION_CHUNK_BYTES // max(1, batch * heads * k_len * 4))
        if chunk >= q_len:
            return F.scaled_dot_product_attention(
                query, key, value, attn_mask=attention_mask, dropout_p=0.0, is_causal=False
            )
        outputs = []
        for start in range(0, q_len, chunk):
            mask = None
            if attention_mask is not None:
                mask = attention_mask[..., start : start + chunk, :]
            outputs.append(
                F.scaled_dot_product_attention(
                    query[:, :, start : start + chunk],
                    key,
                    value,
                    attn_mask=mask,
                    dropout_p=0.0,
                    is_causal=False,
                )
            )
        return torch.cat(outputs, dim=2)

    class QueryChunkedCogVideoXAttnProcessor(CogVideoXAttnProcessor2_0):
        # Mirrors diffusers 0.37 CogVideoXAttnProcessor2_0.__call__; only the
        # scaled_dot_product_attention call is chunked.
        def __call__(
            self,
            attn: Any,
            hidden_states: Any,
            encoder_hidden_states: Any,
            attention_mask: Any = None,
            image_rotary_emb: Any = None,
        ) -> Any:
            text_seq_length = encoder_hidden_states.size(1)
            hidden_states = torch.cat([encoder_hidden_states, hidden_states], dim=1)
            batch_size, sequence_length, _ = hidden_states.shape
            if attention_mask is not None:
                attention_mask = attn.prepare_attention_mask(
                    attention_mask, sequence_length, batch_size
                )
                attention_mask = attention_mask.view(
                    batch_size, attn.heads, -1, attention_mask.shape[-1]
                )
            query = attn.to_q(hidden_states)
            key = attn.to_k(hidden_states)
            value = attn.to_v(hidden_states)
            head_dim = key.shape[-1] // attn.heads
            query = query.view(batch_size, -1, attn.heads, head_dim).transpose(1, 2)
            key = key.view(batch_size, -1, attn.heads, head_dim).transpose(1, 2)
            value = value.view(batch_size, -1, attn.heads, head_dim).transpose(1, 2)
            if attn.norm_q is not None:
                query = attn.norm_q(query)
            if attn.norm_k is not None:
                key = attn.norm_k(key)
            if image_rotary_emb is not None:
                query[:, :, text_seq_length:] = apply_rotary_emb(
                    query[:, :, text_seq_length:], image_rotary_emb
                )
                if not attn.is_cross_attention:
                    key[:, :, text_seq_length:] = apply_rotary_emb(
                        key[:, :, text_seq_length:], image_rotary_emb
                    )
            hidden_states = chunked_sdpa(query, key, value, attention_mask)
            hidden_states = hidden_states.transpose(1, 2).reshape(
                batch_size, -1, attn.heads * head_dim
            )
            hidden_states = attn.to_out[0](hidden_states)
            hidden_states = attn.to_out[1](hidden_states)
            encoder_hidden_states, hidden_states = hidden_states.split(
                [text_seq_length, hidden_states.size(1) - text_seq_length], dim=1
            )
            return hidden_states, encoder_hidden_states

    transformer.set_attn_processor(QueryChunkedCogVideoXAttnProcessor())
    return True


def _cast_scheduler_float64_to_float32(torch: Any, pipeline: Any) -> None:
    """Keep scheduler tables MPS-compatible.

    CogVideoX-2b's CogVideoXDDIMScheduler builds its "scaled_linear" betas in
    float64, so ``alphas_cumprod[timestep]`` with an MPS timestep tries to move
    a float64 table onto MPS, which has no float64 support. float32 keeps the
    same schedule within the precision the float16 latents use anyway.
    """

    scheduler = getattr(pipeline, "scheduler", None)
    tensor_type = getattr(torch, "Tensor", None)
    float64 = getattr(torch, "float64", None)
    if scheduler is None or tensor_type is None or float64 is None:
        return
    for name, value in list(vars(scheduler).items()):
        if isinstance(value, tensor_type) and value.dtype == float64:
            setattr(scheduler, name, value.to(torch.float32))


def _normalize_generation_kwargs(values: dict[str, Any]) -> dict[str, Any]:
    allowed = {
        "prompt",
        "negative_prompt",
        "height",
        "width",
        "num_frames",
        "num_inference_steps",
        "guidance_scale",
        "num_videos_per_prompt",
    }
    return {key: value for key, value in values.items() if key in allowed and value is not None}


def _pipeline_accepts_step_callback(pipeline: Any) -> bool:
    import inspect

    call = getattr(pipeline, "__call__", None)
    if call is None:
        return False
    try:
        signature = inspect.signature(call)
    except (TypeError, ValueError):
        return False
    return "callback_on_step_end" in signature.parameters


__all__ = ["load_runtime"]
