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


def _ray_aabb_t(origin: np.ndarray, direction: np.ndarray, bmin: np.ndarray, bmax: np.ndarray) -> float | None:
    inv_d = np.where(np.abs(direction) > 1e-12, 1.0 / np.where(np.abs(direction) > 1e-12, direction, 1e-12), 1e12)
    t0 = (bmin - origin) * inv_d
    t1 = (bmax - origin) * inv_d
    tmin = float(np.max(np.minimum(t0, t1)))
    tmax = float(np.min(np.maximum(t0, t1)))
    if tmax >= max(tmin, 0.0):
        t_hit = tmin if tmin >= 0.0 else tmax
        if t_hit <= 1.0:
            return t_hit
    return None


def _ray_mesh_t(origin: np.ndarray, direction: np.ndarray, vertices: np.ndarray, faces: np.ndarray) -> float | None:
    v0 = vertices[faces[:, 0]]
    v1 = vertices[faces[:, 1]]
    v2 = vertices[faces[:, 2]]
    e1 = v1 - v0
    e2 = v2 - v0
    h = np.cross(direction[None, :], e2)
    a = np.sum(e1 * h, axis=1)
    valid = np.abs(a) > 1e-12
    inv_a = np.where(valid, 1.0 / np.where(valid, a, 1.0), 0.0)
    s = origin[None, :] - v0
    u = inv_a * np.sum(s * h, axis=1)
    q = np.cross(s, e1)
    v = inv_a * np.sum(direction[None, :] * q, axis=1)
    t = inv_a * np.sum(e2 * q, axis=1)
    hits = valid & (u >= -1e-6) & (u <= 1.0 + 1e-6) & (v >= -1e-6) & (u + v <= 1.0 + 1e-6) & (t >= 0.0) & (t <= 1.0)
    if not np.any(hits):
        return None
    return float(np.min(t[hits]))


def _probe_segment_zup(p0: tuple[float, float, float], p1: tuple[float, float, float], recon, coll):
    o = np.asarray(p0, dtype=np.float64)
    d = np.asarray(p1, dtype=np.float64) - o
    tc = None
    for box in coll.boxes:
        t = _ray_aabb_t(o, d, np.asarray(box.min_pt, dtype=np.float64), np.asarray(box.max_pt, dtype=np.float64))
        if t is not None and (tc is None or t < tc):
            tc = t
    tv = _ray_mesh_t(o, d, recon.vertices, recon.faces)
    hc = (o + tc * d) if tc is not None else None
    hv = (o + tv * d) if tv is not None else None
    return hc, hv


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

    def test_mesh_topology_support_and_alignment_regressions(self):
        scene = build_synthetic_scene(width=320, height=240)
        with tempfile.TemporaryDirectory() as tmp:
            views = render_scene_views(scene, Path(tmp), width=320, height=240)
            recon = reconstruct_surface_from_depth(views, scene.room_bounds, voxel_size=0.10)
            coll = generate_collision_from_tsdf(recon)

            # 1. No zero-area or duplicate triangles, no non-manifold edges, low boundary-edge ratio.
            v0 = recon.vertices[recon.faces[:, 0]]
            v1 = recon.vertices[recon.faces[:, 1]]
            v2 = recon.vertices[recon.faces[:, 2]]
            areas = 0.5 * np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1)
            self.assertEqual(int(np.sum(areas <= 1e-8)), 0)

            _, inv = np.unique(np.round(recon.vertices, 5), axis=0, return_inverse=True)
            wf = inv[recon.faces]
            sorted_tris = np.sort(wf, axis=1)
            uniq_tris = np.unique(sorted_tris, axis=0)
            self.assertEqual(uniq_tris.shape[0], wf.shape[0])

            edges = np.vstack([
                np.sort(wf[:, [0, 1]], axis=1),
                np.sort(wf[:, [1, 2]], axis=1),
                np.sort(wf[:, [2, 0]], axis=1),
            ])
            _, edge_counts = np.unique(edges, axis=0, return_counts=True)
            self.assertEqual(int(np.sum(edge_counts > 2)), 0)
            boundary_ratio = float(np.sum(edge_counts == 1)) / float(edge_counts.size)
            self.assertLess(boundary_ratio, 0.08)

            # 2. Named floor support gaps (Godot (4.9, 0.12, -0.65) and (5.7, 0.15, -4.55) -> Z-up (4.9, 0.65, 0.12) and (5.7, 4.55, 0.15)).
            for pt in [(4.9, 0.65), (5.7, 4.55)]:
                hc, hv = _probe_segment_zup((pt[0], pt[1], 0.15), (pt[0], pt[1], -0.15), recon, coll)
                self.assertIsNotNone(hc, f"Missing collision support at {pt}")
                self.assertIsNotNone(hv, f"Missing visual mesh support at {pt}")
                self.assertLess(abs(float(hc[2]) - 0.0), 0.025)
                self.assertLess(abs(float(hv[2]) - 0.0), 0.025)
                self.assertLess(float(np.linalg.norm(hc - hv)), 0.025)

            # Ceiling coverage over doorway and landing (prevents camera escaping through ceiling holes).
            for pt in [(2.15, 2.55), (5.2, 3.5)]:
                hc, hv = _probe_segment_zup((pt[0], pt[1], 2.8), (pt[0], pt[1], 3.4), recon, coll)
                self.assertIsNotNone(hc, f"Missing ceiling collision at {pt}")
                self.assertIsNotNone(hv, f"Missing ceiling visual mesh at {pt}")
                self.assertLess(abs(float(hc[2]) - 3.2), 0.025)
                self.assertLess(abs(float(hv[2]) - 3.2), 0.025)

            # Narrow gap behind landing [5.8, 6.0] at z=0.5 remains free (not filled with arbitrary opaque solid).
            hc_gap, _ = _probe_segment_zup((5.95, 3.2, 0.5), (5.95, 4.0, 0.5), recon, coll)
            self.assertIsNone(hc_gap, "Unseen gap behind landing must remain open free space")

            # 3. Named doorway protrusion at Godot (Z=-2.85, Y=0.6) -> Z-up (X=2.75..3.25, Y=2.85, Z=0.6).
            hc_door, hv_door = _probe_segment_zup((2.75, 2.85, 0.6), (3.25, 2.85, 0.6), recon, coll)
            if hc_door is not None and hv_door is not None:
                self.assertLess(float(np.linalg.norm(hc_door - hv_door)), 0.01)
            else:
                self.assertIsNone(hc_door, "Collision must not protrude into doorway without visual surface")

            # 4. General mesh/collision alignment at sampled architectural surfaces.
            for p0, p1, tol in [
                ((2.65, 2.68, 0.25), (2.65, 2.68, -0.20), 0.01),  # doorway floor
                ((2.50, 1.30, 1.25), (3.02, 1.30, 1.25), 0.01),   # partition wall
                ((4.90, 3.30, 1.40), (4.90, 3.30, 0.70), 0.01),   # landing
                ((4.90, 2.52, 1.20), (4.90, 2.52, 0.50), 0.02),   # early top tread
            ]:
                hc, hv = _probe_segment_zup(p0, p1, recon, coll)
                self.assertIsNotNone(hc)
                self.assertIsNotNone(hv)
                self.assertLess(float(np.linalg.norm(hc - hv)), tol)


if __name__ == "__main__":
    unittest.main()
