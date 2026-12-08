import tempfile
from pathlib import Path
import unittest

import numpy as np

from reconstruction.multiview import (
    detect_corners,
    reconstruct_multiview_sparse,
    triangulate_two_view_points,
)
from reconstruction.renderer import render_scene_views
from reconstruction.scene import build_synthetic_scene


class MultiviewReconstructionTest(unittest.TestCase):
    def test_detect_corners_and_reconstruct_multiview_points(self):
        scene = build_synthetic_scene()
        with tempfile.TemporaryDirectory() as tmp:
            views = render_scene_views(scene, Path(tmp), width=240, height=180)
            corners = detect_corners(views[0].rgb, max_corners=200)
            self.assertGreaterEqual(corners.shape[0], 40)
            self.assertEqual(corners.shape[1], 2)

            gt_pts, _ = scene.sample_interior_surface_points(spacing=0.10)
            cloud, metrics = reconstruct_multiview_sparse(views, gt_surface_points=gt_pts)
            self.assertGreaterEqual(cloud.shape[0], 60)
            self.assertGreaterEqual(metrics["verified_matches"], 60)
            self.assertLess(metrics["mean_reprojection_error_px"], 1.5)
            self.assertLess(metrics["median_3d_error_m"], 0.10)

    def test_triangulate_rejects_mismatched_or_empty_correspondences(self):
        K = np.eye(3)
        R = np.eye(3)
        t = np.zeros(3)
        with self.assertRaises(ValueError):
            triangulate_two_view_points(K, R, t, K, R, t, np.zeros((0, 2)), np.zeros((0, 2)))
        with self.assertRaises(ValueError):
            triangulate_two_view_points(K, R, t, K, R, t, np.zeros((3, 2)), np.zeros((2, 2)))


if __name__ == "__main__":
    unittest.main()
