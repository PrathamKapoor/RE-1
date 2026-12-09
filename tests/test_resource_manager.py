from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

try:
    from tools import resource_manager as rm
except ModuleNotFoundError as exc:
    if exc.name not in {"tools", "tools.resource_manager"}:
        raise
    rm = None


NOW = "2026-12-09T04:45:00Z"
OBSERVED = "2026-12-09T04:30:00Z"
RESET = "2026-12-09T05:05:04Z"


class ResourceManagerTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(rm, "resource scheduler has not been implemented")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.now = rm.timestamp(NOW)
        self.task = {"id": "T-1", "agent": "A1", "blocked_by": []}
        self.metadata = {"competence": "engineering", "complexity": "routine"}

    def routes(self, *offers):
        normalized = {
            route: {
                "source": "synthetic operator-verified capture",
                "observed_at": OBSERVED,
                "windows": [
                    {"name": name, "remaining_percent": percent, "reset_at": RESET}
                    for name in (("week", "five_hour") if route == "A2" else ("daily",))
                ],
                "max_cost_usd": cost,
            }
            for route, percent, cost in offers
        }
        return rm.read_telemetry(self.root, self.now, normalized)

    def decide(self, routes, metadata=None, **options):
        return rm.decide(
            self.task, self.metadata if metadata is None else metadata, routes,
            rm.rolling_usage([], self.now, "fixture ledger"), self.now, **options,
        )

    def test_rolling_windows_include_now_exclude_lower_bound_future_and_duplicates(self):
        def event(event_id, at, tokens):
            return {
                "event": "execution_completed", "event_id": event_id, "occurred_at": at,
                "route_id": "A4", "tokens": tokens,
            }

        recent = event("recent", NOW, 8)
        records = [
            recent, recent,
            event("hour", "2026-12-09T03:45:00Z", 16),
            event("day", "2026-12-08T04:45:00Z", 32),
            event("week", "2026-12-02T04:45:00Z", 64),
            event("future", "2026-12-09T04:45:01Z", 128),
            event("unmetered", NOW, None),
            {"event": "resource_allocation"},
        ]
        usage = rm.rolling_usage(records, self.now, "execution.jsonl")
        hours, days, weeks = (usage["A4"][period] for period in ("hour", "day", "week"))
        self.assertEqual([w["recorded_tokens"]["value"] for w in (hours, days, weeks)], [8, 24, 56])
        self.assertEqual(hours["executions"]["value"], 2)
        self.assertEqual(hours["unmetered_executions"]["value"], 1)
        self.assertEqual(hours["recorded_tokens"]["status"], "verified")
        self.assertEqual(hours["recorded_tokens"]["source"], "execution.jsonl")

    def test_reset_deferral_waits_for_all_blocked_windows(self):
        routes = self.routes(("A4", 5, 0))
        second_reset = "2026-12-09T08:00:00Z"
        routes["A4"]["windows"]["weekly"] = {
            "remaining_percent": {"status": "verified", "value": 8, "observed_at": OBSERVED},
            "reset_at": {"status": "verified", "value": second_reset, "observed_at": OBSERVED},
        }
        decision = self.decide(routes)
        self.assertEqual(decision["decision"], "defer")
        self.assertEqual(decision["recheck_at"]["value"], second_reset)
        self.assertEqual(decision["recheck_at"]["status"], "estimate")

    def test_premium_reserve_is_configurable_and_preserved_for_advanced_work(self):
        routes = self.routes(("A2", 35, 0))
        decision = self.decide(routes, reserve_percent=40)
        self.assertEqual(decision["decision"], "defer")
        self.assertIn("premium_reserve", decision["candidates"]["A2"]["reasons"])
        decision = self.decide(routes, reserve_percent=30)
        self.assertEqual(decision["route_id"], "A2")
        advanced = dict(self.metadata, complexity="advanced")
        self.assertEqual(self.decide(routes, advanced, reserve_percent=40)["route_id"], "A2")

    def test_routine_prefers_cheapest_qualified_route(self):
        routes = self.routes(("A2", 75, 0), ("A4", 60, 0.04), ("A3", 60, 0))
        self.assertEqual(self.decide(routes, max_cost_usd=0.05)["route_id"], "A3")
        self.assertEqual(self.decide(routes, max_cost_usd=0.01)["route_id"], "A3")
        self.assertIn("cost_over_ceiling", self.decide(routes)["candidates"]["A4"]["reasons"])

    def test_advanced_work_requires_advanced_competence(self):
        routes = self.routes(("A4", 90, 0), ("A2", 45, 0))
        advanced = dict(self.metadata, complexity="advanced")
        self.assertEqual(self.decide(routes, advanced)["route_id"], "A2")
        self.assertEqual(self.decide(self.routes(("A4", 70, 0)), advanced)["decision"], "escalate")
        visual = dict(advanced, competence="visual_qa")
        self.assertIsNone(self.decide(routes, visual)["route_id"])

    def test_dependency_readiness_matches_manual_queue_and_does_not_write(self):
        database = self.root / "tasks.db"
        queue = Path(__file__).resolve().parents[1] / "queue_cli.py"
        for args in [
            ["add", "DEP", "A1", "Prerequisite"],
            ["add", "T-1", "A1", "Dependent", "--after", "DEP"],
        ]:
            subprocess.run([sys.executable, "-B", str(queue), str(database), *args], check=True)
        before = database.read_bytes()
        rows = {row["id"]: row for row in rm.read_queue(database)}
        self.task = rows["T-1"]
        urgent = dict(self.metadata, urgency="urgent")
        decision = self.decide(self.routes(("A4", 70, 0)), urgent)
        self.assertEqual(decision["decision"], "defer")
        self.assertEqual(decision["reason"], "dependencies_pending")
        self.assertEqual(decision["blocked_by"]["value"], ["DEP"])
        self.assertEqual(database.read_bytes(), before)
        with closing(sqlite3.connect(database)) as conn, conn:
            conn.execute("UPDATE task SET result = '{}' WHERE id = 'DEP'")
        self.assertEqual(rm.read_queue(database)[0]["blocked_by"], [])

    def test_unavailable_telemetry_preserves_capture_and_ignores_429_history(self):
        agy = self.root / "agy-usage.txt"
        agy.write_text(f"Gemini Models Weekly Limit Remaining 77% 2026-12-13T15:13:34Z\n"
                       f"Gemini Models Five Hour Limit Remaining 50% {RESET}\n", encoding="utf-8")
        captured = rm.timestamp(OBSERVED).timestamp()
        os.utime(agy, (captured, captured))
        (self.root / "omp-usage.json").write_text('{"reports":[]}', encoding="utf-8")
        (self.root / "omp-kimi-models.json").write_text(
            '{"models":[{"selector":"nvidia/moonshotai/kimi-k3.1-pro","contextWindow":1048576,'
            '"maxTokens":65536,"cost":{"input":0},"pricingStatus":"unknown"}]}', encoding="utf-8",
        )
        (self.root / "opencode-stats.txt").write_text("58 prompts · 1.3b tokens\n", encoding="utf-8")
        (self.root / "historical-429.log").write_text(f"429 reset at {RESET}", encoding="utf-8")
        snapshots = rm.read_telemetry(self.root, self.now)
        self.assertEqual(snapshots["A2"]["windows"]["week"]["remaining_percent"]["value"], 77)
        self.assertEqual(snapshots["A2"]["windows"]["five_hour"]["reset_at"]["status"], "verified")
        self.assertEqual(snapshots["A2"]["windows"]["week"]["remaining_percent"]["observed_at"], OBSERVED)
        self.assertEqual(snapshots["A0"]["max_cost_usd"]["status"], "unavailable")
        self.assertEqual(snapshots["A0"]["catalog"]["context_tokens"]["value"], 1048576)
        self.assertEqual(snapshots["A4"]["windows"]["unknown"]["reset_at"]["status"], "unavailable")
        self.assertEqual(self.decide(snapshots)["decision"], "review")
        later = rm.timestamp(RESET)
        expired = rm.read_telemetry(self.root, later)["A2"]["windows"]["five_hour"]
        self.assertEqual(expired["remaining_percent"]["status"], "unavailable")
        self.assertEqual(expired["remaining_percent"]["previous_observation"]["value"], 50)

    def test_estimate_uses_version_confidence_and_unknowns(self):
        decision = self.decide(self.routes(), dict(self.metadata, complexity="advanced"))
        requirements = decision["requirements"]
        self.assertEqual(requirements["tokens"]["status"], "estimate")
        self.assertEqual(requirements["tokens"]["value"], {"low": 8000, "high": 64000})
        self.assertEqual(requirements["tokens"]["heuristic"], "complexity-band-v1")
        self.assertEqual(requirements["tokens"]["confidence"], "low")
        self.assertEqual(requirements["provider_quota_percent"]["status"], "unavailable")
        self.assertEqual(self.decide(self.routes(), {})["requirements"]["tokens"]["status"], "unavailable")

    def test_policy_or_account_restriction_never_escalates_or_switches_routes(self):
        routes = self.routes(("A4", 80, 0), ("A3", 70, 0))
        for policy in ("refused", "restricted"):
            with self.subTest(policy=policy):
                decision = self.decide(routes, dict(self.metadata, urgency="urgent", policy=policy))
                self.assertEqual(decision["decision"], "review")
                self.assertIsNone(decision["route_id"])
        routes["A4"]["restriction"] = {"status": "verified", "value": True, "observed_at": OBSERVED}
        decision = self.decide(routes, dict(self.metadata, urgency="urgent"))
        self.assertEqual(decision["decision"], "review")
        self.assertEqual(decision["reason"], "account_restriction")

    def test_decision_schema_has_audit_inputs_and_serializes(self):
        decision = self.decide(self.routes(("A4", 80, 0)))
        event = json.loads(json.dumps(decision))
        self.assertEqual(
            {key: event[key] for key in ("event", "schema_version", "occurred_at", "task_id",
                                         "queue_agent", "decision", "route_id", "advisory")},
            {"event": "resource_allocation", "schema_version": 1, "occurred_at": NOW,
             "task_id": "T-1", "queue_agent": "A1", "decision": "delegate", "route_id": "A4",
             "advisory": True},
        )
        self.assertEqual(event["candidates"]["A4"]["telemetry"]["windows"]["daily"]["remaining_percent"]["value"], 80)
        self.assertEqual(event["candidates"]["A4"]["local_usage"]["hour"]["recorded_tokens"]["value"], 0)
        self.assertEqual(event["settings"]["reserve_percent"], 30)
        self.assertTrue(event["event_id"])

    def test_cli_replays_json_input_without_creating_or_changing_queue(self):
        project = Path(__file__).resolve().parents[1]
        database = self.root / "test queue.db"
        cmd = [sys.executable, "-B", str(project / "tools" / "resource_manager.py"),
               "--queue", str(database), "--telemetry", str(self.root), "--now", NOW]
        failed = subprocess.run(cmd, capture_output=True)
        self.assertEqual(failed.returncode, 2)
        self.assertFalse(database.exists())
        subprocess.run([sys.executable, "-B", str(project / "queue_cli.py"), str(database),
                        "add", "T-1", "A1", "Fixture"], check=True)
        metadata = self.root / "metadata.json"
        ledger = self.root / "ledger.jsonl"
        normalized = self.root / "confirmed.json"
        metadata.write_text(json.dumps({"T-1": self.metadata}), encoding="utf-8")
        ledger.write_text(json.dumps({
            "event": "execution_completed", "event_id": "exec-1", "occurred_at": NOW,
            "route_id": "A4", "tokens": 14,
        }) + "\n", encoding="utf-8")
        normalized.write_text(json.dumps({
            "A4": {"source": "fixture", "observed_at": OBSERVED, "max_cost_usd": 0,
                   "windows": [{"name": "daily", "remaining_percent": 50, "reset_at": RESET}]},
        }), encoding="utf-8")
        cmd += ["--metadata", str(metadata), "--ledger", str(ledger), "--verified-telemetry", str(normalized)]
        before = database.read_bytes()
        first = subprocess.check_output(cmd)
        self.assertEqual(first, subprocess.check_output(cmd))
        [event] = json.loads(first)
        self.assertEqual(event["route_id"], "A4")
        self.assertEqual(event["candidates"]["A4"]["local_usage"]["hour"]["recorded_tokens"]["value"], 14)
        self.assertEqual(database.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
