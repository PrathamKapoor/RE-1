import unittest

import numpy as np

from reconstruction.calibration import (
    calibrate_camera_from_correspondences,
    evaluate_calibration_against_gt,
    evaluate_planes_against_gt,
    extract_planes,
)
from reconstruction.renderer import render_single_view
from reconstruction.scene import build_synthetic_scene


class CalibrationAndPlanesTest(unittest.TestCase):
    def test_calibrate_camera_recovers_intrinsics_and_pose_with_pixel_noise(self):
        scene = build_synthetic_scene()
        cam = scene.cameras[0]
        K_gt = cam.intrinsics(320, 240)
        R_gt, t_gt = cam.extrinsics()

        rng = np.random.default_rng(123)
        world_pts = np.array(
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
            ],
            dtype=np.float64,
        )
        cam_pts = (R_gt @ world_pts.T + t_gt[:, None]).T
        proj = (K_gt @ cam_pts.T).T
        uv = proj[:, :2] / proj[:, 2:3]
        uv_noisy = uv + rng.normal(0.0, 0.25, size=uv.shape)

        est = calibrate_camera_from_correspondences(world_pts, uv_noisy)
        metrics = evaluate_calibration_against_gt(est, K_gt, R_gt, t_gt, world_pts, uv_noisy)
        self.assertLess(metrics["reprojection_rmse_px"], 1.0)
        self.assertLess(metrics["rotation_error_deg"], 1.0)
        self.assertLess(metrics["center_error_m"], 0.05)
        self.assertLess(metrics["focal_rel_error_pct"], 2.5)

    def test_calibrate_camera_rejects_insufficient_or_coplanar_points(self):
        pts_5 = np.random.default_rng(1).normal(size=(5, 3))
        uv_5 = np.zeros((5, 2))
        with self.assertRaises(ValueError):
            calibrate_camera_from_correspondences(pts_5, uv_5)

        coplanar = np.column_stack([np.linspace(0, 3, 8), np.linspace(0, 2, 8), np.zeros(8)])
        uv_8 = np.zeros((8, 2))
        with self.assertRaises(ValueError):
            calibrate_camera_from_correspondences(coplanar, uv_8)

    def test_extract_planes_recovers_architectural_planes_and_metrics(self):
        scene = build_synthetic_scene()
        pts_all = []
        for idx in range(len(scene.cameras)):
            _, depth, _, K, R, t = render_single_view(scene, idx, width=160, height=120)
            h, w = depth.shape
            uu, vv = np.meshgrid(np.arange(w), np.arange(h))
            valid = np.isfinite(depth) & (depth > 0.1)
            z = depth[valid]
            x = (uu[valid] - K[0, 2]) * z / K[0, 0]
            y = (vv[valid] - K[1, 2]) * z / K[1, 1]
            pc = np.stack([x, y, z], axis=1)
            pw = (pc - t[None, :]) @ R  # R^T (pc - t)
            pts_all.append(pw[::4])

        cloud = np.vstack(pts_all)
        planes = extract_planes(cloud, distance_threshold=0.03, min_inliers=120, max_planes=10)
        self.assertGreaterEqual(len(planes), 6)
        kinds = {p.kind for p in planes}
        self.assertIn("floor", kinds)
        self.assertIn("wall", kinds)

        report = evaluate_planes_against_gt(planes, scene.planes)
        self.assertGreaterEqual(report["matched_gt_planes"], 5)
        self.assertLess(report["mean_normal_error_deg"], 2.0)
        self.assertLess(report["mean_offset_error_m"], 0.05)


if __name__ == "__main__":
    unittest.main()
