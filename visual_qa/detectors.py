"""Visual QA detectors.

Each detector receives a :class:`visual_qa.frame.Frame` (or a list of frames for
inter-frame checks) and returns a list of :class:`visual_qa.report.Finding`.

Measurements are explicitly tagged by evidence source:

* ``pixels``            - measured from the color screenshot pixels.
* ``auxiliary_maps``    - measured from depth/normals/object-id/UV renders.
* ``scene_metadata``    - declared scene geometry (never an image detection).
* ``camera_metadata``   - declared camera poses.
* ``fused``             - combination of the above.
* ``none``              - check did not have measurable evidence.

A color image alone cannot establish depth, occlusion order, wall tilt or UV
stretch, so the detectors that need those properties require auxiliary maps or
declared metadata and say so in ``evidence.source`` and ``limitations``.
"""

from __future__ import annotations

import math
import os
from statistics import median
from typing import List, Optional, Sequence, Tuple

from .camera import Camera, _add, _cross, _dot, _normalize, _sub, _scale
from .frame import Frame, flat_grayscale, flat_rgb, normal_vector
from .report import DEFAULT_THRESHOLDS, Finding, finding
from .scene import Box, Plane, _hit_box, _hit_plane

CAT_OBSTRUCTION = "camera_obstruction"
CAT_CLIPPING = "geometry_clipping"
CAT_WALL = "wall_alignment"
CAT_STAIR = "stair_alignment"
CAT_TEXTURE = "texture_distortion"
CAT_OCCLUSION = "incorrect_occlusion"
CAT_MATERIAL = "material_color_consistency"
CAT_CONSISTENCY = "animation_camera_consistency"

ALL_CATEGORIES = [CAT_OBSTRUCTION, CAT_CLIPPING, CAT_WALL, CAT_STAIR, CAT_TEXTURE,
                  CAT_OCCLUSION, CAT_MATERIAL, CAT_CONSISTENCY]


# --------------------------------------------------------------------------- #
# small math helpers
# --------------------------------------------------------------------------- #

def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _bbox(mask: Sequence[bool], width: int, height: int) -> Optional[List[int]]:
    xs = [x for y in range(height) for x in range(width) if mask[y * width + x]]
    ys = [y for y in range(height) for x in range(width) if mask[y * width + x]]
    if not xs:
        return None
    return [min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1]


def _yaw_deg(nx: float, nz: float) -> float:
    return (math.degrees(math.atan2(nx, nz)) + 360.0) % 360.0


def _grid_deviation(yaw: float, grid_angles: Sequence[float]) -> float:
    return min(abs((yaw - a + 180.0) % 360.0 - 180.0) for a in grid_angles)


def _reconstruct_world(depth_mm: List[int], camera: Camera) -> List[Optional[Tuple[float, float, float]]]:
    """World point per pixel from a depth map (depth==0 means no surface)."""
    points: List[Optional[Tuple[float, float, float]]] = []
    for y in range(camera.height):
        for x in range(camera.width):
            d = depth_mm[y * camera.width + x]
            if d <= 0:
                points.append(None)
                continue
            direction = camera.pixel_ray_direction(x, y)
            point = _sub(camera.position, _scale(direction, -d / 1000.0))
            points.append(point)
    return points


# --------------------------------------------------------------------------- #
# 1. camera obstruction
# --------------------------------------------------------------------------- #

