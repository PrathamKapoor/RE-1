import json
import os
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from dispatcher import (
    Config, Dispatcher, InFlight, ProcessResult, SubprocessRunner,
    build_command, classify_failure, extract_json, parse_provider_result,
    resolve_executable_argv,
)
from queue_cli import ConflictError, SystemClock, TaskStore, new_token


class FixedClock:
    def __init__(self, now=1000.0):
        self.t = now

    def now(self):
        return self.t

    def monotonic(self):
        return self.t

    def advance(self, seconds):
        self.t += seconds


class FakeHandle:
    def __init__(self, key, result, argv, cwd, stdin, ready):
        self.key = key
        self.result = result
        self.argv = argv
        self.cwd = cwd
        self.stdin = stdin
        self.ready = ready
        self.done = False


class FakeRunner:
    """Deterministic stand-in for process execution; never starts a provider."""

    def __init__(self):
        self.script = {}
        self.accept_script = {}
        self.defer_keys = set()
        self.started = []
        self.checks = []
        self.cancelled = []
        self.active = 0
        self.max_active = 0
        self.polls = 0

    def _key(self, argv, stdin):
        blob = " ".join(argv) + "\n" + (stdin or "")
        for key in self.script:
            if key in blob:
                return key
        return None

    def start(self, argv, cwd=None, input=None, timeout=None):
        key = self._key(argv, input)
        value = self.script.get(key, ProcessResult(0, stdout='{"ok":true}'))
        if isinstance(value, list):
            value = value.pop(0) if len(value) > 1 else value[0]
        handle = FakeHandle(key, value, argv, cwd, input, key not in self.defer_keys)
        self.started.append(handle)
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        return handle

    def poll(self, handle):
        self.polls += 1
        if not handle.ready or handle.done:
            return None
        handle.done = True
        if getattr(handle, "track_active", True):
            self.active -= 1
        return handle.result

    def release(self, key):
        self.defer_keys.discard(key)
        for handle in self.started:
            if handle.key == key:
                handle.ready = True

    def start_check(self, argv, cwd=None, timeout=None):
        self.checks.append((argv, cwd))
        command = " ".join(argv)
        result = ProcessResult(0, stdout="accepted")
        for key, candidate in self.accept_script.items():
            if key in command:
                result = candidate(argv, cwd, timeout) if callable(candidate) else candidate
                break
        handle = FakeHandle("acceptance", result, argv, cwd, None, True)
        handle.track_active = False
        return handle

    def check(self, argv, cwd=None, timeout=None):
        self.checks.append((argv, cwd))
        command = " ".join(argv)
        for key, result in self.accept_script.items():
            if key in command:
                return result(argv, cwd, timeout) if callable(result) else result
        return ProcessResult(0, stdout="accepted")

    def cancel(self, handle, token=None):
        self.cancelled.append((handle, token))
        if not handle.done:
            handle.done = True
            self.active -= 1


def ok_result(value=None, session=None):
    value = {"ok": True} if value is None else value
    return ProcessResult(
        returncode=0, stdout=json.dumps(value), structured=value,
        duration=0.25, resource={"rss_kb": 128}, session_reference=session,
    )


def failure_result(returncode=1, stdout="", stderr="", structured=None):
    return ProcessResult(returncode=returncode, stdout=stdout, stderr=stderr,
                         structured=structured, duration=0.1)


class CommandTest(unittest.TestCase):
    def test_exact_provider_argv_and_stdin(self):
        wt = "C:/wt/codex"
        argv, stdin = build_command("codex", worktree=wt, prompt="PROMPT")
        self.assertEqual(argv, [
            "codex", "exec", "-C", wt, "--sandbox", "workspace-write",
            "-m", "gpt-6.2-sol", "-c", 'model_reasoning_effort="medium"',
            "--json", "-o", "LAST_MESSAGE", "-",
        ])
        self.assertEqual(stdin, "PROMPT")

        wt = "C:/wt/gemini"
        argv, stdin = build_command("gemini", worktree=wt, prompt="PROMPT")
        self.assertEqual(argv, [
            "agy", "--sandbox", "--mode", "accept-edits",
            "--model", "gemini-4-hydrogen-high", "--effort", "high",
            "--output-format", "json", "--print-timeout", "0",
            "--print=PROMPT",
        ])
        self.assertIsNone(stdin)

        wt = "C:/wt/nemotron"
        argv, stdin = build_command("nemotron", worktree=wt, prompt="PROMPT")
        self.assertEqual(argv, [
            "opencode", "run", "--standalone", "--auto", "--format", "json",
            "--model", "openrouter/nvidia/nemotron-3.5-super-vl:free", "PROMPT",
        ])
        self.assertIsNone(stdin)

        wt = "C:/wt/flash"
        argv, stdin = build_command("flash", worktree=wt, prompt="PROMPT")
        self.assertEqual(argv, [
            "opencode", "run", "--standalone", "--auto", "--format", "json",
            "--model", "opencode/hy4-flash-free", "PROMPT",
        ])
        self.assertIsNone(stdin)


class RefinementAdaptersTest(unittest.TestCase):
    GEMINI_PROMPTS = (
        "simple",
        'say "hello" --sandbox',
        "line one\nline two\n  indented",
        "--print=danger --mode reject",
    )

    def test_gemini_default_argv_uses_single_print_equal_argument(self):
        for prompt in self.GEMINI_PROMPTS:
            with self.subTest(prompt=prompt):
                argv, stdin = build_command("gemini", worktree="C:/wt/gemini",
                                            prompt=prompt)
                self.assertEqual(argv, [
                    "agy", "--sandbox", "--mode", "accept-edits", "--model",
                    "gemini-4-hydrogen-high", "--effort", "high",
                    "--output-format", "json", "--print-timeout", "0",
                    "--print=" + prompt,
                ])
                self.assertEqual(argv[-1], "--print=" + prompt)
                self.assertNotIn("--print", argv[:-1])
                self.assertIsNone(stdin)

    def test_gemini_opt_in_is_explicit_and_gemini_only(self):
        opt_in = Config(gemini_skip_permissions=True)
        prompt = 'read "file"\n--sandbox'
        argv, stdin = build_command("gemini", worktree="C:/wt/gemini",
                                    prompt=prompt, config=opt_in)
        self.assertEqual(argv, [
            "agy", "--sandbox", "--dangerously-skip-permissions", "--mode",
            "accept-edits", "--model", "gemini-4-hydrogen-high", "--effort",
            "high", "--output-format", "json", "--print-timeout", "0",
            "--print=" + prompt,
        ])
        self.assertIsNone(stdin)
        for runtime, expected in (
            ("codex", ["codex", "exec"]),
            ("nemotron", ["opencode", "run"]),
            ("flash", ["opencode", "run"]),
        ):
            default, _ = build_command(runtime, worktree="C:/wt/" + runtime,
                                       prompt=prompt)
            changed, _ = build_command(runtime, worktree="C:/wt/" + runtime,
                                       prompt=prompt, config=opt_in)
            self.assertEqual(default, changed)
            self.assertEqual(changed[:2], expected)

    def test_narrow_failure_classification(self):
        self.assertEqual(
            classify_failure(returncode=1, stderr="AssertionError: camera scope "
                             "calculation is incorrect"),
            "implementation",
        )
        self.assertEqual(classify_failure(stderr="policy check finished"),
                         "implementation")
        self.assertEqual(classify_failure(
            stderr="429 rate limit exceeded"), "rate_limit")
        self.assertEqual(classify_failure(
            structured={"error": {"code": "rate_limit_exceeded"}}),
            "rate_limit")
        self.assertEqual(classify_failure(
            structured={"error": "policy refusal: explicitly out of scope for this agent"}),
            "scope_refusal")
        self.assertEqual(classify_failure(stderr="provider temporarily unavailable"),
                         "temporary_outage")
        self.assertEqual(classify_failure(returncode=127), "infrastructure")

    def test_config_validates_bounded_capture_and_timeouts(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            path.write_text(json.dumps({"log_limit": 0}), encoding="utf-8")
            with self.assertRaises(Exception):
                Config.load(path)
            path.write_text(json.dumps({"log_limit": 128,
                                        "gemini_skip_permissions": True}),
                            encoding="utf-8")
            loaded = Config.load(path)
            self.assertEqual(loaded.log_limit, 128)
            self.assertTrue(loaded.gemini_skip_permissions)


class DispatcherTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        self.db = root / "tasks.db"
        self.clock = FixedClock()
        self.store = TaskStore(self.db, clock=self.clock)
        self.worktrees = {name: str(root / "wt" / name)
                          for name in ("codex", "gemini", "nemotron", "flash")}
        for path in self.worktrees.values():
            Path(path).mkdir(parents=True)
        self.config = Config(
            worktrees=self.worktrees, global_concurrency=2,
            per_runtime_concurrency={"codex": 1, "gemini": 1,
                                     "nemotron": 1, "flash": 1},
            lease_seconds=10.0, cycle_limit=5, max_cycles=5,
            cooldown_seconds={"rate_limit": 5.0, "implementation": 2.0,
                              "temporary_outage": 2.0, "infrastructure": 2.0},
            log_limit=1024,
        )
        self.runner = FakeRunner()
        self.dispatcher = Dispatcher(self.store, self.config, self.runner, self.clock)
        self.dispatcher.sleep = lambda _: None

    def tearDown(self):
        self.store.close()
        self.directory.cleanup()

    def add(self, task_id, agent="flash", after=(), acceptance=None, prompt=None):
        prompt = prompt or f"PROMPT {task_id}"
        acceptance = ["accept", task_id] if acceptance is None else acceptance
        self.store.add_task(task_id, agent, f"Objective {task_id}", after=after,
                            prompt=prompt, acceptance=acceptance)

    def test_successful_dispatch_acceptance_and_ingestion(self):
        self.add("build", agent="codex")
        self.runner.script["PROMPT build"] = ok_result(
            {"artifact": "build.zip"}, session="session-9")
        self.runner.accept_script["accept build"] = ProcessResult(0, stdout="ok")

        report = self.dispatcher.run_once()
        self.assertEqual(report["started"], 1)
        self.assertEqual(report["completed"], 1)
        task = self.store.get_task("build", related=True)
        self.assertEqual(task["state"], "accepted")
        self.assertEqual(task["result"], {"artifact": "build.zip"})
        self.assertEqual(task["session_reference"], "session-9")
        self.assertTrue(task["build_location"].endswith("build"))
        self.assertIsNone(task["active_attempt_id"])
        attempt = task["attempts"][0]
        self.assertEqual(attempt["state"], "accepted")
        self.assertEqual(attempt["exit_code"], 0)
        self.assertEqual(attempt["acceptance_exit_code"], 0)
        self.assertEqual(attempt["duration"], 0.25)
        self.assertEqual(attempt["resource"], {"rss_kb": 128})
        self.assertEqual(attempt["result"], {"artifact": "build.zip"})
        self.assertEqual(attempt["stdout"], '{"artifact": "build.zip"}')
        self.assertEqual(attempt["worktree"], self.worktrees["codex"])
        self.assertEqual(attempt["command"][:2], ["codex", "exec"])
        self.assertEqual(self.runner.started[0].stdin, "PROMPT build")
        self.assertEqual(task["records"][0]["kind"], "test")
        self.assertEqual(task["records"][0]["payload"]["exit_code"], 0)
        self.assertIn("accepted", [event["type"] for event in self.store.events("build")])

    def test_dependency_blocking(self):
        self.add("produce", agent="gemini")
        self.add("review", agent="nemotron", after=("produce",))
        self.runner.script["PROMPT produce"] = ok_result({"answer": 42})
        self.runner.script["PROMPT review"] = ok_result({"verdict": "pass"})

        first = self.dispatcher.tick()
        self.assertEqual(first["started"], 1)
        self.assertEqual(self.store.get_task("review")["state"], "pending")
        self.assertEqual([h.key for h in self.runner.started], ["PROMPT produce"])

        second = self.dispatcher.tick()
        self.assertEqual(second["started"], 1)
        self.assertEqual(self.store.get_task("review")["result"], {"verdict": "pass"})
        self.assertEqual([h.key for h in self.runner.started],
                         ["PROMPT produce", "PROMPT review"])

    def test_acceptance_failure_is_separate_from_provider_failure(self):
        self.add("build")
        self.runner.script["PROMPT build"] = ok_result({"answer": 1})
        self.runner.accept_script["accept build"] = ProcessResult(
            1, stdout="", stderr="acceptance mismatch")

        self.dispatcher.run_once()
        task = self.store.get_task("build", related=True)
        self.assertEqual(task["state"], "acceptance_failed")
        self.assertIsNone(task["result"])
        attempt = task["attempts"][0]
        self.assertEqual(attempt["state"], "acceptance_failed")
        self.assertEqual(attempt["exit_code"], 0)
        self.assertEqual(attempt["acceptance_exit_code"], 1)
        self.assertIsNone(attempt["failure_class"])
        self.assertEqual(task["blockers"][0]["kind"], "acceptance")
        self.assertEqual(task["records"][0]["payload"]["exit_code"], 1)

    def test_retryable_failure_and_cooldown(self):
        self.add("build")
        self.runner.script["PROMPT build"] = [
            failure_result(stdout='{"error":"rate limit"}', stderr="HTTP 429"),
            ok_result({"answer": 7}),
        ]
        first = self.dispatcher.run_once()
        self.assertEqual(first["completed"], 1)
        task = self.store.get_task("build", related=True)
        self.assertEqual(task["state"], "pending")
        self.assertEqual(task["attempts_count"], 1)
        self.assertEqual(task["attempts"][0]["failure_class"], "rate_limit")
        self.assertEqual(self.store.runtime_cooldowns(self.clock.now()),
                         {"flash": 1005.0})

        self.clock.advance(1)
        self.assertEqual(self.dispatcher.tick()["started"], 0)

        self.clock.advance(4)
        self.assertEqual(self.dispatcher.tick()["started"], 1)
        task = self.store.get_task("build", related=True)
        self.assertEqual(task["state"], "accepted")
        self.assertEqual(task["result"], {"answer": 7})
        self.assertEqual(task["attempts_count"], 2)
        self.assertEqual(self.store.runtime_cooldowns(self.clock.now()), {})

    def test_scope_refusal_is_persisted_and_never_reassigned(self):
        self.add("risky")
        self.runner.script["PROMPT risky"] = failure_result(
            stderr="out of scope: proprietary game files cannot be modified")
        self.dispatcher.run_once()
        task = self.store.get_task("risky", related=True)
        self.assertEqual(task["state"], "refused")
        self.assertEqual(task["attempts"][0]["failure_class"], "scope_refusal")
        self.assertEqual(task["blockers"][0]["kind"], "scope_policy")

        self.clock.advance(100)
        for _ in range(3):
            self.assertEqual(self.dispatcher.run_cycles(1)[0]["started"], 0)
        self.assertEqual(self.store.get_task("risky")["attempts_count"], 1)

    def test_duplicate_completion_cannot_overwrite_accepted_result(self):
        self.add("build")
        self.runner.script["PROMPT build"] = ok_result({"answer": 1})
        self.dispatcher.run_once()
        task = self.store.get_task("build")
        attempts = self.store.attempts("build")
        token = attempts[0]["token"] if attempts else None
        self.assertIsNotNone(token)

        late = InFlight(token, "build", "flash", self.worktrees["flash"], None)
        self.dispatcher._ingest(late, ok_result({"answer": 999}), self.clock.now())
        self.assertEqual(self.store.get_task("build")["result"], {"answer": 1})
        self.assertFalse(self.store.accept("build", {"answer": 999}))

    def test_stale_lease_recovery_after_restart_without_duplicate_dispatch(self):
        self.add("build")
        self.runner.script["PROMPT build"] = ok_result({"answer": 1})
        self.runner.defer_keys.add("PROMPT build")
        self.dispatcher.tick()
        stale_token = self.store.get_task("build")["active_attempt_id"]
        self.assertIsNotNone(stale_token)

        self.clock.advance(20)
        runner2 = FakeRunner()
        runner2.script["PROMPT build"] = ok_result({"answer": 2})
        restarted = Dispatcher(self.store, self.config, runner2, self.clock)
        # Termination of the old process cannot be confirmed by the fake
        # process, so the supervisor reconciles the worktree explicitly.
        self.store.reconcile_worktree(self.worktrees["flash"])
        report = restarted.tick()
        self.assertEqual(report["recovered"], 1)
        self.assertEqual(report["started"], 1)
        task = self.store.get_task("build", related=True)
        self.assertEqual([a["state"] for a in task["attempts"]], ["stale", "accepted"])
        self.assertEqual(task["attempts_count"], 2)
        self.assertEqual(task["result"], {"answer": 2})

        restarted._ingest(
            InFlight(stale_token, "build", "flash", self.worktrees["flash"], None),
            ok_result({"answer": 999}), self.clock.now())
        self.assertEqual(self.store.get_task("build")["result"], {"answer": 2})

    def test_concurrent_independent_tasks_respect_limits(self):
        self.add("a", agent="codex")
        self.add("b", agent="gemini")
        self.add("c", agent="flash")
        for key in ("PROMPT a", "PROMPT b", "PROMPT c"):
            self.runner.script[key] = ok_result({key: True})
            self.runner.defer_keys.add(key)

        first = self.dispatcher.tick()
        self.assertEqual(first["started"], 2)
        self.assertEqual(first["completed"], 0)
        self.assertEqual(self.runner.max_active, 2)
        self.assertEqual(self.store.active_counts()["total"], 2)
        self.assertEqual([h.key for h in self.runner.started],
                         ["PROMPT a", "PROMPT b"])

        self.runner.release("PROMPT a")
        second = self.dispatcher.tick()
        self.assertEqual(second["completed"], 1)
        self.assertEqual(second["started"], 1)
        self.assertEqual([h.key for h in self.runner.started],
                         ["PROMPT a", "PROMPT b", "PROMPT c"])

    def test_graceful_stop_and_bounded_cycles(self):
        self.add("a", agent="flash")
        self.add("b", agent="codex")
        self.add("c", agent="nemotron")
        for key in ("PROMPT a", "PROMPT b", "PROMPT c"):
            self.runner.script[key] = ok_result({key: True})
            self.runner.defer_keys.add(key)
        self.config.cycle_limit = 1
        self.config.max_cycles = 2
        self.config.global_concurrency = 3
        self.config.shutdown_timeout = 0.02

        reports = self.dispatcher.run_cycles(100)
        self.assertEqual(len(reports), 2)
        self.assertEqual([report["started"] for report in reports], [1, 1])
        # Fail-closed drain cancels owned jobs but leaves attempts/leases for
        # next-start recovery instead of writing terminal failures.
        self.assertEqual(self.store.active_counts()["total"], 2)
        self.assertEqual(reports[-1]["finalized"]["terminated"], 2)
        self.assertTrue(all(
            attempt["state"] == "running"
            for task in self.store.list_tasks() for attempt in task["attempts"]))
        self.clock.advance(20)
        restarted = Dispatcher(self.store, self.config, FakeRunner(), self.clock)
        self.assertEqual(restarted.tick()["recovered"], 2)

        stopped = Dispatcher(self.store, self.config, FakeRunner(), self.clock)
        stopped.stop()
        self.assertTrue(stopped.stopped)
        self.assertEqual(stopped.run_once()["started"], 0)
        self.assertEqual(stopped.run_cycles(5), [])

    def test_cli_recover_reports_stale_lease_and_corrupt_db_fails(self):
        self.add("build")
        token = new_token()
        self.store.begin_attempt("build", token, runtime="flash", lease_until=1010.0)
        script = Path(__file__).resolve().parents[1] / "dispatcher.py"
        result = subprocess.run(
            [sys.executable, str(script), str(self.db), "recover"],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["recovered"], 1)
        self.assertEqual(report["tasks"], ["build"])

        self.store.close()
        self.db.write_bytes(b"corrupt database")
        result = subprocess.run(
            [sys.executable, str(script), str(self.db), "run", "--once"],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("restore", result.stderr)


    def test_manual_record_cannot_race_failing_acceptance_check(self):
        self.add("build")
        self.runner.script["PROMPT build"] = ok_result({"answer": 1})
        manual_results = []

        def check(argv, cwd, timeout):
            manual_results.append(self.store.accept("build", {"answer": 999}))
            return ProcessResult(1, stderr="acceptance mismatch")

        self.runner.accept_script["accept build"] = check
        self.dispatcher.run_once()
        task = self.store.get_task("build", related=True)
        self.assertEqual(manual_results, [False])
        self.assertEqual(task["state"], "acceptance_failed")
        self.assertIsNone(task["result"])
        self.assertEqual(task["attempts"][0]["state"], "acceptance_failed")

    def test_unsupported_assignment_is_skipped_for_supervised_workflow(self):
        self.store.add_task("asset", "kimi", "Supervised asset work")
        report = self.dispatcher.run_once()
        self.assertEqual(report["skipped_unsupported"], 1)
        self.assertEqual(report["started"], 0)
        task = self.store.get_task("asset", related=True)
        self.assertEqual(task["state"], "pending")
        self.assertIn("asset", self.store.ready_ids())
        self.assertEqual(task["blockers"][0]["kind"], "unsupported_assignment")

    def test_configured_default_attempt_limit_controls_retries(self):
        self.config.max_attempts = 2
        self.store.add_task("work", "flash", "Work", prompt="PROMPT work",
                            acceptance=["accept", "work"])
        self.runner.script["PROMPT work"] = failure_result(
            stderr="ordinary implementation failure")
        for _ in range(3):
            self.dispatcher.tick()
            self.clock.advance(3)
        self.dispatcher.finalize()
        task = self.store.get_task("work", related=True)
        self.assertEqual(task["attempts_count"], 2)
        self.assertEqual(task["state"], "failed")

    def test_run_once_drains_owned_child_before_returning(self):
        self.store.add_task(
            "local", "flash", "Local child", prompt="PROMPT local",
            acceptance=[sys.executable, "-c", "raise SystemExit(0)"])
        child = [sys.executable, "-c",
                 "import json,time; time.sleep(0.2); "
                 "print(json.dumps({'answer': 1}))"]
        real = Dispatcher(self.store, self.config,
                          SubprocessRunner(clock=SystemClock(), log_limit=4096),
                          SystemClock())
        real.config.worktrees = self.worktrees
        real.runner.script = None
        original_start = real.runner.start

        def start(argv, cwd=None, input=None, timeout=None):
            return original_start(child, cwd=cwd, input=input, timeout=timeout)

        real.runner.start = start
        report = real.run_once()
        self.assertEqual(report["completed"], 1)
        task = self.store.get_task("local", related=True)
        self.assertEqual(task["state"], "accepted")
        self.assertEqual(task["result"], {"answer": 1})


class RefinementProcessTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.runner = SubprocessRunner(clock=SystemClock(), log_limit=128)

    def tearDown(self):
        self.directory.cleanup()

    def _wait(self, handle, seconds=2.0):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            result = self.runner.poll(handle)
            if result is not None:
                return result
            time.sleep(0.01)
        self.fail("process did not finish within the bounded wait")

    def test_stdin_is_sent_and_output_drained_immediately(self):
        child = [sys.executable, "-c",
                 "import json,sys; data=sys.stdin.read(); "
                 "print(json.dumps({'prompt': data.strip()}))"]
        handle = self.runner.start(child, cwd=self.directory.name,
                                   input="PROMPT text", timeout=2.0)
        result = self._wait(handle)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout), {"prompt": "PROMPT text"})

    def test_large_output_is_bounded_but_not_stalled(self):
        child = [sys.executable, "-c",
                 "import sys; sys.stdout.write('x' * 1048576); sys.stdout.flush()"]
        handle = self.runner.start(child, cwd=self.directory.name, timeout=2.0)
        result = self._wait(handle)
        self.assertEqual(result.returncode, 0)
        self.assertLessEqual(len(result.stdout), 128 + 64)
        self.assertIn("truncated", result.stdout)

    def test_acceptance_capture_uses_same_bound(self):
        check = self.runner.check(
            [sys.executable, "-c",
             "import sys; sys.stderr.write('e' * 1048576); raise SystemExit(1)"],
            cwd=self.directory.name, timeout=2.0)
        self.assertEqual(check.returncode, 1)
        self.assertLessEqual(len(check.stderr), 128 + 64)
        self.assertIn("truncated", check.stderr)

    def test_cancel_accepts_token_and_reaps_process_tree(self):
        child = [sys.executable, "-c",
                 "import subprocess,sys,time; subprocess.Popen([sys.executable,'-c',"
                 "\"import time; time.sleep(5)\"]); time.sleep(5)"]
        handle = self.runner.start(child, cwd=self.directory.name, timeout=5.0)
        self.runner.cancel(handle, token="attempt-token")
        result = self._wait(handle)
        self.assertIsNotNone(result.returncode)


