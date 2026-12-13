import json
import tempfile
from pathlib import Path
import unittest

import numpy as np

from reconstruction.collision import generate_collision_from_tsdf
from reconstruction.depth_recon import ReconstructedMesh, reconstruct_surface_from_depth
from reconstruction.gltf_export import export_glb_and_collision, validate_glb
from reconstruction.renderer import RenderedView, render_scene_views
from reconstruction.scene import build_synthetic_scene
from reconstruction.texture_proj import project_textures_to_mesh


class TextureAndGltfTest(unittest.TestCase):
    def test_projection_excludes_bilinear_color_from_a_perpendicular_surface(self):
        # The quad center projects to (0.25, 0.25). The right-hand pixels
        # represent a perpendicular surface at nearly the same camera depth.
        normal = [0, 0, -1]
        mesh = ReconstructedMesh(
            vertices=np.array([[0.4, 0.4, 2], [0.6, 0.4, 2], [0.6, 0.6, 2], [0.4, 0.6, 2]]),
            faces=np.array([[0, 1, 2], [0, 2, 3]]),
            normals=np.tile(normal, (4, 1)),
            face_normals=np.tile(normal, (2, 1)),
            tsdf=np.empty(0), weight=np.empty(0), grid_min=np.zeros(3), voxel_size=0.10,
        )
        view = RenderedView(
            camera_id="corner", width=2, height=2, K=np.eye(3), R=np.eye(3), t=np.zeros(3),
            rgb_path=Path("corner.png"), depth_path=Path("corner.npy"),
            rgb=np.array([[[100, 0, 0], [0, 0, 200]], [[180, 0, 0], [0, 0, 200]]], dtype=np.uint8),
            depth=np.array([[2.0, 2.05], [2.0, 2.05]]),
            normals=np.array([[normal, [-1, 0, 0]], [normal, [-1, 0, 0]]]),
        )

        _, atlas, metrics = project_textures_to_mesh(mesh, [view], inner_res=1, pad=1)

        self.assertEqual(metrics["covered_texels"], 1)
        self.assertEqual(atlas.getpixel((1, 1)), (120, 0, 0))

    def test_texture_projection_and_glb_export_validate_cleanly(self):
        scene = build_synthetic_scene()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            views = render_scene_views(scene, tmp_path / "views", width=200, height=150)
            recon = reconstruct_surface_from_depth(views, scene.room_bounds, voxel_size=0.12)
            coll = generate_collision_from_tsdf(recon)

            uvs, atlas_img, tex_metrics = project_textures_to_mesh(recon, views)
            self.assertEqual(uvs.shape, (recon.vertices.shape[0], 2))
            self.assertTrue(np.all((uvs >= 0.0) & (uvs <= 1.0)))
            self.assertGreater(tex_metrics["covered_texel_ratio"], 0.70)
            self.assertGreater(tex_metrics["projected_psnr_db"], 22.0)

            glb_path = tmp_path / "scene.glb"
            coll_path = tmp_path / "collision.json"
            export_glb_and_collision(recon, uvs, atlas_img, coll, glb_path, coll_path)

            report = validate_glb(glb_path)
            self.assertEqual(report["gltf_version"], "2.0")
            self.assertEqual(report["vertex_count"], recon.vertices.shape[0])
            self.assertEqual(report["triangle_count"], recon.faces.shape[0])
            self.assertGreater(report["texture_width"], 0)
            self.assertGreater(report["texture_height"], 0)

            coll_data = json.loads(coll_path.read_text(encoding="utf-8"))
            self.assertEqual(len(coll_data["boxes"]), len(coll.boxes))

    def test_atlas_uses_connected_charts_without_dark_gutter_bleed(self):
        scene = build_synthetic_scene(width=240, height=180)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            views = render_scene_views(scene, tmp_path / "views", width=240, height=180)
            recon = reconstruct_surface_from_depth(views, scene.room_bounds, voxel_size=0.10)
            uvs, atlas_img, tex_metrics = project_textures_to_mesh(recon, views)

            num_quads = recon.vertices.shape[0] // 4
            # Connected chart packing should consolidate thousands of quads into far fewer UV islands.
            self.assertIn("chart_count", tex_metrics)
            self.assertLess(tex_metrics["chart_count"], num_quads // 10)
            self.assertGreater(tex_metrics["unseen_texel_ratio"], 0.01)
            self.assertGreater(tex_metrics["projected_psnr_db"], 34.0)

            # Atlas must not contain unpadded dark [48, 48, 48] gutter background pixels.
            arr = np.asarray(atlas_img)
            dark48 = np.all(arr == 48, axis=-1)
            self.assertEqual(int(np.sum(dark48)), 0)
            self.assertTrue(np.all((uvs >= 0.0) & (uvs <= 1.0)))

    def test_validate_glb_rejects_corrupt_binary(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_path = Path(tmp) / "bad.glb"
            bad_path.write_bytes(b"NOT_A_GLB_FILE_1234567890")
            with self.assertRaises(ValueError):
                validate_glb(bad_path)


if __name__ == "__main__":
    unittest.main()