def detect_camera_obstruction(frame: Frame, thresholds: dict) -> List[Finding]:
    cfg = dict(DEFAULT_THRESHOLDS[CAT_OBSTRUCTION], **thresholds.get(CAT_OBSTRUCTION, {}))
    depth_mm = flat_grayscale(frame.depth) if frame.depth is not None else None
    w, h = frame.width, frame.height
    total = w * h
    near_depth_m = float(cfg["obstruction_depth_m"])
    max_near_fraction = float(cfg["max_near_fraction"])

    if depth_mm is None:
        return [finding(
            CAT_OBSTRUCTION, "near_foreground_coverage", True,
            {"near_pixel_fraction": None, "near_depth_m": near_depth_m},
            {"max_near_fraction": max_near_fraction, "obstruction_depth_m": near_depth_m},
            {"region": "full_frame", "artifact": frame.image_path, "source": "none"},
            "no depth map available: obstruction depth cannot be measured from color alone",
        )]

    near_count = sum(1 for d in depth_mm if 0 < d < near_depth_m * 1000.0)
    fraction = near_count / total
    mask = [0 < d < near_depth_m * 1000.0 for d in depth_mm]
    region = _bbox(mask, w, h)
    measured = {"near_pixel_fraction": fraction,
                "near_pixel_count": near_count,
                "total_pixels": total,
                "near_depth_m": near_depth_m}
    threshold = {"max_near_fraction": max_near_fraction,
                 "obstruction_depth_m": near_depth_m}
    pass_ = fraction <= max_near_fraction
    evidence = {"region": region if region else [0, 0, w, h],
                "artifact": os.path.basename(frame.image_path),
                "source": "auxiliary_maps"}
    limitations = ("requires a registered depth map; color image alone cannot "
                   "reliably distinguish a close foreground object from a distant "
                   "one of similar apparent size.")
    return [finding(CAT_OBSTRUCTION, "near_foreground_coverage", pass_, measured,
                    threshold, evidence, limitations)]


# --------------------------------------------------------------------------- #
# 2. geometry clipping
# --------------------------------------------------------------------------- #

def detect_geometry_clipping(frame: Frame, thresholds: dict) -> List[Finding]:
    cfg = dict(DEFAULT_THRESHOLDS[CAT_CLIPPING], **thresholds.get(CAT_CLIPPING, {}))
    camera = frame.camera
    near_margin_m = float(cfg["near_plane_margin_m"])
    max_clipped_fraction = float(cfg["max_clipped_fraction"])
    penetration_tol_m = float(cfg["floor_penetration_tolerance_m"])
    w, h = frame.width, frame.height
    total = w * h

    findings: List[Finding] = []

    # --- check 2a: near-plane clipping (depth-derived) --------------------- #
    depth_mm = flat_grayscale(frame.depth) if frame.depth is not None else None
    ids = flat_grayscale(frame.object_ids) if frame.object_ids is not None else None
    near_mm = (camera.near if camera else 0.0) * 1000.0

    if depth_mm is None or camera is None or ids is None:
        measured = {"clipped_pixel_fraction": None, "near_plane_m": camera.near if camera else None}
        findings.append(finding(
            CAT_CLIPPING, "near_plane_clip", True, measured,
            {"max_clipped_fraction": max_clipped_fraction, "near_plane_m": camera.near if camera else None},
            {"region": "full_frame", "artifact": frame.image_path, "source": "none"},
            "depth map, object ids and camera metadata required to detect near-plane clipping"))
    else:
        clipped = [d > 0 and ids[i] != 0 and d <= near_mm + near_margin_m * 1000.0
                   for i, d in enumerate(depth_mm)]
        clipped_count = sum(clipped)
        fraction = clipped_count / total
        measured = {"clipped_pixel_fraction": fraction,
                    "clipped_pixel_count": clipped_count,
                    "near_plane_m": camera.near,
                    "near_margin_m": near_margin_m}
        pass_ = fraction <= max_clipped_fraction
        region = _bbox(clipped, w, h)
        findings.append(finding(
            CAT_CLIPPING, "near_plane_clip", pass_, measured,
            {"max_clipped_fraction": max_clipped_fraction, "near_plane_m": camera.near},
            {"region": region if region else [0, 0, w, h],
             "artifact": os.path.basename(frame.image_path), "source": "fused"},
            "flags object geometry rendered at or inside the camera near plane; "
            "sub-pixel slivers below the pixel grid are not detectable"))

    # --- check 2b: floor penetration (metadata-derived) -------------------- #
    floor = None
    for obj in frame.scene.get("objects", []):
        if obj.get("kind") == "floor" or obj.get("role") == "floor":
            floor = obj
            break
    planes = frame.scene.get("planes", [])
    if floor is None and planes:
        for p in planes:
            n = p.get("normal", [0, 0, 0])
            if abs(n[1]) > 0.9:
                floor = p
                break

    if floor is None:
        measured = {"floor_penetration_m": None}
        findings.append(finding(
            CAT_CLIPPING, "floor_penetration", True, measured,
            {"floor_penetration_tolerance_m": penetration_tol_m},
            {"region": "full_frame", "artifact": frame.image_path, "source": "none"},
            "no floor plane declared in scene metadata; penetration cannot be validated"))
    else:
        f_point = floor.get("point", [0.0, 0.0, 0.0])
        floor_y = float(f_point[1])
        boxes = [o for o in frame.scene.get("objects", []) if o.get("kind") == "box"]
        max_penetration = 0.0
        penetrated = []
        for box in boxes:
            c = box.get("center", [0.0, 0.0, 0.0])
            size = box.get("size", [0.0, 0.0, 0.0])
            bottom = float(c[1]) - float(size[1]) / 2.0
            penetration = max(0.0, floor_y - bottom)
            if penetration > 1e-6:
                penetrated.append({"object_id": box.get("id"), "penetration_m": penetration})
            max_penetration = max(max_penetration, penetration)
        pass_ = max_penetration <= penetration_tol_m
        measured = {"floor_penetration_m": max_penetration,
                    "floor_y": floor_y,
                    "penetrated_objects": penetrated}
        findings.append(finding(
            CAT_CLIPPING, "floor_penetration", pass_, measured,
            {"floor_penetration_tolerance_m": penetration_tol_m},
            {"region": "full_frame", "artifact": frame.image_path, "source": "scene_metadata"},
            "metadata-derived validation: compares declared object bounds against "
            "the declared floor plane; a single view cannot confirm hidden "
            "interpenetration"))
    return findings


