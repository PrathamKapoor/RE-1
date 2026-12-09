import json
from pathlib import Path
import tempfile
import unittest

from tools.audit_execution import apply_file_attributions, apply_verifications, build_record, preserved_forward_events, raw_forward_events, uninvoked_tasks


class AuditExecutionTest(unittest.TestCase):
    def test_codex_record_uses_observed_duration_and_exit_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "session.jsonl").write_text(
                '{"type":"thread.started","thread_id":"thread-1"}\n'
                '{"type":"turn.completed","usage":{"input_tokens":12,"output_tokens":2}}\n')
            (root / "exit_code.txt").write_text("0\n")
            (root / "result.json").write_text(json.dumps({
                "task_id": "TASK-1", "status": "implemented", "files": ["a.py"]}))
            record = build_record({
                "task_id": "TASK-1", "attempt_id": "main", "runtime": "codex",
                "provider": "ChatGPT/Codex", "model": "gpt-6.2-sol",
                "worktree": "worktrees/codex", "log": "session.jsonl",
                "exit_code": "exit_code.txt", "result": "result.json",
                "background_duration": 5.25, "verification": {"status": "passed"},
            }, root)
            self.assertEqual(record["duration_seconds"], 5.25)
            self.assertEqual(record["provider_request_id"], "thread-1")
            self.assertEqual(record["token_usage"], {"input_tokens": 12, "output_tokens": 2})
            self.assertEqual(record["exit_code"], 0)
            self.assertEqual(record["status"], "completed")
            self.assertEqual(record["files"][0]["path"], "a.py")
            self.assertEqual(record["verification"], {"status": "passed"})
            self.assertIsNotNone(record["started_at"])
            self.assertIsNotNone(record["ended_at"])

    def test_failed_parse_has_no_fabricated_start_or_usage(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "session.json").write_text("")
            (root / "exit_code.txt").write_text("2\n")
            record = build_record({
                "task_id": "TASK-2", "attempt_id": "attempt1", "runtime": "gemini",
                "provider": "Google Antigravity", "model": "gemini-4-hydrogen-high",
                "worktree": "worktrees/gemini", "log": "session.json",
                "exit_code": "exit_code.txt",
            }, root)
            self.assertIsNone(record["started_at"])
            self.assertIsNone(record["duration_seconds"])
            self.assertIsNone(record["token_usage"])
            self.assertEqual(record["exit_code"], 2)
            self.assertEqual(record["status"], "failed")
            self.assertIsNotNone(record["ended_at"])

    def test_pending_tasks_exclude_invoked_and_direct_work(self):
        pending = uninvoked_tasks(
            [{"id": "A", "result": None}, {"id": "B", "result": {}},
             {"id": "C", "result": None}, {"id": "D", "result": None}],
            [{"task_id": "A"}], direct_task_ids={"B", "D"})
        self.assertEqual(pending, ["C"])

    def test_normalized_forward_execution_is_not_written_twice(self):
        records = [{"invocation_id": "NEW-1"}]
        forward = [
            {"event": "execution_started", "invocation_id": "NEW-1", "event_id": "start"},
            {"event": "execution_finished", "invocation_id": "NEW-1", "event_id": "finish"},
            {"event": "execution_completed", "invocation_id": "NEW-1", "event_id": "usage"},
            {"event": "verification", "invocation_id": "NEW-1", "event_id": "verify"},
            {"event": "resource_allocation", "event_id": "allocation"},
        ]
        raw = raw_forward_events(forward, records)
        self.assertEqual([row["event_id"] for row in raw], ["start", "verify", "allocation"])

    def test_forward_file_attribution_merges_outside_worktree_edit(self):
        records = [{"invocation_id": "NEW-1", "files": [{"path": "result.json"}]}]
        forward = [{
            "event": "file_attribution", "invocation_id": "NEW-1",
            "files": [{"path": "STATUS.md", "outside_worktree": True}],
        }]
        apply_file_attributions(records, forward)
        self.assertEqual(records[0]["files"], [
            {"path": "result.json"}, {"path": "STATUS.md", "outside_worktree": True},
        ])

    def test_forward_verification_replaces_unverified_process_status(self):
        records = [{"invocation_id": "NEW-1", "verification": {"status": "unverified"}}]
        forward = [{
            "event": "verification", "invocation_id": "NEW-1", "status": "passed",
            "reviewer": "Kimi", "evidence": ["physical/06-pause.png"],
            "occurred_at": "2026-12-09T08:00:00Z", "internal": "not public",
        }]
        apply_verifications(records, forward)
        self.assertEqual(records[0]["verification"], {
            "status": "passed", "reviewer": "Kimi",
            "evidence": ["physical/06-pause.png"], "occurred_at": "2026-12-09T08:00:00Z",
        })

    def test_future_allocations_and_new_usage_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            rows = [
                {"event": "resource_allocation", "event_id": "allocation-1"},
                {"event": "external_execution", "invocation_id": "OLD-1"},
                {"event": "orchestrator_internal_agent", "agent": "Internal"},
                {"event": "orchestrator_action", "commit": "abc123"},
                {"event": "resource_observation", "route_id": "A2"},
                {"event": "quota_observation", "route_id": "A2"},
                {"event": "execution_completed", "invocation_id": "OLD-1", "event_id": "old-usage"},
                {"event": "execution_completed", "invocation_id": "NEW-1", "event_id": "new-usage"},
            ]
            path.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
            preserved = preserved_forward_events(path, {"OLD-1"})
            self.assertEqual([row.get("event_id") for row in preserved], ["allocation-1", "new-usage"])


if __name__ == "__main__":
    unittest.main()
