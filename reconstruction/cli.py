"""Unified CLI for the authorised indoor environment reconstruction experiment."""

import argparse
import json
from pathlib import Path
import time
import numpy as np

from reconstruction.blender_runner import run_blender_automation
from reconstruction.calibration import (
    calibrate_camera_from_correspondences,
    evaluate_calibration_against_gt,
    evaluate_planes_against_gt,
    extract_planes,
)
from reconstruction.collision import evaluate_collision_against_gt, generate_collision_from_tsdf
from reconstruction.depth_recon import (
    backproject_depth_views,
    evaluate_mesh_against_gt,
    reconstruct_surface_from_depth,
)
from reconstruction.gltf_export import export_glb_and_collision, validate_glb
from reconstruction.multiview import reconstruct_multiview_sparse
from reconstruction.renderer import render_scene_views
from reconstruction.scene import build_synthetic_scene
from reconstruction.texture_proj import project_textures_to_mesh


def _run_calibration_benchmark(scene, views, seed: int) -> dict:
    """Benchmark DLT+LM camera calibration on deterministic 3D-2D landmarks with 0.25 px noise."""
    rng = np.random.default_rng(seed)
    landmarks = np.array(
        [
            [2.9, 0.4, 0.3],
            [2.9, 1.5, 1.8],
            [2.9, 3.3, 0.4],
            [2.9, 4.4, 2.6],
            [1.4, 3.4, 1.2],
            [1.1, 3.8, 0.2],
            [4.3, 1.3, 0.2],
            [4.5, 2.2, 0.8],
            [4.6, 3.1, 1.0],
            [3.5, 2.4, 2.5],
            [2.0, 2.0, 0.0],
            [2.4, 3.1, 3.2],
            [0.2, 1.5, 1.0],
            [5.8, 2.0, 1.5],
        ],
        dtype=np.float64,
    )
    per_view = []
    for view in views:
        pc = (view.R @ landmarks.T + view.t[:, None]).T
        in_front = pc[:, 2] > 0.2
        if int(np.sum(in_front)) < 8:
            continue
        pts_vis = landmarks[in_front]
        pc_vis = pc[in_front]
        proj = (view.K @ pc_vis.T).T
        uv = proj[:, :2] / proj[:, 2:3]
        in_img = (uv[:, 0] >= 0) & (uv[:, 0] < view.width) & (uv[:, 1] >= 0) & (uv[:, 1] < view.height)
        if int(np.sum(in_img)) < 8:
            continue
        pts_w = pts_vis[in_img]
        uv_noisy = uv[in_img] + rng.normal(0.0, 0.25, size=(int(np.sum(in_img)), 2))
        try:
            est = calibrate_camera_from_correspondences(pts_w, uv_noisy)
        except ValueError:
            continue
        m = evaluate_calibration_against_gt(est, view.K, view.R, view.t, pts_w, uv_noisy)
        m["camera_id"] = view.camera_id
        per_view.append(m)

    if not per_view:
        return {"calibrated_views": 0}

    return {
        "calibrated_views": len(per_view),
        "pixel_noise_std": 0.25,
        "mean_reprojection_rmse_px": float(np.mean([m["reprojection_rmse_px"] for m in per_view])),
        "mean_rotation_error_deg": float(np.mean([m["rotation_error_deg"] for m in per_view])),
        "mean_center_error_m": float(np.mean([m["center_error_m"] for m in per_view])),
        "mean_focal_rel_error_pct": float(np.mean([m["focal_rel_error_pct"] for m in per_view])),
    }


