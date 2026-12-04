"""3D asset metadata contract.

Every ``3d`` job result carries one :class:`Model3DMetadata` under
``GenerationResult.metadata["model3d"]``. It describes the GLB file the job
wrote (the first-class 3D output format, see ``docs/creative-3d-roadmap.md``)
and is computed by reading that file back with
:func:`core.model3d.inspect_glb`, never from what the generator intended to
write, so a later post-process step (Blender, decimation) can refresh it the
same way.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Model3DFormat = Literal["glb"]


class MeshBounds(BaseModel):
    """Axis-aligned bounding box in glTF units (metres, Y-up)."""

    model_config = ConfigDict(extra="forbid")

    min: tuple[float, float, float]
    max: tuple[float, float, float]


class Model3DValidation(BaseModel):
    """Structural validation of a 3D output.

    ``errors`` make the file unusable (no geometry, non-finite positions,
    out-of-range indices). ``warnings`` are worth showing but do not block use
    (degenerate triangles, parts of the file this inspector does not read).
    """

    model_config = ConfigDict(extra="forbid")

    valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class Model3DMetadata(BaseModel):
    """Geometry facts about one 3D output file."""

    model_config = ConfigDict(extra="forbid")

    format: Model3DFormat = "glb"
    file_size_bytes: int = Field(ge=0)
    mesh_count: int = Field(ge=0)
    primitive_count: int = Field(ge=0)
    vertex_count: int = Field(ge=0)
    triangle_count: int = Field(ge=0)
    material_count: int = Field(ge=0)
    texture_count: int = Field(ge=0)
    bounds: MeshBounds | None = None
    dimensions: tuple[float, float, float] | None = Field(
        default=None,
        description="Bounding-box size (x, y, z) in metres.",
    )
    validation: Model3DValidation


__all__ = [
    "MeshBounds",
    "Model3DFormat",
    "Model3DMetadata",
    "Model3DValidation",
]
