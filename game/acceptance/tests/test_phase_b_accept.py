"""The phase gate runs all required suites and propagates failures."""

import contextlib
import io
from subprocess import CompletedProcess
import unittest
from unittest.mock import patch


class PhaseBAcceptTests(unittest.TestCase):
    def test_gate_runs_later_suites_after_a_failure(self):
        import phase_b_test_gate

        ran = []

        def run_suite(argv, **kwargs):
            ran.append(argv[3:])
            return CompletedProcess(argv, 1 if len(ran) == 1 else 0, "Ran 3 tests in 0.1s\n")

        with patch.object(phase_b_test_gate.subprocess, "run", side_effect=run_suite):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertNotEqual(phase_b_test_gate.main(), 0)
        self.assertEqual(ran, [
            ["unittest", "discover", "-s", "game/acceptance/tests", "-v"],
            ["unittest", "tests.test_visual_qa_strict", "-v"],
            ["unittest", "tests.test_visual_qa", "-v"],
        ])
