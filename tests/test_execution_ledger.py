import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from tools.execution_ledger import (
    append_event,
    build_command,
    parse_agy_log,
    parse_codex_log,
    parse_opencode_log,
    run_worker,
)


class ExecutionLedgerTest(unittest.TestCase):
    def test_concurrent_appends_are_complete_json_lines(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"

            def write(index):
                for item in range(25):
                    append_event(path, {"event": "test", "index": index, "item": item})

            threads = [threading.Thread(target=write, args=(index,)) for index in range(4)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual(len(rows), 100)
            self.assertEqual({(row["index"], row["item"]) for row in rows},
                             {(index, item) for index in range(4) for item in range(25)})

    def test_provider_parsers_preserve_session_and_usage_scope(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            codex = root / "codex.jsonl"
            codex.write_text(
                '{"type":"thread.started","thread_id":"thread-1"}\n'
                '{"type":"turn.completed","usage":{"input_tokens":20,"cached_input_tokens":5,"output_tokens":3}}\n',
                encoding="utf-8",
            )
            parsed = parse_codex_log(codex)
            self.assertEqual(parsed["provider_request_id"], "thread-1")
            self.assertEqual(parsed["token_usage"], {
                "input_tokens": 20, "cached_input_tokens": 5, "output_tokens": 3})
            self.assertEqual(parsed["token_usage_scope"], "final_turn_completed")

            agy = root / "agy.json"
            agy.write_text(json.dumps({
                "conversation_id": "conversation-1", "duration_seconds": 4.25,
                "usage": {"input_tokens": 100, "output_tokens": 20,
                          "thinking_tokens": 10, "total_tokens": 130},
            }), encoding="utf-8")
            parsed = parse_agy_log(agy)
            self.assertEqual(parsed["provider_request_id"], "conversation-1")
            self.assertEqual(parsed["duration_seconds"], 4.25)
            self.assertEqual(parsed["token_usage_scope"], "cli_reported_total")

            opencode = root / "opencode.jsonl"
            opencode.write_text(
                '{"type":"step_start","sessionID":"session-1"}\n'
                '{"type":"step_finish","part":{"tokens":{"input":30,"output":5,"reasoning":2,"cache":{"read":7,"write":1}}}}\n'
                '{"type":"step_finish","part":{"tokens":{"input":20,"output":4,"reasoning":1,"cache":{"read":3,"write":0}}}}\n',
                encoding="utf-8",
            )
            parsed = parse_opencode_log(opencode)
            self.assertEqual(parsed["provider_request_id"], "session-1")
            self.assertEqual(parsed["token_usage"], {
                "input": 50, "output": 9, "reasoning": 3,
                "cache": {"read": 10, "write": 1},
            })
            self.assertEqual(parsed["token_usage_scope"], "sum_step_finish_tokens")

    def test_run_worker_records_real_process_and_git_file_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = root / "repo"
            repo.mkdir()
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@localhost"], check=True)
            (repo / "tracked.txt").write_text("before\n")
            subprocess.run(["git", "-C", str(repo), "add", "tracked.txt"], check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-qm", "initial"], check=True)
            head = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
            log_dir = root / "logs"
            ledger = root / "ledger.jsonl"
            child = (
                "import json,pathlib,time; "
                "p=pathlib.Path('tracked.txt'); p.write_text('after\\n'); "
                "pathlib.Path('new.txt').write_text('new\\n'); "
                "print(json.dumps({'type':'thread.started','thread_id':'child-1'})); "
                "print(json.dumps({'type':'turn.completed','usage':{'input_tokens':9,'output_tokens':2}}))"
            )
            result = run_worker(
                task_id="TEST-001", runtime="codex", worktree=repo,
                prompt="test", log_dir=log_dir, ledger_path=ledger,
                argv=[sys.executable, "-c", child], duration_budget=10,
            )
            self.assertEqual(result["exit_code"], 0)
            self.assertGreaterEqual(result["duration_seconds"], 0)
            self.assertIsInstance(result["process_id"], int)
            self.assertEqual(result["provider_request_id"], "child-1")
            self.assertEqual(result["token_usage"], {"input_tokens": 9, "output_tokens": 2})
            self.assertEqual(result["git"]["head_before"], head)
            self.assertEqual(result["git"]["head_after"], head)
            self.assertEqual(result["git"]["worker_commits"], [])
            self.assertEqual({item["path"] for item in result["files"]}, {"tracked.txt", "new.txt"})
            rows = [json.loads(line) for line in ledger.read_text().splitlines()]
            self.assertEqual([row["event"] for row in rows],
                             ["execution_started", "execution_finished", "execution_completed"])
            self.assertEqual(rows[1]["evidence"]["stdout"], str(log_dir / "stdout.jsonl"))
            self.assertEqual(rows[2]["route_id"], "A1")
            self.assertIsNone(rows[2]["tokens"])
            self.assertEqual(rows[2]["token_usage"], {"input_tokens": 9, "output_tokens": 2})

    def test_opencode_edit_outside_worktree_is_attributed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = root / "repo"
            repo.mkdir()
            outside = root / "STATUS.md"
            child = (
                "import json,pathlib; "
                f"p=pathlib.Path({str(outside)!r}); p.write_text('changed'); "
                "print(json.dumps({'type':'tool_use','part':{'tool':'edit','state':"
                "{'status':'completed','input':{'path':" + repr(str(outside)) + "}}}}))"
            )
            result = run_worker(
                task_id="TEST-OUTSIDE", runtime="nemotron", worktree=repo,
                prompt="test", log_dir=root / "logs", ledger_path=root / "ledger.jsonl",
                argv=[sys.executable, "-c", child], duration_budget=10,
            )
            self.assertEqual(result["exit_code"], 0)
            record = next(item for item in result["files"] if item.get("outside_worktree"))
            self.assertEqual(record["path"], str(outside.resolve()))
            self.assertEqual(record["evidence"], "provider_tool_event")
            self.assertIsNotNone(record["sha256_after"])

    def test_windows_commands_resolve_installed_cmd_shims(self):
        mapping = {
            "codex.cmd": "C:/Tools/codex.cmd",
            "agy.cmd": "C:/Tools/agy.cmd",
            "opencode.cmd": "C:/Tools/opencode.cmd",
        }
        with patch("tools.execution_ledger.os.name", "nt"), patch("shutil.which", side_effect=mapping.get):
            for runtime, executable in (("codex", "codex.cmd"), ("gemini", "agy.cmd"), ("flash", "opencode.cmd")):
                with self.subTest(runtime=runtime):
                    command = build_command(runtime, Path("."), "test", Path("logs"))
                    self.assertEqual(command[0], mapping[executable])

    def test_failed_child_and_missing_session_stay_explicit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = run_worker(
                task_id="TEST-FAIL", runtime="codex", worktree=root,
                prompt="test", log_dir=root / "logs", ledger_path=root / "ledger.jsonl",
                argv=[sys.executable, "-c", "import sys;sys.exit(7)"], duration_budget=10,
            )
            self.assertEqual(result["exit_code"], 7)
            self.assertEqual(result["status"], "failed")
            self.assertIsNone(result["provider_request_id"])
            self.assertIsNone(result["token_usage"])


if __name__ == "__main__":
    unittest.main()
