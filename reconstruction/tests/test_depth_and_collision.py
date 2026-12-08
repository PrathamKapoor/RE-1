import tempfile
from pathlib import Path
import unittest

import numpy as np

from reconstruction.collision import (
    evaluate_collision_against_gt,
    generate_collision_from_tsdf,
)
from reconstruction.depth_recon import (
    evaluate_mesh_against_gt,
    reconstruct_surface_from_depth,
)
from reconstruction.renderer import render_scene_views
from reconstruction.scene import build_synthetic_scene


class DepthAndCollisionTest(unittest.TestCase):
    def test_tsdf_depth_reconstruction_recovers_accurate_mesh_and_unseen_coverage(self):
        scene = build_synthetic_scene()
        with tempfile.TemporaryDirectory() as tmp:
            views = render_scene_views(scene, Path(tmp), width=240, height=180)
            recon = reconstruct_surface_from_depth(views, scene.room_bounds, voxel_size=0.10)
            self.assertGreater(recon.vertices.shape[0], 500)
            self.assertGreater(recon.faces.shape[0], 500)
            self.assertEqual(recon.normals.shape, recon.vertices.shape)

            gt_pts, _ = scene.sample_interior_surface_points(spacing=0.10)
            metrics = evaluate_mesh_against_gt(recon, gt_pts, views)
            self.assertLess(metrics["recon_to_gt_mean_m"], 0.06)
            self.assertLess(metrics["gt_observed_to_recon_mean_m"], 0.08)
            self.assertGreater(metrics["observed_surface_fraction"], 0.70)
            self.assertLess(metrics["observed_surface_fraction"], 1.0)

    def test_reconstruct_rejects_empty_views_or_invalid_voxel_size(self):
        scene = build_synthetic_scene()
        with self.assertRaises(ValueError):
            reconstruct_surface_from_depth([], scene.room_bounds, voxel_size=0.10)
        with tempfile.TemporaryDirectory() as tmp:
            views = render_scene_views(scene, Path(tmp), width=160, height=120)
            with self.assertRaises(ValueError):
                reconstruct_surface_from_depth(views, scene.room_bounds, voxel_size=-0.05)

    def test_collision_generation_preserves_doorway_and_stairs(self):
        scene = build_synthetic_scene()
        with tempfile.TemporaryDirectory() as tmp:
            views = render_scene_views(scene, Path(tmp), width=240, height=180)
            recon = reconstruct_surface_from_depth(views, scene.room_bounds, voxel_size=0.10)
            coll = generate_collision_from_tsdf(recon)
            self.assertGreaterEqual(len(coll.boxes), 6)
            self.assertGreater(len(coll.boxes), 0)

            metrics = evaluate_collision_against_gt(coll, scene)
            self.assertGreater(metrics["interior_free_space_iou"], 0.85)
            self.assertGreater(metrics["interior_solid_iou"], 0.65)
            self.assertTrue(metrics["doorway_traversable"])
            self.assertGreaterEqual(metrics["detected_stair_steps"], 3)


if __name__ == "__main__":
    unittest.main()
