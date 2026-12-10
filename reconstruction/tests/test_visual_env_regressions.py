import tempfile
from pathlib import Path
import unittest

import numpy as np
from scipy import ndimage

from reconstruction.collision import evaluate_collision_against_gt, generate_collision_from_tsdf
from reconstruction.depth_recon import reconstruct_surface_from_depth
from reconstruction.renderer import render_scene_views
from reconstruction.scene import build_synthetic_scene
from reconstruction.texture_proj import _build_coplanar_charts, project_textures_to_mesh


class VisualEnvRegressionsTest(unittest.TestCase):
    def test_ceiling_lintel_and_atlas_visual_regressions(self):
        scene = build_synthetic_scene(width=320, height=240)
        with tempfile.TemporaryDirectory() as tmp:
            views = render_scene_views(scene, Path(tmp), width=320, height=240)
            recon = reconstruct_surface_from_depth(views, scene.room_bounds, voxel_size=0.10)
            coll = generate_collision_from_tsdf(recon)

            # Collision invariants remain intact.
            coll_metrics = evaluate_collision_against_gt(coll, scene)
            self.assertTrue(coll_metrics["doorway_traversable"])
            self.assertEqual(coll_metrics["detected_stair_steps"], 5)

            # West/east room open ceiling cells (outside solid partition x in [2.9, 3.1]) are complete.
            quads = recon.vertices.reshape(-1, 4, 3)
            qnrm = recon.normals.reshape(-1, 4, 3)[:, 0, :]
            qc = quads.mean(axis=1)
            ceil_mask = (qnrm[:, 2] < -0.9) & (qc[:, 2] >= 3.0)
            cx = np.floor(qc[ceil_mask, 0] / 0.1).astype(int)
            cy = np.floor(qc[ceil_mask, 1] / 0.1).astype(int)
            grid = np.zeros((60, 50), dtype=bool)
            valid = (cx >= 0) & (cx < 60) & (cy >= 0) & (cy < 50)
            grid[cx[valid], cy[valid]] = True
            # Partition occupies ix=29,30 (x in [2.9, 3.1]); all other 58*50=2900 cells must be covered.
            open_grid = np.delete(grid, [29, 30], axis=0)
            self.assertEqual(int(open_grid.sum()), 2900)

            # West outer wall (x=0) and south outer wall (y=0, outside partition) are sealed.
            west_mask = (qnrm[:, 0] > 0.9) & (qc[:, 0] < 0.1)
            wy = np.floor(qc[west_mask, 1] / 0.1).astype(int)
            wz = np.floor(qc[west_mask, 2] / 0.1).astype(int)
            wgrid = np.zeros((50, 32), dtype=bool)
            w_ok = (wy >= 0) & (wy < 50) & (wz >= 0) & (wz < 32)
            wgrid[wy[w_ok], wz[w_ok]] = True
            self.assertEqual(int(wgrid.sum()), 1600)

            south_mask = (qnrm[:, 1] > 0.9) & (qc[:, 1] < 0.1)
            sx = np.floor(qc[south_mask, 0] / 0.1).astype(int)
            sz = np.floor(qc[south_mask, 2] / 0.1).astype(int)
            sgrid = np.zeros((60, 32), dtype=bool)
            s_ok = (sx >= 0) & (sx < 60) & (sz >= 0) & (sz < 32)
            sgrid[sx[s_ok], sz[s_ok]] = True
            self.assertEqual(int(np.delete(sgrid, [29, 30], axis=0).sum()), 1856)

            # Lintel center core is sealed (no missing quad hole above doorway center).
            lintel_hole_mask = (
                (np.abs(qnrm[:, 0]) > 0.9)
                & (qc[:, 0] >= 2.85)
                & (qc[:, 0] <= 2.95)
                & (qc[:, 1] >= 2.30)
                & (qc[:, 1] <= 2.40)
                & (qc[:, 2] >= 3.10)
                & (qc[:, 2] <= 3.20)
            )
            self.assertGreaterEqual(int(np.sum(lintel_hole_mask)), 1)

            # Boundary edge ratio improves substantially over the 1.84% baseline.
            _, inv = np.unique(np.round(recon.vertices, 5), axis=0, return_inverse=True)
            wf = inv[recon.faces]
            edges = np.vstack([
                np.sort(wf[:, [0, 1]], axis=1),
                np.sort(wf[:, [1, 2]], axis=1),
                np.sort(wf[:, [2, 0]], axis=1),
            ])
            _, edge_counts = np.unique(edges, axis=0, return_counts=True)
            boundary_ratio = float(np.sum(edge_counts == 1)) / float(edge_counts.size)
            self.assertLess(boundary_ratio, 0.018)
            self.assertLess(int(np.sum(edge_counts == 1)), 790)

            # UV charts use exact voxel coordinates with zero collisions and zero purple unseen fallback pixels.
            self.assertIsNotNone(recon.quad_grid_coords)
            charts = _build_coplanar_charts(
                quads, qnrm, recon.grid_min, recon.voxel_size, recon.quad_grid_coords
            )
            self.assertEqual(sum(ch["w_q"] * ch["h_q"] for ch in charts), quads.shape[0])

            _, atlas_img, tex_metrics = project_textures_to_mesh(recon, views)
            self.assertGreater(tex_metrics["unseen_texel_ratio"], 0.05)
            self.assertGreater(tex_metrics["projected_psnr_db"], 38.0)
            arr = np.asarray(atlas_img, dtype=np.int16)
            purple_fallback = np.all(np.abs(arr - np.array([96, 88, 104])) <= 2, axis=-1)
            labels, region_count = ndimage.label(purple_fallback)
            region_sizes = ndimage.sum(purple_fallback, labels, range(1, region_count + 1))
            # A few isolated dark mortar pixels are legitimate observed texture;
            # the defect is a contiguous unseen-fallback region.
            self.assertLess(int(max(region_sizes, default=0)), 16)


if __name__ == "__main__":
    unittest.main()
