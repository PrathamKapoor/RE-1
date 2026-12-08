import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class QueueTest(unittest.TestCase):
    def test_dependencies_review_and_history_survive_process_restart(self):
        script = Path(__file__).resolve().parents[1] / "queue_cli.py"
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "tasks.db"

            def call(*args, status=0):
                result = subprocess.run(
                    [sys.executable, str(script), str(db), *args],
                    capture_output=True, text=True, encoding="utf-8",
                )
                self.assertEqual(result.returncode, status, result.stderr)
                return result.stdout

            call("add", "produce", "gemini", "Produce a synthetic answer")
            call("add", "review", "nemotron", "Review the synthetic answer",
                 "--after", "produce")
            self.assertEqual(json.loads(call("ready")), ["produce"])
            call("record", "review", "nemotron", '{"verdict":"pass"}', status=2)
            call("record", "produce", "flash", '{"answer":42}', status=2)
            call("record", "produce", "gemini", '{"answer":42}')
            call("record", "produce", "gemini", '{"answer":0}', status=2)
            self.assertEqual(json.loads(call("ready")), ["review"])
            call("record", "review", "nemotron", '{"verdict":"pass"}')
            self.assertEqual(json.loads(call("ready")), [])
            tasks = json.loads(call("status"))
            self.assertEqual(tasks[0]["result"], {"answer": 42})
            self.assertEqual(tasks[1]["result"], {"verdict": "pass"})