class RefinementParsingTest(unittest.TestCase):
    def test_codex_event_stream_selects_terminal_answer(self):
        stream = "\n".join([
            json.dumps({"type": "thread.started", "thread_id": "thread-1"}),
            json.dumps({"type": "item.started", "item": {"type": "command_execution"}}),
            json.dumps({"type": "item.completed",
                        "item": {"type": "agent_message",
                                 "text": '{"answer": 42}'}}),
        ])
        parsed = parse_provider_result("codex", stream)
        self.assertEqual(parsed.structured, {"answer": 42})
        self.assertEqual(parsed.session_reference, "thread-1")

    def test_opencode_stream_uses_session_id_and_result(self):
        stream = "\n".join([
            json.dumps({"type": "step_start", "sessionID": "ses-7"}),
            json.dumps({"type": "result", "result": '{"answer": 7}'}),
        ])
        parsed = parse_provider_result("flash", stream)
        self.assertEqual(parsed.structured, {"answer": 7})
        self.assertEqual(parsed.session_reference, "ses-7")

    def test_stream_without_final_answer_is_not_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "tasks.db"
            clock = FixedClock()
            store = TaskStore(db, clock=clock)
            config = Config(worktrees={"flash": directory},
                            global_concurrency=1, max_attempts=3,
                            log_limit=1024)
            runner = FakeRunner()
            runner.script["PROMPT nofinal"] = ProcessResult(
                0, stdout=json.dumps({"type": "step_start", "sessionID": "s"}))
            dispatcher = Dispatcher(store, config, runner, clock)
            dispatcher.sleep = lambda _: None
            store.add_task("nofinal", "flash", "No final", prompt="PROMPT nofinal",
                           acceptance=["accept", "nofinal"])
            dispatcher.run_once()
            task = store.get_task("nofinal", related=True)
            self.assertNotEqual(task["state"], "accepted")
            self.assertIsNone(task["result"])
            self.assertEqual(runner.checks, [])
            self.assertEqual(task["attempts"][0]["failure_class"], "implementation")
            store.close()

    def test_codex_last_message_path_is_attempt_specific(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "tasks.db"
            clock = FixedClock()
            store = TaskStore(db, clock=clock)
            config = Config(worktrees={"codex": directory}, global_concurrency=2)
            runner = FakeRunner()
            paths = []
            original_start = runner.start

            def start(argv, cwd=None, input=None, timeout=None):
                paths.append(argv[argv.index("-o") + 1])
                return original_start(argv, cwd, input, timeout)

            runner.start = start
            runner.script["PROMPT a"] = ProcessResult(0, stdout='{"answer":1}')
            runner.script["PROMPT b"] = ProcessResult(0, stdout='{"answer":2}')
            runner.accept_script["accept a"] = ProcessResult(0, stdout="ok")
            runner.accept_script["accept b"] = ProcessResult(0, stdout="ok")
            dispatcher = Dispatcher(store, config, runner, clock)
            try:
                for name in ("a", "b"):
                    store.add_task(name, "codex", name, prompt=f"PROMPT {name}",
                                   acceptance=["accept", name])
                    dispatcher.run_once()
                self.assertEqual(len(paths), 2)
                self.assertEqual(len(set(paths)), 2)
                self.assertTrue(all(path.startswith("LAST_MESSAGE-")
                                    for path in paths))
            finally:
                store.close()


class HelperTest(unittest.TestCase):
    def test_json_extraction_and_failure_classification(self):
        self.assertEqual(extract_json('noise {"a":1} trailing'), {"a": 1})
        self.assertIsNone(extract_json("not json"))
        self.assertEqual(classify_failure(stderr="HTTP 429 too many requests"),
                         "rate_limit")
        self.assertEqual(classify_failure(stderr="service temporarily unavailable"),
                         "temporary_outage")
        self.assertEqual(classify_failure(stderr="out of scope, policy refusal"),
                         "scope_refusal")
        self.assertEqual(classify_failure(returncode=127), "infrastructure")
        self.assertEqual(classify_failure(returncode=1, stderr="assertion failed"),
                         "implementation")

    def test_real_acceptance_process_uses_list_argv(self):
        runner = SubprocessRunner()
        good = runner.check([sys.executable, "-c", "print('accepted')"],
                            timeout=10)
        bad = runner.check([sys.executable, "-c",
                            "import sys; sys.stderr.write('no'); sys.exit(1)"],
                           timeout=10)
        self.assertEqual(good.returncode, 0)
        self.assertEqual(bad.returncode, 1)
        self.assertIn("no", bad.stderr)


class RefinementRound2DispatcherTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.db = self.root / "tasks.db"
        self.clock = FixedClock()
        self.store = TaskStore(self.db, clock=self.clock)
        self.worktrees = {name: str(self.root / "wt" / name)
                          for name in ("codex", "gemini", "nemotron", "flash")}
        for path in self.worktrees.values():
            Path(path).mkdir(parents=True)
        self.config = Config(
            worktrees=self.worktrees, global_concurrency=2,
            per_runtime_concurrency={"codex": 1, "gemini": 1,
                                     "nemotron": 1, "flash": 1},
            lease_seconds=10.0, cycle_limit=5, max_cycles=5,
            cooldown_seconds={"rate_limit": 5.0, "implementation": 2.0,
                              "temporary_outage": 2.0, "infrastructure": 2.0},
            log_limit=1024, cleanup_timeout=0.5,
        )

    def tearDown(self):
        self.store.close()
        self.directory.cleanup()

    def test_f02_descendant_inheriting_pipes_does_not_survive_poll_or_cancel(self):
        marker = self.root / "descendant_wrote.txt"
        runner = SubprocessRunner(clock=SystemClock(), log_limit=512, cleanup_timeout=0.5)
        # Parent spawns a long-lived descendant that inherits stdout/stderr, then exits 0.
        parent_code = (
            "import subprocess, sys, time\n"
            f"marker = {str(marker)!r}\n"
            "desc = [sys.executable, '-c', "
            "\"import pathlib, sys, time; time.sleep(0.25); "
            "pathlib.Path(sys.argv[1]).write_text('alive'); "
            "print('DESC_WROTE', flush=True)\", marker]\n"
            "subprocess.Popen(desc)\n"
            "print('{\"ok\": true}', flush=True)\n"
        )
        handle = runner.start([sys.executable, "-c", parent_code],
                              cwd=str(self.root), timeout=5.0)
        deadline = time.monotonic() + 3.0
        result = None
        while time.monotonic() < deadline:
            result = runner.poll(handle)
            if result is not None:
                break
            time.sleep(0.02)
        self.assertIsNotNone(result)
        # All drain threads must have exited before poll() returns.
        self.assertFalse(any(t.is_alive() for t in handle._threads))
        time.sleep(0.35)
        self.assertFalse(marker.exists())

        # Cancellation also kills descendants and finishes drain threads.
        marker2 = self.root / "descendant_cancel.txt"
        parent_code2 = (
            "import subprocess, sys, time\n"
            f"marker = {str(marker2)!r}\n"
            "subprocess.Popen([sys.executable, '-c', "
            "\"import pathlib, sys, time; time.sleep(0.2); "
            "pathlib.Path(sys.argv[1]).write_text('alive'); "
            "print('LATE_OUT', flush=True)\", marker])\n"
            "time.sleep(5)\n"
        )
        handle2 = runner.start([sys.executable, "-c", parent_code2],
                               cwd=str(self.root), timeout=5.0)
        time.sleep(0.08)
        confirmed = runner.cancel(handle2, token="tok-cancel")
        self.assertTrue(confirmed)
        self.assertFalse(any(t.is_alive() for t in handle2._threads))
        time.sleep(0.3)
        self.assertFalse(marker2.exists())

    def test_f02_recovery_keeps_worktree_blocked_when_termination_fails(self):
        self.store.add_task("work", "flash", "Work", prompt="PROMPT work",
                            acceptance=["accept", "work"])
        tok = new_token()
        self.store.claim_attempt(
            "work", tok, runtime="flash", worktree=self.worktrees["flash"],
            lease_until=1005.0, now=1000.0)
        self.store.set_attempt_pid(tok, 999999)
        self.clock.advance(20.0)
        dispatcher = Dispatcher(self.store, self.config, FakeRunner(), self.clock)
        with mock.patch("dispatcher._terminate_tree", return_value=False):
            recovered = dispatcher.recover()
        self.assertEqual(recovered, ["work"])
        self.assertEqual(
            self.store.worktree_state(self.worktrees["flash"])["state"],
            "needs_reconciliation",
        )

    def test_f03_stale_poll_timestamp_and_acceptance_lease_renewal(self):
        # Part A: clock advances past expiry inside poll -> completion rejected
        self.config.lease_seconds = 1.0
        self.store.add_task("a", "flash", "A", prompt="PROMPT a",
                            acceptance=["accept", "a"])
        runner = FakeRunner()
        runner.script["PROMPT a"] = ok_result({"answer": 1})
        orig_poll = runner.poll

        def advancing_poll(handle):
            self.clock.advance(2.0)
            return orig_poll(handle)

        runner.poll = advancing_poll
        d = Dispatcher(self.store, self.config, runner, self.clock)
        d.sleep = lambda _: None
        report = d.run_once()
        self.assertEqual(report["completed"], 0)
        task = self.store.get_task("a", related=True)
        self.assertNotEqual(task["state"], "acceptance_failed")
        self.assertNotEqual(task["state"], "accepted")

        # Part B: synchronous check advancing clock past expiry must not report completed=1
        self.clock.t = 2000.0
        self.store.add_task("b", "flash", "B", prompt="PROMPT b",
                            acceptance=["accept", "b"])
        runner2 = FakeRunner()
        runner2.script["PROMPT b"] = ok_result({"answer": 2})

        def slow_check(argv, cwd, timeout):
            self.clock.advance(2.0)
            return ProcessResult(0, stdout="ok")

        runner2.accept_script["accept b"] = slow_check
        d2 = Dispatcher(self.store, self.config, runner2, self.clock)
        d2.sleep = lambda _: None
        report2 = d2.run_once()
        self.assertEqual(report2["completed"], 0)
        self.assertEqual(d2.handles, {})

        # Part C: real local acceptance child renews leases for itself & sibling
        self.clock.t = 3000.0
        real_cfg = Config(
            worktrees=self.worktrees, global_concurrency=2,
            per_runtime_concurrency={"codex": 1, "gemini": 1,
                                     "nemotron": 1, "flash": 1},
            lease_seconds=0.15, shutdown_timeout=2.0, cleanup_timeout=0.5,
        )
        real_runner = SubprocessRunner(clock=SystemClock(), log_limit=1024)
        real_store = TaskStore(self.root / "real.db", clock=SystemClock())
        try:
            real_store.add_task(
                "slowacc", "flash", "Slow acceptance",
                prompt="PROMPT slowacc",
                acceptance=[sys.executable, "-c", "import time; time.sleep(0.35)"],
            )
            real_store.add_task(
                "sibling", "codex", "Slow sibling",
                prompt="PROMPT sibling",
                acceptance=[sys.executable, "-c", "raise SystemExit(0)"],
            )
            real_d = Dispatcher(real_store, real_cfg, real_runner, SystemClock())
            orig_start = real_runner.start

            def fake_provider_start(argv, cwd=None, input=None, timeout=None):
                if argv and argv[0] == "opencode":
                    return orig_start(
                        [sys.executable, "-c", "print('{\"answer\": 42}')"],
                        cwd=cwd, input=None, timeout=timeout)
                if argv and argv[0] == "codex":
                    return orig_start(
                        [sys.executable, "-c", "import time; time.sleep(0.35); print('{\"sibling\": 1}')"],
                        cwd=cwd, input=None, timeout=timeout)
                return orig_start(argv, cwd=cwd, input=input, timeout=timeout)

            real_runner.start = fake_provider_start
            rep = real_d.run_once()
            self.assertEqual(rep["completed"], 2)
            self.assertEqual(rep["recovered"], 0)
            self.assertEqual(real_store.get_task("slowacc")["state"], "accepted")
            self.assertEqual(real_store.get_task("sibling")["state"], "accepted")
        finally:
            real_store.close()

    def test_f05_parses_real_recorded_streams_and_rejects_non_answers(self):
        # 1) Recorded OpenCode JSONL part.text
        runs_dir = Path(__file__).resolve().parents[3] / "runs"
        orch_stream = runs_dir / "ORCH-001" / "session.jsonl"
        if orch_stream.exists():
            parsed = parse_provider_result(
                "flash", orch_stream.read_text(encoding="utf-8", errors="replace"))
            self.assertEqual(parsed.session_reference, "ses_da8b72228ffekzYO34h8IN0vTu")
            self.assertIsInstance(parsed.structured, dict)
            self.assertEqual(parsed.structured.get("task_id"), "ORCH-001")

        # Inline OpenCode part.text fixture (actual schema)
        opencode_real = "\n".join([
            json.dumps({"type": "step_start", "timestamp": 1, "sessionID": "ses_real",
                        "part": {"type": "step-start"}}),
            json.dumps({"type": "text", "timestamp": 2, "sessionID": "ses_real",
                        "part": {"type": "text", "text": json.dumps({"task_id": "T1", "status": "ok"})}}),
            json.dumps({"type": "step_finish", "timestamp": 3, "sessionID": "ses_real",
                        "part": {"type": "step-finish", "reason": "stop"}}),
        ])
        parsed_oc = parse_provider_result("flash", opencode_real)
        self.assertEqual(parsed_oc.structured, {"task_id": "T1", "status": "ok"})
        self.assertEqual(parsed_oc.session_reference, "ses_real")

        # 2) Standalone Codex turn.completed usage event must NOT parse as result
        codex_usage_only = json.dumps({
            "type": "turn.completed",
            "usage": {"input_tokens": 100, "output_tokens": 10},
        })
        self.assertIsNone(parse_provider_result("codex", codex_usage_only).structured)

        # 3) Standalone OpenCode error envelope must NOT parse as result
        opencode_error = json.dumps({
            "type": "error", "timestamp": 1, "sessionID": "ses_err",
            "error": {"type": "provider.quota", "status": 429, "message": "limit"},
        })
        self.assertIsNone(parse_provider_result("flash", opencode_error).structured)

        # 4) Recorded Gemini empty denial response (RECON-001 attempt 2) must NOT parse
        recon2 = runs_dir / "RECON-001" / "session-attempt2.json"
        if recon2.exists():
            raw2 = recon2.read_text(encoding="utf-8")
        else:
            raw2 = json.dumps({
                "conversation_id": "73155b91-2fea-40ff-bc2c-719b89495656",
                "status": "SUCCESS",
                "response": "",
                "denied_actions": [{"action": "read_file", "display_name": "ReadFile"}],
            })
        parsed_g2 = parse_provider_result("gemini", raw2)
        self.assertIsNone(parsed_g2.structured)
        self.assertEqual(parsed_g2.session_reference, "73155b91-2fea-40ff-bc2c-719b89495656")

        # 5) Recorded Gemini valid response with fenced JSON (RECON-001 attempt 3)
        recon3 = runs_dir / "RECON-001" / "session-attempt3.json"
        if recon3.exists():
            parsed_g3 = parse_provider_result("gemini", recon3.read_text(encoding="utf-8"))
            self.assertEqual(parsed_g3.session_reference, "76e88a9a-7d60-4b39-af32-325e6d57e8c3")
            self.assertIsInstance(parsed_g3.structured, dict)
            self.assertEqual(parsed_g3.structured.get("task_id"), "RECON-001")

        # 6) Recorded OpenCode quota error stream (ORCH-REFINE-1) must NOT parse as result
        refine1 = runs_dir / "ORCH-REFINE-1" / "session.jsonl"
        if refine1.exists():
            parsed_r1 = parse_provider_result(
                "flash", refine1.read_text(encoding="utf-8", errors="replace"))
            self.assertIsNone(parsed_r1.structured)

        # 7) Recorded Codex stream (ENGINE-CTRL)
        engine_ctrl = runs_dir / "ENGINE-CTRL" / "session.jsonl"
        if engine_ctrl.exists():
            parsed_ec = parse_provider_result(
                "codex", engine_ctrl.read_text(encoding="utf-8", errors="replace"))
            self.assertEqual(parsed_ec.session_reference, "01a25748-d388-7483-a364-46b95deb15c9")
            self.assertIsInstance(parsed_ec.structured, dict)
            self.assertIn("ENGINE-001", parsed_ec.structured)

    def test_f06_windows_shim_resolution_preserves_list_argv_and_no_shell(self):
        shim_dir = self.root / "shims"
        shim_dir.mkdir()
        target_dir = shim_dir / "node_modules" / "@openai" / "codex" / "bin"
        target_dir.mkdir(parents=True)
        entry_py = target_dir / "codex.js"
        entry_py.write_text(
            "import json, sys; print(json.dumps({'argv': sys.argv[1:]}))",
            encoding="utf-8",
        )
        # Shim 1: npm node-wrapper .cmd shim (like codex.CMD)
        (shim_dir / "fake-codex.cmd").write_text(
            "@ECHO off\r\n"
            "SET dp0=%~dp0\r\n"
            'SET "_prog=node"\r\n'
            'endLocal & "%_prog%"  "%dp0%\\node_modules\\@openai\\codex\\bin\\codex.js" %*\r\n',
            encoding="utf-8",
        )
        # Shim 2: direct native-exe .cmd shim (like opencode.CMD)
        (shim_dir / "fake-opencode.cmd").write_text(
            "@ECHO off\r\n"
            "SET dp0=%~dp0\r\n"
            f'"{sys.executable}"   %*\r\n',
            encoding="utf-8",
        )
        # Shim 3: unsupported arbitrary batch script must fail closed
        (shim_dir / "unsafe.cmd").write_text(
            "@ECHO off\r\necho hello\r\n",
            encoding="utf-8",
        )

        def fake_which(name, path=None):
            if name in ("fake-codex", "fake-codex.cmd"):
                return str(shim_dir / "fake-codex.cmd")
            if name in ("fake-opencode", "fake-opencode.cmd"):
                return str(shim_dir / "fake-opencode.cmd")
            if name in ("unsafe", "unsafe.cmd"):
                return str(shim_dir / "unsafe.cmd")
            if name in ("node", "node.exe"):
                return sys.executable
            if Path(name).is_file():
                return name
            return None

        with mock.patch("dispatcher.os.name", "nt"), \
             mock.patch("dispatcher.shutil.which", side_effect=fake_which):
            argv_codex = resolve_executable_argv(["fake-codex", "exec", 'say "hi" & echo pwn'])
            self.assertEqual(argv_codex[0], sys.executable)
            self.assertEqual(Path(argv_codex[1]), entry_py)
            self.assertEqual(argv_codex[2:], ["exec", 'say "hi" & echo pwn'])

            argv_oc = resolve_executable_argv(["fake-opencode", "-c", "import json; print(json.dumps({'ok': True}))"])
            self.assertEqual(argv_oc[0], sys.executable)

            with self.assertRaises(OSError):
                resolve_executable_argv(["unsafe", "arg"])

        # Actually execute resolved list argv without shell, preserving metacharacters
        proc = subprocess.run(argv_codex, capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(proc.stdout)["argv"], ["exec", 'say "hi" & echo pwn'])

    def test_f07_graceful_stop_gaps_and_shutdown_budget(self):
        # 1) Stop triggered immediately after claim_attempt prevents runner.start
        self.store.add_task("s1", "flash", "Stop after claim", prompt="PROMPT s1",
                            acceptance=["accept", "s1"])
        runner = FakeRunner()
        d = Dispatcher(self.store, self.config, runner, self.clock)
        orig_claim = self.store.claim_attempt

        def claim_then_stop(*args, **kwargs):
            res = orig_claim(*args, **kwargs)
            d.stop()
            return res

        with mock.patch.object(self.store, "claim_attempt", side_effect=claim_then_stop):
            report = d.tick()
        self.assertEqual(report["started"], 0)
        self.assertEqual(runner.started, [])
        self.assertEqual(self.store.get_task("s1")["state"], "pending")

        # 2) Pre-stopped run_cycles(1) drains/terminates already-owned handles
        store2 = TaskStore(self.root / "f07_2.db", clock=self.clock)
        try:
            store2.add_task("s2", "codex", "Deferred", prompt="PROMPT s2",
                            acceptance=["accept", "s2"])
            runner2 = FakeRunner()
            runner2.script["PROMPT s2"] = ok_result({"s2": True})
            runner2.defer_keys.add("PROMPT s2")
            d2 = Dispatcher(store2, self.config, runner2, self.clock)
            d2.sleep = lambda _: None
            d2.tick()
            self.assertEqual(len(d2.handles), 1)
            d2.stop()
            d2.run_cycles(1)
            self.assertEqual(len(d2.handles), 0)
            # The attempt stays owned for next-start recovery.
            self.assertEqual(store2.active_counts()["total"], 1)
            self.assertEqual(store2.attempts("s2")[0]["state"], "running")
        finally:
            store2.close()

        # 3) Missing acceptance executable does not crash run_once or strand sibling
        store3 = TaskStore(self.root / "f07_3.db", clock=SystemClock())
        try:
            store3.add_task("missing_acc", "codex", "Bad accept", prompt="PROMPT bad",
                            acceptance=["nonexistent_accept_binary_xyz"])
            store3.add_task("good_sib", "gemini", "Good sibling", prompt="PROMPT good",
                            acceptance=[sys.executable, "-c", "raise SystemExit(0)"])
            real_runner = SubprocessRunner(clock=SystemClock(), log_limit=1024)
            orig_start = real_runner.start

            def scripted_start(argv, cwd=None, input=None, timeout=None):
                if argv and argv[0] in ("codex", "agy"):
                    return orig_start(
                        [sys.executable, "-c", "print('{\"ok\": true}')"],
                        cwd=cwd, input=None, timeout=timeout)
                return orig_start(argv, cwd=cwd, input=input, timeout=timeout)

            real_runner.start = scripted_start
            d3 = Dispatcher(store3, self.config, real_runner, SystemClock())
            rep3 = d3.run_once()
            self.assertEqual(d3.handles, {})
            self.assertEqual(store3.get_task("missing_acc")["state"], "acceptance_failed")
            self.assertEqual(store3.get_task("good_sib")["state"], "accepted")
            self.assertGreaterEqual(rep3["completed"], 2)
        finally:
            store3.close()

        # 4) Sleeping acceptance command respects shutdown_timeout
        store4 = TaskStore(self.root / "f07_4.db", clock=SystemClock())
        try:
            store4.add_task(
                "sleep_acc", "flash", "Sleep accept", prompt="PROMPT sleep",
                acceptance=[sys.executable, "-c", "import time; time.sleep(3.0)"],
            )
            cfg_short = Config(
                worktrees=self.worktrees, global_concurrency=1,
                per_runtime_concurrency={"flash": 1},
                shutdown_timeout=0.35, acceptance_timeout=10.0, cleanup_timeout=0.5,
            )
            real_runner2 = SubprocessRunner(clock=SystemClock(), log_limit=1024)
            orig_start2 = real_runner2.start

            def scripted_start2(argv, cwd=None, input=None, timeout=None):
                if argv and argv[0] == "opencode":
                    return orig_start2(
                        [sys.executable, "-c", "import time; time.sleep(0.05); print('{\"ok\": true}')"],
                        cwd=cwd, input=None, timeout=timeout)
                return orig_start2(argv, cwd=cwd, input=input, timeout=timeout)

            real_runner2.start = scripted_start2
            d4 = Dispatcher(store4, cfg_short, real_runner2, SystemClock())
            t0 = time.monotonic()
            d4.run_once()
            elapsed = time.monotonic() - t0
            self.assertLess(elapsed, 0.75)
            self.assertEqual(d4.handles, {})
        finally:
            store4.close()

    def test_f09_unterminated_line_and_last_message_are_strictly_bounded(self):
        runner = SubprocessRunner(clock=SystemClock(), log_limit=128,
                                  result_limit=1024, cleanup_timeout=1.0)
        child = [sys.executable, "-c",
                 "import sys; sys.stdout.write('x' * 1048576); sys.stdout.flush()"]
        handle = runner.start(child, cwd=str(self.root), timeout=5.0)
        deadline = time.monotonic() + 3.0
        result = None
        while time.monotonic() < deadline:
            result = runner.poll(handle)
            if result is not None:
                break
            time.sleep(0.01)
        self.assertIsNotNone(result)
        self.assertLessEqual(len(result.stream_text), 1024)
        self.assertLessEqual(len(result.stdout), 128 + 64)

        # _last_message_text must read at most result_limit chars
        big_file = Path(self.worktrees["codex"]) / "LAST_MESSAGE-tok1"
        big_file.write_text("z" * 5000, encoding="utf-8")
        self.store.add_task("lm", "codex", "LM")
        self.store.claim_attempt(
            "lm", "tok1", runtime="codex", worktree=self.worktrees["codex"],
            command=["codex", "exec", "-o", "LAST_MESSAGE-tok1", "-"],
            lease_until=1010.0, now=1000.0)
        cfg = Config(worktrees=self.worktrees, result_limit=256)
        d = Dispatcher(self.store, cfg, FakeRunner(), self.clock)
        txt = d._last_message_text(InFlight("tok1", "lm", "codex", self.worktrees["codex"], None))
        self.assertEqual(len(txt), 256)

    def test_f10_dispatcher_honors_configured_max_attempts_above_and_below_three(self):
        self.config.max_attempts = 4
        self.store.add_task("four", "flash", "Four", prompt="PROMPT four",
                            acceptance=["accept", "four"])
        runner = FakeRunner()
        runner.script["PROMPT four"] = [
            failure_result(stderr="err1"),
            failure_result(stderr="err2"),
            failure_result(stderr="err3"),
            ok_result({"attempt": 4}),
        ]
        d = Dispatcher(self.store, self.config, runner, self.clock)
        d.sleep = lambda _: None
        for _ in range(4):
            d.run_once()
            self.clock.advance(5.0)
        task = self.store.get_task("four")
        self.assertEqual(task["attempts_count"], 4)
        self.assertEqual(task["state"], "accepted")

        self.config.max_attempts = 1
        self.store.add_task("one", "flash", "One", prompt="PROMPT one",
                            acceptance=["accept", "one"])
        tok = new_token()
        self.store.claim_attempt(
            "one", tok, runtime="flash", default_max_attempts=1,
            lease_until=self.clock.now() + 1.0, now=self.clock.now())
        self.clock.advance(5.0)
        d1 = Dispatcher(self.store, self.config, FakeRunner(), self.clock)
        d1.recover()
        self.assertEqual(self.store.get_task("one")["state"], "failed")

    def test_f12_unqualified_numeric_substrings_are_implementation_failures(self):
        self.assertEqual(
            classify_failure(returncode=1, stderr="AssertionError: pixel offset 429"),
            "implementation",
        )
        self.assertEqual(
            classify_failure(returncode=1, stderr="AssertionError: pixel offset 503"),
            "implementation",
        )
        self.assertEqual(
            classify_failure(returncode=1, stderr="HTTP 429 Too Many Requests"),
            "rate_limit",
        )
        self.assertEqual(
            classify_failure(returncode=1, stderr="HTTP 503 Service Unavailable"),
            "temporary_outage",
        )
        self.assertEqual(
            classify_failure(
                returncode=1,
                structured={"type": "error", "error": {"type": "provider.quota", "status": 429, "message": "Free usage limit reached"}},
            ),
            "rate_limit",
        )


class RefinementRound3DispatcherTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.db = self.root / "tasks.db"
        self.clock = FixedClock(now=0.0)
        self.store = TaskStore(self.db, clock=self.clock)
        self.worktrees = {name: str(self.root / "wt" / name)
                          for name in ("codex", "gemini", "nemotron", "flash")}
        for path in self.worktrees.values():
            Path(path).mkdir(parents=True)
        self.config = Config(
            worktrees=self.worktrees, global_concurrency=2,
            per_runtime_concurrency={"codex": 1, "gemini": 1,
                                     "nemotron": 1, "flash": 1},
            lease_seconds=10.0, cycle_limit=5, max_cycles=5,
            cooldown_seconds={"rate_limit": 5.0, "implementation": 2.0,
                              "temporary_outage": 2.0, "infrastructure": 2.0},
            log_limit=1024, cleanup_timeout=0.5,
        )

    def tearDown(self):
        self.store.close()
        self.directory.cleanup()

    def test_r3_03_timed_out_and_jobless_windows_handle_never_downgrade_to_root_check(self):
        from dispatcher import ProcessHandle

        class FakePopen:
            def __init__(self, pid=4321):
                self.pid = pid
                self.stdin = None
                self.stdout = None
                self.stderr = None
                self.returncode = None

            def poll(self):
                return self.returncode

            def wait(self, timeout=None):
                self.returncode = 0
                return 0

        class StubbornJob:
            def __init__(self):
                self.handle = 999

            def active_count(self):
                return 1

            def terminate(self, timeout=1.0):
                return False

            def close(self):
                self.handle = None

        runner = SubprocessRunner(clock=self.clock, cleanup_timeout=0.1)
        # 1) Timed-out handle whose job termination fails must report tree_confirmed=False
        popen = FakePopen()
        job = StubbornJob()
        handle = ProcessHandle(
            popen, ["fake"], None, started=0.0, deadline=1.0, runner=runner, job=job)
        self.clock.t = 2.0
        with mock.patch("dispatcher.os.name", "nt"), \
             mock.patch("dispatcher._is_pid_alive", return_value=False):
            res = handle.poll()
        self.assertIsNotNone(res)
        self.assertFalse(res.tree_confirmed)

        # 2) Windows handle without Job Object (creation/assignment failure) must not
        # confirm tree cleanup on normal exit
        popen2 = FakePopen()
        popen2.returncode = 0
        handle2 = ProcessHandle(
            popen2, ["fake"], None, started=0.0, deadline=5.0, runner=runner, job=None)
        with mock.patch("dispatcher.os.name", "nt"), \
             mock.patch("dispatcher._is_pid_alive", return_value=False):
            res2 = handle2.poll()
        self.assertIsNotNone(res2)
        self.assertFalse(res2.tree_confirmed)

    def test_r3_04_windows_recovery_uses_bounded_wait_and_never_confirms_bare_pid(self):
        from dispatcher import _terminate_tree

        class HangingCommunicatePopen:
            def __init__(self, *args, **kwargs):
                self.returncode = 0
                self.killed = False
                self.comm_calls = 0

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def communicate(self, input=None, timeout=None):
                self.comm_calls += 1
                if timeout is None:
                    raise AssertionError("unbounded communicate() called!")
                raise subprocess.TimeoutExpired(cmd="taskkill", timeout=timeout)

            def wait(self, timeout=None):
                if timeout is None:
                    raise AssertionError("unbounded wait() called!")
                if not self.killed:
                    raise subprocess.TimeoutExpired(cmd="taskkill", timeout=timeout)
                return 0

            def kill(self):
                self.killed = True

        with mock.patch("dispatcher.os.name", "nt"), \
             mock.patch("dispatcher.subprocess.Popen", side_effect=HangingCommunicatePopen):
            ok = _terminate_tree(12345, 0.1)
        self.assertFalse(ok)

        # Even if taskkill returns 0, bare-PID Windows recovery must not confirm tree death
        class SuccessPopen:
            def __init__(self, *args, **kwargs):
                self.returncode = 0

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def communicate(self, input=None, timeout=None):
                return ("", "")

            def wait(self, timeout=None):
                return 0

            def kill(self):
                pass

        with mock.patch("dispatcher.os.name", "nt"), \
             mock.patch("dispatcher.subprocess.Popen", side_effect=SuccessPopen), \
             mock.patch("dispatcher._is_pid_alive", return_value=False):
            ok2 = _terminate_tree(12345, 0.1)
        self.assertFalse(ok2)

    def test_r3_05_tick_resamples_clock_after_recovery_before_renewing(self):
        self.clock.t = 4.0
        self.store.add_task("a", "flash", "A", prompt="PROMPT a", acceptance=["accept", "a"])
        tok = new_token()
        self.store.claim_attempt(
            "a", tok, runtime="flash", worktree=self.worktrees["flash"],
            lease_until=10.0, now=4.0)
        runner = FakeRunner()
        runner.defer_keys.add("PROMPT a")
        handle = FakeHandle("PROMPT a", ok_result(), ["opencode"], self.worktrees["flash"], None, False)
        d = Dispatcher(self.store, self.config, runner, self.clock)
        d.sleep = lambda _: None
        d.handles[tok] = InFlight(tok, "a", "flash", self.worktrees["flash"], handle)

        def slow_recover():
            self.clock.t = 11.0
            return []

        d.recover = slow_recover
        d.tick(max_dispatches=0)
        attempt = self.store.attempt_by_token(tok)
        self.assertLessEqual(attempt["lease_expires_at"], 10.0)

    def test_r3_06_truncated_opencode_stream_rejects_usage_metadata(self):
        runs_dir = Path(__file__).resolve().parents[3] / "runs"
        orch_stream = runs_dir / "ORCH-001" / "session.jsonl"
        if orch_stream.exists():
            raw = orch_stream.read_text(encoding="utf-8", errors="replace")
        else:
            raw = (
                '{"type":"step_finish","timestamp":1,"sessionID":"ses_1",'
                '"part":{"type":"step-finish","reason":"stop","cost":0,'
                '"tokens":{"input":260,"output":377,"reasoning":0,"cache":{"read":73216,"write":0}}}}'
            )
        for limit in (100, 200):
            parsed = parse_provider_result("flash", raw[-limit:])
            self.assertIsNone(parsed.structured, f"tail {limit} falsely parsed as answer")

        # TailBuffer-prefixed truncated text must also be rejected
        prefixed = "[truncated 5000 chars]\n" + raw[-200:]
        self.assertIsNone(parse_provider_result("flash", prefixed).structured)

    def test_r3_07_shutdown_budget_bounds_collection_and_cancellation(self):
        self.config.shutdown_timeout = 0.05
        self.config.cleanup_timeout = 0.5
        self.store.add_task("a", "flash", "A", prompt="PROMPT a", acceptance=["accept", "a"])
        tok = new_token()
        self.store.claim_attempt(
            "a", tok, runtime="flash", worktree=self.worktrees["flash"],
            lease_until=100.0, now=0.0)

        seen_cancel_timeouts = []

        class BudgetRunner:
            def poll(self, handle, timeout=None):
                time.sleep(min(0.02, 0.02 if timeout is None else max(0.0, timeout)))
                return None

            def cancel(self, handle, token=None, timeout=None):
                seen_cancel_timeouts.append(timeout)
                if timeout is not None:
                    time.sleep(min(0.08, max(0.0, timeout)))
                else:
                    time.sleep(0.08)
                return False

        d = Dispatcher(self.store, self.config, BudgetRunner(), self.clock)
        d.sleep = lambda s: time.sleep(s)
        d.handles[tok] = InFlight(tok, "a", "flash", self.worktrees["flash"], object())
        t0 = time.monotonic()
        rep = d.finalize()
        elapsed = time.monotonic() - t0
        self.assertEqual(rep["terminated"], 1)
        self.assertEqual(len(seen_cancel_timeouts), 1)
        self.assertIsNotNone(seen_cancel_timeouts[0])
        self.assertLessEqual(seen_cancel_timeouts[0], 0.05)
        self.assertLess(elapsed, 0.12)

    def test_r3_10_structured_error_status_preserved_into_failure_classification(self):
        self.store.add_task("q", "flash", "Quota", prompt="PROMPT q", acceptance=["accept", "q"])
        err_event = json.dumps({
            "type": "error",
            "sessionID": "ses_q",
            "error": {"status": 429, "message": "quota"},
        })
        runner = FakeRunner()
        runner.script["PROMPT q"] = ProcessResult(returncode=1, stdout=err_event)
        d = Dispatcher(self.store, self.config, runner, self.clock)
        d.sleep = lambda _: None
        d.run_once()
        task = self.store.get_task("q", related=True)
        self.assertEqual(task["last_failure_class"], "rate_limit")
        self.assertEqual(task["attempts"][0]["failure_class"], "rate_limit")
        self.assertIn("flash", self.store.runtime_cooldowns(self.clock.now()))


class RefinementRound4DispatcherTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.db = self.root / "tasks.db"
        self.clock = FixedClock(now=0.0)
        self.store = TaskStore(self.db, clock=self.clock)
        self.worktrees = {name: str(self.root / "wt" / name)
                          for name in ("codex", "gemini", "nemotron", "flash")}
        for path in self.worktrees.values():
            Path(path).mkdir(parents=True)
        self.config = Config(
            worktrees=self.worktrees, global_concurrency=2,
            per_runtime_concurrency={"codex": 1, "gemini": 1,
                                     "nemotron": 1, "flash": 1},
            lease_seconds=1.0, cycle_limit=5, max_cycles=5,
            cooldown_seconds={"rate_limit": 5.0, "implementation": 2.0,
                              "temporary_outage": 2.0, "infrastructure": 2.0},
            log_limit=1024, cleanup_timeout=0.5,
        )

    def tearDown(self):
        self.store.close()
        self.directory.cleanup()

    def test_r4_01_stale_dispatcher_fences_launch_before_runner_start(self):
        self.store.add_task("a", "flash", "A", prompt="PROMPT a", acceptance=["accept", "a"])
        self.store.add_task("b", "flash", "B", prompt="PROMPT b", acceptance=["accept", "b"])
        runner_a = FakeRunner()
        d_a = Dispatcher(self.store, self.config, runner_a, self.clock)
        d_a.sleep = lambda _: None

        orig_claim = self.store.claim_attempt
        tok_b = new_token()
        stole = []

        def claim_then_lose_ownership(*args, **kwargs):
            seq = orig_claim(*args, **kwargs)
            if not stole:
                stole.append(True)
                self.clock.t = 2.0
                self.store.expire_stale_leases(2.0, confirm_termination=False)
                self.store.reconcile_worktree(self.worktrees["flash"], now=2.0)
                self.store.claim_attempt(
                    "b", tok_b, runtime="flash", worktree=self.worktrees["flash"],
                    lease_until=12.0, now=2.0)
            return seq

        with mock.patch.object(self.store, "claim_attempt", side_effect=claim_then_lose_ownership):
            d_a.tick(max_dispatches=1)

        # The fence inside A's write transaction sees the expired lease before
        # the runner starts; the attempted steal is rolled back with A's claim.
        self.assertEqual(runner_a.started, [])
        self.assertEqual(runner_a.cancelled, [])
        self.assertIsNone(self.store.get_task("a")["active_attempt_id"])
        self.assertIsNone(self.store.get_task("b")["active_attempt_id"])
        wt = self.store.worktree_state(self.worktrees["flash"])
        self.assertTrue(wt is None or wt["state"] == "free")
        # The nested same-store steal was rolled back without spawning; release
        # its synthetic OS lock before exercising the fresh independent claim.
        self.store.release_launch_lock(self.worktrees["flash"])
        # A fresh claim after the fenced dispatcher returns succeeds.
        fresh = new_token()
        self.store.claim_attempt(
            "b", fresh, runtime="flash", worktree=self.worktrees["flash"],
            lease_until=12.0, now=2.0)
        self.assertEqual(self.store.get_task("b")["active_attempt_id"], fresh)

    def test_r4_03_recovery_never_signals_exited_or_recycled_pid(self):
        from dispatcher import _terminate_tree

        # 1) Exited provider PID must be cleared on record_terminal before accepting expires
        self.store.add_task("acc", "flash", "Accept", prompt="PROMPT acc", acceptance=["accept", "acc"])
        tok = new_token()
        self.store.claim_attempt(
            "acc", tok, runtime="flash", worktree=self.worktrees["flash"],
            lease_until=10.0, now=0.0)
        self.store.set_attempt_pid(tok, 43210)
        self.store.record_terminal(tok, result=ok_result({"ok": True}), now=1.0)
        self.clock.t = 11.0
        d = Dispatcher(self.store, self.config, FakeRunner(), self.clock)
        with mock.patch("dispatcher._terminate_tree") as term_mock:
            recovered = d.recover()
        self.assertEqual(recovered, ["acc"])
        term_mock.assert_not_called()

        # 2) Recycled PID (identity mismatch) must never invoke Windows taskkill or POSIX killpg
        expected_win = {"kind": "win32_creation_time", "pid": 54321, "creation_time": 111}
        recycled_win = {"kind": "win32_creation_time", "pid": 54321, "creation_time": 222}
        with mock.patch("dispatcher.os.name", "nt"), \
             mock.patch("dispatcher._get_process_identity", return_value=recycled_win), \
             mock.patch("dispatcher.subprocess.Popen") as popen_mock:
            self.assertFalse(_terminate_tree(54321, 0.2, expected_identity=expected_win))
        popen_mock.assert_not_called()

        # 3) Unverified PID (no identity) fails closed
        with mock.patch("dispatcher.os.name", "nt"), \
             mock.patch("dispatcher.subprocess.Popen") as popen_mock:
            self.assertFalse(_terminate_tree(54321, 0.2))
        popen_mock.assert_not_called()

        # 4) POSIX recycled PID (even if group leader) must never call os.killpg
        expected_posix = {"kind": "proc_stat_starttime", "pid": 54321, "starttime": "100", "pgid": 54321}
        recycled_posix = {"kind": "proc_stat_starttime", "pid": 54321, "starttime": "999", "pgid": 54321}
        with mock.patch("dispatcher.os.name", "posix"), \
             mock.patch("dispatcher._get_process_identity", return_value=recycled_posix), \
             mock.patch("dispatcher.os.getpgid", create=True, return_value=54321), \
             mock.patch("dispatcher.os.getpgrp", create=True, return_value=1), \
             mock.patch("dispatcher.os.killpg", create=True) as killpg_mock:
            self.assertFalse(_terminate_tree(54321, 0.2, expected_identity=expected_posix))
        killpg_mock.assert_not_called()

    def test_r4_04_deadline_timeout_not_masked_by_zero_exit_during_cancel(self):
        from dispatcher import ProcessHandle

        class LateZeroPopen:
            def __init__(self):
                self.pid = 7777
                self.stdin = None
                self.stdout = None
                self.stderr = None
                self.returncode = None

            def poll(self):
                return self.returncode

            def wait(self, timeout=None):
                self.returncode = 0
                return 0

        class EmptyJob:
            def __init__(self):
                self.handle = 888

            def active_count(self):
                return 0

            def terminate(self, timeout=1.0):
                return True

            def close(self):
                self.handle = None

        runner = SubprocessRunner(clock=self.clock, cleanup_timeout=0.1)
        popen = LateZeroPopen()
        handle = ProcessHandle(
            popen, ["fake"], None, started=0.0, deadline=1.0, runner=runner, job=EmptyJob())
        handle.out_full.append('{"answer": 42}')
        handle.out_tail.append('{"answer": 42}')
        self.clock.t = 2.0
        with mock.patch("dispatcher.os.name", "nt"):
            res = handle.poll()
        self.assertIsNotNone(res)
        self.assertEqual(res.returncode, 124)
        self.assertTrue(res.tree_confirmed)

        # Ingestion must NOT publish the timed-out answer
        self.store.add_task("t4", "flash", "T4", prompt="PROMPT t4", acceptance=["accept", "t4"])
        tok = new_token()
        self.store.claim_attempt(
            "t4", tok, runtime="flash", worktree=self.worktrees["flash"],
            lease_until=100.0, now=0.0)
        fake_runner = FakeRunner()
        d = Dispatcher(self.store, self.config, fake_runner, self.clock)
        inflight = InFlight(tok, "t4", "flash", self.worktrees["flash"], handle)
        d._ingest(inflight, res, self.clock.now())
        task = self.store.get_task("t4")
        self.assertIsNone(task["result"])
        self.assertNotEqual(task["state"], "accepted")
        self.assertEqual(fake_runner.checks, [])

    def test_r4_05_gemini_truncated_stream_rejects_nested_json_fragment(self):
        tail = '{"cost":0}\n}\n'
        parsed = parse_provider_result("gemini", tail, truncated=True)
        self.assertIsNone(parsed.structured)

        self.store.add_task("g", "gemini", "G", prompt="PROMPT g", acceptance=["accept", "g"])
        runner = FakeRunner()
        runner.script["PROMPT g"] = ProcessResult(
            returncode=0, stdout=tail, stream_text=tail, stream_truncated=True)
        d = Dispatcher(self.store, self.config, runner, self.clock)
        d.sleep = lambda _: None
        d.run_once()
        task = self.store.get_task("g")
        self.assertIsNone(task["result"])
        self.assertNotEqual(task["state"], "accepted")
        self.assertEqual(runner.checks, [])

    def test_r4_06_shutdown_bounds_sqlite_writes_and_acceptance_timeout(self):
        # 1a) 10ms shutdown with 60ms BEGIN IMMEDIATE delay does not take 125ms across writes
        self.config.shutdown_timeout = 0.01
        self.config.lease_seconds = 10.0
        self.store.add_task("s1", "flash", "S1", prompt="PROMPT s1", acceptance=["accept", "s1"])
        self.store.add_task("s1b", "codex", "S1b", prompt="PROMPT s1b", acceptance=["accept", "s1b"])
        tok = new_token()
        tok_b = new_token()
        self.store.claim_attempt(
            "s1", tok, runtime="flash", worktree=self.worktrees["flash"],
            lease_until=100.0, now=0.0)
        self.store.claim_attempt(
            "s1b", tok_b, runtime="codex", worktree=self.worktrees["codex"],
            lease_until=100.0, now=0.0)

        class ImmediateRunner:
            def poll(self, handle, timeout=None):
                return None

            def cancel(self, handle, token=None, timeout=None):
                return True

        begin_count = []
        seen_busy = []

        class DelayConn:
            def __init__(self, inner):
                self._inner = inner

            def execute(self, sql, *args, **kwargs):
                norm = sql.strip().upper()
                if norm.startswith("PRAGMA BUSY_TIMEOUT"):
                    seen_busy.append(norm)
                if norm.startswith("BEGIN IMMEDIATE"):
                    begin_count.append(1)
                    time.sleep(0.06)
                return self._inner.execute(sql, *args, **kwargs)

            def __getattr__(self, name):
                return getattr(self._inner, name)

        self.store.db = DelayConn(self.store.db)
        try:
            d = Dispatcher(self.store, self.config, ImmediateRunner(), self.clock)
            d.sleep = lambda s: time.sleep(s)
            d.handles[tok] = InFlight(tok, "s1", "flash", self.worktrees["flash"], object())
            t0 = time.monotonic()
            d.finalize()
            elapsed = time.monotonic() - t0
            self.assertLess(elapsed, 0.11)
            self.assertLessEqual(len(begin_count), 1)

            # 1b) When one failure write starts within remaining budget, busy_timeout is
            # bounded below 5000ms and the second handle's write is skipped once budget expires.
            begin_count.clear()
            seen_busy.clear()
            d.handles[tok] = InFlight(tok, "s1", "flash", self.worktrees["flash"], object())
            d.handles[tok_b] = InFlight(tok_b, "s1b", "codex", self.worktrees["codex"], object())
            t1 = time.monotonic()
            d.finalize(timeout=0.12)
            elapsed_b = time.monotonic() - t1
            self.assertLess(elapsed_b, 0.25)
            # Shutdown performs no writes at all, so no BEGIN IMMEDIATE and no
            # adjusted busy timeout is observed.
            self.assertEqual(len(begin_count), 0)
            self.assertEqual(seen_busy, [])
        finally:
            self.store.db = self.store.db._inner

        # 2) Acceptance started during draining must receive remaining budget, never full 120s
        store2 = TaskStore(self.root / "s2.db", clock=self.clock)
        try:
            cfg2 = Config(
                worktrees=self.worktrees, global_concurrency=1,
                per_runtime_concurrency={"flash": 1},
                lease_seconds=100.0, shutdown_timeout=0.05,
                acceptance_timeout=120.0, cleanup_timeout=0.5,
            )
            store2.add_task("s2", "flash", "S2", prompt="PROMPT s2", acceptance=["accept", "s2"])
            tok2 = new_token()
            store2.claim_attempt(
                "s2", tok2, runtime="flash", worktree=self.worktrees["flash"],
                lease_until=100.0, now=0.0)
            seen_acc_timeouts = []

            class AccRunner:
                def poll(self, handle, timeout=None):
                    return ok_result({"ok": True})

                def start_check(self, argv, cwd=None, timeout=None):
                    seen_acc_timeouts.append(timeout)
                    return object()

                def cancel(self, handle, token=None, timeout=None):
                    return True

            d2 = Dispatcher(store2, cfg2, AccRunner(), self.clock)
            d2.sleep = lambda s: time.sleep(s)
            d2.handles[tok2] = InFlight(tok2, "s2", "flash", self.worktrees["flash"], object())
            d2.finalize()
            # A provider completing during drain never starts acceptance.
            self.assertEqual(seen_acc_timeouts, [])
        finally:
            store2.close()

    def test_r4_07_provider_error_survives_trailing_text_and_string_error_keeps_status(self):
        stream = "\n".join([
            json.dumps({
                "type": "error", "sessionID": "ses_1",
                "error": {"status": 429, "message": "quota"},
            }),
            json.dumps({
                "type": "text", "sessionID": "ses_1",
                "part": {"type": "text", "text": json.dumps({"answer": 42})},
            }),
        ])
        # 1) Exit 1: classifies as rate_limit with cooldown
        self.store.add_task("e1", "flash", "E1", prompt="PROMPT e1",
                            acceptance=["accept", "e1"], max_attempts=1)
        runner = FakeRunner()
        runner.script["PROMPT e1"] = ProcessResult(returncode=1, stdout=stream)
        d = Dispatcher(self.store, self.config, runner, self.clock)
        d.sleep = lambda _: None
        d.run_once()
        t1 = self.store.get_task("e1", related=True)
        self.assertEqual(t1["last_failure_class"], "rate_limit")
        self.assertIn("flash", self.store.runtime_cooldowns(self.clock.now()))

        # 2) Exit 0: must NOT publish {"answer": 42}
        self.clock.t = 100.0
        self.store.add_task("e0", "flash", "E0", prompt="PROMPT e0", acceptance=["accept", "e0"])
        runner2 = FakeRunner()
        runner2.script["PROMPT e0"] = ProcessResult(returncode=0, stdout=stream)
        d2 = Dispatcher(self.store, self.config, runner2, self.clock)
        d2.sleep = lambda _: None
        d2.run_once()
        t0 = self.store.get_task("e0", related=True)
        self.assertIsNone(t0["result"])
        self.assertNotEqual(t0["state"], "accepted")
        self.assertEqual(t0["last_failure_class"], "rate_limit")
        self.assertEqual(runner2.checks, [])

        # 3) String error with top-level status 503 classifies as temporary_outage
        self.assertEqual(
            classify_failure(
                returncode=1,
                structured={"type": "error", "status": 503, "error": "backend"},
            ),
            "temporary_outage",
        )

    def test_r4_08_dispatcher_binds_runtime_acceptance_command_and_rejects_bool_exit(self):
        # Task without task-level acceptance uses config.acceptance[runtime]; store binds it
        cfg = Config(
            worktrees=self.worktrees,
            acceptance={"flash": ["runtime-chk", "--fast"]},
            global_concurrency=1, per_runtime_concurrency={"flash": 1},
            lease_seconds=10.0,
        )
        self.store.add_task("rt", "flash", "RuntimeAcc", prompt="PROMPT rt")

        class DeferredAccRunner(FakeRunner):
            def start_check(self, argv, cwd=None, timeout=None):
                self.checks.append((argv, cwd))
                return FakeHandle("acc", ProcessResult(0), argv, cwd, None, ready=False)

        runner = DeferredAccRunner()
        runner.script["PROMPT rt"] = ok_result({"ok": True})
        d = Dispatcher(self.store, cfg, runner, self.clock)
        d.sleep = lambda _: None
        d.tick()
        tok = self.store.get_task("rt")["active_attempt_id"]
        self.assertIsNotNone(tok)
        self.assertEqual(self.store.attempt_by_token(tok)["state"], "accepting")

        # Substituted command must be rejected; exact bound runtime command succeeds
        self.assertFalse(self.store.accept(
            "rt", {"ok": True}, token=tok,
            acceptance={"command": ["other-chk"], "exit_code": 0}, now=self.clock.now()))
        self.assertTrue(self.store.accept(
            "rt", {"ok": True}, token=tok,
            acceptance={"command": ["runtime-chk", "--fast"], "exit_code": 0},
            now=self.clock.now()))

        # Provider ProcessResult with returncode=False must not be treated as exit 0
        self.store.add_task("bf", "flash", "BoolFalse", prompt="PROMPT bf", acceptance=["accept", "bf"])
        runner2 = FakeRunner()
        runner2.script["PROMPT bf"] = ProcessResult(
            returncode=False, stdout='{"ok": true}', structured={"ok": True})
        d2 = Dispatcher(self.store, self.config, runner2, self.clock)
        d2.sleep = lambda _: None
        d2.run_once()
        t_bf = self.store.get_task("bf")
        self.assertIsNone(t_bf["result"])
        self.assertNotEqual(t_bf["state"], "accepted")
        self.assertEqual(runner2.checks, [])

    def test_r4_09_exhausted_cleanup_budget_skips_taskkill_and_wait(self):
        from dispatcher import _terminate_tree

        wait_calls = []
        popen_calls = []

        class RecordingPopen:
            def __init__(self, *args, **kwargs):
                popen_calls.append(args)
                self.returncode = None

            def wait(self, timeout=None):
                wait_calls.append(timeout)
                raise subprocess.TimeoutExpired(cmd="taskkill", timeout=timeout)

            def kill(self):
                pass

        ident = {"kind": "win32_creation_time", "pid": 12345, "creation_time": 100}
        with mock.patch("dispatcher.os.name", "nt"), \
             mock.patch("dispatcher._get_process_identity", return_value=ident), \
             mock.patch("dispatcher._is_pid_alive", return_value=True), \
             mock.patch("dispatcher.subprocess.Popen", side_effect=RecordingPopen):
            ok = _terminate_tree(12345, 0.0, expected_identity=ident)
        self.assertFalse(ok)
        self.assertEqual(popen_calls, [])
        self.assertEqual(wait_calls, [])

        # Recovery termination is fail closed: no taskkill and no waits at all.
        wait_calls2 = []

        class ExhaustingPopen:
            def __init__(self, *args, **kwargs):
                self.returncode = None
                self.killed = False

            def wait(self, timeout=None):
                wait_calls2.append(timeout)
                time.sleep(0.02)
                raise subprocess.TimeoutExpired(cmd="taskkill", timeout=timeout)

            def kill(self):
                self.killed = True

        with mock.patch("dispatcher.os.name", "nt"), \
             mock.patch("dispatcher._get_process_identity", return_value=ident), \
             mock.patch("dispatcher._is_pid_alive", return_value=True), \
             mock.patch("dispatcher.subprocess.Popen", side_effect=ExhaustingPopen):
            ok2 = _terminate_tree(12345, 0.01, expected_identity=ident)
        self.assertFalse(ok2)
        self.assertEqual(len(wait_calls2), 0)

    def test_r4_10_posix_cancellation_reaps_direct_child_before_confirming(self):
        from dispatcher import ProcessHandle

        class DirectChildPopen:
            def __init__(self):
                self.pid = 9001
                self.stdin = None
                self.stdout = None
                self.stderr = None
                self.returncode = None
                self.reaped = False

            def poll(self):
                return self.returncode

            def wait(self, timeout=None):
                self.reaped = True
                self.returncode = -9
                return -9

        popen = DirectChildPopen()
        sigkilled = []

        def fake_killpg(pgid, sig):
            if sig == getattr(signal, "SIGKILL", 9):
                sigkilled.append(pgid)
                return None
            if sig == 0:
                if not popen.reaped:
                    return None
                raise ProcessLookupError()

        runner = SubprocessRunner(clock=self.clock, cleanup_timeout=0.2)
        with mock.patch("dispatcher.os.name", "posix"), \
             mock.patch("dispatcher._get_process_identity", return_value={
                 "kind": "proc_stat_starttime", "pid": 9001, "starttime": "1", "pgid": 9001
             }), \
             mock.patch("dispatcher.os.killpg", create=True, side_effect=fake_killpg):
            handle = ProcessHandle(
                popen, ["fake"], None, started=0.0, deadline=10.0, runner=runner)
            confirmed = handle.cancel(timeout=0.2)
        self.assertTrue(sigkilled)
        self.assertTrue(popen.reaped)
        self.assertTrue(confirmed)
        self.assertTrue(handle.tree_confirmed)


class FailClose1DispatcherTest(unittest.TestCase):
    """Regressions for ORCH-FAILCLOSE-1 dispatcher fail-closed contracts."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.db = self.root / "tasks.db"
        self.clock = FixedClock(now=0.0)
        self.store = TaskStore(self.db, clock=self.clock)
        self.worktrees = {name: str(self.root / "wt" / name)
                          for name in ("codex", "gemini", "nemotron", "flash")}
        for path in self.worktrees.values():
            Path(path).mkdir(parents=True)
        self.config = Config(
            worktrees=self.worktrees, global_concurrency=2,
            per_runtime_concurrency={"codex": 1, "gemini": 1,
                                     "nemotron": 1, "flash": 1},
            lease_seconds=1.0, cycle_limit=5, max_cycles=5,
            cooldown_seconds={"rate_limit": 5.0, "implementation": 2.0,
                              "temporary_outage": 2.0, "infrastructure": 2.0},
            log_limit=1024, cleanup_timeout=0.5,
        )

    def tearDown(self):
        if getattr(self, "rival", None) is not None:
            self.rival.close()
        self.store.close()
        self.directory.cleanup()

    def add(self, task_id, acceptance=None):
        self.store.add_task(task_id, "flash", task_id.upper(),
                            prompt=f"PROMPT {task_id}",
                            acceptance=["accept", task_id] if acceptance is None else acceptance)

    def _rival(self):
        self.rival = TaskStore(self.db, clock=self.clock)
        self.rival.db.execute("PRAGMA busy_timeout = 10")
        return self.rival

    def test_fc01_provider_launch_is_atomic_and_rechecks_expiry(self):
        self.add("a")
        self.add("b")
        saw_lock = []
        case = self

        class LockProbeRunner(FakeRunner):
            def start(self, argv, cwd=None, input=None, timeout=None):
                saw_lock.append(self_dispatcher.store.db.in_transaction)
                if len(saw_lock) == 1:
                    with case.assertRaises((sqlite3.OperationalError, ConflictError)):
                        rival.claim_attempt(
                            "a", new_token(), runtime="flash",
                            worktree=case.worktrees["flash"],
                            lease_until=10.0, now=0.0)
                return super().start(argv, cwd=cwd, input=input, timeout=timeout)

        rival = self._rival()
        runner = LockProbeRunner()
        runner.script["PROMPT a"] = ok_result({"v": 1})
        self_dispatcher = Dispatcher(self.store, self.config, runner, self.clock)
        self_dispatcher.sleep = lambda _: None
        self_dispatcher.run_once()
        self.assertEqual(saw_lock[:1], [True])
        self.assertEqual(self.store.get_task("a")["result"], {"v": 1})

        # Expiry during spawn: the claim is rolled back and the live handle is
        # cancelled rather than silently lost.
        self.clock.t = 50.0
        expiry_runner = FakeRunner()
        tokens = []

        def start_expire(argv, cwd=None, input=None, timeout=None):
            self.clock.t = 52.0
            handle = FakeHandle("PROMPT b", ok_result({"v": 2}), argv, cwd, input, True)
            expiry_runner.started.append(handle)
            return handle

        expiry_runner.start = start_expire
        d2 = Dispatcher(self.store, self.config, expiry_runner, self.clock)
        d2.sleep = lambda _: None
        d2.tick(max_dispatches=1)
        self.assertIsNone(self.store.get_task("b")["active_attempt_id"])
        self.assertEqual(len(expiry_runner.cancelled), 1)

    def test_fc01_acceptance_launch_is_fenced_inside_write_lock(self):
        self.add("acc")
        saw_lock = []
        case = self

        class DeferredAccRunner(FakeRunner):
            def start_check(self, argv, cwd=None, timeout=None):
                saw_lock.append(self_dispatcher.store.db.in_transaction)
                with case.assertRaises((sqlite3.OperationalError, ConflictError)):
                    rival.claim_attempt(
                        "acc", new_token(), runtime="flash",
                        worktree=case.worktrees["flash"],
                        lease_until=10.0, now=0.0)
                return FakeHandle("acc", ProcessResult(0), argv, cwd, None, False)

        rival = self._rival()
        runner = DeferredAccRunner()
        runner.script["PROMPT acc"] = ok_result({"v": 7})
        self_dispatcher = Dispatcher(self.store, self.config, runner, self.clock)
        self_dispatcher.sleep = lambda _: None
        self_dispatcher.tick()
        self.assertEqual(saw_lock, [True])
        attempt = self.store.attempts("acc")[0]
        self.assertEqual(attempt["state"], "accepting")
        self.assertEqual(attempt["acceptance_command"], ["accept", "acc"])

    def test_fc03_recovery_never_signals_an_unowned_pid(self):
        self.add("old")
        tok = new_token()
        wt = self.worktrees["flash"]
        self.store.claim_attempt("old", tok, runtime="flash", worktree=wt,
                                 lease_until=1.0, now=0.0)
        ident = {"kind": "win32_creation_time", "pid": 555, "creation_time": 11}
        self.store.set_attempt_pid(tok, 555, identity=ident)
        self.clock.t = 2.0
        dispatcher = Dispatcher(self.store, self.config, FakeRunner(), self.clock)
        with mock.patch("dispatcher.os.name", "nt"), \
             mock.patch("dispatcher._get_process_identity", return_value=ident), \
             mock.patch("dispatcher._is_pid_alive", return_value=True), \
             mock.patch("dispatcher.subprocess.Popen") as popen, \
             mock.patch("dispatcher.os.killpg", create=True) as killpg:
            self.assertEqual(dispatcher.recover(), ["old"])
        popen.assert_not_called()
        killpg.assert_not_called()
        self.assertEqual(self.store.worktree_state(wt)["state"],
                         "needs_reconciliation")

    def test_fc06_finalize_performs_no_writes_and_launches_no_acceptance(self):
        self.add("s")
        tok = new_token()
        wt = self.worktrees["flash"]
        self.store.claim_attempt("s", tok, runtime="flash", worktree=wt,
                                 lease_until=100.0, now=0.0)
        seen_timeouts = []
        cancelled = []

        class CompletingRunner:
            def poll(self, handle, timeout=None):
                return ok_result({"v": 1})

            def start_check(self, argv, cwd=None, timeout=None):
                seen_timeouts.append(timeout)
                return object()

            def cancel(self, handle, token=None, timeout=None):
                cancelled.append(token)
                return True

        class CountingConn:
            def __init__(self, inner):
                self._inner = inner
                self.begins = []

            def execute(self, sql, *args, **kwargs):
                if sql.strip().upper().startswith(("BEGIN IMMEDIATE", "BEGIN EXCLUSIVE")):
                    self.begins.append(sql)
                return self._inner.execute(sql, *args, **kwargs)

            def __getattr__(self, name):
                return getattr(self._inner, name)

        counting = CountingConn(self.store.db)
        self.store.db = counting
        try:
            dispatcher = Dispatcher(self.store, self.config, CompletingRunner(), self.clock)
            dispatcher.handles[tok] = InFlight(tok, "s", "flash", wt, object())
            report = dispatcher.finalize(timeout=0.05)
        finally:
            self.store.db = counting._inner
        self.assertEqual(seen_timeouts, [])
        self.assertEqual(counting.begins, [])
        # The completing provider is only reaped; no acceptance starts.
        self.assertEqual(report["drained"], 1)
        self.assertEqual(cancelled, [])
        task = self.store.get_task("s", related=True)
        self.assertEqual(task["active_attempt_id"], tok)
        self.assertEqual(task["attempts"][0]["state"], "running")
        self.assertEqual(self.store.worktree_state(wt)["state"], "held")

    def test_fc06_stopped_tick_starts_no_recovery_write(self):
        self.add("stopped")
        tok = new_token()
        self.store.claim_attempt("stopped", tok, runtime="flash",
                                 worktree=self.worktrees["flash"],
                                 lease_until=1.0, now=0.0)
        self.clock.t = 2.0
        dispatcher = Dispatcher(self.store, self.config, FakeRunner(), self.clock)
        dispatcher.stop()
        begins = []

        def trace(sql):
            if sql.strip().upper().startswith(("BEGIN IMMEDIATE", "BEGIN EXCLUSIVE")):
                begins.append(sql)

        self.store.db.set_trace_callback(trace)
        try:
            report = dispatcher.tick()
        finally:
            self.store.db.set_trace_callback(None)
        self.assertEqual(report["started"], 0)
        self.assertEqual(begins, [])
        self.assertEqual(self.store.attempts("stopped")[0]["state"], "running")

    def test_fc07_actionable_error_priority_and_strict_top_level_status(self):
        stream = "\n".join([
            json.dumps({"type": "error", "error": "backend"}),
            json.dumps({"type": "error", "error": {"status": 429, "message": "quota"}}),
            json.dumps({"type": "text", "part": {
                "text": json.dumps({"answer": 42})}}),
            json.dumps({"type": "error", "error": "backend again"}),
        ])
        parsed = parse_provider_result("flash", stream)
        self.assertIsNotNone(parsed.error_structured)
        self.assertEqual(classify_failure(structured=parsed.error_structured),
                         "rate_limit")
        self.assertIsNone(parsed.structured)
        self.assertEqual(classify_failure(
            structured={"status": None, "status_code": 503}), "temporary_outage")
        self.assertEqual(classify_failure(structured={"code": 429}), "rate_limit")
        self.assertEqual(classify_failure(
            structured={"status": True, "status_code": 503.0}), "implementation")

        refusal_stream = "\n".join([
            json.dumps({"type": "error", "error": {"code": "scope_refusal"}}),
            json.dumps({"type": "error", "error": "backend"}),
        ])
        refusal = parse_provider_result("flash", refusal_stream)
        self.assertEqual(classify_failure(structured=refusal.error_structured),
                         "scope_refusal")

    def test_fc09_unknown_pid_is_never_signalled_and_cleanup_has_one_deadline(self):
        from dispatcher import _terminate_tree

        win_ident = {"kind": "win32_creation_time", "pid": 555, "creation_time": 11}
        with mock.patch("dispatcher._get_process_identity",
                        return_value=win_ident), \
             mock.patch("dispatcher._is_pid_alive", return_value=True), \
             mock.patch("dispatcher.subprocess.Popen") as popen:
            self.assertFalse(_terminate_tree(555, 1.0, expected_identity=win_ident))
        popen.assert_not_called()

        posix_ident = {"kind": "proc_stat_starttime", "pid": 777,
                       "starttime": "1", "pgid": 777}
        with mock.patch("dispatcher.os.name", "posix"), \
             mock.patch("dispatcher._get_process_identity",
                        return_value=posix_ident), \
             mock.patch("dispatcher.os.getpgid", create=True, return_value=777), \
             mock.patch("dispatcher.os.getpgrp", create=True, return_value=1), \
             mock.patch("dispatcher.os.killpg", create=True) as killpg:
            self.assertFalse(_terminate_tree(777, 1.0,
                                             expected_identity=posix_ident))
        killpg.assert_not_called()

    def test_fc51_registration_failure_keeps_and_cancels_live_acceptance_handle(self):
        self.add("r5")
        tok = new_token()
        wt = self.worktrees["flash"]
        self.store.claim_attempt("r5", tok, runtime="flash", worktree=wt,
                                 lease_until=100.0, now=0.0)

        class AsyncAccRunner(FakeRunner):
            def start_check(self, argv, cwd=None, timeout=None):
                handle = FakeHandle("acc", ProcessResult(0), argv, cwd, None, True)
                handle.pid = 99999
                handle._process_identity = {
                    "kind": "test", "pid": 99999, "creation_time": 1}
                self.started.append(handle)
                return handle

        runner = AsyncAccRunner()
        dispatcher = Dispatcher(self.store, self.config, runner, self.clock)
        provider_handle = FakeHandle(
            "PROMPT r5", ok_result({"v": 1}), ["fake"], wt, None, True)
        dispatcher.handles[tok] = InFlight(
            tok, "r5", "flash", wt, provider_handle)
        original = self.store.set_attempt_pid

        def busy(*args, **kwargs):
            raise sqlite3.OperationalError("database is locked")

        self.store.set_attempt_pid = busy
        try:
            dispatcher._collect()
        except sqlite3.OperationalError:
            pass
        finally:
            self.store.set_attempt_pid = original
        self.assertEqual(len(runner.started), 1)
        self.assertIn(runner.started[0], [item[0] for item in runner.cancelled])
        self.assertEqual(self.store.get_task("r5")["active_attempt_id"], tok)


class FailClose2DispatcherTest(unittest.TestCase):
    """Independent residuals from Codex ORCH-FAILCLOSE-REVIEW."""

    setUp = FailClose1DispatcherTest.setUp
    tearDown = FailClose1DispatcherTest.tearDown
    add = FailClose1DispatcherTest.add
    _rival = FailClose1DispatcherTest._rival

    def test_fc2_01_db_failure_holds_worktree_until_cleanup_is_confirmed(self):
        self.add("a")
        self.add("b")
        rival = self._rival()

        class FlakyCancelRunner(FakeRunner):
            def __init__(self):
                super().__init__()
                self.cancel_ok = False

            def start(self, argv, cwd=None, input=None, timeout=None):
                handle = super().start(argv, cwd=cwd, input=input, timeout=timeout)
                handle.pid = 99123
                handle._process_identity = {"kind": "test", "pid": 99123}
                return handle

            def cancel(self, handle, token=None, timeout=None):
                self.cancelled.append((handle, token))
                return self.cancel_ok

        runner = FlakyCancelRunner()
        dispatcher = Dispatcher(self.store, self.config, runner, self.clock)
        original = self.store.set_attempt_pid
        self.store.set_attempt_pid = mock.Mock(side_effect=sqlite3.OperationalError("database is locked"))
        try:
            dispatcher._start(self.store.get_task("a"), 0.0)
        finally:
            self.store.set_attempt_pid = original
        self.assertEqual(len(runner.started), 1)
        self.assertEqual(len(runner.cancelled), 1)
        token = next(iter(dispatcher.handles))
        with self.assertRaises(ConflictError):
            rival.claim_attempt(
                "b", new_token(), runtime="flash", worktree=self.worktrees["flash"],
                lease_until=10.0, now=0.0)
        runner.cancel_ok = True
        self.assertTrue(dispatcher._drop(token, timeout=0.1))
        rival.claim_attempt(
            "b", new_token(), runtime="flash", worktree=self.worktrees["flash"],
            lease_until=10.0, now=0.0)

    def test_fc2_02_synchronous_acceptance_is_not_executed(self):
        self.add("sync")
        runner = FakeRunner()
        runner.start_check = None  # Deliberately supports only synchronous check().
        runner.script["PROMPT sync"] = ok_result({"answer": 42})
        dispatcher = Dispatcher(self.store, self.config, runner, self.clock)
        dispatcher.tick()
        self.assertEqual(runner.checks, [])
        attempt = self.store.attempts("sync")[0]
        self.assertEqual(attempt["state"], "accepting")
        self.assertIsNone(self.store.get_task("sync")["result"])

    def test_fc2_03_reconfigured_acceptance_command_is_not_selected(self):
        self.add("bound", acceptance=["check-a"])
        token = new_token()
        wt = self.worktrees["flash"]
        self.store.claim_attempt(
            "bound", token, runtime="flash", worktree=wt,
            acceptance_command=["check-a"], lease_until=100.0, now=0.0)
        self.store.configure("bound", acceptance=["check-b"])

        class DeferredAccRunner(FakeRunner):
            def start_check(self, argv, cwd=None, timeout=None):
                self.checks.append((argv, cwd))
                return FakeHandle("acc", ProcessResult(0), argv, cwd, None, False)

        runner = DeferredAccRunner()
        dispatcher = Dispatcher(self.store, self.config, runner, self.clock)
        provider = FakeHandle("PROMPT bound", ok_result({"answer": 42}), ["fake"], wt, None, True)
        dispatcher.handles[token] = InFlight(token, "bound", "flash", wt, provider)
        dispatcher._collect()
        self.assertEqual([argv for argv, _cwd in runner.checks], [["check-a"]])
        self.assertEqual(self.store.attempt_by_token(token)["acceptance_command"], ["check-a"])

    def test_fc2_04_stop_after_terminal_commit_starts_no_further_write(self):
        self.add("stop")
        token = new_token()
        wt = self.worktrees["flash"]
        self.store.claim_attempt("stop", token, runtime="flash", worktree=wt,
                                 lease_until=100.0, now=0.0)
        dispatcher = Dispatcher(self.store, self.config, FakeRunner(), self.clock)
        original = self.store.record_terminal
        begins_after_stop = []

        def record_and_stop(*args, **kwargs):
            recorded = original(*args, **kwargs)
            dispatcher.stop()
            return recorded

        self.store.record_terminal = record_and_stop
        self.store.db.set_trace_callback(
            lambda sql: begins_after_stop.append(sql)
            if dispatcher.stopped and sql.strip().upper().startswith(
                ("BEGIN IMMEDIATE", "BEGIN EXCLUSIVE")) else None)
        try:
            provider = FakeHandle("PROMPT stop", failure_result(returncode=1, stdout="bad"), ["fake"], wt, None, True)
            dispatcher.handles[token] = InFlight(token, "stop", "flash", wt, provider)
            dispatcher._collect()
        finally:
            self.store.db.set_trace_callback(None)
            self.store.record_terminal = original
        self.assertEqual(begins_after_stop, [])
        self.assertEqual(self.store.attempt_by_token(token)["state"], "accepting")

    def test_fc2_05_posix_automatic_launch_and_reaped_group_signal_are_refused(self):
        runner = SubprocessRunner(clock=self.clock)
        with mock.patch("dispatcher.os.name", "posix"), \
             mock.patch("dispatcher.subprocess.Popen") as popen:
            with self.assertRaises(OSError):
                runner.start(["python", "-c", "pass"], timeout=0.1)
        popen.assert_not_called()

        from dispatcher import ProcessHandle

        class ReapedPopen:
            pid = 9123
            stdin = None
            stdout = None
            stderr = None
            returncode = -9

            def poll(self):
                return self.returncode

        with mock.patch("dispatcher.os.name", "posix"), \
             mock.patch("dispatcher.os.killpg", create=True) as killpg:
            handle = ProcessHandle(
                ReapedPopen(), ["fake"], None, started=0.0, deadline=1.0,
                runner=runner)
            self.assertFalse(handle.cancel(timeout=0.1))
        killpg.assert_not_called()

    def test_fc2_06_zero_budget_owned_cleanup_does_no_new_operation(self):
        from dispatcher import ProcessHandle, _WinJob

        job = object.__new__(_WinJob)
        job.handle = 123
        native = mock.Mock()
        with mock.patch("dispatcher._kernel32", native):
            self.assertFalse(job.terminate(timeout=0.0))
        native.TerminateJobObject.assert_not_called()

        class PollPopen:
            pid = 555
            stdin = None
            stdout = None
            stderr = None
            returncode = None

            def __init__(self):
                self.polls = 0

            def poll(self):
                self.polls += 1
                return self.returncode

        class Job:
            def __init__(self):
                self.handle = 999
                self.closed = False

            def close(self):
                self.closed = True
                self.handle = None

        popen = PollPopen()
        owned_job = Job()
        runner = SubprocessRunner(clock=self.clock)
        with mock.patch("dispatcher.os.name", "nt"):
            handle = ProcessHandle(
                popen, ["fake"], None, started=0.0, deadline=1.0,
                runner=runner, job=owned_job)
            self.assertFalse(handle.cancel(timeout=0.0))
        self.assertEqual(popen.polls, 0)
        self.assertFalse(owned_job.closed)

    def test_fc2_07_post_popen_construction_failure_reaps_owned_child(self):
        from dispatcher import ProcessHandle

        class RawPopen:
            def __init__(self):
                self.pid = 8123
                self._handle = 77
                self.stdin = None
                self.stdout = None
                self.stderr = None
                self.returncode = None
                self.killed = False
                self.waited = False

            def kill(self):
                self.killed = True
                self.returncode = -9

            def wait(self, timeout=None):
                self.waited = True
                return self.returncode

        class OwnedJob:
            def __init__(self):
                self.handle = 999
                self.closed = False

            def assign(self, _handle):
                return True

            def close(self):
                self.closed = True
                self.handle = None

        raw = RawPopen()
        job = OwnedJob()
        runner = SubprocessRunner(clock=self.clock)
        with mock.patch("dispatcher.os.name", "nt"), \
             mock.patch("dispatcher._WinJob", return_value=job), \
             mock.patch("dispatcher._ntdll") as ntdll, \
             mock.patch("dispatcher.subprocess.Popen", return_value=raw), \
             mock.patch("dispatcher.ProcessHandle", side_effect=RuntimeError("reader start failed")):
            with self.assertRaises(RuntimeError):
                runner.start(["python"], timeout=0.1)
        self.assertTrue(raw.killed)
        self.assertTrue(raw.waited)
        self.assertTrue(job.closed)


class FailClose3DispatcherTest(unittest.TestCase):
    """Final boundary cases from independent lifecycle verification."""

    setUp = FailClose1DispatcherTest.setUp
    tearDown = FailClose1DispatcherTest.tearDown
    add = FailClose1DispatcherTest.add
    _rival = FailClose1DispatcherTest._rival

    def test_fc3_01_database_alias_uses_one_lock_namespace(self):
        alias = f"{self.root}/./tasks.db"
        other = TaskStore(alias, clock=self.clock)
        try:
            self.assertEqual(self.store._lock_root, other._lock_root)
        finally:
            other.close()

    def test_fc3_02_store_close_does_not_release_unconfirmed_lock(self):
        self.add("a")
        self.add("b")
        token = new_token()
        wt = self.worktrees["flash"]
        self.store._acquire_worktree_lock(wt, token)
        self.store.close()
        rival = self._rival()
        with self.assertRaises(ConflictError):
            rival.claim_attempt("b", new_token(), runtime="flash", worktree=wt,
                                lease_until=100.0, now=0.0)
        self.store.release_launch_lock(wt, token)

    def test_fc3_03_delayed_acceptance_begin_cannot_cross_deadline(self):
        self.add("deadline")
        token = new_token()
        wt = self.worktrees["flash"]
        self.store.claim_attempt("deadline", token, runtime="flash", worktree=wt,
                                 acceptance_command=["accept", "deadline"],
                                 lease_until=100.0, now=0.0)
        class DeferredRunner(FakeRunner):
            def start_check(self, argv, cwd=None, timeout=None):
                self.checks.append((argv, cwd))
                return FakeHandle("acc", ProcessResult(0), argv, cwd, None, False)

        runner = DeferredRunner()
        dispatcher = Dispatcher(self.store, self.config, runner, self.clock)
        begins = []

        def delay_acceptance_begin(sql):
            norm = sql.strip().upper()
            if norm.startswith(("BEGIN IMMEDIATE", "BEGIN EXCLUSIVE")):
                begins.append(sql)
                if len(begins) == 2:
                    time.sleep(0.03)

        self.store.db.set_trace_callback(delay_acceptance_begin)
        try:
            inflight = InFlight(token, "deadline", "flash", wt, object())
            dispatcher._ingest(inflight, ok_result({"answer": 42}), 0.0,
                               deadline=time.monotonic() + 0.005)
        finally:
            self.store.db.set_trace_callback(None)
        self.assertEqual(runner.checks, [])
        self.assertIsNone(self.store.attempt_by_token(token)["pid"])

    def test_fc3_04_stop_skips_pending_lease_renewal(self):
        self.add("first")
        self.add("second")
        first, second = new_token(), new_token()
        wt = self.worktrees["flash"]
        wt_second = self.worktrees["codex"]
        for task_id, token, worktree in (("first", first, wt), ("second", second, wt_second)):
            self.store.claim_attempt(task_id, token, runtime="flash", worktree=worktree,
                                     lease_until=100.0, now=0.0)
        dispatcher = Dispatcher(self.store, self.config, FakeRunner(), self.clock)
        original = self.store.record_terminal
        begins_after_stop = []

        def record_and_stop(*args, **kwargs):
            recorded = original(*args, **kwargs)
            dispatcher.stop()
            return recorded

        self.store.record_terminal = record_and_stop
        self.store.db.set_trace_callback(
            lambda sql: begins_after_stop.append(sql)
            if dispatcher.stopped and sql.strip().upper().startswith(
                ("BEGIN IMMEDIATE", "BEGIN EXCLUSIVE")) else None)
        ready = FakeHandle("first", ok_result({"answer": 42}), ["fake"], wt, None, True)
        waiting = FakeHandle("second", ok_result({"answer": 42}), ["fake"], wt, None, False)
        dispatcher.handles[first] = InFlight(first, "first", "flash", wt, ready)
        dispatcher.handles[second] = InFlight(second, "second", "flash", wt_second, waiting)
        try:
            dispatcher._collect_waiting(timeout=0.05)
        finally:
            self.store.db.set_trace_callback(None)
            self.store.record_terminal = original
        self.assertEqual(begins_after_stop, [])

    def test_fc3_05_unconfirmed_result_remains_owned_for_drain(self):
        self.add("pending")
        token = new_token()
        wt = self.worktrees["flash"]
        self.store.claim_attempt("pending", token, runtime="flash", worktree=wt,
                                 lease_until=100.0, now=0.0)

        class UnconfirmedRunner:
            def poll(self, handle, timeout=None):
                return ProcessResult(124, tree_confirmed=False)

            def cancel(self, handle, token=None, timeout=None):
                return False

        dispatcher = Dispatcher(self.store, self.config, UnconfirmedRunner(), self.clock)
        dispatcher.handles[token] = InFlight(token, "pending", "flash", wt, object())
        dispatcher._collect(publish=False)
        self.assertIn(token, dispatcher.handles)
        report = dispatcher.finalize(timeout=0.01)
        self.assertEqual(report["remaining"], 1)

    def test_fc3_06_job_termination_does_not_query_after_deadline(self):
        from dispatcher import _WinJob

        job = object.__new__(_WinJob)
        job.handle = 123
        job.active_count = mock.Mock(return_value=1)
        native = mock.Mock()
        with mock.patch("dispatcher._kernel32", native), \
             mock.patch("dispatcher.time.monotonic", side_effect=[0.0, 0.0, 0.02, 0.02, 0.02]):
            self.assertFalse(job.terminate(timeout=0.001))
        job.active_count.assert_not_called()

    def test_fc3_07_unconfirmed_cancel_can_confirm_and_close_later(self):
        from dispatcher import ProcessHandle

        class Popen:
            pid = 9812
            stdin = None
            stdout = None
            stderr = None
            returncode = -9

            def poll(self):
                return self.returncode

        class Job:
            def __init__(self):
                self.handle = 999
                self.closed = False

            def active_count(self):
                return 0

            def close(self):
                self.closed = True
                self.handle = None

        job = Job()
        runner = SubprocessRunner(clock=self.clock)
        with mock.patch("dispatcher.os.name", "nt"):
            handle = ProcessHandle(Popen(), ["fake"], None, 0.0, 1.0, runner, job=job)
            handle._cancelled = True
            handle._cancel_confirmed = False
            self.assertTrue(handle.cancel(timeout=0.1))
        self.assertTrue(job.closed)

    def test_fc3_08_native_resume_failure_cleans_suspended_child(self):
        class RawPopen:
            def __init__(self):
                self.pid = 8123
                self._handle = 77
                self.stdin = None
                self.stdout = None
                self.stderr = None
                self.returncode = None
                self.killed = False
                self.waited = False

            def kill(self):
                self.killed = True
                self.returncode = -9

            def wait(self, timeout=None):
                self.waited = True
                return self.returncode

        class OwnedJob:
            def __init__(self):
                self.handle = 999
                self.closed = False

            def assign(self, _handle):
                return True

            def close(self):
                self.closed = True
                self.handle = None

        raw = RawPopen()
        job = OwnedJob()
        runner = SubprocessRunner(clock=self.clock)
        with mock.patch("dispatcher.os.name", "nt"), \
             mock.patch("dispatcher._WinJob", return_value=job), \
             mock.patch("dispatcher._ntdll") as ntdll, \
             mock.patch("dispatcher.subprocess.Popen", return_value=raw):
            ntdll.NtResumeProcess.return_value = -1073741790
            with self.assertRaises(OSError):
                runner.start(["python"], timeout=0.1)
        self.assertTrue(raw.killed)
        self.assertTrue(raw.waited)
        self.assertTrue(job.closed)


class FailClose4DispatcherTest(unittest.TestCase):
    """URI, publication and cancellation cases from final independent review."""

    setUp = FailClose1DispatcherTest.setUp
    tearDown = FailClose1DispatcherTest.tearDown
    add = FailClose1DispatcherTest.add
    _rival = FailClose1DispatcherTest._rival

    def test_fc4_01_sqlite_uri_shares_lock_namespace(self):
        other = TaskStore(self.db.as_uri() + "?mode=rw", clock=self.clock)
        try:
            self.assertEqual(self.store._lock_root, other._lock_root)
        finally:
            other.close()

    def _accepting(self, task_id="accept"):
        self.add(task_id)
        token = new_token()
        wt = self.worktrees["flash"]
        self.store.claim_attempt(
            task_id, token, runtime="flash", worktree=wt,
            acceptance_command=["accept", task_id], lease_until=100.0, now=0.0)
        self.store.record_terminal(
            token, result=ok_result({"answer": 42}), now=0.0,
            acceptance_command=["accept", task_id])
        inflight = InFlight(
            token, task_id, "flash", wt, object(), phase="accepting",
            structured={"answer": 42}, acceptance_cmd=["accept", task_id])
        return token, wt, inflight

    def test_fc4_02_stop_at_acceptance_renewal_blocks_publication(self):
        token, _wt, inflight = self._accepting("stop-publish")
        dispatcher = Dispatcher(self.store, self.config, FakeRunner(), self.clock)
        begins_after_stop = []
        self.store.db.set_trace_callback(
            lambda sql: begins_after_stop.append(sql)
            if dispatcher.stopped and sql.strip().upper().startswith(
                ("BEGIN IMMEDIATE", "BEGIN EXCLUSIVE")) else None)
        original = self.store.renew_lease

        def renew_and_stop(*args, **kwargs):
            renewed = original(*args, **kwargs)
            dispatcher.stop()
            return renewed

        self.store.renew_lease = renew_and_stop
        try:
            dispatcher._finish_acceptance(
                inflight, ProcessResult(0, stdout="accepted"), 0.0)
        finally:
            self.store.renew_lease = original
            self.store.db.set_trace_callback(None)
        self.assertEqual(begins_after_stop, [])
        self.assertIsNone(self.store.get_task("stop-publish")["result"])

    def test_fc4_03_acceptance_poll_after_deadline_does_not_publish(self):
        token, wt, inflight = self._accepting("deadline-publish")

        class SlowPollRunner:
            def poll(self, handle, timeout=None):
                time.sleep(0.03)
                return ProcessResult(0, stdout="accepted")

        dispatcher = Dispatcher(self.store, self.config, SlowPollRunner(), self.clock)
        dispatcher.handles[token] = inflight
        dispatcher._collect_waiting(timeout=0.005)
        self.assertIsNone(self.store.get_task("deadline-publish")["result"])
        self.assertEqual(self.store.attempt_by_token(token)["state"], "accepting")

    def test_fc4_04_cancel_retry_reissues_termination(self):
        from dispatcher import ProcessHandle

        class Popen:
            pid = 9812
            stdin = None
            stdout = None
            stderr = None
            returncode = None

            def poll(self):
                return self.returncode

            def wait(self, timeout=None):
                self.returncode = -9
                return -9

        class Job:
            def __init__(self):
                self.handle = 999
                self.calls = 0
                self.closed = False

            def active_count(self):
                return 0 if self.calls >= 2 else 1

            def terminate(self, timeout=1.0):
                self.calls += 1
                return self.calls >= 2

            def close(self):
                self.closed = True
                self.handle = None

        job = Job()
        runner = SubprocessRunner(clock=self.clock)
        with mock.patch("dispatcher.os.name", "nt"):
            handle = ProcessHandle(Popen(), ["fake"], None, 0.0, 1.0, runner, job=job)
            self.assertFalse(handle.cancel(timeout=0.1))
            self.assertTrue(handle.cancel(timeout=0.1))
        self.assertEqual(job.calls, 2)
        self.assertTrue(job.closed)

    def test_fc4_05_cancel_deadline_blocks_fresh_poll_and_retry_operations(self):
        from dispatcher import ProcessHandle

        class Popen:
            pid = 9812
            stdin = None
            stdout = None
            stderr = None
            returncode = None

            def __init__(self):
                self.polls = 0

            def poll(self):
                self.polls += 1
                return self.returncode

        class Job:
            def __init__(self):
                self.handle = 999
                self.queries = 0
                self.closed = False

            def active_count(self):
                self.queries += 1
                return 1

            def terminate(self, timeout=1.0):
                time.sleep(0.02)
                return False

            def close(self):
                self.closed = True
                self.handle = None

        popen = Popen()
        job = Job()
        runner = SubprocessRunner(clock=self.clock)
        with mock.patch("dispatcher.os.name", "nt"):
            handle = ProcessHandle(popen, ["fake"], None, 0.0, 1.0, runner, job=job)
            self.assertFalse(handle.cancel(timeout=0.001))
            polls = popen.polls
            queries = job.queries
            self.assertFalse(handle.cancel(timeout=0.0))
        self.assertLessEqual(polls, 1)
        self.assertEqual(popen.polls, polls)
        self.assertEqual(job.queries, queries)
        self.assertFalse(job.closed)


class FailClose5DispatcherTest(unittest.TestCase):
    """URI query and post-poll deadline regressions."""

    setUp = FailClose1DispatcherTest.setUp
    tearDown = FailClose1DispatcherTest.tearDown
    add = FailClose1DispatcherTest.add
    _rival = FailClose1DispatcherTest._rival

    def test_fc5_01_unrelated_uri_parameter_does_not_mark_memory_database(self):
        other = TaskStore(self.db.as_uri() + "?mode=rw&review=mode=memory", clock=self.clock)
        try:
            self.assertEqual(self.store._lock_root, other._lock_root)
        finally:
            other.close()

    def test_fc5_02_collection_does_not_renew_after_deadline(self):
        self.add("slow")
        token = new_token()
        wt = self.worktrees["flash"]
        self.store.claim_attempt("slow", token, runtime="flash", worktree=wt,
                                 lease_until=100.0, now=0.0)

        class SlowPollRunner:
            def poll(self, handle, timeout=None):
                time.sleep(0.02)
                return None

        dispatcher = Dispatcher(self.store, self.config, SlowPollRunner(), self.clock)
        dispatcher.handles[token] = InFlight(token, "slow", "flash", wt, object())
        begins = []
        self.store.db.set_trace_callback(
            lambda sql: begins.append(sql)
            if sql.strip().upper().startswith(("BEGIN IMMEDIATE", "BEGIN EXCLUSIVE")) else None)
        try:
            dispatcher._collect_waiting(timeout=0.005)
        finally:
            self.store.db.set_trace_callback(None)
        self.assertEqual(begins, [])

    def test_fc5_03_initial_poll_expiry_blocks_job_query_and_close(self):
        from dispatcher import ProcessHandle

        class Popen:
            pid = 9812
            stdin = None
            stdout = None
            stderr = None
            returncode = 0

            def poll(self):
                return self.returncode

        class Job:
            def __init__(self):
                self.handle = 999
                self.queries = 0
                self.closed = False

            def active_count(self):
                self.queries += 1
                return 1

            def terminate(self, timeout=1.0):
                self.queries += 1
                return False

            def close(self):
                self.closed = True
                self.handle = None

        job = Job()
        runner = SubprocessRunner(clock=self.clock)
        with mock.patch("dispatcher.os.name", "nt"), \
             mock.patch("dispatcher.time.monotonic", side_effect=[0.0, 0.0, 0.02, 0.02, 0.02]):
            handle = ProcessHandle(Popen(), ["fake"], None, 0.0, 1.0, runner, job=job)
            self.assertFalse(handle.cancel(timeout=0.001))
        self.assertEqual(job.queries, 0)
        self.assertFalse(job.closed)


class NoopPollRunner:
    """A runner whose provider poll never completes."""

    def poll(self, handle, timeout=None):
        return None


class OrchAcceptLatestDispatcherTest(unittest.TestCase):
    """LATEST-02/03/04: no write or owned-process call may start past a deadline."""

    setUp = FailClose1DispatcherTest.setUp
    tearDown = FailClose1DispatcherTest.tearDown
    add = FailClose1DispatcherTest.add

    def _running(self, task_id, token, worktree, lease_until=100.0):
        self.add(task_id)
        self.store.claim_attempt(
            task_id, token, runtime="flash", worktree=worktree,
            lease_until=lease_until, now=0.0)

    def test_latest_02_late_successful_poll_starts_no_terminal_write(self):
        token = new_token()
        wt = self.worktrees["flash"]
        self._running("late-terminal", token, wt)

        class LateSuccessRunner:
            def poll(self, handle, timeout=None):
                time.sleep(0.03)
                return ok_result({"answer": 42})

        dispatcher = Dispatcher(self.store, self.config, LateSuccessRunner(), self.clock)
        dispatcher.handles[token] = InFlight(token, "late-terminal", "flash", wt, object())
        writes = []
        self.store.db.set_trace_callback(
            lambda sql: writes.append(sql)
            if sql.strip().upper().startswith(("BEGIN IMMEDIATE", "BEGIN EXCLUSIVE")) else None)
        try:
            dispatcher._collect_waiting(timeout=0.005)
        finally:
            self.store.db.set_trace_callback(None)
        self.assertEqual(writes, [])
        self.assertEqual(self.store.attempt_by_token(token)["state"], "running")
        self.assertIsNone(self.store.get_task("late-terminal")["result"])

    def test_latest_03_collection_deadline_bounds_renewal_batch(self):
        pairs = [("renew-a", self.worktrees["flash"]),
                 ("renew-b", self.worktrees["gemini"])]
        inflights = {}
        for task_id, wt in pairs:
            token = new_token()
            self._running(task_id, token, wt)
            # The stored lease stays valid; only the tracked renewal timestamp
            # is due, so _renew(force=False) attempts a real DB renewal.
            inflights[token] = InFlight(
                token, task_id, "flash", wt, object(),
                lease_until=-1.0, last_renewed_mono=0.0)

        class NoopRunner:
            def poll(self, handle, timeout=None):
                return None

        dispatcher = Dispatcher(self.store, self.config, NoopRunner(), self.clock)
        dispatcher.handles.update(inflights)

        now = [0.0]
        statements = []
        advanced = []

        def trace(sql):
            statements.append(sql)
            if sql.strip().upper().startswith("COMMIT") and not advanced:
                advanced.append(True)
                now[0] = 0.060

        self.store.db.set_trace_callback(trace)
        try:
            with mock.patch("dispatcher.time.monotonic", side_effect=lambda: now[0]):
                dispatcher._collect_waiting(timeout=0.010)
        finally:
            self.store.db.set_trace_callback(None)
        # A bounded renewal takes every lock at BEGIN EXCLUSIVE so COMMIT
        # cannot complete after the collection deadline.
        begins = [sql for sql in statements
                  if sql.strip().upper().startswith("BEGIN EXCLUSIVE")]
        self.assertEqual(len(begins), 1)
        busy = [int(sql.strip().split("=")[1].strip()) for sql in statements
                if sql.strip().upper().startswith("PRAGMA BUSY_TIMEOUT")]
        self.assertTrue(any(value <= 10 for value in busy), busy)

    def test_latest_03_sqlite_contention_stays_in_budget_and_fails_closed(self):
        token = new_token()
        wt = self.worktrees["flash"]
        self._running("contend", token, wt)
        dispatcher = Dispatcher(self.store, self.config, NoopPollRunner(), self.clock)
        dispatcher.handles[token] = InFlight(
            token, "contend", "flash", wt, object(),
            lease_until=99.0, last_renewed_mono=0.0)

        rival = TaskStore(self.db, clock=self.clock)
        rival.db.execute("PRAGMA busy_timeout = 80")
        rival.db.execute("BEGIN IMMEDIATE")
        commits = []
        self.store.db.set_trace_callback(
            lambda sql: commits.append(sql)
            if sql.strip().upper().startswith("COMMIT") else None)
        try:
            # The busy timeout is bounded by the remaining budget, and a
            # lock conflict ends the pass instead of propagating an error.
            dispatcher._collect_waiting(timeout=0.010)
        finally:
            self.store.db.set_trace_callback(None)
            rival.db.rollback()
            rival.close()
        self.assertEqual(commits, [])
        self.assertEqual(
            self.store.attempt_by_token(token)["lease_expires_at"], 100.0)

    def test_latest_04_wait_consuming_cancel_budget_does_not_query_or_close_job(self):
        from dispatcher import ProcessHandle

        class Popen:
            pid = 9812
            stdin = None
            stdout = None
            stderr = None
            returncode = None

            def poll(self):
                return self.returncode

            def wait(self, timeout=None):
                self.returncode = 0
                return 0

        class Job:
            def __init__(self):
                self.handle = 999
                self.queries = 0
                self.closed = False

            def active_count(self):
                self.queries += 1
                return 0

            def terminate(self, timeout=1.0):
                return True

            def close(self):
                self.closed = True
                self.handle = None

        popen = Popen()
        job = Job()
        runner = SubprocessRunner(clock=self.clock)
        with mock.patch("dispatcher.os.name", "nt"), \
             mock.patch("dispatcher.time.monotonic",
                        side_effect=[0.0] * 7 + [0.020] * 10):
            handle = ProcessHandle(popen, ["fake"], None, 0.0, 1.0, runner, job=job)
            self.assertFalse(handle.cancel(timeout=0.001))
        self.assertEqual(job.queries, 0)
        self.assertFalse(job.closed)


class OrchAcceptVerifyDispatcherTest(unittest.TestCase):
    """VERIFY-02/03/04: no terminal write, lease commit or Job close may cross a deadline."""

    setUp = FailClose1DispatcherTest.setUp
    tearDown = FailClose1DispatcherTest.tearDown
    add = FailClose1DispatcherTest.add

    def test_verify_02_last_message_read_past_deadline_starts_no_terminal_write(self):
        token = new_token()
        wt = self.worktrees["codex"]
        self.store.add_task(
            "verify-late-read", "codex", "VERIFY LATE READ",
            prompt="PROMPT verify-late-read", acceptance=["accept", "verify-late-read"])
        self.store.claim_attempt(
            "verify-late-read", token, runtime="codex", worktree=wt,
            lease_until=100.0, now=0.0)
        dispatcher = Dispatcher(self.store, self.config, NoopPollRunner(), self.clock)
        inflight = InFlight(token, "verify-late-read", "codex", wt, object())
        dispatcher.handles[token] = inflight

        now = [0.0]
        original_read = dispatcher._read_last_message

        def read_and_advance(item):
            # The result is confirmed in budget, but reading LAST_MESSAGE
            # consumes it; the terminal write must not begin afterwards.
            now[0] = 0.060
            return original_read(item)

        dispatcher._read_last_message = read_and_advance
        statements = []

        def trace(sql):
            norm = sql.strip().upper()
            if norm.startswith("BEGIN IMMEDIATE") or norm.startswith("BEGIN EXCLUSIVE"):
                statements.append(norm)

        self.store.db.set_trace_callback(trace)
        try:
            with mock.patch("dispatcher.time.monotonic", side_effect=lambda: now[0]):
                dispatcher._ingest(inflight, ok_result({"answer": 42}), 0.0,
                                   deadline=0.010)
        finally:
            self.store.db.set_trace_callback(None)
        self.assertEqual(statements, [])
        self.assertEqual(self.store.attempt_by_token(token)["state"], "running")
        self.assertIsNone(self.store.get_task("verify-late-read")["result"])

    def test_verify_02_competing_writer_does_not_propagate_lock_error(self):
        token = new_token()
        wt = self.worktrees["flash"]
        self.add("verify-contend")
        self.store.claim_attempt(
            "verify-contend", token, runtime="flash", worktree=wt,
            lease_until=100.0, now=0.0)

        class ImmediateSuccessRunner:
            def poll(self, handle, timeout=None):
                return ok_result({"answer": 42})

        dispatcher = Dispatcher(
            self.store, self.config, ImmediateSuccessRunner(), self.clock)
        dispatcher.handles[token] = InFlight(
            token, "verify-contend", "flash", wt, object())

        rival = sqlite3.connect(str(self.db), check_same_thread=False, timeout=5)
        rival.execute("BEGIN IMMEDIATE")
        self.rival = rival
        statements = []

        def trace(sql):
            norm = sql.strip().upper()
            if norm.startswith(("BEGIN IMMEDIATE", "BEGIN EXCLUSIVE")):
                statements.append(norm)

        self.store.db.set_trace_callback(trace)
        try:
            # Give the contended write enough budget to reach BEGIN under full-
            # suite load; the separate late-read case covers deadline expiry.
            dispatcher._collect_waiting(timeout=0.5)
        finally:
            self.store.db.set_trace_callback(None)
            rival.rollback()
        self.assertEqual(statements, ["BEGIN EXCLUSIVE"])
        self.assertEqual(self.store.attempt_by_token(token)["state"], "running")

    def test_verify_03_reader_blocked_renewal_never_commits_after_deadline(self):
        token = new_token()
        wt = self.worktrees["flash"]
        self.add("verify-reader")
        self.store.claim_attempt(
            "verify-reader", token, runtime="flash", worktree=wt,
            lease_until=0.25, now=0.0)
        dispatcher = Dispatcher(self.store, self.config, NoopPollRunner(), self.clock)
        dispatcher.handles[token] = InFlight(
            token, "verify-reader", "flash", wt, object(),
            lease_until=-1.0, last_renewed_mono=0.0)

        # A real second connection holds a SHARED read lock. The renewal's
        # lock acquisition is signalled, and the reader is released 25 ms later
        # -- beyond the 10 ms collection budget.
        rival = sqlite3.connect(str(self.db), check_same_thread=False, timeout=5)
        rival.execute("PRAGMA busy_timeout = 5000")
        rival.execute("BEGIN")
        rival.execute("SELECT token FROM attempt").fetchall()
        self.rival = rival
        started = []

        def release_reader():
            time.sleep(0.025)
            try:
                rival.rollback()
            except sqlite3.Error:
                pass

        def trace(sql):
            if not started and sql.strip().upper().startswith("BEGIN"):
                started.append(True)
                threading.Thread(target=release_reader, daemon=True).start()

        self.store.db.set_trace_callback(trace)
        try:
            dispatcher._collect_waiting(timeout=0.010)
        finally:
            self.store.db.set_trace_callback(None)

        fresh = TaskStore(self.db, clock=self.clock)
        try:
            self.assertEqual(
                fresh.attempt_by_token(token)["lease_expires_at"], 0.25)
        finally:
            fresh.close()

    def test_verify_04_output_join_crossing_cancel_budget_keeps_job_owned(self):
        from dispatcher import ProcessHandle

        class Popen:
            pid = 9812
            stdin = None
            stdout = None
            stderr = None
            returncode = None

            def poll(self):
                return self.returncode

            def wait(self, timeout=None):
                self.returncode = 0
                return 0

        class Job:
            def __init__(self):
                self.handle = 999
                self.queries = 0
                self.closed = False

            def active_count(self):
                self.queries += 1
                return 0

            def terminate(self, timeout=1.0):
                return True

            def close(self):
                self.closed = True
                self.handle = None

        now = [0.0]

        class FakeThread:
            def join(self, timeout=None):
                now[0] = 0.020

            def is_alive(self):
                return False

        popen = Popen()
        job = Job()
        runner = SubprocessRunner(clock=self.clock)
        with mock.patch("dispatcher.os.name", "nt"), \
             mock.patch("dispatcher.time.monotonic", side_effect=lambda: now[0]):
            handle = ProcessHandle(popen, ["fake"], None, 0.0, 1.0, runner, job=job)
            handle._threads = [FakeThread()]
            self.assertFalse(handle.cancel(timeout=0.001))
        self.assertFalse(job.closed)
        self.assertIsNotNone(job.handle)
        self.assertFalse(handle._cancel_confirmed)
