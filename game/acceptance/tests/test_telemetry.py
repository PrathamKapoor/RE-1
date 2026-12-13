"""Checkpoint telemetry is read-only and never fabricates progress."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from game.acceptance.errors import TelemetryError
from game.acceptance.sandbox import create_run_sandbox
from game.acceptance.telemetry import CheckpointTelemetry, LiveTelemetry

from game.acceptance.tests.fakes import base_state, write_checkpoint


def fingerprint(directory: Path):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(directory.rglob("*")) if p.is_file()}


class TelemetryTests(unittest.TestCase):
    def make(self):
        holder = []
        cm = tempfile.TemporaryDirectory()
        holder.append(cm)
        temp = Path(cm.name)
        sandbox = create_run_sandbox(temp, task_id="B-ACCEPT-001")
        return holder, sandbox

    def test_reads_latest_checkpoint_without_writing(self):
        holder, sandbox = self.make()
        with holder[0]:
            directory = write_checkpoint(sandbox, base_state()).parent
            before = fingerprint(sandbox.root)
            telemetry = CheckpointTelemetry(sandbox)
            snapshot = telemetry.read_latest()
            self.assertIsNotNone(snapshot)
            self.assertEqual(snapshot.data["room"], "west")
            self.assertEqual(snapshot.path.parent, directory)
            self.assertEqual(len(snapshot.sha256), 64)
            self.assertEqual(fingerprint(sandbox.root), before)
            self.assertEqual(len(telemetry.reads), 1)

    def test_latest_is_chosen_by_checkpoint_generation(self):
        holder, sandbox = self.make()
        with holder[0]:
            write_checkpoint(sandbox, base_state(room="west"))
            write_checkpoint(sandbox, base_state(room="east"))
            snapshot = CheckpointTelemetry(sandbox).read_latest()
            self.assertEqual(snapshot.data["room"], "east")

    def test_missing_checkpoint_returns_none(self):
        holder, sandbox = self.make()
        with holder[0]:
            self.assertIsNone(CheckpointTelemetry(sandbox).read_latest())

    def test_malformed_checkpoint_fails_closed(self):
        holder, sandbox = self.make()
        with holder[0]:
            directory = write_checkpoint(sandbox, base_state()).parent
            (directory / f"{2:020d}-{'b' * 32}.json").write_text("{broken", encoding="utf-8")
            with self.assertRaisesRegex(TelemetryError, "unreadable"):
                CheckpointTelemetry(sandbox).read_latest()

    def test_rejects_invalid_version_and_state_types(self):
        for overrides in ({"version": True}, {"room": "elsewhere"},
                          {"position": [0, 1, float("nan")]}, {"powered": "true"},
                          {"acquired": {"west_fuse": "true"}}):
            with self.subTest(overrides=overrides):
                holder, sandbox = self.make()
                with holder[0]:
                    write_checkpoint(sandbox, base_state(**overrides))
                    with self.assertRaises(TelemetryError):
                        CheckpointTelemetry(sandbox).read_latest()

    def test_mansion_schema_is_supported_without_weakening_defaults(self):
        holder, sandbox = self.make()
        with holder[0]:
            sandbox.app_name = "Blackwood House"
            sandbox.save_layout = "mansion-progression"
            data = base_state(room="safe", layout="mansion-v1")
            data["doors"] = {"signal_gate": True}
            data["storage"] = {"medkit": 1}
            write_checkpoint(sandbox, data)
            telemetry = CheckpointTelemetry(
                sandbox, expected_layout="mansion-v1",
                rooms=frozenset({"entrance", "safe"}), required_door="signal_gate")
            snapshot = telemetry.read_latest()
            self.assertEqual(snapshot.data["room"], "safe")
            self.assertEqual(snapshot.data["storage"], {"medkit": 1})

    def test_live_directory_uses_generation_stamped_read_only_snapshots(self):
        holder, sandbox = self.make()
        with holder[0]:
            directory = sandbox.save_root / "live-telemetry"
            directory.mkdir()
            data = base_state()
            data["paused"] = False
            data["ui_mode"] = "none"
            filename = f"{1:020d}-{'c' * 32}.json"
            (directory / filename).write_text(json.dumps(data), encoding="utf-8")
            telemetry = LiveTelemetry(sandbox, directory)
            snapshot = telemetry.read_latest()
            self.assertEqual(snapshot.path, directory / filename)
            self.assertFalse(snapshot.data["paused"])

    def test_unexpected_layout_is_rejected(self):
        holder, sandbox = self.make()
        with holder[0]:
            write_checkpoint(sandbox, base_state(layout="not-this-layout"))
            with self.assertRaises(TelemetryError):
                CheckpointTelemetry(sandbox).read_latest()

    def test_rejects_read_when_save_location_is_outside_run(self):
        holder, sandbox = self.make()
        with holder[0], tempfile.TemporaryDirectory() as external:
            sandbox.env["APPDATA"] = external
            write_checkpoint(sandbox, base_state())
            with self.assertRaisesRegex(TelemetryError, "isolated"):
                CheckpointTelemetry(sandbox).read_latest()


if __name__ == "__main__":
    unittest.main()

