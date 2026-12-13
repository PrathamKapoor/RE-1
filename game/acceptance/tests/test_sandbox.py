"""Every acceptance run must get a fresh, isolated save directory."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from game.acceptance.errors import SandboxError
from game.acceptance.sandbox import create_run_sandbox


class SandboxTests(unittest.TestCase):
    def test_run_id_cannot_escape_the_run_base(self):
        with tempfile.TemporaryDirectory() as name:
            base = Path(name) / "runs"
            with self.assertRaises(SandboxError):
                create_run_sandbox(base, forced_name="../escaped")
            self.assertFalse((base.parent / "escaped").exists())

    def test_each_run_has_a_unique_fresh_directory(self):
        with tempfile.TemporaryDirectory() as name:
            base = Path(name) / "runs"
            first = create_run_sandbox(base, task_id="B-ACCEPT-001")
            second = create_run_sandbox(base, task_id="B-ACCEPT-001")
            self.assertNotEqual(first.root, second.root)
            self.assertTrue(first.root.is_dir())
            self.assertTrue(second.root.is_dir())
            self.assertNotEqual(first.save_dir, second.save_dir)
            self.assertNotEqual(first.env["APPDATA"], second.env["APPDATA"])

    def test_pre_existing_directory_is_rejected_not_reused(self):
        with tempfile.TemporaryDirectory() as name:
            base = Path(name) / "runs"
            root = base / "collision-run"
            root.mkdir(parents=True)
            with self.assertRaises(SandboxError):
                create_run_sandbox(base, forced_name="collision-run")

    def test_redirects_godot_user_data_without_inheriting_real_save_dir(self):
        with tempfile.TemporaryDirectory() as name:
            base = Path(name) / "runs"
            sandbox = create_run_sandbox(base, task_id="B-ACCEPT-001")
            self.assertEqual(sandbox.env["APPDATA"], str(sandbox.save_root))
            self.assertEqual(sandbox.env["LOCALAPPDATA"], str(sandbox.save_root))
            self.assertTrue(str(sandbox.save_root).startswith(str(sandbox.root)))
            self.assertTrue(sandbox.evidence.is_dir())
            self.assertEqual(sandbox.app_name, "Relay Annex")
            self.assertEqual(sandbox.save_layout, "reconstruction-progression")
            # The harness never points at the historical shared save directory.
            self.assertNotIn("progress-audit", str(sandbox.env["APPDATA"]))

    def test_run_id_and_paths_are_recorded(self):
        with tempfile.TemporaryDirectory() as name:
            sandbox = create_run_sandbox(Path(name), task_id="B-ACCEPT-001")
            record = sandbox.as_dict()
            self.assertEqual(record["task_id"], "B-ACCEPT-001")
            self.assertTrue(record["run_id"])
            self.assertEqual(record["save_root"], str(sandbox.save_root))
            self.assertEqual(record["evidence"], str(sandbox.evidence))
            self.assertNotIn("queue", " ".join(record.keys()))


if __name__ == "__main__":
    unittest.main()