# --------------------------------------------------------------------------- #
# 3. wall alignment
# --------------------------------------------------------------------------- #

def detect_wall_alignment(frame: Frame, thresholds: dict) -> List[Finding]:
    cfg = dict(DEFAULT_THRESHOLDS[CAT_WALL], **thresholds.get(CAT_WALL, {}))
    max_vert_dev = float(cfg["max_vertical_deviation"])
    max_grid_dev = float(cfg["max_grid_deviation_deg"])
    grid_angles = [float(a) for a in frame.scene.get("grid_angles_deg", [0, 90, 180, 270])]
    up = tuple(frame.scene.get("up", [0.0, 1.0, 0.0]))
    wall_ids = [int(w["id"]) for w in frame.scene.get("walls", [])]

    findings: List[Finding] = []
    ids = flat_grayscale(frame.object_ids) if frame.object_ids is not None else None

    if not wall_ids or frame.normals is None or ids is None:
        return [finding(
            CAT_WALL, "wall_vertical_and_grid_aligned", True,
            {"max_vertical_deviation": None, "max_grid_deviation_deg": None},
            {"max_vertical_deviation": max_vert_dev, "max_grid_deviation_deg": max_grid_dev},
            {"region": "full_frame", "artifact": frame.image_path, "source": "none"},
            "wall ids, normals map and scene metadata required to check wall alignment")]

    normals = frame.normals
    w, h = normals.width, normals.height
    max_vert = 0.0
    max_grid = 0.0
    region_points = []
    target = set(wall_ids)
    for idx in range(w * h):
        if ids[idx] in target:
            x, y = idx % w, idx // w
            region_points.append((x, y))
            nx, ny, nz = normal_vector(normals, x, y)
            max_vert = max(max_vert, abs(_dot((nx, ny, nz), up)))
            max_grid = max(max_grid, _grid_deviation(_yaw_deg(nx, nz), grid_angles))

    pass_ = max_vert <= max_vert_dev and max_grid <= max_grid_dev
    measured = {"max_vertical_deviation": max_vert if region_points else None,
                "max_grid_deviation_deg": max_grid if region_points else None,
                "wall_pixel_count": len(region_points)}
    region = _bbox([ids[i] in target for i in range(w * h)], w, h) if region_points else [0, 0, w, h]
    findings.append(finding(
        CAT_WALL, "wall_vertical_and_grid_aligned", pass_, measured,
        {"max_vertical_deviation": max_vert_dev, "max_grid_deviation_deg": max_grid_dev},
        {"region": region, "artifact": os.path.basename(frame.image_path),
         "source": "fused" if region_points else "none"},
        "wall tilt is measured from the normal map; a color image alone cannot "
        "distinguish a tilted wall from a lit flat wall, and occlusion can hide "
        "misaligned wall sections"))
    return findings


