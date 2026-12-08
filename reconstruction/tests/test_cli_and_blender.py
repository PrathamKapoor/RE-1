import ast
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from reconstruction.blender_runner import run_blender_automation


class CliAndBlenderTest(unittest.TestCase):
    def test_blender_automation_script_is_valid_python_and_uses_bpy(self):
        script_path = Path(__file__).resolve().parents[1] / "blender_automation.py"
        source = script_path.read_text(encoding="utf-8")
        ast.parse(source)
        self.assertIn("import bpy", source)
        self.assertIn("import_scene.gltf", source)
        self.assertIn("export_scene.gltf", source)

    def test_blender_runner_reports_exact_blocker_without_fake_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            glb_in = tmp_path / "in.glb"
            coll_in = tmp_path / "coll.json"
            glb_out = tmp_path / "out.glb"
            glb_in.write_bytes(b"stub")
            coll_in.write_text('{"boxes": []}', encoding="utf-8")
            result = run_blender_automation(
                input_glb=glb_in,
                collision_json=coll_in,
                output_glb=glb_out,
                blender_bin=tmp_path / "nonexistent_blender.exe",
            )
            self.assertEqual(result["status"], "blocked")
            self.assertFalse(glb_out.exists())
            self.assertTrue(result["blocker"])

    def test_cli_end_to_end_run_and_error_cases(self):
        repo_root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "recon_out"
            res = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "reconstruction.cli",
                    "run",
                    "--output-dir",
                    str(out_dir),
                    "--width",
                    "200",
                    "--height",
                    "150",
                    "--voxel-size",
                    "0.12",
                ],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            payload = json.loads(res.stdout)
            self.assertTrue((out_dir / "reconstructed_scene.glb").exists())
            self.assertTrue((out_dir / "collision.json").exists())
            self.assertTrue((out_dir / "projected_atlas.png").exists())
            self.assertTrue((out_dir / "metrics.json").exists())
            self.assertTrue(payload["glb_validation"]["valid"])

            # Clean validation subcommand.
            val_ok = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "reconstruction.cli",
                    "validate",
                    "--glb",
                    str(out_dir / "reconstructed_scene.glb"),
                ],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(val_ok.returncode, 0, val_ok.stderr)

            # Error case: invalid voxel size.
            bad_voxel = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "reconstruction.cli",
                    "run",
                    "--output-dir",
                    str(out_dir),
                    "--voxel-size",
                    "-0.1",
                ],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertNotEqual(bad_voxel.returncode, 0)

            # Error case: corrupt GLB validation fails non-zero.
            corrupt = Path(tmp) / "corrupt.glb"
            corrupt.write_bytes(b"corrupt")
            bad_val = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "reconstruction.cli",
                    "validate",
                    "--glb",
                    str(corrupt),
                ],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertNotEqual(bad_val.returncode, 0)


if __name__ == "__main__":
    unittest.main()
