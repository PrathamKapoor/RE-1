"""Synthetic scene renderer (pure standard library).

Generates authorised synthetic fixtures: a color image plus registered depth,
normal, object-id and UV auxiliary maps. The renderer is only used to produce
fixtures; detectors consume the emitted maps and metadata directly.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .camera import Camera, _add, _cross, _dot, _normalize, _scale, _sub
from .png import (
    encode_grayscale16,
    encode_grayscale8,
    encode_png,
    encode_rgb,
)

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
RED = (220, 40, 40)
GREEN = (40, 180, 80)
BLUE = (60, 100, 220)
YELLOW = (230, 210, 50)
CYAN = (60, 200, 200)
GRAY = (130, 130, 130)
BROWN = (150, 100, 60)


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _mat3_rotate_y(angle_deg: float):
    """Return (ux, uy, uz) basis rows rotating a vector by angle around Y."""
    a = math.radians(angle_deg)
    s, c = math.sin(a), math.cos(a)
    # columns of the rotation matrix applied to local vectors
    return ((c, 0.0, -s), (0.0, 1.0, 0.0), (s, 0.0, c))


def _rotate_point(point, angle_deg):
    (c, _, s), _, (_, _, c2) = _mat3_rotate_y(angle_deg)
    # matrix columns: (c,0,s), (0,1,0), (-s,0,c) -> active rotation by +angle
    a = math.radians(angle_deg)
    si, co = math.sin(a), math.cos(a)
    x, y, z = point
    return (co * x + si * z, y, -si * x + co * z)


@dataclass
class Material:
    mat_id: int
    base_color: Tuple[int, int, int] = WHITE
    checkerboard: bool = False
    check_scale: float = 1.0  # checks per unit length
    check_color2: Tuple[int, int, int] = BLACK
    shaded: bool = True  # apply Lambertian shading


@dataclass
class Plane:
    """Infinite plane: point + unit normal. Front side is the normal direction."""
    obj_id: int
    mat_id: int
    point: Tuple[float, float, float]
    normal: Tuple[float, float, float]
    uv_scale: float = 1.0


@dataclass
class Box:
    obj_id: int
    mat_id: int
    center: Tuple[float, float, float]
    size: Tuple[float, float, float]  # wx, wy, wz
    rotation_y_deg: float = 0.0


@dataclass
class Scene:
    camera: Camera
    materials: List[Material] = field(default_factory=list)
    planes: List[Plane] = field(default_factory=list)
    boxes: List[Box] = field(default_factory=list)
    background_color: Tuple[int, int, int] = BLACK
    light_dir: Tuple[float, float, float] = (0.25, 0.7, 0.45)


def _material_by_id(scene: Scene, mat_id: int) -> Material:
    for mat in scene.materials:
        if mat.mat_id == mat_id:
            return mat
    raise ValueError(f"unknown material id {mat_id}")


def _box_local_point(box: Box, world: Tuple[float, float, float]) -> Tuple[float, float, float]:
    a = math.radians(box.rotation_y_deg)
    si, co = math.sin(a), math.cos(a)
    dx, dy, dz = _sub(world, box.center)
    # inverse rotation (by -angle)
    lx = co * dx - si * dz
    lz = si * dx + co * dz
    return (lx, dy, lz)


def _hit_box(ray_origin, ray_dir, box: Box) -> Optional[Tuple[float, Tuple[float, float, float],
                                                              Tuple[float, float]]]:
    o = _box_local_point(box, ray_origin)
    # rotate ray direction into box local space (inverse rotation of direction)
    a = math.radians(box.rotation_y_deg)
    si, co = math.sin(a), math.cos(a)
    rx, ry, rz = ray_dir
    ld = (co * rx - si * rz, ry, si * rx + co * rz)
    half = (box.size[0] / 2.0, box.size[1] / 2.0, box.size[2] / 2.0)

    t_min, t_max = -float("inf"), float("inf")
    entry_axis = exit_axis = -1
    for i, (origin, direction, extent) in enumerate(zip(o, ld, half)):
        if direction == 0:
            if abs(origin) > extent:
                return None
            continue
        lo = (-extent - origin) / direction
        hi = (extent - origin) / direction
        if direction < 0:
            lo, hi = hi, lo
        if lo > t_min:
            t_min = lo
            entry_axis = i
        if hi < t_max:
            t_max = hi
            exit_axis = i
        if t_min > t_max:
            return None
    if t_max < 0.0:
        return None
    t, axis = (t_min, entry_axis) if t_min >= 0 else (t_max, exit_axis)
    hit = (o[0] + ld[0] * t, o[1] + ld[1] * t, o[2] + ld[2] * t)
    # world-space normal for the hit face
    sign = 1.0 if hit[axis] >= 0 else -1.0
    local_normal = [0.0, 0.0, 0.0]
    local_normal[axis] = sign
    lx, ly, lz = local_normal
    wx = co * lx - si * lz
    wz = si * lx + co * lz
    world_normal = _normalize((wx, ly, wz))

    # UV on the hit face: use the two dominant local axes
    u_axis, v_axis = _face_uv_axes(2 * axis + int(sign > 0))
    ua = _dot(hit, u_axis) / box.size[_dominant(u_axis)] + 0.5
    va = _dot(hit, v_axis) / box.size[_dominant(v_axis)] + 0.5
    return t, world_normal, (ua % 1.0, va % 1.0)


def _dominant(axis: Tuple[float, float, float]) -> int:
    return max(range(3), key=lambda i: abs(axis[i]))


def _face_uv_axes(face: int) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]:
    if face == 0:  # -X
        return ((0.0, 0.0, -1.0), (0.0, 1.0, 0.0))
    if face == 1:  # +X
        return ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    if face == 2:  # -Y
        return ((1.0, 0.0, 0.0), (0.0, 0.0, -1.0))
    if face == 3:  # +Y
        return ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    if face == 4:  # -Z
        return ((-1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    return ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0))  # +Z


def _hit_plane(ray_origin, ray_dir, plane: Plane) -> Optional[Tuple[float,
                                                                     Tuple[float, float, float],
                                                                     Tuple[float, float]]]:
    nd = _dot(ray_dir, plane.normal)
    if abs(nd) < 1e-9:
        return None
    t = _dot(_sub(plane.point, ray_origin), plane.normal) / nd
    if t < 0.0:
        return None
    hit = _add(ray_origin, _scale(ray_dir, t))
    # planar UV from an arbitrary screen-aligned basis scaled by uv_scale
    ref = (1.0, 0.0, 0.0) if abs(plane.normal[0]) < 0.9 else (0.0, 1.0, 0.0)
    u_axis = _normalize(_cross(ref, plane.normal))
    v_axis = _normalize(_cross(plane.normal, u_axis))
    rel = _sub(hit, plane.point)
    u = (_dot(rel, u_axis) * plane.uv_scale) % 1.0
    v = (_dot(rel, v_axis) * plane.uv_scale) % 1.0
    normal = plane.normal if nd < 0 else _scale(plane.normal, -1.0)
    return t, normal, (u, v)


def _shade(base, normal, light_dir, shaded: bool) -> Tuple[int, int, int]:
    if not shaded:
        return base
    diffuse = max(0.0, _dot(normal, light_dir))
    level = 0.35 + 0.65 * diffuse
    return tuple(_clamp(int(c * level + 0.5), 0, 255) for c in base)


def _checker_color(mat: Material, uv: Tuple[float, float]) -> Tuple[int, int, int]:
    u, v = uv
    if (math.floor(u * mat.check_scale) + math.floor(v * mat.check_scale)) % 2 == 0:
        return mat.base_color
    return mat.check_color2


def render(scene: Scene) -> dict:
    """Render the scene. Returns dict of PNGImage-like pixel arrays plus maps.

    Keys: ``color`` (RGB ints flat), ``depth_mm`` (int flat), ``normal`` (RGB
    ints flat), ``object_id`` (int flat), ``uv_u`` (0..65535 int flat),
    ``uv_v`` (0..65535 int flat).
    """
    cam = scene.camera
    w, h = cam.width, cam.height
    n_pixels = w * h
    color = list(scene.background_color) * n_pixels
    depth = [0] * n_pixels
    normal = [0] * (n_pixels * 3)
    obj_id = [0] * n_pixels
    uv_u = [0] * n_pixels
    uv_v = [0] * n_pixels
    nearest = [float("inf")] * n_pixels

    def consider(idx, ray_origin, ray_dir, obj_id_val, mat_id_val, hit):
        nonlocal color, depth, normal, obj_id, uv_u, uv_v, nearest
        t, surf_normal, uv = hit
        if t < nearest[idx] and cam.near <= t <= cam.far:
            nearest[idx] = t
            depth[idx] = int(_clamp(t * 1000.0, 0, 65535))
            obj_id[idx] = obj_id_val
            normal[idx * 3] = int(_clamp((surf_normal[0] + 1.0) * 127.5, 0, 255))
            normal[idx * 3 + 1] = int(_clamp((surf_normal[1] + 1.0) * 127.5, 0, 255))
            normal[idx * 3 + 2] = int(_clamp((surf_normal[2] + 1.0) * 127.5, 0, 255))
            uv_u[idx] = int(_clamp(uv[0] * 65535, 0, 65535))
            uv_v[idx] = int(_clamp(uv[1] * 65535, 0, 65535))
            mat = _material_by_id(scene, mat_id_val)
            base = _checker_color(mat, uv) if mat.checkerboard else mat.base_color
            color[idx * 3:idx * 3 + 3] = list(_shade(base, surf_normal,
                                                      scene.light_dir, mat.shaded))

    for y in range(h):
        for x in range(w):
            idx = y * w + x
            ray_dir = cam.pixel_ray_direction(x, y)
            for plane in scene.planes:
                hit = _hit_plane(cam.position, ray_dir, plane)
                if hit is not None:
                    consider(idx, cam.position, ray_dir, plane.obj_id,
                             plane.mat_id, hit)
            for box in scene.boxes:
                hit = _hit_box(cam.position, ray_dir, box)
                if hit is not None:
                    consider(idx, cam.position, ray_dir, box.obj_id,
                             box.mat_id, hit)

    return {
        "color": color,
        "depth_mm": depth,
        "normal": normal,
        "object_id": obj_id,
        "uv_u": uv_u,
        "uv_v": uv_v,
    }


def write_render(directory: str, stem: str, render_data: dict, camera: Camera,
                 scene_meta: dict) -> dict:
    """Write PNG artifacts and sidecar JSON; returns artifact paths."""
    import os

    os.makedirs(directory, exist_ok=True)
    w, h = camera.width, camera.height
    paths = {}
    paths["color"] = f"{directory}/{stem}_color.png"
    paths["depth"] = f"{directory}/{stem}_depth.png"
    paths["normals"] = f"{directory}/{stem}_normals.png"
    paths["ids"] = f"{directory}/{stem}_ids.png"
    paths["uv_u"] = f"{directory}/{stem}_uv_u.png"
    paths["uv_v"] = f"{directory}/{stem}_uv_v.png"
    with open(paths["color"], "wb") as fh:
        fh.write(encode_rgb(render_data["color"], w, h))
    with open(paths["depth"], "wb") as fh:
        fh.write(encode_grayscale16(render_data["depth_mm"], w, h))
    with open(paths["normals"], "wb") as fh:
        fh.write(encode_rgb(render_data["normal"], w, h))
    with open(paths["ids"], "wb") as fh:
        fh.write(encode_grayscale8(render_data["object_id"], w, h))
    with open(paths["uv_u"], "wb") as fh:
        fh.write(encode_grayscale16(render_data["uv_u"], w, h))
    with open(paths["uv_v"], "wb") as fh:
        fh.write(encode_grayscale16(render_data["uv_v"], w, h))
    # Embed relative auxiliary-map paths in the sidecar so Frame.load can
    # resolve them next to the metadata file.
    meta = {
        "camera": camera.as_dict(),
        "scene": scene_meta,
        "depth": os.path.basename(paths["depth"]),
        "normals": os.path.basename(paths["normals"]),
        "object_ids": os.path.basename(paths["ids"]),
        "uv_u": os.path.basename(paths["uv_u"]),
        "uv_v": os.path.basename(paths["uv_v"]),
    }
    paths["meta"] = f"{directory}/{stem}_meta.json"
    with open(paths["meta"], "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
    return paths
