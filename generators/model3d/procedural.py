"""Procedural (no-weights) mesh builder and preview renderer.

This is the Phase 1 stand-in for a learned 3D model: it reads the prompt for a
shape word and a colour word, builds a clean watertight primitive, and renders
a shaded still with Pillow. Output quality is intentionally modest; the point
is that a ``3d`` job produces a real, valid GLB plus a preview with zero model
weights installed, exactly like the storyboard video runtime does for video.
"""

from __future__ import annotations

import colorsys
import hashlib
import math
from collections.abc import Callable, Sequence

from PIL import Image, ImageDraw, ImageFilter

from core.model3d import TriangleMesh

Vec3 = tuple[float, float, float]

SHAPES: tuple[str, ...] = ("box", "sphere", "cylinder", "cone", "torus", "crystal")
DETAIL_SEGMENTS: dict[str, int] = {"low": 12, "medium": 24, "high": 48}

# Keyword -> shape. Checked in order, first hit wins, so more specific words
# come first. Japanese and English, matched as substrings of the lowercased
# prompt. Single kanji that commonly appear inside unrelated words (木 in 木製)
# are left out.
_SHAPE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("torus", ("torus", "donut", "doughnut", "ring", "ドーナツ", "リング", "輪")),
    ("crystal", ("crystal", "gem", "jewel", "diamond", "宝石", "クリスタル", "結晶", "水晶")),
    (
        "cone",
        ("cone", "pyramid", "spire", "tree", "mountain", "円錐", "ピラミッド", "山", "ツリー"),
    ),
    (
        "cylinder",
        ("cylinder", "pillar", "column", "can", "tower", "barrel", "円柱", "柱", "塔", "缶", "樽"),
    ),
    ("sphere", ("sphere", "ball", "orb", "planet", "globe", "球", "ボール", "惑星", "玉")),
    (
        "box",
        ("box", "cube", "block", "crate", "brick", "箱", "立方体", "ブロック", "キューブ", "木箱"),
    ),
)

_COLOR_KEYWORDS: tuple[tuple[tuple[float, float, float], tuple[str, ...]], ...] = (
    ((0.75, 0.77, 0.80), ("silver", "steel", "metal", "銀", "鋼", "金属")),
    ((0.83, 0.69, 0.22), ("gold", "golden", "金")),
    ((0.80, 0.16, 0.16), ("red", "crimson", "赤", "紅")),
    ((0.95, 0.50, 0.12), ("orange", "オレンジ", "橙")),
    ((0.95, 0.82, 0.20), ("yellow", "黄")),
    ((0.20, 0.65, 0.32), ("green", "emerald", "緑", "翠")),
    ((0.18, 0.40, 0.85), ("blue", "sapphire", "青", "蒼")),
    ((0.52, 0.30, 0.82), ("purple", "violet", "紫")),
    ((0.95, 0.52, 0.72), ("pink", "ピンク", "桃")),
    ((0.95, 0.95, 0.93), ("white", "白")),
    ((0.10, 0.10, 0.12), ("black", "黒")),
    ((0.45, 0.30, 0.18), ("wood", "wooden", "brown", "木製", "茶")),
)

_METALLIC_WORDS = ("gold", "silver", "steel", "metal", "chrome", "金", "銀", "鋼", "金属")


