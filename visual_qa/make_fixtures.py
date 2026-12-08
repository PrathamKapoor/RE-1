"""Generate authorised synthetic VISQA fixtures.

Produces, for every detector category, a clean control, a defective case and a
boundary case (plus negative controls where meaningful). Each fixture is a
color PNG plus registered depth/normal/object-id/UV maps and a sidecar JSON
with declared camera pose and scene metadata.

All output is written under ``visual_qa/fixtures/``. Nothing here touches any
real game assets; every image and number is originally synthesized.
"""

from __future__ import annotations

import json
import math
import os
from typing import Dict, List, Tuple

from .camera import Camera
from .png import encode_grayscale16, encode_grayscale8, encode_rgb
from .frame import Frame

FIXTURE_DIR = os.path.join(os.path.dirname(__file__), "fixtures")

# Object id -> base color (unshaded, used by the occlusion detector).
PALETTE = {
    0: (0, 0, 0),        # background
    1: (200, 200, 200),  # white wall / floor
    2: (220, 50, 50),    # red
    3: (50, 180, 80),    # green
    4: (60, 100, 220),   # blue
    5: (230, 210, 50),   # yellow
    6: (160, 100, 60),   # brown
}

CAMERA = Camera((0.0, 1.6, 2.0), (0.0, 1.6, 0.0), (0.0, 1.0, 0.0), 60.0, 0.1, 50.0, 160, 120)
W, H = CAMERA.width, CAMERA.height


def _normal_rgb(nx: float, ny: float, nz: float) -> Tuple[int, int, int]:
    return (
        int((nx + 1.0) * 127.5),
        int((ny + 1.0) * 127.5),
        int((nz + 1.0) * 127.5),
    )


