import tempfile
from pathlib import Path
import unittest

import numpy as np
from PIL import Image

from reconstruction.scene import build_synthetic_scene
from reconstruction.renderer import render_scene_views


class SyntheticSceneAndViewsTest(unittest.TestCase):
    def test_scene_contains_planes_stairs_door_cameras_and_collision(self):
        scene = build_synthetic_scene()
        self.assertGreaterEqual(len(scene.planes), 6)
        self.assertGreaterEqual(len(scene.cameras), 5)
        self.assertGreaterEqual(len(scene.stairs), 4)
        self.assertEqual(len(scene.door_openings), 1)
        self.assertGreaterEqual(len(scene.collision_boxes), 8)

        door = scene.door_openings[0]
        self.assertGreater(door.width, 0.7)
        self.assertGreater(door.height, 1.9)

        # Door opening center must be free of solid collision boxes.
        cx, cy, cz = door.center
        for box in scene.collision_boxes:
            inside = (
                box.min_pt[0] < cx < box.max_pt[0]
                and box.min_pt[1] < cy < box.max_pt[1]
                and box.min_pt[2] < cz < box.max_pt[2]
            )
            self.assertFalse(inside, f"Collision box {box.id} blocks doorway center")

    def test_render_views_produces_deterministic_rgb_and_depth(self):
        scene = build_synthetic_scene()
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            views = render_scene_views(scene, out_dir, width=160, height=120)
            self.assertEqual(len(views), len(scene.cameras))
            for view in views:
                self.assertTrue(view.rgb_path.exists())
                self.assertTrue(view.depth_path.exists())
                with Image.open(view.rgb_path) as img:
                    self.assertEqual(img.size, (160, 120))
                depth = np.load(view.depth_path)
                self.assertEqual(depth.shape, (120, 160))
                valid = depth[np.isfinite(depth) & (depth > 0)]
                self.assertGreater(valid.size, 1000)


if __name__ == "__main__":
    unittest.main()
