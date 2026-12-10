import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest

from queue_cli import ConflictError, DatabaseUnavailableError, QueueError, TaskStore, new_token


SCRIPT = Path(__file__).resolve().parents[1] / "queue_cli.py"


def cli(db, *args, status=0):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(db), *args],
        capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode != status:
        raise AssertionError(
            f"exit {result.returncode} != {status}: {result.stdout}\n{result.stderr}"
        )
    return result.stdout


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


class QueueMigrationTest(unittest.TestCase):
    def test_legacy_database_migrates_additively(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "legacy.db"
            old = sqlite3.connect(db)
            old.executescript("""
                CREATE TABLE task (
                    id TEXT PRIMARY KEY NOT NULL,
                    agent TEXT NOT NULL,
                    objective TEXT NOT NULL,
                    result TEXT,
                    recorded_at TEXT
                );
                CREATE TABLE dependency (
                    task_id TEXT REFERENCES task(id),
                    prerequisite TEXT REFERENCES task(id),
                    PRIMARY KEY (task_id, prerequisite),
                    CHECK (task_id != prerequisite)
                );
            """)
            old.execute(
                "INSERT INTO task (id, agent, objective, result, recorded_at) "
                "VALUES (?, ?, ?, ?, ?)",
                ("smoke", "gemini", "Smoke task", '{"answer":42}', "2026-01-01 00:00:00"),
            )
            old.commit()
            old.close()

            tasks = json.loads(cli(db, "status"))
            self.assertEqual(tasks[0]["result"], {"answer": 42})
            self.assertEqual(tasks[0]["state"], "accepted")
            self.assertEqual(json.loads(cli(db, "ready")), [])
            cli(db, "add", "next", "flash", "Follow up", "--after", "smoke")
            self.assertEqual(json.loads(cli(db, "ready")), ["next"])


class RefinementStoreTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db = Path(self.directory.name) / "tasks.db"
        self.clock = FixedClock()
        self.store = TaskStore(self.db, clock=self.clock)
        self.result = outcome(structured={"answer": 1})

    def tearDown(self):
        self.store.close()
        self.directory.cleanup()

    def begin(self, task_id="work", token=None, lease_until=1010.0, **extra):
        token = token or new_token()
        self.store.begin_attempt(
            task_id, token, runtime="flash", lease_until=lease_until, **extra)
        return token

    def test_acceptance_phase_keeps_ownership_and_is_recoverable(self):
        self.store.add_task("work", "flash", "Work")
        token = self.begin()
        self.assertTrue(self.store.record_terminal(
            token, result=self.result, structured={"answer": 1},
            session="session-1", now=1005.0))
        task = self.store.get_task("work", related=True)
        self.assertEqual(task["state"], "running")
        self.assertEqual(task["active_attempt_id"], token)
        self.assertEqual(task["session_reference"], "session-1")
        self.assertEqual(task["attempts"][0]["state"], "accepting")
        self.assertEqual(task["attempts"][0]["result"], {"answer": 1})

        self.assertFalse(self.store.accept("work", {"answer": 2}))
        self.assertEqual(self.store.expire_stale_leases(1011.0), ["work"])
        task = self.store.get_task("work", related=True)
        self.assertEqual(task["state"], "pending")
        self.assertIsNone(task["result"])
        self.assertEqual(task["attempts"][0]["state"], "stale")
        self.assertFalse(self.store.record_terminal(token, result=self.result))
        self.assertFalse(self.store.finalize_acceptance(
            token, result={"answer": 1}, accepted=True))

    def test_expired_lease_fences_completion_before_recovery(self):
        self.store.add_task("work", "flash", "Work")
        token = self.begin(lease_until=1010.0)
        self.clock.t = 1020.0
        self.assertFalse(self.store.record_terminal(token, result=self.result))
        task = self.store.get_task("work", related=True)
        self.assertIsNone(task["attempts"][0]["result"])
        self.assertEqual(task["active_attempt_id"], token)
        self.assertEqual(self.store.expire_stale_leases(1020.0), ["work"])

    def test_recovery_terminalizes_exhausted_budget(self):
        self.store.add_task("work", "flash", "Work", max_attempts=1)
        self.begin()
        self.assertEqual(self.store.expire_stale_leases(1011.0), ["work"])
        task = self.store.get_task("work", related=True)
        self.assertEqual(task["state"], "failed")
        self.assertIn("budget", task["blockers"][0]["reason"])
        self.assertNotIn("work", self.store.ready_ids())
        self.assertNotIn("work", [t["id"] for t in self.store.dispatchable()])

    def test_renew_lease_extends_ownership(self):
        self.store.add_task("work", "flash", "Work")
        token = self.begin(lease_until=1010.0)
        self.assertTrue(self.store.renew_lease(token, 1030.0, now=1005.0))
        self.assertEqual(self.store.expire_stale_leases(1020.0), [])
        self.assertEqual(self.store.get_task("work")["state"], "running")
        self.assertEqual(self.store.expire_stale_leases(1031.0), ["work"])

    def test_claim_rechecks_capacity_cooldown_worktree_and_default_limit(self):
        self.store.add_task("a", "flash", "A")
        self.store.add_task("b", "flash", "B")
        token_a = new_token()
        self.store.claim_attempt(
            "a", token_a, runtime="flash", worktree="C:/wt/flash",
            build_location="C:/build/a", global_limit=1,
            per_runtime_limit={"flash": 1}, default_max_attempts=2,
            cooldown_now=1000.0, lease_until=1010.0, now=1000.0)
        self.assertIsInstance(token_a, str)
        with self.assertRaises(Exception) as caught:
            self.store.claim_attempt(
                "b", new_token(), runtime="flash", worktree="C:/wt/other",
                build_location="C:/build/b", global_limit=1,
                per_runtime_limit={"flash": 1}, default_max_attempts=2,
                cooldown_now=1000.0, lease_until=1010.0, now=1000.0)
        self.assertIn("limit", str(caught.exception).lower())
        self.assertEqual(self.store.get_task("b")["build_location"], None)
        self.assertEqual(self.store.get_task("a")["build_location"], "C:/build/a")
        self.assertEqual(self.store.active_counts()["total"], 1)

        self.store.finalize_failure(
            token_a, failure_class="rate_limit", error="429", retryable=True,
            cooldown_until=1005.0, default_max_attempts=2, now=1001.0)
        self.assertEqual(self.store.runtime_cooldowns(1001.0),
                         {"flash": 1005.0})
        with self.assertRaises(Exception):
            self.store.claim_attempt(
                "b", new_token(), runtime="flash", worktree="C:/wt/flash",
                global_limit=2, per_runtime_limit={"flash": 2},
                default_max_attempts=2, cooldown_now=1001.0,
                lease_until=1010.0, now=1001.0)

    def test_configured_default_attempt_limit_is_applied(self):
        self.store.add_task("work", "flash", "Work")
        for expected in (1, 2):
            token = new_token()
            self.store.claim_attempt(
                "work", token, runtime="flash", default_max_attempts=2,
                lease_until=1010.0, now=1000.0)
            self.store.record_terminal(token, result=self.result, now=1000.0)
            state = self.store.finalize_failure(
                token, failure_class="implementation", error="failed",
                default_max_attempts=2, now=1001.0)
            self.assertEqual(state, "pending" if expected == 1 else "failed")
        self.assertEqual(self.store.get_task("work")["attempts_count"], 2)
        self.assertNotIn("work", self.store.ready_ids())

    def test_cooldown_applies_even_when_task_budget_is_exhausted(self):
        self.store.add_task("work", "flash", "Work", max_attempts=1)
        token = new_token()
        self.store.claim_attempt(
            "work", token, runtime="flash", default_max_attempts=1,
            lease_until=1010.0, now=1000.0)
        self.store.record_terminal(token, result=self.result, now=1000.0)
        state = self.store.finalize_failure(
            token, failure_class="rate_limit", error="429",
            cooldown_until=1005.0, default_max_attempts=1, now=1001.0)
        self.assertEqual(state, "failed")
        self.assertEqual(self.store.runtime_cooldowns(1001.0), {"flash": 1005.0})
        self.assertNotIn("work", self.store.ready_ids())

    def test_worktree_busy_and_reconciliation_gate(self):
        self.store.add_task("a", "flash", "A")
        self.store.add_task("b", "flash", "B")
        token = self.store.claim_attempt(
            "a", new_token(), runtime="flash", worktree="C:/wt/flash",
            lease_until=1010.0, now=1000.0)
        with self.assertRaises(Exception) as caught:
            self.store.claim_attempt(
                "b", new_token(), runtime="flash", worktree="C:/wt/flash",
                lease_until=1010.0, now=1000.0)
        self.assertIn("worktree", str(caught.exception).lower())

        self.assertEqual(self.store.expire_stale_leases(
            1011.0, detailed=True, confirm_termination=False)["tasks"], ["a"])
        self.assertEqual(self.store.worktree_state("C:/wt/flash")["state"],
                         "needs_reconciliation")
        with self.assertRaises(Exception):
            self.store.claim_attempt(
                "a", new_token(), runtime="flash", worktree="C:/wt/flash",
                lease_until=1020.0, now=1012.0)
        self.store.reconcile_worktree("C:/wt/flash")
        self.assertTrue(self.store.claim_attempt(
            "a", new_token(), runtime="flash", worktree="C:/wt/flash",
            lease_until=1020.0, now=1012.0))


class FixedClock:
    def __init__(self, now=1000.0):
        self.t = now

    def now(self):
        return self.t

    def advance(self, seconds):
        self.t += seconds


def outcome(returncode=0, stdout='{"ok":true}', structured=None, **extra):
    values = {
        "returncode": returncode, "stdout": stdout, "stderr": "",
        "duration": 1.5, "resource": {"rss": 1024}, "session_reference": None,
        "structured": {"ok": True} if structured is None else structured,
    }
    values.update(extra)
    return types.SimpleNamespace(**values)


class QueueDurabilityTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db = Path(self.directory.name) / "tasks.db"
        self.clock = FixedClock()
        self.store = TaskStore(self.db, clock=self.clock)

    def tearDown(self):
        self.store.close()
        self.directory.cleanup()

    def test_metadata_records_and_results_survive_restart(self):
        self.store.add_task(
            "build", "codex", "Build the target", model="gpt-6.2-sol",
            worktree="C:/wt/codex", prompt="PROMPT build",
            acceptance=["python", "-c", "pass"], build_location="C:/build/out",
        )
        token = new_token()
        self.store.begin_attempt(
            "build", token, runtime="codex", model="gpt-6.2-sol",
            worktree="C:/wt/codex", command=["codex", "exec"], prompt="PROMPT build",
            lease_until=1010.0,
        )
        self.store.add_record("build", "test", {"passed": 2}, actor="codex")
        self.store.add_record("build", "review", {"verdict": "pass"}, actor="nemotron")
        self.store.add_record("build", "refinement", {"change": "camera"}, actor="flash")
        self.store.add_blocker("build", "info", "waiting for source inventory")

        self.store.close()
        self.store = TaskStore(self.db, clock=self.clock)
        task = self.store.get_task("build", related=True)
        self.assertEqual(task["model"], "gpt-6.2-sol")
        self.assertEqual(task["worktree"], "C:/wt/codex")
        self.assertEqual(task["acceptance"], ["python", "-c", "pass"])
        self.assertEqual(task["build_location"], "C:/build/out")
        self.assertEqual(task["state"], "running")
        self.assertEqual(task["attempts_count"], 1)
        self.assertEqual(len(task["attempts"]), 1)
        self.assertEqual([r["kind"] for r in task["records"]],
                         ["test", "review", "refinement"])
        self.assertEqual(task["blockers"][0]["reason"], "waiting for source inventory")

        self.assertTrue(self.store.finish_attempt(
            token, result=outcome(structured={"artifact": "build.zip"}), now=1005.0))
        accepted = self.store.accept(
            "build", {"artifact": "build.zip"}, token=token,
            session_reference="session-42", accepted_by="dispatcher",
            acceptance={"command": ["python", "-c", "pass"], "exit_code": 0},
        )
        self.assertTrue(accepted)
        task = self.store.get_task("build", related=True)
        self.assertEqual(task["result"], {"artifact": "build.zip"})
        self.assertEqual(task["state"], "accepted")
        self.assertEqual(task["session_reference"], "session-42")
        self.assertEqual(task["attempts"][0]["state"], "accepted")
        self.assertFalse(self.store.accept("build", {"artifact": "other"}))

    def test_stale_token_cannot_accept_or_complete_a_newer_attempt(self):
        self.store.add_task("work", "flash", "Do work")
        old = new_token()
        self.store.begin_attempt("work", old, runtime="flash", lease_until=1010.0)
        self.assertEqual(self.store.expire_stale_leases(1020.0), ["work"])
        fresh = new_token()
        self.store.begin_attempt("work", fresh, runtime="flash", lease_until=1030.0)

        self.assertFalse(self.store.finish_attempt(old, result=outcome(), now=1021.0))
        self.assertFalse(self.store.accept("work", {"stale": True}, token=old))
        task = self.store.get_task("work")
        self.assertIsNone(task["result"])
        self.assertEqual(task["active_attempt_id"], fresh)
        self.assertEqual(task["attempts_count"], 2)
        self.assertEqual(task["state"], "running")

        self.assertTrue(self.store.finish_attempt(fresh, result=outcome(), now=1022.0))
        self.assertFalse(self.store.finish_attempt(fresh, result=outcome(), now=1023.0))

    def test_duplicate_task_and_single_active_attempt(self):
        self.store.add_task("only", "gemini", "First")
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.add_task("only", "flash", "Duplicate")
        self.store.begin_attempt("only", new_token(), runtime="gemini", lease_until=1010)
        with self.assertRaises(Exception):
            self.store.begin_attempt("only", new_token(), runtime="gemini", lease_until=1010)

    def test_missing_prerequisite_is_not_ignored_by_inner_join(self):
        self.store.add_task("parent", "flash", "Parent")
        self.store.add_task("child", "flash", "Child", after=("parent",))
        other = sqlite3.connect(self.db)
        other.execute("PRAGMA foreign_keys = OFF")
        other.execute("DELETE FROM task WHERE id = 'parent'")
        other.commit()
        other.close()
        self.assertNotIn("child", self.store.ready_ids())
        self.assertNotIn("child", [t["id"] for t in self.store.dispatchable()])

    def test_corrupt_database_fails_clearly_without_recreating_file(self):
        self.store.close()
        self.db.write_bytes(b"this is definitely not a sqlite database")
        before = self.db.read_bytes()
        with self.assertRaises(DatabaseUnavailableError) as caught:
            TaskStore(self.db)
        self.assertIn("restore", str(caught.exception))
        self.assertEqual(self.db.read_bytes(), before)
        result = subprocess.run(
            [sys.executable, str(SCRIPT), str(self.db), "status"],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("restore", result.stderr)

    def _open_expecting_failure(self):
        opened = None
        try:
            with self.assertRaises(DatabaseUnavailableError) as caught:
                opened = TaskStore(self.db)
        finally:
            if opened is not None:
                opened.close()
        return str(caught.exception)

    def test_zero_byte_existing_database_is_not_initialized(self):
        self.store.close()
        self.db.write_bytes(b"")
        message = self._open_expecting_failure()
        self.assertIn("empty", message.lower())
        self.assertEqual(self.db.stat().st_size, 0)

    def test_foreign_key_violations_and_invalid_results_fail_closed(self):
        self.store.close()
        self.db.unlink()
        db = sqlite3.connect(self.db)
        db.executescript("""
            CREATE TABLE task (
                id TEXT PRIMARY KEY NOT NULL, agent TEXT NOT NULL,
                objective TEXT NOT NULL, result TEXT, recorded_at TEXT
            );
            CREATE TABLE dependency (
                task_id TEXT REFERENCES task(id),
                prerequisite TEXT REFERENCES task(id),
                PRIMARY KEY (task_id, prerequisite)
            );
        """)
        db.execute("INSERT INTO task VALUES ('a','flash','A',NULL,NULL)")
        db.execute("INSERT INTO dependency VALUES ('a','ghost')")
        db.commit()
        db.close()
        self.assertIn("foreign key", self._open_expecting_failure().lower())

        self.db.unlink()
        db = sqlite3.connect(self.db)
        db.executescript("""
            CREATE TABLE task (
                id TEXT PRIMARY KEY NOT NULL, agent TEXT NOT NULL,
                objective TEXT NOT NULL, result TEXT, recorded_at TEXT
            );
            CREATE TABLE dependency (
                task_id TEXT REFERENCES task(id),
                prerequisite TEXT REFERENCES task(id),
                PRIMARY KEY (task_id, prerequisite)
            );
        """)
        db.execute("INSERT INTO task VALUES ('a','flash','A','not json','2026-01-01')")
        db.commit()
        db.close()
        self.assertIn("result", self._open_expecting_failure().lower())


class RefinementRound2StoreTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db = Path(self.directory.name) / "tasks.db"
        self.clock = FixedClock()
        self.store = TaskStore(self.db, clock=self.clock)

    def tearDown(self):
        self.store.close()
        self.directory.cleanup()

    def test_f01_claim_acquires_write_lock_before_eligibility_checks(self):
        # Two connections to the same file-backed DB (or shared DB) racing
        # via SQLite trace callback right before UPDATE task.
        self.store.add_task("a", "flash", "A")
        self.store.add_task("b", "flash", "B")
        store2 = TaskStore(self.db, clock=self.clock)
        store2.db.execute("PRAGMA busy_timeout = 10")
        try:
            # Case 1: global_limit=1, per_runtime_limit=1
            fired = []

            def trace(sql):
                if not fired and "UPDATE task SET active_attempt_id" in sql:
                    fired.append(True)
                    try:
                        store2.claim_attempt(
                            "b", new_token(), runtime="flash",
                            global_limit=1, per_runtime_limit={"flash": 1},
                            lease_until=1010.0, now=1000.0)
                    except (ConflictError, sqlite3.OperationalError):
                        pass

            self.store.db.set_trace_callback(trace)
            try:
                self.store.claim_attempt(
                    "a", new_token(), runtime="flash",
                    global_limit=1, per_runtime_limit={"flash": 1},
                    lease_until=1010.0, now=1000.0)
            except (ConflictError, sqlite3.OperationalError):
                pass
            finally:
                self.store.db.set_trace_callback(None)
            self.assertEqual(self.store.active_counts()["total"], 1)

            # Case 2: capacity 2, same worktree string
            self.store.add_task("c", "codex", "C")
            self.store.add_task("d", "gemini", "D")
            fired2 = []
            tok_c = new_token()
            tok_d = new_token()

            def trace_wt(sql):
                if not fired2 and "UPDATE task SET active_attempt_id" in sql:
                    fired2.append(True)
                    try:
                        store2.claim_attempt(
                            "d", tok_d, runtime="gemini", worktree="C:/wt/shared",
                            global_limit=5, per_runtime_limit={"codex": 5, "gemini": 5},
                            lease_until=1010.0, now=1000.0)
                    except (ConflictError, sqlite3.OperationalError):
                        pass

            self.store.db.set_trace_callback(trace_wt)
            try:
                self.store.claim_attempt(
                    "c", tok_c, runtime="codex", worktree="C:/wt/shared",
                    global_limit=5, per_runtime_limit={"codex": 5, "gemini": 5},
                    lease_until=1010.0, now=1000.0)
            except (ConflictError, sqlite3.OperationalError):
                pass
            finally:
                self.store.db.set_trace_callback(None)
            wt_row = self.store.worktree_state("C:/wt/shared")
            self.assertIsNotNone(wt_row)
            held_by_c = self.store.get_task("c")["active_attempt_id"]
            held_by_d = self.store.get_task("d")["active_attempt_id"]
            self.assertEqual(sum(1 for x in (held_by_c, held_by_d) if x is not None), 1)
            self.assertEqual(wt_row["token"], held_by_c or held_by_d)

            # Case 3: candidate agent changed from flash to kimi before UPDATE
            self.store.add_task("e", "flash", "E")
            fired3 = []

            def trace_reconfig(sql):
                if not fired3 and "UPDATE task SET active_attempt_id" in sql:
                    fired3.append(True)
                    try:
                        store2.configure("e", agent="kimi")
                    except (QueueError, sqlite3.OperationalError):
                        pass

            self.store.db.set_trace_callback(trace_reconfig)
            try:
                self.store.claim_attempt(
                    "e", new_token(), runtime="flash",
                    global_limit=10, per_runtime_limit={"flash": 10},
                    lease_until=1010.0, now=1000.0)
            except (ConflictError, sqlite3.OperationalError):
                pass
            finally:
                self.store.db.set_trace_callback(None)
            # If configure succeeded before claim acquired write lock, claim must fail;
            # if claim acquired write lock first, configure could not mutate it mid-claim.
            task_e = self.store.get_task("e")
            if task_e["agent"] == "kimi":
                self.assertIsNone(task_e["active_attempt_id"])
        finally:
            store2.close()

    def test_f02_reconcile_refuses_held_unexpired_worktree(self):
        self.store.add_task("a", "flash", "A")
        self.store.add_task("b", "flash", "B")
        tok = new_token()
        self.store.claim_attempt(
            "a", tok, runtime="flash", worktree="C:/wt/flash",
            lease_until=1010.0, now=1000.0)
        self.assertFalse(self.store.reconcile_worktree("C:/wt/flash"))
        self.assertEqual(self.store.worktree_state("C:/wt/flash")["state"], "held")
        with self.assertRaises(ConflictError):
            self.store.claim_attempt(
                "b", new_token(), runtime="flash", worktree="C:/wt/flash",
                lease_until=1010.0, now=1001.0)

    def test_f04_nested_contexts_roll_back_atomically_on_trigger_abort(self):
        self.store.add_task("a", "flash", "A")
        self.store.add_task("b", "flash", "B")
        self.store.add_task("c", "flash", "C")
        tok_a = new_token()
        self.store.claim_attempt(
            "a", tok_a, runtime="flash", worktree="C:/wt/a",
            lease_until=1010.0, now=1000.0)
        self.store.record_terminal(tok_a, result=outcome(), now=1001.0)

        self.store.db.execute("""
            CREATE TRIGGER abort_ev BEFORE INSERT ON event
            WHEN NEW.type IN ('acceptance_failed', 'provider_failure', 'lease_expired')
            BEGIN
                SELECT RAISE(ABORT, 'simulated event failure');
            END;
        """)

        # 1) acceptance_failed rollback
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.finalize_acceptance(
                tok_a, result=None, accepted=False, exit_code=1, detail="bad",
                now=1002.0)
        task_a = self.store.get_task("a", related=True)
        self.assertEqual(task_a["state"], "running")
        self.assertEqual(task_a["active_attempt_id"], tok_a)
        self.assertEqual(task_a["attempts"][0]["state"], "accepting")
        self.assertEqual(task_a["blockers"], [])
        self.assertEqual(self.store.worktree_state("C:/wt/a")["state"], "held")

        # 2) provider_failure + cooldown rollback
        tok_b = new_token()
        self.store.claim_attempt(
            "b", tok_b, runtime="flash", worktree="C:/wt/b",
            lease_until=1010.0, now=1000.0)
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.finalize_failure(
                tok_b, failure_class="rate_limit", error="HTTP 429",
                retryable=True, cooldown_until=1060.0, default_max_attempts=1,
                now=1002.0)
        task_b = self.store.get_task("b", related=True)
        self.assertEqual(task_b["state"], "running")
        self.assertEqual(task_b["active_attempt_id"], tok_b)
        self.assertEqual(task_b["blockers"], [])
        self.assertEqual(self.store.runtime_cooldowns(1002.0), {})
        self.assertEqual(self.store.worktree_state("C:/wt/b")["state"], "held")

        # 3) lease_expired rollback
        tok_c = new_token()
        self.store.claim_attempt(
            "c", tok_c, runtime="flash", worktree="C:/wt/c",
            lease_until=1005.0, now=1000.0)
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.expire_stale_leases(1011.0, default_max_attempts=1)
        task_c = self.store.get_task("c", related=True)
        self.assertEqual(task_c["state"], "running")
        self.assertEqual(task_c["active_attempt_id"], tok_c)
        self.assertEqual(task_c["blockers"], [])
        self.assertEqual(self.store.worktree_state("C:/wt/c")["state"], "held")

    def test_f08_token_accept_validates_task_agent_exit_and_evidence(self):
        self.store.add_task("a", "flash", "A")
        self.store.add_task("other", "codex", "Other")
        tok_a = new_token()
        self.store.claim_attempt("a", tok_a, runtime="flash", lease_until=1010.0, now=1000.0)
        self.store.record_terminal(tok_a, result=outcome(returncode=7), now=1001.0)

        # Mismatched task and agent + non-zero provider exit + no acceptance evidence
        self.assertFalse(self.store.accept(
            "other", {"answer": 1}, agent="not-flash", token=tok_a, now=1002.0))
        self.assertEqual(self.store.get_task("a")["state"], "running")
        self.assertEqual(self.store.get_task("other")["state"], "pending")

        # Even matching task/agent must reject provider exit != 0
        self.assertFalse(self.store.accept(
            "a", {"answer": 1}, agent="flash", token=tok_a,
            acceptance={"command": ["ok"], "exit_code": 0}, now=1002.0))
        self.assertIsNone(self.store.get_task("a")["result"])

        # Provider exit 0 without passing acceptance evidence must also fail
        self.store.add_task("ok_task", "flash", "OK", acceptance=["chk"])
        tok_ok = new_token()
        self.store.claim_attempt("ok_task", tok_ok, runtime="flash", lease_until=1010.0, now=1000.0)
        self.store.record_terminal(
            tok_ok, result=outcome(returncode=0, structured={"answer": 1}), now=1001.0)
        self.assertFalse(self.store.accept(
            "ok_task", {"answer": 1}, agent="flash", token=tok_ok, now=1002.0))
        self.assertFalse(self.store.accept(
            "ok_task", {"answer": 1}, agent="flash", token=tok_ok,
            acceptance={"command": ["chk"], "exit_code": 1}, now=1002.0))
        self.assertTrue(self.store.accept(
            "ok_task", {"answer": 1}, agent="flash", token=tok_ok,
            acceptance={"command": ["chk"], "exit_code": 0}, now=1002.0))

    def test_f10_dispatchable_and_recovery_honor_default_max_attempts(self):
        self.store.add_task("four", "flash", "Four")
        for _ in range(3):
            tok = new_token()
            self.store.claim_attempt(
                "four", tok, runtime="flash", default_max_attempts=4,
                lease_until=1010.0, now=1000.0)
            self.store.finalize_failure(
                tok, failure_class="implementation", error="retry",
                default_max_attempts=4, now=1001.0)
        self.assertIn("four", [t["id"] for t in self.store.dispatchable(default_max_attempts=4)])

        self.store.add_task("one", "flash", "One")
        tok1 = new_token()
        self.store.claim_attempt(
            "one", tok1, runtime="flash", default_max_attempts=1,
            lease_until=1005.0, now=1000.0)
        self.assertEqual(self.store.expire_stale_leases(1010.0, default_max_attempts=1), ["one"])
        self.assertEqual(self.store.get_task("one")["state"], "failed")

    def test_f11_migration_recovers_interrupted_legacy_completion(self):
        self.store.close()
        self.db.unlink()
        old = sqlite3.connect(self.db)
        old.executescript("""
            CREATE TABLE task (
                id TEXT PRIMARY KEY NOT NULL,
                agent TEXT NOT NULL,
                objective TEXT NOT NULL,
                result TEXT,
                recorded_at TEXT,
                state TEXT NOT NULL DEFAULT 'pending',
                attempts_count INTEGER NOT NULL DEFAULT 0,
                active_attempt_id TEXT
            );
            CREATE TABLE dependency (
                task_id TEXT REFERENCES task(id),
                prerequisite TEXT REFERENCES task(id),
                PRIMARY KEY (task_id, prerequisite)
            );
            CREATE TABLE attempt (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT NOT NULL REFERENCES task(id),
                token TEXT NOT NULL UNIQUE,
                seq INTEGER NOT NULL,
                state TEXT NOT NULL,
                started_at REAL,
                finished_at REAL,
                lease_expires_at REAL
            );
        """)
        old.execute(
            "INSERT INTO task (id, agent, objective, result, recorded_at, state, attempts_count, active_attempt_id) "
            "VALUES ('stranded', 'flash', 'Interrupted', NULL, NULL, 'running', 1, NULL)"
        )
        old.execute(
            "INSERT INTO attempt (task_id, token, seq, state, started_at, finished_at, lease_expires_at) "
            "VALUES ('stranded', 'legacy-tok', 1, 'succeeded', 100.0, 101.0, 9999999999.0)"
        )
        old.commit()
        old.close()

        self.store = TaskStore(self.db, clock=self.clock)
        recovered = self.store.expire_stale_leases(1000.0)
        self.assertEqual(recovered, ["stranded"])
        self.assertIn("stranded", self.store.ready_ids())
        self.assertEqual(self.store.get_task("stranded")["state"], "pending")


class RefinementRound3StoreTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db = Path(self.directory.name) / "tasks.db"
        self.clock = FixedClock(now=0.0)
        self.store = TaskStore(self.db, clock=self.clock)

    def tearDown(self):
        self.store.close()
        self.directory.cleanup()

    def test_r3_01_reconcile_refuses_worktree_with_renewed_lease(self):
        self.store.add_task("a", "flash", "A")
        self.store.add_task("b", "flash", "B")
        tok_a = new_token()
        self.store.claim_attempt(
            "a", tok_a, runtime="flash", worktree="C:/wt/w",
            lease_until=10.0, now=0.0)
        self.clock.t = 9.0
        self.assertTrue(self.store.renew_lease(tok_a, 20.0, now=9.0))
        self.clock.t = 11.0
        self.assertFalse(self.store.reconcile_worktree("C:/wt/w", now=11.0))
        self.assertEqual(self.store.worktree_state("C:/wt/w")["state"], "held")
        with self.assertRaises(ConflictError):
            self.store.claim_attempt(
                "b", new_token(), runtime="flash", worktree="C:/wt/w",
                lease_until=25.0, now=11.0)

    def test_r3_02_immutable_attempt_runtime_capacity_and_windows_path_aliases(self):
        self.store.add_task("a", "flash", "A")
        self.store.add_task("b", "flash", "B")
        tok_a = new_token()
        self.store.claim_attempt(
            "a", tok_a, runtime="flash", worktree="C:/wt/one",
            global_limit=2, per_runtime_limit={"flash": 1, "codex": 1},
            lease_until=100.0, now=1.0)
        self.store.configure("a", agent="codex")
        counts = self.store.active_counts()
        self.assertEqual(counts.get("flash"), 1)
        self.assertEqual(counts.get("codex", 0), 0)
        with self.assertRaises(ConflictError):
            self.store.claim_attempt(
                "b", new_token(), runtime="flash", worktree="C:/wt/two",
                global_limit=2, per_runtime_limit={"flash": 1, "codex": 1},
                lease_until=100.0, now=2.0)

        # Windows path aliases (forward slash vs backslash, case/trailing slash)
        self.store.add_task("w1", "codex", "W1")
        self.store.add_task("w2", "gemini", "W2")
        wt_forward = str(Path(self.directory.name) / "shared_wt").replace("\\", "/")
        wt_backward = wt_forward.replace("/", "\\") + "\\"
        self.store.claim_attempt(
            "w1", new_token(), runtime="codex", worktree=wt_forward,
            global_limit=5, per_runtime_limit={"codex": 5, "gemini": 5},
            lease_until=100.0, now=3.0)
        with self.assertRaises(ConflictError):
            self.store.claim_attempt(
                "w2", new_token(), runtime="gemini", worktree=wt_backward,
                global_limit=5, per_runtime_limit={"codex": 5, "gemini": 5},
                lease_until=100.0, now=3.0)

    def test_r3_05_prelock_timestamp_cannot_defeat_lease_expiry(self):
        self.store.add_task("a", "flash", "A")
        tok = new_token()
        self.clock.t = 0.0
        self.store.claim_attempt("a", tok, runtime="flash", lease_until=1.0, now=0.0)
        self.clock.t = 0.9

        fired = []

        def trace(sql):
            if not fired and sql.strip().upper().startswith("BEGIN IMMEDIATE"):
                fired.append(True)
                self.clock.t = 1.1

        self.store.db.set_trace_callback(trace)
        try:
            recorded = self.store.record_terminal(tok, result=outcome(returncode=0))
        finally:
            self.store.db.set_trace_callback(None)
        self.assertFalse(recorded)
        self.assertEqual(self.store.attempt_by_token(tok)["state"], "running")

        # Stale explicit timestamp passed to renew_lease must also be rejected
        self.assertFalse(self.store.renew_lease(tok, 10.0, now=0.5))

    def test_r3_08_commit_busy_rolls_back_transaction_cleanly(self):
        class BusyCommitConn:
            def __init__(self, inner):
                self._inner = inner
                self.fail_next_commit = False

            def commit(self):
                if self.fail_next_commit:
                    self.fail_next_commit = False
                    raise sqlite3.OperationalError("database is locked")
                return self._inner.commit()

            def __getattr__(self, name):
                return getattr(self._inner, name)

        mem = TaskStore(":memory:", clock=self.clock)
        try:
            mem.add_task("a", "flash", "A")
            mem.add_task("b", "codex", "B")
            wrapped = BusyCommitConn(mem.db)
            mem.db = wrapped
            wrapped.fail_next_commit = True
            with self.assertRaises(ConflictError):
                mem.claim_attempt("a", new_token(), runtime="flash", lease_until=10.0, now=1.0)
            self.assertFalse(mem.db.in_transaction)
            self.assertIsNone(mem.get_task("a")["active_attempt_id"])
            seq = mem.claim_attempt("b", new_token(), runtime="codex", lease_until=10.0, now=2.0)
            self.assertEqual(seq, 1)
        finally:
            mem.close()

    def test_r3_09_token_accept_binds_result_command_and_strict_exit_code(self):
        self.store.add_task("a", "flash", "A", acceptance=["required-check"])
        tok = new_token()
        self.store.claim_attempt("a", tok, runtime="flash", lease_until=10.0, now=1.0)
        self.store.record_terminal(tok, result=outcome(returncode=0, structured={"actual": 1}), now=2.0)

        # Bool exit_code=False and missing command must be rejected
        self.assertFalse(self.store.accept(
            "a", {"actual": 1}, token=tok, acceptance={"exit_code": False}, now=3.0))
        # Result substitution must be rejected
        self.assertFalse(self.store.accept(
            "a", {"substituted": 1}, token=tok,
            acceptance={"command": ["required-check"], "exit_code": 0}, now=3.0))
        # Wrong command must be rejected
        self.assertFalse(self.store.accept(
            "a", {"actual": 1}, token=tok,
            acceptance={"command": ["other-check"], "exit_code": 0}, now=3.0))
        # Exact matching result, configured command, and integer exit_code=0 succeeds
        self.assertTrue(self.store.accept(
            "a", {"actual": 1}, token=tok,
            acceptance={"command": ["required-check"], "exit_code": 0}, now=3.0))
        self.assertEqual(self.store.get_task("a")["result"], {"actual": 1})


class FailClose1StoreTest(unittest.TestCase):
    """Regressions for ORCH-FAILCLOSE-1 fail-closed store contracts."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db = Path(self.directory.name) / "tasks.db"
        self.clock = FixedClock(now=0.0)
        self.store = TaskStore(self.db, clock=self.clock)
        self.rival = TaskStore(self.db, clock=self.clock)
        self.rival.db.execute("PRAGMA busy_timeout = 10")

    def tearDown(self):
        self.rival.close()
        self.store.close()
        self.directory.cleanup()

    def test_fc01_spawn_runs_inside_write_lock_and_expired_lease_aborts(self):
        """claim+spawn+PID registration must be one transaction with a post-spawn time recheck."""
        self.store.add_task("a", "flash", "A")
        saw_lock = []

        def spawn():
            saw_lock.append(self.store.db.in_transaction)
            with self.assertRaises((sqlite3.OperationalError, ConflictError)):
                self.rival.claim_attempt(
                    "a", new_token(), runtime="flash", lease_until=10.0, now=0.0)
            return types.SimpleNamespace(
                pid=321, _process_identity={"kind": "test", "pid": 321})

        def on_spawned(handle):
            return handle.pid, handle._process_identity

        outcome = self.store.claim_and_launch(
            "a", new_token(), spawn=spawn, on_spawned=on_spawned,
            runtime="flash", lease_until=2.0, now=0.0)
        self.assertEqual(saw_lock, [True])
        self.assertTrue(outcome.ok)
        self.assertIsNotNone(self.store.get_task("a")["active_attempt_id"])
        self.assertEqual(self.store.attempt_by_token(
            self.store.get_task("a")["active_attempt_id"])["pid"], 321)

        # A lease that expires during spawn must roll the claim back but still
        # hand the live handle back so the caller can cancel it safely.
        self.store.add_task("b", "flash", "B")
        token_b = new_token()

        def spawn_expire():
            self.clock.t = 3.0
            return types.SimpleNamespace(pid=322, _process_identity=None)

        outcome_b = self.store.claim_and_launch(
            "b", token_b, spawn=spawn_expire, on_spawned=lambda h: (h.pid, None),
            runtime="flash", lease_until=2.0, now=0.0)
        self.assertFalse(outcome_b.ok)
        self.assertEqual(outcome_b.reason, "lease_expired_during_spawn")
        self.assertEqual(outcome_b.handle.pid, 322)
        self.assertIsNone(self.store.get_task("b")["active_attempt_id"])
        self.assertIsNone(self.store.worktree_state(str(Path(self.directory.name) / "wt")))

    def test_fc08_first_acceptance_binding_wins_over_terminal_and_reconfigure(self):
        """The command selected for an attempt cannot be replaced later."""
        self.store.add_task("a", "flash", "A", acceptance=["check-a"])
        tok = new_token()
        self.store.claim_attempt(
            "a", tok, runtime="flash", acceptance_command=["check-a"],
            lease_until=10.0, now=1.0)
        self.assertTrue(self.store.record_terminal(
            tok, result=outcome(returncode=0, structured={"v": 1}),
            acceptance_command=["check-b"], now=2.0))
        self.assertEqual(self.store.attempt_by_token(tok)["acceptance_command"],
                         ["check-a"])
        self.assertFalse(self.store.accept(
            "a", {"v": 1}, token=tok,
            acceptance={"command": ["check-b"], "exit_code": 0}, now=3.0))
        self.store.configure("a", acceptance=["check-b"])
        self.assertFalse(self.store.accept(
            "a", {"v": 1}, token=tok,
            acceptance={"command": ["check-b"], "exit_code": 0}, now=3.0))
        self.assertTrue(self.store.accept(
            "a", {"v": 1}, token=tok,
            acceptance={"command": ["check-a"], "exit_code": 0}, now=3.0))


class RefinementRound4StoreTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db = Path(self.directory.name) / "tasks.db"
        self.clock = FixedClock(now=0.0)
        self.store = TaskStore(self.db, clock=self.clock)

    def tearDown(self):
        self.store.close()
        self.directory.cleanup()

    def test_r4_01_refuses_already_expired_claim_inside_transaction(self):
        self.store.add_task("a", "flash", "A")
        wt = str(Path(self.directory.name) / "wt")
        fired = []

        def trace(sql):
            if not fired and sql.strip().upper().startswith("BEGIN IMMEDIATE"):
                fired.append(True)
                self.clock.t = 2.0

        self.store.db.set_trace_callback(trace)
        try:
            with self.assertRaises(ConflictError):
                self.store.claim_attempt(
                    "a", new_token(), runtime="flash", worktree=wt,
                    lease_until=1.0, now=0.0)
        finally:
            self.store.db.set_trace_callback(None)

        task = self.store.get_task("a", related=True)
        self.assertEqual(task["state"], "pending")
        self.assertIsNone(task["active_attempt_id"])
        self.assertEqual(task["attempts"], [])
        self.assertIsNone(self.store.worktree_state(wt))

    def test_r4_02_migration_preserves_live_holders_across_windows_path_aliases(self):
        legacy_db = Path(self.directory.name) / "legacy_aliases.db"
        wt_dir = Path(self.directory.name) / "shared_wt"
        wt_dir.mkdir()
        wt_back = str(wt_dir).replace("/", "\\")
        wt_fwd = str(wt_dir).replace("\\", "/")

        conn = sqlite3.connect(legacy_db)
        conn.executescript("""
            CREATE TABLE task (
                id TEXT PRIMARY KEY NOT NULL,
                agent TEXT NOT NULL,
                objective TEXT NOT NULL,
                result TEXT,
                recorded_at TEXT,
                state TEXT NOT NULL DEFAULT 'pending',
                attempts_count INTEGER NOT NULL DEFAULT 0,
                active_attempt_id TEXT
            );
            CREATE TABLE dependency (
                task_id TEXT REFERENCES task(id),
                prerequisite TEXT REFERENCES task(id),
                PRIMARY KEY (task_id, prerequisite)
            );
            CREATE TABLE attempt (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT NOT NULL REFERENCES task(id),
                token TEXT NOT NULL UNIQUE,
                seq INTEGER NOT NULL,
                state TEXT NOT NULL,
                runtime TEXT,
                worktree TEXT,
                started_at REAL,
                lease_expires_at REAL
            );
            CREATE TABLE worktree_state (
                worktree TEXT PRIMARY KEY,
                token TEXT,
                state TEXT NOT NULL,
                expires_at REAL,
                updated_at TEXT
            );
        """)
        tok_a = new_token()
        tok_b = new_token()
        conn.execute(
            "INSERT INTO task (id, agent, objective, state, attempts_count, active_attempt_id) "
            "VALUES ('a', 'flash', 'A', 'running', 1, ?)", (tok_a,))
        conn.execute(
            "INSERT INTO task (id, agent, objective, state, attempts_count, active_attempt_id) "
            "VALUES ('b', 'codex', 'B', 'running', 1, ?)", (tok_b,))
        conn.execute(
            "INSERT INTO task (id, agent, objective, state) "
            "VALUES ('c', 'gemini', 'C', 'pending')")
        conn.execute(
            "INSERT INTO attempt (task_id, token, seq, state, runtime, worktree, started_at, lease_expires_at) "
            "VALUES ('a', ?, 1, 'running', 'flash', ?, 0.0, 100.0)", (tok_a, wt_back))
        conn.execute(
            "INSERT INTO attempt (task_id, token, seq, state, runtime, worktree, started_at, lease_expires_at) "
            "VALUES ('b', ?, 1, 'running', 'codex', ?, 0.0, 100.0)", (tok_b, wt_fwd))
        conn.execute(
            "INSERT INTO worktree_state (worktree, token, state, expires_at, updated_at) "
            "VALUES (?, ?, 'held', 100.0, '2026-01-01T00:00:00+00:00')", (wt_back, tok_a))
        conn.execute(
            "INSERT INTO worktree_state (worktree, token, state, expires_at, updated_at) "
            "VALUES (?, ?, 'held', 100.0, '2026-01-01T00:00:00+00:00')", (wt_fwd, tok_b))
        conn.commit()
        conn.close()

        migrated = TaskStore(legacy_db, clock=self.clock)
        try:
            self.clock.t = 10.0
            self.assertEqual(migrated.attempt_by_token(tok_a)["state"], "running")
            self.assertEqual(migrated.attempt_by_token(tok_b)["state"], "running")

            # Finalizing A while B still holds a valid running lease must NOT free the worktree.
            self.assertEqual(
                migrated.finalize_failure(
                    tok_a, failure_class="implementation", error="done-a", now=10.0),
                "pending",
            )
            self.assertFalse(migrated.reconcile_worktree(wt_back, now=10.0))
            with self.assertRaises(ConflictError):
                migrated.claim_attempt(
                    "c", new_token(), runtime="gemini", worktree=wt_fwd,
                    lease_until=50.0, now=10.0)

            # Once B also completes, reconciliation can free the worktree and C can claim.
            self.assertEqual(
                migrated.finalize_failure(
                    tok_b, failure_class="implementation", error="done-b", now=11.0),
                "pending",
            )
            self.assertTrue(migrated.reconcile_worktree(wt_fwd, now=11.0))
            self.assertEqual(
                migrated.claim_attempt(
                    "c", new_token(), runtime="gemini", worktree=wt_back,
                    lease_until=50.0, now=12.0),
                1,
            )
        finally:
            migrated.close()

    def test_r4_08_strict_json_equality_boolean_exit_codes_and_unbound_command(self):
        # 1) Type-strict JSON equality: {"n": 1} != {"n": True}
        self.store.add_task("strict", "flash", "Strict", acceptance=["chk"])
        tok = new_token()
        self.store.claim_attempt("strict", tok, runtime="flash", lease_until=10.0, now=0.0)
        self.store.record_terminal(tok, result=outcome(returncode=0, structured={"n": 1}), now=1.0)
        self.assertFalse(self.store.accept(
            "strict", {"n": True}, token=tok,
            acceptance={"command": ["chk"], "exit_code": 0}, now=2.0))
        self.assertIsNone(self.store.get_task("strict")["result"])
        self.assertTrue(self.store.accept(
            "strict", {"n": 1}, token=tok,
            acceptance={"command": ["chk"], "exit_code": 0}, now=2.0))

        # 2) Boolean provider returncode=False must not be stored as integer 0 or accepted
        self.store.add_task("boolexit", "flash", "BoolExit", acceptance=["chk"])
        tok_b = new_token()
        self.store.claim_attempt("boolexit", tok_b, runtime="flash", lease_until=10.0, now=0.0)
        self.store.record_terminal(
            tok_b, result=outcome(returncode=False, structured={"ok": True}), now=1.0)
        att_b = self.store.attempt_by_token(tok_b)
        self.assertIsNot(att_b["exit_code"], 0)
        self.assertFalse(self.store.accept(
            "boolexit", {"ok": True}, token=tok_b,
            acceptance={"command": ["chk"], "exit_code": 0}, now=2.0))

        # 3) Unbound command without task-level or attempt-level command must be rejected
        self.store.add_task("unbound", "flash", "Unbound")
        tok_u = new_token()
        self.store.claim_attempt("unbound", tok_u, runtime="flash", lease_until=10.0, now=0.0)
        self.store.record_terminal(
            tok_u, result=outcome(returncode=0, structured={"ok": True}), now=1.0)
        self.assertFalse(self.store.accept(
            "unbound", {"ok": True}, token=tok_u,
            acceptance={"command": ["arbitrary"], "exit_code": 0}, now=2.0))
        self.assertIsNone(self.store.get_task("unbound")["result"])


class OrchAcceptLatestStoreTest(unittest.TestCase):
    """LATEST-01: SQLite URI spellings must share the real database lock root."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db = Path(self.directory.name) / "tasks.db"
        self.clock = FixedClock(now=0.0)
        self.store = TaskStore(self.db, clock=self.clock)

    def tearDown(self):
        self.store.close()
        self.directory.cleanup()

    def test_latest_01_tab_uri_key_shares_disk_lock_namespace(self):
        # urlparse strips the literal tab, so parse_qs sees a trailing
        # mode=memory even though SQLite opens the same disk file with mode=rw.
        uri = self.db.as_uri() + "?mode=rw&mo\tde=memory"
        rival = TaskStore(uri, clock=self.clock)
        try:
            owner_file = self.store.db.execute(
                "PRAGMA database_list").fetchone()[2]
            rival_file = rival.db.execute(
                "PRAGMA database_list").fetchone()[2]
            self.assertEqual(os.path.normcase(owner_file),
                             os.path.normcase(rival_file))
            self.assertEqual(self.store._lock_root, rival._lock_root)

            wt = str(Path(self.directory.name) / "wt")
            self.store._acquire_worktree_lock(wt, "owner")
            try:
                with self.assertRaises(ConflictError):
                    rival._acquire_worktree_lock(wt, "rival")
            finally:
                self.store.release_launch_lock(wt, "owner")
        finally:
            rival.close()