def build_frame(
    directory: str,
    stem: str,
    regions: List[dict],
    camera: Camera,
    scene_meta: Dict,
    materials: Dict[int, Dict],
) -> Dict[str, str]:
    """regions: dicts with x0,y0,x1,y1, depth_mm, obj_id, normal, mat_id, uv_mode."""
    n = W * H
    color = [0] * (n * 3)
    depth = [0] * n
    normal = [0] * (n * 3)
    oid = [0] * n
    uvu = [0] * n
    uvv = [0] * n

    for reg in regions:
        x0, y0, x1, y1 = reg["x0"], reg["y0"], reg["x1"], reg["y1"]
        iid = reg["obj_id"]
        nx, ny, nz = reg.get("normal", (0.0, 0.0, 1.0))
        mat = materials.get(reg.get("mat_id", 1), {})
        base = mat.get("base_color", PALETTE.get(iid, (128, 128, 128)))
        uv_mode = reg.get("uv_mode", "identity")
        u_scale = reg.get("u_scale", 1.0)
        v_scale = reg.get("v_scale", 1.0)
        for y in range(y0, y1):
            for x in range(x0, x1):
                idx = y * W + x
                color[idx * 3] = base[0]
                color[idx * 3 + 1] = base[1]
                color[idx * 3 + 2] = base[2]
                if "tread_y" in reg:
                    dy = camera.pixel_ray_direction(x, y)[1]
                    distance = (reg["tread_y"] - camera.position[1]) / dy
                    depth[idx] = round(distance * 1000)
                elif "plane_z" in reg:
                    dz = camera.pixel_ray_direction(x, y)[2]
                    distance = (reg["plane_z"] - camera.position[2]) / dz
                    depth[idx] = round(distance * 1000)
                else:
                    depth[idx] = int(reg["depth_mm"])
                oid[idx] = iid
                normal[idx * 3] = _normal_rgb(nx, ny, nz)[0]
                normal[idx * 3 + 1] = _normal_rgb(nx, ny, nz)[1]
                normal[idx * 3 + 2] = _normal_rgb(nx, ny, nz)[2]
                if uv_mode == "identity":
                    uvu[idx] = int((x / W) * 65535)
                    uvv[idx] = int((y / H) * 65535)
                elif uv_mode == "stretch_x":
                    # UV changes 8x faster in X than in Y -> high stretch.
                    uvu[idx] = int(((x / W) * 8.0 * u_scale) % 1.0 * 65535)
                    uvv[idx] = int(((y / H) * 0.125 * v_scale) % 1.0 * 65535)
                elif uv_mode == "shear":
                    uvu[idx] = int(((x / W + 0.5 * (y / H)) % 1.0) * 65535)
                    uvv[idx] = int((y / H) * 65535)

    os.makedirs(directory, exist_ok=True)
    paths: Dict[str, str] = {}
    paths["color"] = f"{directory}/{stem}_color.png"
    paths["depth"] = f"{directory}/{stem}_depth.png"
    paths["normals"] = f"{directory}/{stem}_normals.png"
    paths["ids"] = f"{directory}/{stem}_ids.png"
    paths["uv_u"] = f"{directory}/{stem}_uv_u.png"
    paths["uv_v"] = f"{directory}/{stem}_uv_v.png"
    with open(paths["color"], "wb") as fh:
        fh.write(encode_rgb(color, W, H))
    with open(paths["depth"], "wb") as fh:
        fh.write(encode_grayscale16(depth, W, H))
    with open(paths["normals"], "wb") as fh:
        fh.write(encode_rgb(normal, W, H))
    with open(paths["ids"], "wb") as fh:
        fh.write(encode_grayscale8(oid, W, H))
    with open(paths["uv_u"], "wb") as fh:
        fh.write(encode_grayscale16(uvu, W, H))
    with open(paths["uv_v"], "wb") as fh:
        fh.write(encode_grayscale16(uvv, W, H))

    meta = {
        "camera": camera.as_dict(),
        "scene": scene_meta,
        "materials": [{"id": k, **v} for k, v in materials.items()],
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


def full_background(regions_depth: float = 2500.0) -> List[dict]:
    """Single background region covering the whole frame."""
    return [{"x0": 0, "y0": 0, "x1": W, "y1": H, "depth_mm": regions_depth,
             "obj_id": 1, "normal": (0.0, 0.0, 1.0), "mat_id": 1}]


def main() -> None:
    os.makedirs(FIXTURE_DIR, exist_ok=True)
    materials = {
        1: {"base_color": PALETTE[1], "checkerboard": False},
        2: {"base_color": PALETTE[2], "checkerboard": False},
        3: {"base_color": PALETTE[3], "checkerboard": False},
        4: {"base_color": PALETTE[4], "checkerboard": False},
        5: {"base_color": PALETTE[5], "checkerboard": True, "check_scale": 8.0},
    }
    scene_base = {
        "objects": [
            {"id": 1, "kind": "wall", "mat_id": 1, "point": [0, 0, 0], "normal": [0, 0, 1]},
            {"id": 2, "kind": "wall", "mat_id": 2, "point": [0, 0, 0], "normal": [0, 0, 1]},
            {"id": 3, "kind": "wall", "mat_id": 3, "point": [0, 0, 0], "normal": [0, 0, 1]},
            {"id": 4, "kind": "wall", "mat_id": 4, "point": [0, 0, 0], "normal": [0, 0, 1]},
            {"id": 5, "kind": "wall", "mat_id": 5, "point": [0, 0, 0], "normal": [0, 0, 1]},
        ],
        "walls": [{"id": 1}, {"id": 2}, {"id": 3}, {"id": 4}, {"id": 5}],
        "grid_angles_deg": [0, 90, 180, 270],
        "up": [0.0, 1.0, 0.0],
        "stairs": [],
    }

    # ------------------------------------------------------------------ #
    # 1. camera_obstruction : near_foreground_coverage
    # ------------------------------------------------------------------ #
    # Clean: far background only -> 0% near (<0.6m).
    build_frame(FIXTURE_DIR, "obs_clean",
                full_background(2500.0), CAMERA, dict(scene_base), materials)
    # Defective: a close foreground slab (depth 0.30m) covering ~40% of pixels.
    close = [{"x0": 40, "y0": 30, "x1": 120, "y1": 90, "depth_mm": 300.0,
              "obj_id": 2, "normal": (0.0, 0.0, 1.0), "mat_id": 2}]
    build_frame(FIXTURE_DIR, "obs_defective",
                full_background(2500.0) + close, CAMERA, dict(scene_base), materials)
    # Boundary: close slab covering ~2% of pixels (threshold 0.02).
    # 2% of 19200 = 384 px. A slab at depth 0.30m spanning 48x8 px.
    bound = [{"x0": 56, "y0": 56, "x1": 104, "y1": 64, "depth_mm": 300.0,
              "obj_id": 2, "normal": (0.0, 0.0, 1.0), "mat_id": 2}]
    build_frame(FIXTURE_DIR, "obs_boundary",
                full_background(2500.0) + bound, CAMERA, dict(scene_base), materials)

    # ------------------------------------------------------------------ #
    # 2. geometry_clipping : near_plane_clip + floor_penetration
    # ------------------------------------------------------------------ #
    FLOOR_PLANE = {"id": 90, "mat_id": 1, "point": [0.0, 0.0, 0.0],
                   "normal": [0.0, 1.0, 0.0], "uv_scale": 1.0}
    # Clean: nothing at/below near plane (0.1m), no floor penetration.
    build_frame(FIXTURE_DIR, "clip_clean",
                full_background(2500.0), CAMERA,
                dict(scene_base, planes=[FLOOR_PLANE]), materials)
    # Defective near-clip: hand-crafted depth map has an object pixel at depth
    # == near plane (0.1m = 100 mm), inside the near margin.
    _write_hand_depth_frame("clip_defective_near_clip", CAMERA,
                            dict(scene_base, planes=[FLOOR_PLANE]),
                            materials, near_clip=True)
    # Defective floor penetration: box bottom below floor (metadata-derived).
    scene_pen = dict(scene_base, planes=[FLOOR_PLANE],
                     objects=[{"id": 1, "kind": "box", "mat_id": 1,
                               "center": [0, -0.1, 2.0], "size": [0.4, 0.4, 0.4]}])
    build_frame(FIXTURE_DIR, "clip_defective_penetration",
                full_background(2500.0), CAMERA, scene_pen, materials)
    # Boundary floor penetration: box bottom just inside the tolerance
    # (center_y - size/2 = 0.19 - 0.20 = -0.01 -> penetration 0.01 m <= 0.02 -> pass).
    scene_bound_pen = dict(scene_base, planes=[FLOOR_PLANE],
                           objects=[{"id": 1, "kind": "box", "mat_id": 1,
                                     "center": [0, 0.19, 2.0], "size": [0.4, 0.4, 0.4]}])
    build_frame(FIXTURE_DIR, "clip_boundary_penetration",
                full_background(2500.0), CAMERA, scene_bound_pen, materials)

    # ------------------------------------------------------------------ #
    # 3. wall_alignment : wall_vertical_and_grid_aligned
    # ------------------------------------------------------------------ #
    # Clean: all walls vertical (normal horizontal) -> |n·up| = 0.
    build_frame(FIXTURE_DIR, "wall_clean",
                full_background(2500.0), CAMERA, dict(scene_base), materials)
    # Defective: a tilted wall region (15 deg from vertical -> |n·up| = sin(15) ~0.259).
    tilted_wall = full_background(2500.0) + [
        {"x0": 60, "y0": 40, "x1": 100, "y1": 80, "depth_mm": 1500.0,
         "obj_id": 2, "normal": (math.cos(math.radians(15)), math.sin(math.radians(15)), 0.0),
         "mat_id": 2}]
    build_frame(FIXTURE_DIR, "wall_defective", tilted_wall, CAMERA, dict(scene_base), materials)
    # Boundary: tilt just at threshold (|n·up| == sin(5.55deg) ~ 0.097 == tolerance).
    ang = math.radians(5.55)
    yaw = math.radians(8)
    bound_wall = full_background(2500.0) + [
        {"x0": 60, "y0": 40, "x1": 100, "y1": 80, "depth_mm": 1500.0,
         "obj_id": 2, "normal": (math.cos(ang) * math.cos(yaw), math.sin(ang),
                                 math.cos(ang) * math.sin(yaw)), "mat_id": 2}]
    build_frame(FIXTURE_DIR, "wall_boundary", bound_wall, CAMERA, dict(scene_base), materials)

    # ------------------------------------------------------------------ #
    # 4. stair_alignment : stair_rise_uniformity
    # ------------------------------------------------------------------ #
    scene_stairs = dict(scene_base, walls=[{"id": 1}], stairs=[{"id": 4, "step_count": 3}])
    for stem, levels in (
        ("stair_clean", (1.0, 1.15, 1.30)),
        ("stair_defective", (1.0, 1.15, 1.37)),
        ("stair_boundary", (1.0, 1.15, 1.339)),
    ):
        treads = [
            {"x0": x0, "x1": x1, "y0": y0, "y1": y1, "tread_y": level,
             "obj_id": 4, "normal": (0, 1, 0), "mat_id": 4}
            for (x0, x1, y0, y1), level in zip(
                ((58, 102, 90, 99), (64, 96, 84, 90), (70, 90, 76, 84)), levels)
        ]
        build_frame(FIXTURE_DIR, stem, full_background() + treads, CAMERA, scene_stairs, materials)

    # ------------------------------------------------------------------ #
    # 5. texture_distortion : uv_stretch_and_shear
    # ------------------------------------------------------------------ #
    # Texture fixtures cover the whole frame with object id 5 so the UV Jacobian
    # is measured without edge-crossing into a differently-mapped background.
    tex_region = {"x0": 0, "y0": 0, "x1": W, "y1": H, "depth_mm": 1500.0,
                  "obj_id": 5, "normal": (0.0, 0.0, 1.0), "mat_id": 5}
    scene_tex = dict(scene_base,
                     materials=[{"id": 5, "base_color": PALETTE[5],
                                 "checkerboard": True, "check_scale": 8.0}])
    # Clean: identity UV -> stretch ~1.33 (aspect ratio only).
    build_frame(FIXTURE_DIR, "tex_clean", [dict(tex_region, uv_mode="identity")],
                CAMERA, scene_tex, materials)
    # Defective: stretch_x UV -> high condition number (~48x).
    build_frame(FIXTURE_DIR, "tex_defective", [dict(tex_region, uv_mode="stretch_x")],
                CAMERA, scene_tex, materials)
    # Boundary: stretch just under the 2.5 threshold (u_scale 0.05 -> ~2.4x),
    # a negative control showing the detector tolerates stretch up to the limit.
    build_frame(FIXTURE_DIR, "tex_boundary",
                [dict(tex_region, uv_mode="stretch_x", u_scale=0.05)],
                CAMERA, scene_tex, materials)

    # ------------------------------------------------------------------ #
    # 6. incorrect_occlusion : depth_vs_color_occlusion_order
    # ------------------------------------------------------------------ #
    # A box projects to 40 x 20 pixels in front of an infinite background plane.
    # Bad pixels consistently record the farther surface in color, ID and depth.
    scene_occlusion = {
        "planes": [{"id": 1, "mat_id": 1, "point": [0, 0, -0.5], "normal": [0, 0, 1]}],
        "objects": [{"id": 2, "kind": "box", "mat_id": 2, "center": [0, 1.6, 0.95],
                     "size": [80 * CAMERA.tan_fov / H, 40 * CAMERA.tan_fov / H, 0.1]}],
    }
    background = dict(full_background()[0], plane_z=-0.5)
    near = dict(background, x0=60, y0=50, x1=100, y1=70, plane_z=1.0, obj_id=2, mat_id=2)
    for stem, shown in (
        ("occ_clean", [near]),
        ("occ_defective", []),
        ("occ_boundary", [near, dict(background, x0=60, y0=50, x1=68, y1=54)]),
    ):
        build_frame(FIXTURE_DIR, stem, [background] + shown, CAMERA, scene_occlusion, materials)

    # ------------------------------------------------------------------ #
    # 7. animation_camera_consistency : inter_frame_camera_motion (two frames)
    # ------------------------------------------------------------------ #
    cam_small = Camera((0.0, 1.6, 2.0), (0.0, 1.6, 0.0), (0.0, 1.0, 0.0), 60.0, 0.1, 50.0, W, H)
    cam_big = Camera((3.0, 1.6, 2.0), (3.0, 1.6, 0.0), (0.0, 1.0, 0.0), 60.0, 0.1, 50.0, W, H)
    # Clean pair: 0 m position delta.
    p1 = build_frame(FIXTURE_DIR, "cons_clean_a", full_background(2500.0), cam_small,
                     dict(scene_base), materials)
    p2 = build_frame(FIXTURE_DIR, "cons_clean_b", full_background(2500.0), cam_small,
                     dict(scene_base), materials)
    # Defective pair: 3.0 m position delta (>0.5 threshold).
    p3 = build_frame(FIXTURE_DIR, "cons_def_a", full_background(2500.0), cam_small,
                     dict(scene_base), materials)
    p4 = build_frame(FIXTURE_DIR, "cons_def_b", full_background(2500.0), cam_big,
                     dict(scene_base), materials)
    print("fixtures written to", FIXTURE_DIR)
    for key in ("obs_clean", "obs_defective", "occ_clean", "occ_defective"):
        print(key, "->", FIXTURE_DIR)


def _write_hand_depth_frame(stem: str, camera: Camera, scene_meta: Dict,
                            materials: Dict, near_clip: bool) -> None:
    """Hand-craft a frame whose depth map puts an object at the near plane."""
    n = W * H
    color = [0] * (n * 3)
    depth = [0] * n
    normal = [0] * (n * 3)
    oid = [0] * n
    uvu = [0] * n
    uvv = [0] * n
    for y in range(H):
        for x in range(W):
            idx = y * W + x
            color[idx * 3:idx * 3 + 3] = PALETTE[1]
            depth[idx] = 2500
            normal[idx * 3:idx * 3 + 3] = (127, 127, 255)
            uvu[idx] = int((x / W) * 65535)
            uvv[idx] = int((y / H) * 65535)
    # a central object region at the near plane (depth == near = 0.1m = 100 mm)
    for y in range(50, 70):
        for x in range(70, 90):
            idx = y * W + x
            color[idx * 3:idx * 3 + 3] = PALETTE[2]
            depth[idx] = 100 if near_clip else 200  # 100mm == near plane
            oid[idx] = 2
            normal[idx * 3:idx * 3 + 3] = (127, 127, 255)

    directory = FIXTURE_DIR
    paths = {}
    paths["color"] = f"{directory}/{stem}_color.png"
    paths["depth"] = f"{directory}/{stem}_depth.png"
    paths["normals"] = f"{directory}/{stem}_normals.png"
    paths["ids"] = f"{directory}/{stem}_ids.png"
    paths["uv_u"] = f"{directory}/{stem}_uv_u.png"
    paths["uv_v"] = f"{directory}/{stem}_uv_v.png"
    with open(paths["color"], "wb") as fh:
        fh.write(encode_rgb(color, W, H))
    with open(paths["depth"], "wb") as fh:
        fh.write(encode_grayscale16(depth, W, H))
    with open(paths["normals"], "wb") as fh:
        fh.write(encode_rgb(normal, W, H))
    with open(paths["ids"], "wb") as fh:
        fh.write(encode_grayscale8(oid, W, H))
    with open(paths["uv_u"], "wb") as fh:
        fh.write(encode_grayscale16(uvu, W, H))
    with open(paths["uv_v"], "wb") as fh:
        fh.write(encode_grayscale16(uvv, W, H))
    meta = {"camera": camera.as_dict(), "scene": scene_meta,
            "materials": [{"id": k, **v} for k, v in materials.items()],
            "depth": os.path.basename(paths["depth"]),
            "normals": os.path.basename(paths["normals"]),
            "object_ids": os.path.basename(paths["ids"]),
            "uv_u": os.path.basename(paths["uv_u"]),
            "uv_v": os.path.basename(paths["uv_v"])}
    paths["meta"] = f"{directory}/{stem}_meta.json"
    with open(paths["meta"], "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)


if __name__ == "__main__":
    main()
