"""Evaluate completed partition exports against a held-out synthetic camera and geometry."""

import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import platform
from statistics import median
from time import perf_counter

import numpy as np
from PIL import Image, ImageDraw

from reconstruction.planar_baseline import build
from reconstruction.planar_experiment import TILE, atlas_uv, reconstruct
from reconstruction.planar_fixture import capture_scene
from reconstruction.renderer import _intersect_ray_box, render_single_view
from reconstruction.scene import CollisionBox


def read_boxes(path):
    records = json.loads(path.read_text(encoding="utf-8"))["boxes"]
    return [CollisionBox(b["id"], b["min_z_up"], b["max_z_up"], b["role"], "atlas") for b in records]


def bounds_metrics(boxes, truth):
    def overlap(a, b):
        lo = np.maximum(a.min_pt, b.min_pt)
        hi = np.minimum(a.max_pt, b.max_pt)
        return float(np.maximum(hi - lo, 0).prod())

    intersection = sum(overlap(a, b) for a in boxes for b in truth)
    union = sum(overlap(b, b) for b in [*boxes, *truth]) - intersection

    def dimensions(group):
        left, right, top = group
        return {
            "opening_width": right.min_pt[1] - left.max_pt[1],
            "opening_height": top.min_pt[2] - left.min_pt[2],
            "partition_width": right.max_pt[1] - left.min_pt[1],
            "partition_height": top.max_pt[2] - left.min_pt[2],
            "west_face_x": left.min_pt[0],
            "thickness": left.max_pt[0] - left.min_pt[0],
        }

    observed, reference = dimensions(boxes), dimensions(truth)
    return {"collision_volume_iou": intersection / union, "dimensions_m": observed,
            "abs_dimension_errors_m": {k: abs(v - reference[k]) for k, v in observed.items()}}


def render_export(boxes, atlas, camera):
    """Raycast exported boxes and sample the same per-face UVs as the GLB."""
    k, (r, t) = camera.intrinsics(), camera.extrinsics()
    u, v = np.meshgrid(np.arange(camera.width), np.arange(camera.height))
    rays = np.column_stack([u.ravel(), v.ravel(), np.ones(u.size)]) @ np.linalg.inv(k).T @ r
    origin = -r.T @ t
    depth = np.full(u.size, np.inf)
    rgb = np.full((u.size, 3), 30, dtype=np.uint8)
    for index, box in enumerate(boxes):
        hit, normals = _intersect_ray_box(origin, rays, box)
        closer = hit < depth
        depth[closer] = hit[closer]
        for face in range(6):
            axis, side = divmod(face, 2)
            a, b = (axis + 1) % 3, (axis + 2) % 3
            mask = closer & (normals[:, axis] == 2 * side - 1)
            point = origin + hit[mask, None] * rays[mask]
            lo, hi = np.asarray(box.min_pt), np.asarray(box.max_pt)
            local = np.clip((point - lo) / (hi - lo), 0, 1)
            x, y = atlas_uv(index, face, local[:, a], local[:, b], len(boxes))
            rgb[mask] = atlas[(y * len(boxes) * TILE).astype(int), (x * 6 * TILE).astype(int)]
    return rgb.reshape(camera.height, camera.width, 3), depth.reshape(camera.height, camera.width)


def benchmark(root, repeats):
    work = root / "benchmark"
    steps = {"stereo": lambda: reconstruct(root / "observations", work / "stereo"),
             "direct": lambda: build(work / "direct")}
    samples = {name: [] for name in steps}
    for step in steps.values():
        step()
    for _ in range(repeats):
        for name, step in steps.items():
            start = perf_counter()
            step()
            samples[name].append(1000 * (perf_counter() - start))
    return {name: {"median_ms": median(values), "samples_ms": values} for name, values in samples.items()}


def evaluate(root, repeats):
    names = ("stereo", "direct")
    models = {name: read_boxes(root / name / "collision.json") for name in names}
    timings = benchmark(root, repeats)
    # Begin oracle use only after completed export generation and timed trials.
    scene = capture_scene()
    truth = [box for box in scene.collision_boxes if box.id.startswith("partition_")]
    camera = scene.cameras[2]
    full_rgb, _, _, _, _, _ = render_single_view(scene, 2)
    rgb, depth, _, _, _, _ = render_single_view(replace(scene, collision_boxes=truth), 2)
    reference = np.isfinite(depth)
    rgb[~reference] = 30
    render_path = root / "renders"
    render_path.mkdir(exist_ok=True)
    frames = {"oracle": rgb}
    Image.fromarray(full_rgb).save(render_path / "held_out_context.png")
    estimate = json.loads((root / "stereo" / "estimate.json").read_text(encoding="utf-8"))
    calibration = {}
    for true in scene.cameras[:2]:
        est = estimate["cameras"][true.id]
        k, (r, t) = true.intrinsics(), true.extrinsics()
        er, et = np.asarray(est["R"]), np.asarray(est["t"])
        calibration[true.id] = {
            "target_fit_rmse_px": est["target_reprojection_rmse_px"],
            "camera_center_error_m": float(np.linalg.norm(er.T @ et - r.T @ t)),
            "rotation_error_deg": float(np.degrees(np.arccos(np.clip((np.trace(er @ r.T) - 1) / 2, -1, 1)))),
            "focal_error_px": abs(k[0, 0] - est["K"][0][0]),
        }
    report = {"host": platform.platform(), "calibration": calibration,
              "reference_dimensions_m": bounds_metrics(truth, truth)["dimensions_m"],
              "timing_scope": "Warm process; includes build, export, validation and observation I/O; excludes capture, annotation, authoring, startup, evaluation and Godot",
              "models": {}}
    for name, boxes in models.items():
        assets = root / name
        with Image.open(assets / "atlas.png") as atlas:
            frame, predicted_depth = render_export(boxes, np.asarray(atlas), camera)
        frames[name] = frame
        hit = np.isfinite(predicted_depth)
        common = hit & reference
        delta = predicted_depth[common] - depth[common]
        report["models"][name] = {
            **bounds_metrics(boxes, truth), **timings[name],
            "held_out_silhouette_iou": float(common.sum() / (hit | reference).sum()),
            "held_out_reference_pixel_recall": float(common.sum() / reference.sum()),
            "held_out_common_pixel_depth_rmse_m": float(np.sqrt(np.mean(delta ** 2))),
            "held_out_common_pixel_rgb_mae_8bit": float(np.abs(frame[common].astype(float) - rgb[common]).mean()),
            "collision_boxes": len(boxes), "triangles": len(boxes) * 12,
            "assets": {f.name: {"bytes": f.stat().st_size, "sha256": hashlib.sha256(f.read_bytes()).hexdigest()}
                       for f in (assets / "partition.glb", assets / "atlas.png", assets / "collision.json")},
        }
    sheet = Image.new("RGB", (camera.width * len(frames), camera.height + 26), (30, 30, 30))
    for index, (name, frame) in enumerate(frames.items()):
        image = Image.fromarray(frame)
        image.save(render_path / f"held_out_{name}.png")
        sheet.paste(image, (index * camera.width, 26))
        ImageDraw.Draw(sheet).text((index * camera.width + 10, 7),
                                  {"oracle": "Fixture reference", "stereo": "RGB stereo", "direct": "Direct model"}[name],
                                  fill="white")
    sheet.save(render_path / "held_out_comparison.png")
    (root / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--repeats", type=int, default=7)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    evaluate(args.root, args.repeats)