# --------------------------------------------------------------------------- #
# 4. stair alignment
# --------------------------------------------------------------------------- #

def _tread_levels(elevations: dict[int, float], width: int) -> List[float]:
    """Find connected, approximately horizontal patches in the registered map."""
    tolerance_m = 0.003  # allow millimetre depth quantization and reconstruction error
    remaining = set(elevations)
    patches = []
    for seed in elevations:
        if seed not in remaining:
            continue
        remaining.remove(seed)
        pending = [seed]
        heights = []
        while pending:
            i = pending.pop()
            heights.append(elevations[i])
            neighbors = [i - width, i + width]
            if i % width > 0:
                neighbors.append(i - 1)
            if i % width < width - 1:
                neighbors.append(i + 1)
            for j in neighbors:
                if j in remaining and abs(elevations[j] - elevations[seed]) <= tolerance_m:
                    remaining.remove(j)
                    pending.append(j)
        if len(heights) >= 2:
            patches.append(median(heights))

    # One tread can appear in several islands if partly obscured.
    levels = []
    for height in sorted(patches):
        if not levels or height - levels[-1] > tolerance_m:
            levels.append(height)
    return levels


def detect_stair_alignment(frame: Frame, thresholds: dict) -> List[Finding]:
    cfg = dict(DEFAULT_THRESHOLDS[CAT_STAIR], **thresholds.get(CAT_STAIR, {}))
    max_rise_dev = float(cfg["max_rise_deviation_m"])
    camera = frame.camera
    stair_entries = frame.scene.get("stairs", [])

    findings: List[Finding] = []
    if not stair_entries or frame.depth is None or frame.object_ids is None or camera is None:
        return [finding(
            CAT_STAIR, "stair_rise_uniformity", True,
            {"max_rise_deviation_m": None, "mean_rise_m": None, "steps": 0},
            {"max_rise_deviation_m": max_rise_dev},
            {"region": "full_frame", "artifact": frame.image_path, "source": "none"},
            "stair ids, depth map and camera metadata required to measure stair geometry")]

    ids = flat_grayscale(frame.object_ids)
    depth_mm = flat_grayscale(frame.depth)
    w, h = frame.width, frame.height
    points = _reconstruct_world(depth_mm, camera)
    up = _normalize(tuple(frame.scene.get("up", (0.0, 1.0, 0.0))))

    for entry in stair_entries:
        stair_id = int(entry["id"])
        step_count = int(entry.get("step_count", 2))
        elevations = {i: _dot(point, up) for i, point in enumerate(points)
                      if ids[i] == stair_id and point is not None
                      and (frame.normals is None
                           or _dot(normal_vector(frame.normals, i % w, i // w), up) >= 0.95)}
        levels = _tread_levels(elevations, w)
        region = _bbox([i in elevations for i in range(w * h)], w, h) or [0, 0, w, h]
        evidence = {"region": region, "artifact": os.path.basename(frame.image_path),
                    "source": "fused" if levels else "none"}
        threshold = {"max_rise_deviation_m": max_rise_dev}
        if len(levels) < 2 or len(levels) != step_count:
            findings.append(finding(
                CAT_STAIR, "stair_rise_uniformity", True,
                {"max_rise_deviation_m": None, "mean_rise_m": None, "rises_m": [],
                 "steps": len(levels), "expected_steps": step_count}, threshold, evidence,
                "the expected number of visible horizontal treads is required to measure the rises"))
            continue
        rises = [upper - lower for lower, upper in zip(levels, levels[1:])]
        median_rise = sorted(rises)[len(rises) // 2]
        max_dev = max(abs(r - median_rise) for r in rises)
        measured = {"max_rise_deviation_m": max_dev,
                    "mean_rise_m": sum(rises) / len(rises),
                    "median_rise_m": median_rise,
                    "rises_m": rises,
                    "steps": len(rises) + 1}
        pass_ = max_dev <= max_rise_dev
        findings.append(finding(
            CAT_STAIR, "stair_rise_uniformity", pass_, measured,
            threshold, evidence,
            "measured from horizontal patches reconstructed using registered maps and camera metadata; "
            "steps hidden from view or too small to resolve are not measured"))
    return findings


# --------------------------------------------------------------------------- #
# 5. texture distortion
# --------------------------------------------------------------------------- #

def _uv_condition_number(a: float, b: float, c: float, d: float) -> Optional[float]:
    """Condition number of a 2x2 Jacobian [[a, b], [c, d]]."""
    f = a * a + b * b + c * c + d * d
    det = a * d - b * c
    disc = f * f - 4.0 * det * det
    if disc < 0.0:
        disc = 0.0
    lam_max = (f + math.sqrt(disc)) / 2.0
    lam_min = det * det / lam_max if lam_max else 0.0
    if lam_min <= 1e-12:
        return None
    return math.sqrt(lam_max / lam_min)


_UV_PERIOD = 65535


def _uv_step(channel, first, second):
    return (channel[second] - channel[first] + _UV_PERIOD // 2) % _UV_PERIOD - _UV_PERIOD // 2


def _uv_island_boundary(steps):
    if None in steps:
        return False
    left_outer, left, jump, right, right_outer = steps
    # Two consistent signed steps on each side provide one-sided affine evidence.
    # Allow for up to two counts of error when comparing quantized differences.
    if any(abs(a - b) > 2 for near, far in ((left, left_outer), (right, right_outer))
           for a, b in zip(near, far)):
        return False
    # Require an isolated jump well outside both local step sizes.
    local_step = max(math.hypot(*step) for step in (left_outer, left, right, right_outer))
    return math.hypot(*jump) > 4 * max(2, local_step)


def _uv_axis_derivatives(starts, length, stride, ids, target, channels, normals):
    for start in starts:
        steps = []
        for first in range(start, start + (length - 1) * stride, stride):
            second = first + stride
            same_surface = ids[first] in target and ids[first] == ids[second]
            if same_surface and normals is not None:
                same_surface = _dot(normals[first], normals[second]) >= 0.95
            steps.append(tuple(_uv_step(channel, first, second) for channel in channels)
                         if same_surface else None)

        boundaries = [edge for edge in range(2, len(steps) - 2)
                      if _uv_island_boundary(steps[edge - 2:edge + 3])]
        for edge in boundaries:
            steps[edge] = None

        for coord, (before, after) in enumerate(zip([None] + steps, steps + [None])):
            if before is not None and after is not None:
                derivative = tuple((a + b) / (2 * _UV_PERIOD) for a, b in zip(before, after))
            elif before is not None or after is not None:
                derivative = tuple(delta / _UV_PERIOD for delta in (before or after))
            else:
                continue
            yield start + coord * stride, derivative


def detect_texture_distortion(frame: Frame, thresholds: dict) -> List[Finding]:
    cfg = dict(DEFAULT_THRESHOLDS[CAT_TEXTURE], **thresholds.get(CAT_TEXTURE, {}))
    max_stretch = float(cfg["max_uv_stretch"])
    checker_materials = {mat_id for mat_id, material in frame.materials.items()
                         if material.get("checkerboard")}
    textured_ids = {int(o["id"]) for o in frame.scene.get("objects", [])
                    if int(o.get("material_id", o.get("mat_id", -1))) in checker_materials}
    textured_ids |= {int(p["id"]) for p in frame.scene.get("planes", [])
                     if int(p.get("mat_id", p.get("material_id", -1))) in checker_materials}

    findings: List[Finding] = []
    if not textured_ids or frame.uv_u is None or frame.uv_v is None or frame.object_ids is None:
        return [finding(
            CAT_TEXTURE, "uv_stretch_and_shear", True,
            {"max_stretch": None, "mean_stretch": None, "p95_stretch": None},
            {"max_uv_stretch": max_stretch},
            {"region": "full_frame", "artifact": frame.image_path, "source": "none"},
            "textured region ids and UV maps required; UV distortion cannot be "
            "measured from color alone because perspective already deforms patterns")]

    ids = flat_grayscale(frame.object_ids)
    channels = (flat_grayscale(frame.uv_u), flat_grayscale(frame.uv_v))
    w, h = frame.width, frame.height
    normals = None
    if frame.normals is not None:
        normals = [normal_vector(frame.normals, i % w, i // w) if obj_id in textured_ids else None
                   for i, obj_id in enumerate(ids)]

    horizontal = [None] * (w * h)
    for i, derivative in _uv_axis_derivatives(range(0, w * h, w), w, 1,
                                              ids, textured_ids, channels, normals):
        horizontal[i] = derivative

    stretches = []
    singular_count = 0
    for i, (du_dy, dv_dy) in _uv_axis_derivatives(range(w), h, w, ids, textured_ids,
                                                   channels, normals):
        if horizontal[i] is None:
            continue
        du_dx, dv_dx = horizontal[i]
        stretch = _uv_condition_number(du_dx, du_dy, dv_dx, dv_dy)
        if stretch is None:
            singular_count += 1
        else:
            stretches.append(stretch)

    if not stretches and not singular_count:
        measured = {"max_stretch": None, "mean_stretch": None, "p95_stretch": None,
                    "pixel_count": 0}
        findings.append(finding(
            CAT_TEXTURE, "uv_stretch_and_shear", True, measured,
            {"max_uv_stretch": max_stretch},
            {"region": "full_frame", "artifact": frame.image_path, "source": "none"},
            "no textured pixel has same-surface UV neighbors along both axes"))
    else:
        stretches.sort()
        max_st = stretches[-1] if stretches else None
        mean_st = sum(stretches) / len(stretches) if stretches else None
        p95 = stretches[int(0.95 * (len(stretches) - 1))] if stretches else None
        pass_ = not singular_count and max_st <= max_stretch
        measured = {"max_stretch": None if singular_count else max_st,
                    "mean_stretch": mean_st, "p95_stretch": p95,
                    "stretch_status": "singular" if singular_count else "finite",
                    "singular_pixel_count": singular_count,
                    "pixel_count": len(stretches) + singular_count}
        region = _bbox([obj_id in textured_ids for obj_id in ids], w, h)
        findings.append(finding(
            CAT_TEXTURE, "uv_stretch_and_shear", pass_, measured,
            {"max_uv_stretch": max_stretch},
            {"region": region if region else [0, 0, w, h],
             "artifact": os.path.basename(frame.image_path), "source": "fused"},
            "UV derivatives use registered maps and scene material assignments; "
            "isolated UV jumps with locally affine steps on both sides are treated as island edges; "
            "mean and percentile use finite samples only, and singular samples fail the check"))
    return findings


# --------------------------------------------------------------------------- #
# 6. incorrect occlusion
# --------------------------------------------------------------------------- #

def _color_distance(c1, c2) -> float:
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(c1, c2)))


def detect_incorrect_occlusion(frame: Frame, thresholds: dict) -> List[Finding]:
    cfg = dict(DEFAULT_THRESHOLDS[CAT_OCCLUSION], **thresholds.get(CAT_OCCLUSION, {}))
    depth_tolerance = float(cfg["depth_match_tolerance_mm"])
    material_cfg = dict(DEFAULT_THRESHOLDS[CAT_MATERIAL], **thresholds.get(CAT_MATERIAL, {}))
    color_tolerance = float(material_cfg["color_match_tolerance"])
    w, h = frame.width, frame.height
    total = w * h
    ids = flat_grayscale(frame.object_ids) if frame.object_ids is not None else None
    depth = flat_grayscale(frame.depth) if frame.depth is not None else None
    camera = frame.camera

    declared_planes = frame.scene.get("planes", [])
    objects = frame.scene.get("objects", []) + declared_planes
    id_color = {}
    geometry = []
    for obj in objects:
        obj_id = int(obj["id"])
        mat_id = int(obj.get("mat_id", obj.get("material_id", -1)))
        material = frame.materials.get(mat_id, {})
        if "base_color" in material and not (material.get("shaded") or material.get("checkerboard")):
            id_color[obj_id] = tuple(material["base_color"])
        if obj.get("kind") == "box" and "center" in obj and "size" in obj:
            box = Box(obj_id, mat_id, tuple(obj["center"]), tuple(obj["size"]),
                      float(obj.get("rotation_y_deg", 0)))
            geometry.append((box, _hit_box))
        elif (obj.get("kind") == "plane" or obj in declared_planes) and "point" in obj and "normal" in obj:
            plane = Plane(obj_id, mat_id, tuple(obj["point"]), tuple(obj["normal"]))
            geometry.append((plane, _hit_plane))

    mismatch = [False] * total
    comparable_colors = 0
    if ids is not None and id_color:
        color = flat_rgb(frame.color)
        for i, obj_id in enumerate(ids):
            expected = id_color.get(obj_id)
            if expected is not None and obj_id != 0:
                comparable_colors += 1
                mismatch[i] = _color_distance(color[i * 3:i * 3 + 3], expected) > color_tolerance

    violation = [False] * total
    overlaps = 0
    if depth is not None and ids is not None and camera is not None and len(geometry) >= 2:
        for i, obj_id in enumerate(ids):
            if obj_id == 0 or depth[i] == 0:
                continue
            ray = camera.pixel_ray_direction(i % w, i // w)
            hits = {}
            for surface, intersect in geometry:
                hit = intersect(camera.position, ray, surface)
                if hit is not None and camera.near <= hit[0] <= camera.far:
                    hits[surface.obj_id] = min(hit[0] * 1000, hits.get(surface.obj_id, math.inf))
            observed_hit = hits.get(obj_id)
            if len(hits) < 2 or observed_hit is None or abs(depth[i] - observed_hit) > depth_tolerance:
                continue
            overlaps += 1
            violation[i] = depth[i] - min(hits.values()) > depth_tolerance

    def result(category, check, mask, tested, threshold, limitations, **measurements):
        count = sum(mask)
        fraction = count / total if tested else None
        return finding(
            category, check, fraction is None or fraction <= threshold["max_violation_fraction"],
            {"violation_fraction": fraction, "violation_pixel_count": count if tested else None,
             "total_pixels": total, "tested_pixel_count": tested, **measurements},
            threshold,
            {"region": _bbox(mask, w, h) or [0, 0, w, h],
             "artifact": os.path.basename(frame.image_path), "source": "fused" if tested else "none"},
            limitations)

    findings = [result(
        CAT_OCCLUSION, "depth_vs_color_occlusion_order", violation, overlaps,
        {"max_violation_fraction": float(cfg["max_violation_fraction"]),
         "depth_match_tolerance_mm": depth_tolerance},
        "compares registered depth and IDs with the nearest declared box or plane on each ray; "
        "requires overlapping geometry and a measured depth matching the reported surface")]
    if comparable_colors:
        findings.append(result(
            CAT_MATERIAL, "material_color_mismatch", mismatch, comparable_colors,
            {"max_violation_fraction": float(material_cfg["max_violation_fraction"]),
             "color_match_tolerance": color_tolerance},
            "compares screenshot pixels with the flat base color assigned to their registered object ID",
            color_match_tolerance=color_tolerance))
    return findings


# --------------------------------------------------------------------------- #
# 7. animation / camera consistency (inter-frame)
# --------------------------------------------------------------------------- #

def detect_animation_consistency(frames: Sequence[Frame], thresholds: dict) -> List[Finding]:
    cfg = dict(DEFAULT_THRESHOLDS[CAT_CONSISTENCY],
               **thresholds.get(CAT_CONSISTENCY, {}))
    max_pos_delta = float(cfg["max_position_delta_m"])
    max_angle_delta = float(cfg["max_look_angle_delta_deg"])
    max_fov_delta = float(cfg["max_fov_delta_deg"])

    findings: List[Finding] = []
    if len(frames) < 2:
        return [finding(
            CAT_CONSISTENCY, "inter_frame_camera_motion", True,
            {"position_delta_m": None, "look_angle_delta_deg": None, "roll_delta_deg": None,
             "fov_delta_deg": None},
            {"max_position_delta_m": max_pos_delta, "max_look_angle_delta_deg": max_angle_delta},
            {"region": "full_frame", "artifact": ", ".join(f.image_path for f in frames),
             "source": "none"},
            "at least two frames with camera metadata are required for consistency checking")]

    for i in range(len(frames) - 1):
        a, b = frames[i], frames[i + 1]
        if a.camera is None or b.camera is None:
            findings.append(finding(
                CAT_CONSISTENCY, f"inter_frame_camera_motion_{i}_{i + 1}", True,
                {"position_delta_m": None, "look_angle_delta_deg": None, "roll_delta_deg": None,
                 "fov_delta_deg": None},
                {"max_position_delta_m": max_pos_delta, "max_look_angle_delta_deg": max_angle_delta},
                {"region": "full_frame", "artifact": f"{a.image_path} / {b.image_path}",
                 "source": "none"},
                "both frames need camera metadata"))
            continue
        pa, pb = a.camera.position, b.camera.position
        pos_delta = math.sqrt(sum((x - y) ** 2 for x, y in zip(pa, pb)))
        fa = _normalize(a.camera.forward)
        fb = _normalize(b.camera.forward)
        cos_ang = _clamp(_dot(fa, fb), -1.0, 1.0)
        angle_delta = math.degrees(math.acos(cos_ang))
        # Rotate the first up vector by the shortest change of look direction.
        # With opposite forward vectors that rotation has no unique axis.
        roll_delta = None
        if cos_ang > -1.0 + 1e-12:
            transported_up = _sub(a.camera.up, _scale(_add(fa, fb),
                                                      _dot(a.camera.up, fb) / (1 + cos_ang)))
            roll_delta = math.degrees(math.atan2(
                abs(_dot(fb, _cross(transported_up, b.camera.up))),
                _dot(transported_up, b.camera.up)))
        max_roll_delta = float(cfg["max_roll_delta_deg"])
        fov_delta = abs(a.camera.fov_y_deg - b.camera.fov_y_deg)
        pass_ = (pos_delta <= max_pos_delta and angle_delta <= max_angle_delta
                 and (roll_delta is None or roll_delta <= max_roll_delta)
                 and fov_delta <= max_fov_delta)
        measured = {"position_delta_m": pos_delta,
                    "look_angle_delta_deg": angle_delta,
                    "roll_delta_deg": roll_delta,
                    "fov_delta_deg": fov_delta,
                    "frame_a": os.path.basename(a.image_path),
                    "frame_b": os.path.basename(b.image_path)}
        # pixel corroboration: fraction of strongly differing pixels
        source = "camera_metadata"
        if a.color.size == b.color.size:
            a_pixels, b_pixels = flat_rgb(a.color), flat_rgb(b.color)
            diff = sum(any(abs(a_pixels[k + c] - b_pixels[k + c]) > 60 for c in range(3))
                       for k in range(0, len(a_pixels), 3))
            measured["color_diff_fraction"] = diff / (a.width * a.height)
            source = "fused"
        findings.append(finding(
            CAT_CONSISTENCY, f"inter_frame_camera_motion_{i}_{i + 1}", pass_, measured,
            {"max_position_delta_m": max_pos_delta, "max_look_angle_delta_deg": max_angle_delta,
             "max_fov_delta_deg": max_fov_delta, "max_roll_delta_deg": max_roll_delta},
            {"region": "full_frame",
             "artifact": f"{os.path.basename(a.image_path)} / {os.path.basename(b.image_path)}",
             "source": source},
            "camera pose deltas are metadata-derived; the color diff is only a "
            "corroborating pixel measurement and cannot establish pose by itself"))
    return findings


# --------------------------------------------------------------------------- #
# registry
# --------------------------------------------------------------------------- #

DETECTORS = {
    CAT_OBSTRUCTION: detect_camera_obstruction,
    CAT_CLIPPING: detect_geometry_clipping,
    CAT_WALL: detect_wall_alignment,
    CAT_STAIR: detect_stair_alignment,
    CAT_TEXTURE: detect_texture_distortion,
    CAT_OCCLUSION: detect_incorrect_occlusion,
}

DETECTOR_ORDER = [CAT_OBSTRUCTION, CAT_CLIPPING, CAT_WALL, CAT_STAIR, CAT_TEXTURE,
                  CAT_OCCLUSION]
