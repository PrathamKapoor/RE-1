"""Strict VISQA acceptance mode must reject failed findings without changing normal reports."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from visual_qa.cli import strict_exit_code

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "visual_qa" / "fixtures"


def run_cli(*args):
    return subprocess.run([sys.executable, "-B", "-m", "visual_qa.cli", *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", cwd=str(ROOT))


class StrictVisualQATests(unittest.TestCase):
    def test_ordinary_report_generation_still_exits_zero_with_failed_findings(self):
        with tempfile.TemporaryDirectory() as name:
            out = Path(name) / "report.json"
            result = run_cli("--input", FIXTURES / "obs_defective_color.png",
                             "--meta", FIXTURES / "obs_defective_meta.json",
                             "--out", out)
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertGreater(data["summary"]["failed_findings"], 0)
            self.assertFalse(data["summary"]["pass"])

    def test_strict_mode_exits_nonzero_when_report_has_failed_findings(self):
        with tempfile.TemporaryDirectory() as name:
            out = Path(name) / "report.json"
            result = run_cli("--strict", "--input", FIXTURES / "obs_defective_color.png",
                             "--meta", FIXTURES / "obs_defective_meta.json",
                             "--out", out)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("failed finding", (result.stderr + result.stdout).lower())
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertGreater(data["summary"]["failed_findings"], 0)

    def test_strict_mode_exits_zero_for_clean_report(self):
        with tempfile.TemporaryDirectory() as name:
            out = Path(name) / "report.json"
            result = run_cli("--strict", "--input", FIXTURES / "obs_clean_color.png",
                             "--meta", FIXTURES / "obs_clean_meta.json",
                             "--out", out)
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["summary"]["failed_findings"], 0)

    def test_check_report_wrapper_rejects_generated_defective_report(self):
        with tempfile.TemporaryDirectory() as name:
            out = Path(name) / "report.json"
            run_cli("--input", FIXTURES / "obs_defective_color.png",
                    "--meta", FIXTURES / "obs_defective_meta.json", "--out", out)
            result = run_cli("--check-report", out)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("failed finding", result.stderr.lower())

    def test_wrapper_accepts_generated_clean_report(self):
        with tempfile.TemporaryDirectory() as name:
            out = Path(name) / "report.json"
            run_cli("--input", FIXTURES / "obs_clean_color.png",
                    "--meta", FIXTURES / "obs_clean_meta.json", "--out", out)
            self.assertEqual(run_cli("--check-report", out).returncode, 0)

    def test_strict_exit_code_ignores_forged_pass_summary(self):
        forged = {"summary": {"pass": True, "failed_findings": 0},
                  "findings": [{"pass": False, "severity": "high",
                                "check": "material_color_mismatch"}]}
        self.assertEqual(strict_exit_code(forged), 1)

    def test_strict_exit_code_fails_closed_on_malformed_report(self):
        self.assertEqual(strict_exit_code({}), 2)
        self.assertEqual(strict_exit_code({"findings": "not-a-list"}), 2)

    def test_missing_report_file_is_an_error_not_a_pass(self):
        with tempfile.TemporaryDirectory() as name:
            result = run_cli("--check-report", Path(name) / "absent.json")
            self.assertEqual(result.returncode, 2)
            self.assertIn("report", result.stderr.lower())

    def test_non_boolean_finding_verdicts_are_malformed(self):
        for verdict in (0, 1, "false", None):
            with self.subTest(verdict=verdict):
                self.assertEqual(strict_exit_code({"findings": [{"pass": verdict}]}), 2)

    def test_empty_or_explicitly_failed_summary_cannot_pass(self):
        self.assertEqual(strict_exit_code({"findings": []}), 2)
        self.assertEqual(strict_exit_code({"findings": [{"pass": True}],
                                           "summary": {"pass": False}}), 2)


if __name__ == "__main__":
    unittest.main()
