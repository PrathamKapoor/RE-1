import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np


class PlanarExperimentTests(unittest.TestCase):
    def test_reconstruction_uses_only_a_standalone_observation_bundle(self):
        from reconstruction.planar_experiment import reconstruct
        from reconstruction.planar_fixture import capture

        with tempfile.TemporaryDirectory() as temp:
            bundle = Path(temp) / "observations"
            capture(bundle)
            first = reconstruct(bundle, Path(temp) / "first")
            # These files have the usual oracle names but cannot be parsed.
            for name in ("cameras_gt.json", "ground_truth_scene.json", "left_depth.npy"):
                (bundle / name).write_text("poisoned oracle", encoding="utf-8")
            audited_run = """
from pathlib import Path
import sys
from reconstruction.planar_experiment import reconstruct

bundle, output = map(Path, sys.argv[1:])
allowed = {'observations.json', 'left.png', 'left_calibration.png', 'right_calibration.png'}
def audit(event, args):
    if event == 'open' and isinstance(args[0], str):
        path = Path(args[0]).resolve()
        if path.is_relative_to(bundle) and path.name not in allowed:
            raise AssertionError(f'Unexpected observation read: {path}')
sys.addaudithook(audit)
reconstruct(bundle, output)
"""
            completed = subprocess.run([sys.executable, "-B", "-c", audited_run, str(bundle),
                                        str(Path(temp) / "second")], capture_output=True, text=True)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            for name in ("estimate.json", "partition.glb", "collision.json"):
                self.assertEqual((Path(temp) / "first" / name).read_bytes(),
                                 (Path(temp) / "second" / name).read_bytes())
            self.assertGreater(first["dimensions_m"]["opening_width"], 0.9)
            self.assertLess(first["dimensions_m"]["opening_width"], 1.1)

    def test_oracle_fields_are_rejected_at_input_boundary(self):
        from reconstruction.planar_experiment import read_observations

        source = Path(__file__).parents[1] / "planar_observations.json"
        original = json.loads(source.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "observations.json"
            for field in ("depth", "K", "R", "t", "camera_gt", "room_bounds"):
                with self.subTest(field=field):
                    path.write_text(json.dumps({**original, field: []}), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        read_observations(path)

    def test_planar_fit_recovers_an_independently_specified_opening(self):
        from reconstruction.planar_experiment import fit_partition

        points = np.array([[4, -1, 3], [4, 3, 3], [4, 0, 2], [4, 1.25, 2],
                           [4, 0, 0], [4, 1.25, 0]])
        boxes, dimensions = fit_partition(points, 0.16)
        self.assertEqual(dimensions["opening_width"], 1.25)
        self.assertEqual(dimensions["opening_height"], 2.0)
        self.assertEqual(len(boxes), 3)
        self.assertEqual(boxes[2].min_pt, (4.0, 0.0, 2.0))