def cmd_run(args: argparse.Namespace) -> int:
    if args.width < 32 or args.height < 32:
        raise SystemExit("width and height must be >= 32")
    if args.voxel_size <= 0.0:
        raise SystemExit("voxel-size must be > 0")
    if args.noise_std < 0.0:
        raise SystemExit("noise-std must be >= 0")

    t0 = time.perf_counter()
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    scene = build_synthetic_scene(width=args.width, height=args.height)
    views = render_scene_views(
        scene,
        out_dir / "views",
        width=args.width,
        height=args.height,
        noise_std=args.noise_std,
        seed=args.seed,
    )

    calib_metrics = _run_calibration_benchmark(scene, views, seed=args.seed)

    depth_cloud, _ = backproject_depth_views(views, stride=2)
    extracted_planes = extract_planes(depth_cloud, distance_threshold=0.03, min_inliers=120, max_planes=10, seed=args.seed)
    plane_metrics = evaluate_planes_against_gt(extracted_planes, scene.planes)

    gt_surface_pts, _ = scene.sample_interior_surface_points(spacing=0.10)
    sparse_cloud, multiview_metrics = reconstruct_multiview_sparse(views, gt_surface_points=gt_surface_pts)
    np.save(out_dir / "multiview_sparse_points.npy", sparse_cloud)

    recon = reconstruct_surface_from_depth(views, scene.room_bounds, voxel_size=args.voxel_size)
    mesh_metrics = evaluate_mesh_against_gt(recon, gt_surface_pts, views)

    collision = generate_collision_from_tsdf(recon)
    collision_metrics = evaluate_collision_against_gt(collision, scene)

    uvs, atlas_img, tex_metrics = project_textures_to_mesh(
        recon,
        views,
        inner_res=args.inner_res,
        authored_completion=args.authored_completion,
    )
    atlas_path = out_dir / "projected_atlas.png"
    atlas_img.save(atlas_path)

    glb_path = out_dir / "reconstructed_scene.glb"
    coll_path = out_dir / "collision.json"
    export_glb_and_collision(recon, uvs, atlas_img, collision, glb_path, coll_path)
    glb_validation = validate_glb(glb_path)

    blender_result = None
    if args.run_blender:
        blender_result = run_blender_automation(
            input_glb=glb_path,
            collision_json=coll_path,
            output_glb=out_dir / "blender_roundtrip.glb",
            report_json=out_dir / "blender_report.json",
        )

    elapsed_s = round(time.perf_counter() - t0, 3)
    report = {
        "scene_name": scene.name,
        "parameters": {
            "width": args.width,
            "height": args.height,
            "voxel_size_m": args.voxel_size,
            "depth_noise_std_m": args.noise_std,
            "seed": args.seed,
        },
        "elapsed_seconds": elapsed_s,
        "camera_calibration": calib_metrics,
        "plane_extraction": plane_metrics,
        "multiview_reconstruction": multiview_metrics,
        "depth_reconstruction": mesh_metrics,
        "collision_generation": collision_metrics,
        "texture_projection": tex_metrics,
        "glb_validation": glb_validation,
        "blender_automation": blender_result,
        "artifacts": {
            "views_dir": str(out_dir / "views"),
            "projected_atlas_png": str(atlas_path),
            "reconstructed_glb": str(glb_path),
            "collision_json": str(coll_path),
            "multiview_sparse_npy": str(out_dir / "multiview_sparse_points.npy"),
        },
    }
    (out_dir / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    try:
        report = validate_glb(Path(args.glb))
    except ValueError as exc:
        raise SystemExit(f"GLB validation failed: {exc}") from exc
    print(json.dumps(report, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="Run full synthetic reconstruction experiment")
    run_p.add_argument("--output-dir", required=True, help="Directory for generated views, mesh, textures, and metrics")
    run_p.add_argument("--width", type=int, default=320)
    run_p.add_argument("--height", type=int, default=240)
    run_p.add_argument("--voxel-size", type=float, default=0.10)
    run_p.add_argument("--noise-std", type=float, default=0.0)
    run_p.add_argument("--seed", type=int, default=42)
    run_p.add_argument("--inner-res", type=int, default=12, help="Texels per reconstructed quad side")
    run_p.add_argument("--authored-completion", action="store_true", help="Fill unseen texels with recorded original authored completion")
    run_p.add_argument("--run-blender", action="store_true", help="Invoke headless Blender automation if available")

    val_p = sub.add_parser("validate", help="Parse and deeply validate an exported GLB artifact")
    val_p.add_argument("--glb", required=True, help="Path to GLB file")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.command == "run":
        return cmd_run(args)
    return cmd_validate(args)


if __name__ == "__main__":
    raise SystemExit(main())