def _prompt_hash(prompt: str, seed: int | None) -> int:
    digest = hashlib.sha256(f"{seed}:{prompt}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def choose_shape(prompt: str, seed: int | None, requested: str | None = None) -> str:
    """Pick a shape: an explicit request wins, then a prompt keyword, then the seed."""

    if requested:
        if requested not in SHAPES:
            raise ValueError(f"Unknown shape {requested!r}; expected one of {', '.join(SHAPES)}.")
        return requested
    lowered = prompt.lower()
    for shape, words in _SHAPE_KEYWORDS:
        if any(word in lowered for word in words):
            return shape
    return SHAPES[_prompt_hash(prompt, seed) % len(SHAPES)]


def choose_material(
    prompt: str, seed: int | None
) -> tuple[tuple[float, float, float, float], float, float]:
    """Return (base colour RGBA, metallic, roughness) from the prompt."""

    lowered = prompt.lower()
    rgb: tuple[float, float, float] | None = None
    for color, words in _COLOR_KEYWORDS:
        if any(word in lowered for word in words):
            rgb = color
            break
    if rgb is None:
        hue = (_prompt_hash(prompt, seed) % 360) / 360.0
        rgb = colorsys.hsv_to_rgb(hue, 0.55, 0.85)
    metallic = 0.85 if any(word in lowered for word in _METALLIC_WORDS) else 0.05
    roughness = 0.3 if metallic > 0.5 else 0.6
    return (rgb[0], rgb[1], rgb[2], 1.0), metallic, roughness


# -- geometry ---------------------------------------------------------------


def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _normalize(v: Vec3) -> Vec3:
    length = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if length <= 1e-12:
        return (0.0, 1.0, 0.0)
    return (v[0] / length, v[1] / length, v[2] / length)


def _smooth_normals(positions: Sequence[Vec3], indices: Sequence[int]) -> list[Vec3]:
    sums = [[0.0, 0.0, 0.0] for _ in positions]
    for start in range(0, len(indices), 3):
        ia, ib, ic = indices[start : start + 3]
        face = _cross(_sub(positions[ib], positions[ia]), _sub(positions[ic], positions[ia]))
        for index in (ia, ib, ic):
            sums[index][0] += face[0]
            sums[index][1] += face[1]
            sums[index][2] += face[2]
    return [_normalize((s[0], s[1], s[2])) for s in sums]


def _flat(
    positions: Sequence[Vec3], indices: Sequence[int]
) -> tuple[list[Vec3], list[Vec3], list[int]]:
    out_positions: list[Vec3] = []
    out_normals: list[Vec3] = []
    for start in range(0, len(indices), 3):
        a, b, c = (positions[i] for i in indices[start : start + 3])
        normal = _normalize(_cross(_sub(b, a), _sub(c, a)))
        out_positions.extend((a, b, c))
        out_normals.extend((normal, normal, normal))
    return out_positions, out_normals, list(range(len(out_positions)))


def _box(_segments: int) -> tuple[list[Vec3], list[int], bool]:
    h = 0.5
    corners = [
        (-h, -h, -h),
        (h, -h, -h),
        (h, h, -h),
        (-h, h, -h),
        (-h, -h, h),
        (h, -h, h),
        (h, h, h),
        (-h, h, h),
    ]
    faces = [
        (4, 5, 6, 7),
        (1, 0, 3, 2),
        (5, 1, 2, 6),
        (0, 4, 7, 3),
        (7, 6, 2, 3),
        (0, 1, 5, 4),
    ]
    indices: list[int] = []
    for a, b, c, d in faces:
        indices.extend((a, b, c, a, c, d))
    return corners, indices, True


def _sphere(segments: int) -> tuple[list[Vec3], list[int], bool]:
    rings = max(6, segments // 2)
    positions: list[Vec3] = []
    for ring in range(rings + 1):
        phi = math.pi * ring / rings
        for seg in range(segments + 1):
            theta = 2 * math.pi * seg / segments
            positions.append(
                (
                    0.5 * math.sin(phi) * math.cos(theta),
                    0.5 * math.cos(phi),
                    0.5 * math.sin(phi) * math.sin(theta),
                )
            )
    indices: list[int] = []
    row = segments + 1
    for ring in range(rings):
        for seg in range(segments):
            a = ring * row + seg
            b = a + row
            if ring != 0:
                indices.extend((a, a + 1, b))
            if ring != rings - 1:
                indices.extend((a + 1, b + 1, b))
    return positions, indices, False


def _lathe_caps(
    segments: int,
    bottom_radius: float,
    top_radius: float,
) -> tuple[list[Vec3], list[int], bool]:
    """Cylinder/cone side with separate cap vertices so caps stay flat-shaded."""

    positions: list[Vec3] = []
    indices: list[int] = []
    y0, y1 = -0.5, 0.5
    ring = [
        (math.cos(2 * math.pi * s / segments), math.sin(2 * math.pi * s / segments))
        for s in range(segments)
    ]

    side_start = len(positions)
    for cx, cz in ring:
        positions.append((bottom_radius * cx, y0, bottom_radius * cz))
        positions.append((top_radius * cx, y1, top_radius * cz))
    for s in range(segments):
        b0 = side_start + 2 * s
        t0 = b0 + 1
        b1 = side_start + 2 * ((s + 1) % segments)
        t1 = b1 + 1
        if top_radius > 0:
            indices.extend((b0, t0, t1, b0, t1, b1))
        else:
            indices.extend((b0, t0, b1))

    bottom_center = len(positions)
    positions.append((0.0, y0, 0.0))
    bottom_ring = len(positions)
    positions.extend((bottom_radius * cx, y0, bottom_radius * cz) for cx, cz in ring)
    for s in range(segments):
        indices.extend((bottom_center, bottom_ring + s, bottom_ring + (s + 1) % segments))

    if top_radius > 0:
        top_center = len(positions)
        positions.append((0.0, y1, 0.0))
        top_ring = len(positions)
        positions.extend((top_radius * cx, y1, top_radius * cz) for cx, cz in ring)
        for s in range(segments):
            indices.extend((top_center, top_ring + (s + 1) % segments, top_ring + s))
    return positions, indices, False


def _cylinder(segments: int) -> tuple[list[Vec3], list[int], bool]:
    return _lathe_caps(segments, 0.4, 0.4)


def _cone(segments: int) -> tuple[list[Vec3], list[int], bool]:
    return _lathe_caps(segments, 0.5, 0.0)


def _torus(segments: int) -> tuple[list[Vec3], list[int], bool]:
    major, minor = 0.36, 0.14
    tube = max(8, segments // 2)
    positions: list[Vec3] = []
    for i in range(segments):
        u = 2 * math.pi * i / segments
        for j in range(tube):
            v = 2 * math.pi * j / tube
            r = major + minor * math.cos(v)
            positions.append((r * math.cos(u), minor * math.sin(v), r * math.sin(u)))
    indices: list[int] = []
    for i in range(segments):
        for j in range(tube):
            a = i * tube + j
            b = ((i + 1) % segments) * tube + j
            c = ((i + 1) % segments) * tube + (j + 1) % tube
            d = i * tube + (j + 1) % tube
            indices.extend((a, d, c, a, c, b))
    return positions, indices, False


def _crystal(segments: int) -> tuple[list[Vec3], list[int], bool]:
    sides = max(5, min(12, segments // 3))
    positions: list[Vec3] = [(0.0, 0.5, 0.0), (0.0, -0.5, 0.0)]
    for s in range(sides):
        angle = 2 * math.pi * s / sides
        positions.append((0.32 * math.cos(angle), 0.08, 0.32 * math.sin(angle)))
    indices: list[int] = []
    for s in range(sides):
        a = 2 + s
        b = 2 + (s + 1) % sides
        indices.extend((0, b, a, 1, a, b))
    return positions, indices, True


_BUILDERS: dict[str, Callable[[int], tuple[list[Vec3], list[int], bool]]] = {
    "box": _box,
    "sphere": _sphere,
    "cylinder": _cylinder,
    "cone": _cone,
    "torus": _torus,
    "crystal": _crystal,
}


def build_mesh(
    shape: str,
    *,
    segments: int,
    size: float,
    base_color: tuple[float, float, float, float],
    metallic: float,
    roughness: float,
) -> TriangleMesh:
    """Build a shape centred on the origin, resting its longest side at ``size`` metres."""

    builder = _BUILDERS.get(shape)
    if builder is None:
        raise ValueError(f"Unknown shape {shape!r}.")
    positions, indices, flat = builder(segments)
    positions = [(x * size, y * size, z * size) for x, y, z in positions]
    if flat:
        positions, normals, indices = _flat(positions, indices)
    else:
        normals = _smooth_normals(positions, indices)
    return TriangleMesh(
        positions=positions,
        normals=normals,
        indices=indices,
        base_color=base_color,
        metallic=metallic,
        roughness=roughness,
        name=shape,
    )


# -- preview ----------------------------------------------------------------


def render_preview(
    mesh: TriangleMesh,
    *,
    size: int = 512,
    background: tuple[int, int, int] = (24, 26, 34),
) -> Image.Image:
    """Render a flat-shaded three-quarter view of ``mesh`` with Pillow only."""

    supersample = 2
    canvas_size = size * supersample
    image = Image.new("RGB", (canvas_size, canvas_size), background)
    draw = ImageDraw.Draw(image)

    # Soft vertical gradient behind the object.
    top = tuple(min(255, c + 22) for c in background)
    for y in range(canvas_size):
        t = y / max(1, canvas_size - 1)
        color = tuple(int(top[i] * (1 - t) + background[i] * t) for i in range(3))
        draw.line([(0, y), (canvas_size, y)], fill=color)

    yaw, pitch = math.radians(35.0), math.radians(-24.0)
    cy, sy, cp, sp = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch)

    def to_view(p: Vec3) -> Vec3:
        x = cy * p[0] - sy * p[2]
        z = sy * p[0] + cy * p[2]
        y = cp * p[1] - sp * z
        z2 = sp * p[1] + cp * z
        return (x, y, z2)

    view = [to_view(p) for p in mesh.positions]
    xs = [v[0] for v in view]
    ys = [v[1] for v in view]
    extent = max(max(xs) - min(xs), max(ys) - min(ys), 1e-6)
    scale = canvas_size * 0.62 / extent
    mid_x = (max(xs) + min(xs)) / 2
    mid_y = (max(ys) + min(ys)) / 2
    center = canvas_size / 2

    def project(v: Vec3) -> tuple[float, float]:
        return (
            center + (v[0] - mid_x) * scale,
            center - (v[1] - mid_y) * scale + canvas_size * 0.02,
        )

    # Ground shadow.
    shadow = Image.new("L", (canvas_size, canvas_size), 0)
    shadow_draw = ImageDraw.Draw(shadow)
    base_y = center + (max(ys) - min(ys)) * scale / 2 + canvas_size * 0.03
    half_w = (max(xs) - min(xs)) * scale * 0.55
    shadow_draw.ellipse(
        [center - half_w, base_y - half_w * 0.16, center + half_w, base_y + half_w * 0.16],
        fill=120,
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(canvas_size * 0.02))
    image.paste((8, 8, 12), (0, 0), shadow)
    draw = ImageDraw.Draw(image)

    light = _normalize((-0.4, 0.75, 0.55))
    base = mesh.base_color
    specular_strength = 0.35 if mesh.metallic > 0.5 else 0.12
    triangles: list[tuple[float, list[tuple[float, float]], tuple[int, int, int]]] = []
    for start in range(0, len(mesh.indices), 3):
        ia, ib, ic = mesh.indices[start : start + 3]
        a, b, c = view[ia], view[ib], view[ic]
        normal = _normalize(_cross(_sub(b, a), _sub(c, a)))
        if normal[2] >= 0:  # facing away from a camera looking down -z
            continue
        # Shade with the smooth vertex normals averaged over the face.
        n = _normalize(
            tuple(  # type: ignore[arg-type]
                mesh.normals[ia][k] + mesh.normals[ib][k] + mesh.normals[ic][k] for k in range(3)
            )
        )
        n_view = to_view(n)
        diffuse = max(0.0, n_view[0] * light[0] + n_view[1] * light[1] - n_view[2] * light[2])
        half = _normalize((light[0], light[1], light[2] + 1.0))
        spec = max(0.0, n_view[0] * half[0] + n_view[1] * half[1] - n_view[2] * half[2]) ** 24
        shade = 0.36 + 0.64 * diffuse
        color = tuple(
            int(max(0, min(255, (base[k] * shade + spec * specular_strength) * 255)))
            for k in range(3)
        )
        depth = (a[2] + b[2] + c[2]) / 3
        triangles.append((depth, [project(a), project(b), project(c)], color))  # type: ignore[arg-type]

    # Painter's algorithm: farthest first. The camera looks down -z, so larger
    # z is farther away.
    triangles.sort(key=lambda item: -item[0])
    for _depth, points, color in triangles:
        draw.polygon(points, fill=color, outline=color)

    return image.resize((size, size), Image.Resampling.LANCZOS)


__all__ = [
    "DETAIL_SEGMENTS",
    "SHAPES",
    "build_mesh",
    "choose_material",
    "choose_shape",
    "render_preview",
]
