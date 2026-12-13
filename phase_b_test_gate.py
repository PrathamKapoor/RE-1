"""Run the Phase B harness review tests without launching the game."""

import json
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
SUITES = (
    ("unittest", "discover", "-s", "game/acceptance/tests", "-v"),
    ("unittest", "tests.test_visual_qa_strict", "-v"),
    ("unittest", "tests.test_visual_qa", "-v"),
)


def main() -> int:
    results = []
    started = time.perf_counter()
    for suite in SUITES:
        command = ("-B", "-m", *suite)
        suite_started = time.perf_counter()
        try:
            run = subprocess.run([sys.executable, *command], cwd=ROOT,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, encoding="utf-8", errors="replace")
            output, exit_code = run.stdout, run.returncode
        except OSError as exc:
            output, exit_code = str(exc), 1
        print(output, end="" if output.endswith("\n") else "\n", flush=True)
        count = re.search(r"^Ran (\d+) tests? in [\d.]+s$", output, re.MULTILINE)
        test_count = int(count[1]) if count else 0
        results.append({"command": ["python", *command], "count": test_count,
                        "duration_seconds": round(time.perf_counter() - suite_started, 3),
                        "exit_code": exit_code, "passed": exit_code == 0 and test_count > 0})
    exit_code = int(any(not suite["passed"] for suite in results))
    print(json.dumps({"command": ["python", "phase_b_test_gate.py"],
                      "count": sum(suite["count"] for suite in results),
                      "duration_seconds": round(time.perf_counter() - started, 3),
                      "exit_code": exit_code, "suites": results}))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
