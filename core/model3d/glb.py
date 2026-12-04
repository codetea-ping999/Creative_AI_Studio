"""Minimal, dependency-free GLB (binary glTF 2.0) writer and inspector.

The writer emits one mesh with one triangle primitive (POSITION, NORMAL,
indices) and one PBR material. The inspector reads any GLB whose geometry is
stored in the embedded binary chunk and reports the facts in
:class:`core.schemas.model3d.Model3DMetadata`; it never executes or follows
anything outside the file.
"""

from __future__ import annotations

import json
import math
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.schemas.model3d import MeshBounds, Model3DMetadata, Model3DValidation

_GLB_MAGIC = 0x46546C67  # b"glTF"
_GLB_VERSION = 2
_CHUNK_JSON = 0x4E4F534A  # b"JSON"
_CHUNK_BIN = 0x004E4942  # b"BIN\0"

_FLOAT = 5126
_UNSIGNED_BYTE = 5121
_UNSIGNED_SHORT = 5123
_UNSIGNED_INT = 5125
_INDEX_FORMATS = {_UNSIGNED_BYTE: "B", _UNSIGNED_SHORT: "H", _UNSIGNED_INT: "I"}
_ARRAY_BUFFER = 34962
_ELEMENT_ARRAY_BUFFER = 34963
_MODE_TRIANGLES = 4

#: Refuse to inspect files larger than this; a 3D job output is never this big.
MAX_INSPECT_BYTES = 512 * 1024 * 1024


class GlbError(ValueError):
    """Raised when a file is not a readable GLB container."""


@dataclass(slots=True)
class TriangleMesh:
    """Indexed triangle mesh with per-vertex normals and one base colour."""

    positions: list[tuple[float, float, float]]
    normals: list[tuple[float, float, float]]
    indices: list[int]
    base_color: tuple[float, float, float, float] = (0.8, 0.8, 0.8, 1.0)
    metallic: float = 0.0
    roughness: float = 0.6
    name: str = "mesh"
    extras: dict[str, Any] = field(default_factory=dict)

    @property
    def triangle_count(self) -> int:
        return len(self.indices) // 3


def _pad(data: bytes, fill: bytes) -> bytes:
    remainder = len(data) % 4
    return data if remainder == 0 else data + fill * (4 - remainder)


def write_glb(mesh: TriangleMesh, path: str | Path, *, generator: str) -> Path:
    """Write ``mesh`` as a single-primitive GLB file and return its path."""

    if not mesh.positions or len(mesh.indices) < 3:
        raise ValueError("Cannot write an empty mesh.")
    if len(mesh.normals) != len(mesh.positions):
        raise ValueError("Mesh needs exactly one normal per vertex.")
    if len(mesh.indices) % 3:
        raise ValueError("Mesh indices must describe whole triangles.")

    vertex_count = len(mesh.positions)
    position_bytes = b"".join(struct.pack("<3f", *p) for p in mesh.positions)
    normal_bytes = b"".join(struct.pack("<3f", *n) for n in mesh.normals)
    index_bytes = struct.pack(f"<{len(mesh.indices)}I", *mesh.indices)

    views: list[dict[str, Any]] = []
    binary = bytearray()
    for payload, target in (
        (position_bytes, _ARRAY_BUFFER),
        (normal_bytes, _ARRAY_BUFFER),
        (index_bytes, _ELEMENT_ARRAY_BUFFER),
    ):
        views.append(
            {
                "buffer": 0,
                "byteOffset": len(binary),
                "byteLength": len(payload),
                "target": target,
            }
        )
        binary.extend(_pad(payload, b"\x00"))

    xs, ys, zs = zip(*mesh.positions)
    document: dict[str, Any] = {
        "asset": {"version": "2.0", "generator": generator},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": mesh.name}],
        "meshes": [
            {
                "name": mesh.name,
                "primitives": [
                    {
                        "attributes": {"POSITION": 0, "NORMAL": 1},
                        "indices": 2,
                        "material": 0,
                        "mode": _MODE_TRIANGLES,
                    }
                ],
            }
        ],
        "materials": [
            {
                "name": f"{mesh.name}-material",
                "pbrMetallicRoughness": {
                    "baseColorFactor": [round(c, 4) for c in mesh.base_color],
                    "metallicFactor": round(mesh.metallic, 4),
                    "roughnessFactor": round(mesh.roughness, 4),
                },
            }
        ],
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": views,
        "accessors": [
            {
                "bufferView": 0,
                "componentType": _FLOAT,
                "count": vertex_count,
                "type": "VEC3",
                "min": [min(xs), min(ys), min(zs)],
                "max": [max(xs), max(ys), max(zs)],
            },
            {
                "bufferView": 1,
                "componentType": _FLOAT,
                "count": vertex_count,
                "type": "VEC3",
            },
            {
                "bufferView": 2,
                "componentType": _UNSIGNED_INT,
                "count": len(mesh.indices),
                "type": "SCALAR",
            },
        ],
    }
    if mesh.extras:
        document["meshes"][0]["extras"] = mesh.extras

    json_chunk = _pad(json.dumps(document, separators=(",", ":")).encode("utf-8"), b" ")
    bin_chunk = bytes(binary)
    total_length = 12 + 8 + len(json_chunk) + 8 + len(bin_chunk)

    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("wb") as handle:
        handle.write(struct.pack("<III", _GLB_MAGIC, _GLB_VERSION, total_length))
        handle.write(struct.pack("<II", len(json_chunk), _CHUNK_JSON))
        handle.write(json_chunk)
        handle.write(struct.pack("<II", len(bin_chunk), _CHUNK_BIN))
        handle.write(bin_chunk)
    return output


