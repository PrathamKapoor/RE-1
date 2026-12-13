from dataclasses import replace
import tempfile
from pathlib import Path
import unittest

import numpy as np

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

            # UV charts use exact voxel coordinates with zero collisions.
            self.assertIsNotNone(recon.quad_grid_coords)
            charts = _build_coplanar_charts(
                quads, qnrm, recon.grid_min, recon.voxel_size, recon.quad_grid_coords
            )
            self.assertEqual(sum(ch["w_q"] * ch["h_q"] for ch in charts), quads.shape[0])

            _, _, tex_metrics = project_textures_to_mesh(recon, views)
            self.assertGreater(tex_metrics["unseen_texel_ratio"], 0.05)
            self.assertGreater(tex_metrics["projected_psnr_db"], 38.0)
            # The old purple marker also matches directly observed partition pigment.
            self.assertLess(tex_metrics["largest_fallback_atlas_region_px"], 16)

    def test_outer_walls_and_grounded_cores_have_no_missing_holes(self):
        scene = build_synthetic_scene(width=320, height=240)
        with tempfile.TemporaryDirectory() as tmp:
            views = render_scene_views(scene, Path(tmp), width=320, height=240)
            recon = reconstruct_surface_from_depth(views, scene.room_bounds, voxel_size=0.10)
            coll = generate_collision_from_tsdf(recon)

            quads = recon.vertices.reshape(-1, 4, 3)
            qnrm = recon.normals.reshape(-1, 4, 3)[:, 0, :]
            qc = quads.mean(axis=1)

            # North outer wall (y=5.0, outside partition ix in [29, 30]) must have 0 missing cells (58*32 = 1856).
            north_mask = (qnrm[:, 1] < -0.9) & (qc[:, 1] > 4.85)
            nx_i = np.floor(qc[north_mask, 0] / 0.1).astype(int)
            nz_i = np.floor(qc[north_mask, 2] / 0.1).astype(int)
            ngrid = np.zeros((60, 32), dtype=bool)
            n_ok = (nx_i >= 0) & (nx_i < 60) & (nz_i >= 0) & (nz_i < 32)
            ngrid[nx_i[n_ok], nz_i[n_ok]] = True
            self.assertEqual(int(np.delete(ngrid, [29, 30], axis=0).sum()), 1856)

            # East outer wall (x=6.0) must have 0 missing cells (50*32 = 1600).
            east_mask = (qnrm[:, 0] < -0.9) & (qc[:, 0] > 5.85)
            ey_i = np.floor(qc[east_mask, 1] / 0.1).astype(int)
            ez_i = np.floor(qc[east_mask, 2] / 0.1).astype(int)
            egrid = np.zeros((50, 32), dtype=bool)
            e_ok = (ey_i >= 0) & (ey_i < 50) & (ez_i >= 0) & (ez_i < 32)
            egrid[ey_i[e_ok], ez_i[e_ok]] = True
            self.assertEqual(int(egrid.sum()), 1600)

            # Grounded landing top must be intact across its interior footprint.
            landing_top = (
                (qnrm[:, 2] > 0.9)
                & (qc[:, 0] >= 4.25)
                & (qc[:, 0] <= 5.75)
                & (qc[:, 1] >= 2.85)
                & (qc[:, 1] <= 4.35)
                & (qc[:, 2] >= 0.92)
            )
            self.assertGreaterEqual(int(np.sum(landing_top)), 210)

            # Watertight boundary edges drop well below the 616-edge baseline.
            _, inv = np.unique(np.round(recon.vertices, 5), axis=0, return_inverse=True)
            wf = inv[recon.faces]
            edges = np.vstack([
                np.sort(wf[:, [0, 1]], axis=1),
                np.sort(wf[:, [1, 2]], axis=1),
                np.sort(wf[:, [2, 0]], axis=1),
            ])
            _, edge_counts = np.unique(edges, axis=0, return_counts=True)
            self.assertLess(int(np.sum(edge_counts == 1)), 250)

            # Collision gap behind landing [5.8, 6.0] at z=0.5 must stay open free space.
            for box in coll.boxes:
                overlaps = (
                    5.90 < box.max_pt[0]
                    and 6.00 > box.min_pt[0]
                    and 3.2 < box.max_pt[1]
                    and 4.0 > box.min_pt[1]
                    and 0.45 < box.max_pt[2]
                    and 0.55 > box.min_pt[2]
                )
                self.assertFalse(overlaps, f"Gap behind landing occluded by {box.id}")

    def test_texture_projection_resolution_coverage_and_authored_completion(self):
        scene = build_synthetic_scene(width=320, height=240)
        with tempfile.TemporaryDirectory() as tmp:
            views = render_scene_views(scene, Path(tmp), width=320, height=240)
            recon = reconstruct_surface_from_depth(views, scene.room_bounds, voxel_size=0.10)
            uvs, atlas_img, tex_metrics = project_textures_to_mesh(
                recon, views, authored_completion=True
            )
            self.assertEqual(uvs.shape, (recon.vertices.shape[0], 2))
            self.assertGreaterEqual(tex_metrics.get("inner_res", 0), 12)
            self.assertGreater(tex_metrics["covered_texel_ratio"], 0.80)
            self.assertGreater(tex_metrics["unseen_texel_ratio"], 0.03)
            self.assertGreater(tex_metrics["projected_psnr_db"], 38.0)

            authored = tex_metrics.get("authored_completion")
            self.assertIsInstance(authored, dict)
            self.assertTrue(authored.get("enabled"))
            self.assertEqual(
                authored["observed_texels"] + authored["completed_texels"],
                tex_metrics["total_texels"],
            )
            self.assertGreater(authored["completed_texels"], 0)
            self.assertIn("provenance", authored)

            # Authored chart pixels and clamped gutters must replace neutral fallback.
            self.assertLess(tex_metrics["fallback_atlas_pixels"], 16)
            arr = np.asarray(atlas_img, dtype=np.int16)
            self.assertEqual(int(np.sum(np.all(arr == 48, axis=-1))), 0)

    def test_fallback_metrics_count_unresolved_chart_and_its_gutter(self):
        scene = build_synthetic_scene(width=160, height=120)
        with tempfile.TemporaryDirectory() as tmp:
            views = render_scene_views(scene, Path(tmp))
            recon = reconstruct_surface_from_depth(views, scene.room_bounds)
            quad = replace(
                recon,
                vertices=recon.vertices[:4],
                normals=recon.normals[:4],
                faces=np.array([[0, 1, 2], [0, 2, 3]]),
                face_normals=recon.face_normals[:2],
                quad_grid_coords=recon.quad_grid_coords[:1],
            )
            empty_view = replace(views[0], depth=np.full_like(views[0].depth, np.nan))

            _, _, fallback = project_textures_to_mesh(quad, [empty_view], inner_res=2, pad=1)
            self.assertEqual(fallback["covered_texels"], 0)
            self.assertEqual(fallback["fallback_atlas_pixels"], 16)
            self.assertEqual(fallback["largest_fallback_atlas_region_px"], 16)

            _, _, authored = project_textures_to_mesh(
                quad, [empty_view], inner_res=2, pad=1, authored_completion=True
            )
            self.assertEqual(authored["covered_texels"], 0)
            self.assertEqual(authored["authored_completion"]["completed_texels"], 4)
            self.assertEqual(authored["fallback_atlas_pixels"], 0)


if __name__ == "__main__":
    unittest.main()