def _read_container(data: bytes) -> tuple[dict[str, Any], bytes | None]:
    if len(data) < 20:
        raise GlbError("File is too small to be a GLB.")
    magic, version, length = struct.unpack_from("<III", data, 0)
    if magic != _GLB_MAGIC:
        raise GlbError("File is not a GLB (bad magic).")
    if version != _GLB_VERSION:
        raise GlbError(f"Unsupported GLB version {version}.")
    if length > len(data):
        raise GlbError("GLB header length exceeds the file size.")

    offset = 12
    document: dict[str, Any] | None = None
    binary: bytes | None = None
    while offset + 8 <= length:
        chunk_length, chunk_type = struct.unpack_from("<II", data, offset)
        start = offset + 8
        end = start + chunk_length
        if end > length:
            raise GlbError("GLB chunk runs past the end of the file.")
        if chunk_type == _CHUNK_JSON and document is None:
            try:
                parsed = json.loads(data[start:end].decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise GlbError("GLB JSON chunk is not valid JSON.") from exc
            if not isinstance(parsed, dict):
                raise GlbError("GLB JSON chunk is not an object.")
            document = parsed
        elif chunk_type == _CHUNK_BIN and binary is None:
            binary = data[start:end]
        offset = end
    if document is None:
        raise GlbError("GLB has no JSON chunk.")
    return document, binary


def _list(document: dict[str, Any], key: str) -> list[Any]:
    value = document.get(key)
    return value if isinstance(value, list) else []


class _AccessorReader:
    def __init__(self, document: dict[str, Any], binary: bytes | None) -> None:
        self.accessors = _list(document, "accessors")
        self.views = _list(document, "bufferViews")
        self.buffers = _list(document, "buffers")
        self.binary = binary

    def _view_bytes(self, accessor: dict[str, Any]) -> tuple[bytes, int, int]:
        view_index = accessor.get("bufferView")
        if not isinstance(view_index, int) or not 0 <= view_index < len(self.views):
            raise GlbError("Accessor has no readable bufferView.")
        view = self.views[view_index]
        buffer_index = view.get("buffer", 0)
        if buffer_index != 0 or self.binary is None:
            raise GlbError("Accessor data is outside the embedded binary chunk.")
        if 0 <= buffer_index < len(self.buffers) and self.buffers[buffer_index].get("uri"):
            raise GlbError("Accessor data is outside the embedded binary chunk.")
        view_offset = int(view.get("byteOffset", 0))
        view_length = int(view.get("byteLength", 0))
        if view_offset < 0 or view_offset + view_length > len(self.binary):
            raise GlbError("bufferView runs past the binary chunk.")
        stride = int(view.get("byteStride", 0))
        return (
            self.binary[view_offset : view_offset + view_length],
            int(accessor.get("byteOffset", 0)),
            stride,
        )

    def accessor(self, index: Any) -> dict[str, Any]:
        if not isinstance(index, int) or not 0 <= index < len(self.accessors):
            raise GlbError(f"Accessor {index!r} does not exist.")
        accessor = self.accessors[index]
        if not isinstance(accessor, dict):
            raise GlbError(f"Accessor {index!r} is malformed.")
        return accessor

    def read_vec3(self, index: Any) -> list[tuple[float, float, float]]:
        accessor = self.accessor(index)
        if accessor.get("componentType") != _FLOAT or accessor.get("type") != "VEC3":
            raise GlbError("POSITION accessor is not float VEC3.")
        count = int(accessor.get("count", 0))
        data, offset, stride = self._view_bytes(accessor)
        stride = stride or 12
        if count and offset + (count - 1) * stride + 12 > len(data):
            raise GlbError("POSITION accessor runs past its bufferView.")
        return [struct.unpack_from("<3f", data, offset + i * stride) for i in range(count)]

    def read_indices(self, index: Any) -> list[int]:
        accessor = self.accessor(index)
        fmt = _INDEX_FORMATS.get(accessor.get("componentType", -1))
        if fmt is None or accessor.get("type") != "SCALAR":
            raise GlbError("Index accessor has an unsupported component type.")
        count = int(accessor.get("count", 0))
        data, offset, _stride = self._view_bytes(accessor)
        size = struct.calcsize(fmt)
        if offset + count * size > len(data):
            raise GlbError("Index accessor runs past its bufferView.")
        return list(struct.unpack_from(f"<{count}{fmt}", data, offset))


def _triangle_area(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    c: tuple[float, float, float],
) -> float:
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    cx, cy, cz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    return 0.5 * math.sqrt(cx * cx + cy * cy + cz * cz)


def inspect_glb(path: str | Path) -> Model3DMetadata:
    """Read a GLB file back and describe its geometry.

    Raises :class:`GlbError` only when the file is not a GLB container at all;
    problems inside a readable container are reported through
    ``validation.errors`` / ``validation.warnings`` instead.
    """

    file_path = Path(path)
    size = file_path.stat().st_size
    if size > MAX_INSPECT_BYTES:
        raise GlbError(f"GLB is larger than {MAX_INSPECT_BYTES} bytes.")
    document, binary = _read_container(file_path.read_bytes())
    reader = _AccessorReader(document, binary)

    errors: list[str] = []
    warnings: list[str] = []
    meshes = _list(document, "meshes")
    primitive_count = 0
    vertex_count = 0
    triangle_count = 0
    degenerate = 0
    mins = [math.inf, math.inf, math.inf]
    maxs = [-math.inf, -math.inf, -math.inf]
    non_finite = False

    for mesh in meshes:
        primitives = mesh.get("primitives") if isinstance(mesh, dict) else None
        for primitive in primitives if isinstance(primitives, list) else []:
            if not isinstance(primitive, dict):
                continue
            primitive_count += 1
            attributes = primitive.get("attributes")
            if not isinstance(attributes, dict) or "POSITION" not in attributes:
                warnings.append("a primitive has no POSITION attribute and was skipped")
                continue
            try:
                positions = reader.read_vec3(attributes["POSITION"])
            except GlbError as exc:
                errors.append(str(exc))
                continue
            vertex_count += len(positions)
            for point in positions:
                if not all(math.isfinite(value) for value in point):
                    non_finite = True
                    continue
                for axis in range(3):
                    mins[axis] = min(mins[axis], point[axis])
                    maxs[axis] = max(maxs[axis], point[axis])

            mode = primitive.get("mode", _MODE_TRIANGLES)
            if mode != _MODE_TRIANGLES:
                warnings.append(f"primitive mode {mode} is not triangles and was not counted")
                continue
            if "indices" in primitive:
                try:
                    indices = reader.read_indices(primitive["indices"])
                except GlbError as exc:
                    errors.append(str(exc))
                    continue
            else:
                indices = list(range(len(positions)))
            if len(indices) % 3:
                warnings.append("an index list does not describe whole triangles")
            if any(i >= len(positions) for i in indices):
                errors.append("an index points past the end of its vertex list")
                continue
            for start in range(0, len(indices) - 2, 3):
                triangle_count += 1
                a, b, c = (positions[indices[start + k]] for k in range(3))
                if _triangle_area(a, b, c) <= 1e-12:
                    degenerate += 1

    if non_finite:
        errors.append("vertex positions contain NaN or infinite values")
    if vertex_count == 0 or triangle_count == 0:
        errors.append("file contains no triangle geometry")
    if degenerate:
        warnings.append(f"{degenerate} degenerate (zero-area) triangles")
    for node in _list(document, "nodes"):
        if isinstance(node, dict) and any(
            k in node for k in ("matrix", "rotation", "scale", "translation")
        ):
            warnings.append("node transforms are not applied to the reported bounds")
            break

    bounds: MeshBounds | None = None
    dimensions: tuple[float, float, float] | None = None
    if all(math.isfinite(v) for v in (*mins, *maxs)):
        bounds = MeshBounds(
            min=(round(mins[0], 6), round(mins[1], 6), round(mins[2], 6)),
            max=(round(maxs[0], 6), round(maxs[1], 6), round(maxs[2], 6)),
        )
        dimensions = (
            round(maxs[0] - mins[0], 6),
            round(maxs[1] - mins[1], 6),
            round(maxs[2] - mins[2], 6),
        )

    return Model3DMetadata(
        format="glb",
        file_size_bytes=size,
        mesh_count=len(meshes),
        primitive_count=primitive_count,
        vertex_count=vertex_count,
        triangle_count=triangle_count,
        material_count=len(_list(document, "materials")),
        texture_count=len(_list(document, "textures")),
        bounds=bounds,
        dimensions=dimensions,
        validation=Model3DValidation(
            valid=not errors,
            errors=errors,
            warnings=warnings,
        ),
    )


__all__ = ["GlbError", "MAX_INSPECT_BYTES", "TriangleMesh", "inspect_glb", "write_glb"]
