"""A persistent local queue for supervised and automatically dispatched work.

The same SQLite store backs the human-supervised CLI commands (``add``,
``record``, ``ready``, ``status``) and the automatic dispatcher.  Schema
changes are additive: an existing database, including one with completed
smoke results, is migrated in place and is never rebuilt over.
"""

from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import uuid

if os.name == "nt":
    import msvcrt
else:
    import fcntl


class QueueError(Exception):
    """Base class for queue/database failures."""


class DatabaseUnavailableError(QueueError):
    """The database exists but cannot be read or migrated safely."""


class ConflictError(QueueError):
    """A scheduling miss: capacity, cooldown, worktree or ownership lost."""


class _OSWorktreeLock:
    """Non-blocking OS lock held until owned process cleanup is confirmed."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = self.path.open("a+b")
        try:
            self.handle.seek(0, os.SEEK_END)
            if self.handle.tell() == 0:
                self.handle.write(b"\0")
                self.handle.flush()
            self.handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BaseException:
            self.handle.close()
            raise

    def close(self):
        if self.handle is None:
            return
        try:
            self.handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
        finally:
            self.handle.close()
            self.handle = None

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


@dataclass
class LaunchOutcome:
    """Result of an atomic claim/revalidation + spawn + PID registration."""

    ok: bool
    handle: object = None
    reason: str | None = None
    exception: BaseException | None = None


class _LaunchAbort(Exception):
    """Internal rollback signal that carries the live handle back to the caller."""

    def __init__(self, outcome):
        super().__init__(outcome.reason or "launch aborted")
        self.outcome = outcome


class SystemClock:
    def now(self):
        return time.time()

    def monotonic(self):
        return time.monotonic()


# -1 means "use the dispatcher's configured default"; positive values are
# explicit per-task overrides.  Legacy databases keep their existing value.
TASK_COLUMNS = {
    "state": "TEXT NOT NULL DEFAULT 'pending'",
    "model": "TEXT",
    "worktree": "TEXT",
    "prompt": "TEXT",
    "acceptance": "TEXT",
    "max_attempts": "INTEGER NOT NULL DEFAULT -1",
    "created_at": "TEXT",
    "updated_at": "TEXT",
    "accepted_at": "TEXT",
    "attempts_count": "INTEGER NOT NULL DEFAULT 0",
    "active_attempt_id": "TEXT",
    "session_reference": "TEXT",
    "build_location": "TEXT",
    "last_failure_class": "TEXT",
    "last_error": "TEXT",
}
ATTEMPT_COLUMNS = {
    "runtime": "TEXT",
    "model": "TEXT",
    "worktree": "TEXT",
    "command": "TEXT",
    "prompt": "TEXT",
    "started_at": "REAL",
    "finished_at": "REAL",
    "lease_expires_at": "REAL",
    "exit_code": "INTEGER",
    "stdout": "TEXT",
    "stderr": "TEXT",
    "duration": "REAL",
    "resource": "TEXT",
    "result": "TEXT",
    "session_reference": "TEXT",
    "failure_class": "TEXT",
    "error": "TEXT",
    "acceptance_command": "TEXT",
    "acceptance_exit_code": "INTEGER",
    "acceptance_detail": "TEXT",
    "final_text": "TEXT",
    "pid": "INTEGER",
    "pid_identity": "TEXT",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS task (
    id TEXT PRIMARY KEY NOT NULL,
    agent TEXT NOT NULL,
    objective TEXT NOT NULL,
    result TEXT,
    recorded_at TEXT
);
CREATE TABLE IF NOT EXISTS dependency (
    task_id TEXT REFERENCES task(id),
    prerequisite TEXT REFERENCES task(id),
    PRIMARY KEY (task_id, prerequisite),
    CHECK (task_id != prerequisite)
);
CREATE TABLE IF NOT EXISTS attempt (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL REFERENCES task(id),
    token TEXT NOT NULL UNIQUE,
    seq INTEGER NOT NULL,
    state TEXT NOT NULL,
    runtime TEXT,
    model TEXT,
    worktree TEXT,
    command TEXT,
    prompt TEXT,
    started_at REAL,
    finished_at REAL,
    lease_expires_at REAL,
    exit_code INTEGER,
    stdout TEXT,
    stderr TEXT,
    duration REAL,
    resource TEXT,
    result TEXT,
    session_reference TEXT,
    failure_class TEXT,
    error TEXT,
    acceptance_exit_code INTEGER,
    acceptance_detail TEXT
);
CREATE TABLE IF NOT EXISTS record (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL REFERENCES task(id),
    kind TEXT NOT NULL,
    payload TEXT NOT NULL,
    actor TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS blocker (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL REFERENCES task(id),
    kind TEXT NOT NULL,
    reason TEXT NOT NULL,
    resolved INTEGER NOT NULL DEFAULT 0,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS event (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT,
    attempt_token TEXT,
    type TEXT NOT NULL,
    detail TEXT,
    created_at REAL
);
CREATE TABLE IF NOT EXISTS runtime_state (
    runtime TEXT PRIMARY KEY,
    cooldown_until REAL,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    last_failure_class TEXT
);
CREATE TABLE IF NOT EXISTS worktree_state (
    worktree TEXT PRIMARY KEY,
    token TEXT,
    state TEXT NOT NULL,
    expires_at REAL,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS attempt_task_idx ON attempt(task_id, seq);
CREATE INDEX IF NOT EXISTS event_task_idx ON event(task_id, id);
"""

UNRESOLVED = """
    SELECT 1 FROM dependency AS d
    LEFT JOIN task AS prerequisite ON prerequisite.id = d.prerequisite
    WHERE d.task_id = task.id
      AND (prerequisite.id IS NULL OR prerequisite.result IS NULL
           OR prerequisite.state != 'accepted')
"""


def new_token():
    return uuid.uuid4().hex


def bounded(text, limit=65536):
    """Keep a bounded tail of captured output so logs cannot grow without limit."""
    if text is None:
        return ""
    text = str(text)
    if limit <= 0 or len(text) <= limit:
        return text
    return f"[truncated {len(text) - limit} chars]\n" + text[-limit:]


def loads(value, default=None):
    if value is None or value == "":
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def canonical_worktree(worktree):
    """Normalize a worktree path so Windows/POSIX aliases map to one lock key."""
    if not worktree:
        return None
    raw = str(worktree)
    try:
        resolved = str(Path(raw).resolve())
    except OSError:
        resolved = os.path.abspath(raw)
    return os.path.normcase(os.path.normpath(resolved))


def _json_strict_equal(a, b):
    """Compare JSON values with strict type checking (e.g. 1 != True, 1 != 1.0)."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        if len(a) != len(b) or a.keys() != b.keys():
            return False
        return all(_json_strict_equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        if len(a) != len(b):
            return False
        return all(_json_strict_equal(x, y) for x, y in zip(a, b))
    return a == b


class TaskStore:
    """Durable, transactional task state with lease fencing."""

    def __init__(self, path, *, clock=None):
        self._raw_path = str(path)
        self._is_uri = isinstance(path, str) and path.startswith("file:")
        self.path = Path(path)
        self.clock = clock or SystemClock()
        self.db = None
        self._tx_depth = 0
        self._tx_deadline = None
        self._worktree_locks = {}
        self._connect()
        identity = self._lock_identity()
        self._lock_root = Path(tempfile.gettempdir()) / "re1-dispatch-locks" / hashlib.sha256(
            identity.encode("utf-8", errors="replace")).hexdigest()

    def _lock_identity(self):
        """Identify the database file SQLite actually opened, for lock naming.

        Generic URL parsers strip control characters such as a literal tab
        before query parameters are examined, while SQLite does not. Re-parsing
        a ``file:`` URI therefore disagrees with the file SQLite opens and can
        split one disk-backed queue into two OS lock namespaces. Ask SQLite
        itself (``PRAGMA database_list``) so every spelling of one file agrees.
        """
        row = None
        if self.db is not None:
            try:
                row = self.db.execute("PRAGMA database_list").fetchone()
            except sqlite3.Error:
                row = None
        filename = row[2] if row is not None else None
        if filename:
            return os.path.normcase(os.path.normpath(str(Path(filename).resolve())))
        if self._raw_path == ":memory:":
            return uuid.uuid4().hex
        # Shared-cache in-memory databases have no file to lock. Keep each
        # spelling private rather than inventing cross-process ownership.
        return self._raw_path

    def _acquire_worktree_lock(self, worktree, token):
        wt_key = canonical_worktree(worktree)
        if not wt_key:
            return
        current = self._worktree_locks.get(wt_key)
        if current is not None:
            if current[0] == token:
                return
            raise ConflictError(f"worktree {worktree} has a live OS ownership lock")
        digest = hashlib.sha256(wt_key.encode("utf-8", errors="replace")).hexdigest()
        try:
            lock = _OSWorktreeLock(self._lock_root / f"{digest}.lock")
        except OSError as exc:
            raise ConflictError(f"worktree {worktree} has a live OS ownership lock") from exc
        self._worktree_locks[wt_key] = (token, lock)

    def release_launch_lock(self, worktree, token=None):
        wt_key = canonical_worktree(worktree)
        current = self._worktree_locks.get(wt_key)
        if current is None:
            return False
        if token is not None and current[0] != token:
            return False
        current[1].close()
        del self._worktree_locks[wt_key]
        return True

    @contextmanager
    def write_budget(self, deadline):
        """Bound outermost write transactions to a monotonic wall-clock deadline."""
        previous = self._tx_deadline
        self._tx_deadline = deadline
        try:
            yield
        finally:
            self._tx_deadline = previous

    @contextmanager
    def _tx(self):
        """Re-entrant write transaction: bounded writes take BEGIN EXCLUSIVE."""
        if self._tx_depth == 0:
            deadline = self._tx_deadline
            if deadline is not None and time.monotonic() >= deadline:
                raise ConflictError("write budget exhausted before transaction")
            adjusted_busy = False
            if deadline is not None:
                rem = max(0.0, deadline - time.monotonic())
                busy_ms = int(rem * 1000)
                self.db.execute(f"PRAGMA busy_timeout = {busy_ms}")
                adjusted_busy = True
            try:
                # A bounded write takes every lock before it writes anything.
                # With BEGIN IMMEDIATE the RESERVED lock is held while a reader
                # keeps SHARED, so COMMIT blocks and can succeed after the
                # budget expires -- a pending COMMIT cannot then be undone.
                # BEGIN EXCLUSIVE instead makes the lock wait happen at BEGIN,
                # where an overrun can still roll back with no durable write.
                self.db.execute("BEGIN EXCLUSIVE" if deadline is not None
                                else "BEGIN IMMEDIATE")
                if deadline is not None and time.monotonic() >= deadline:
                    try:
                        self.db.rollback()
                    except sqlite3.Error:
                        pass
                    raise ConflictError("write budget exhausted acquiring locks")
                self._tx_depth = 1
                try:
                    yield
                    if deadline is not None and time.monotonic() >= deadline:
                        raise ConflictError("write budget exhausted at commit")
                    self.db.commit()
                except BaseException:
                    try:
                        self.db.rollback()
                    except sqlite3.Error:
                        pass
                    raise
                finally:
                    self._tx_depth = 0
            finally:
                if adjusted_busy:
                    try:
                        self.db.execute("PRAGMA busy_timeout = 5000")
                    except sqlite3.Error:
                        pass
        else:
            savepoint = f"sp_{self._tx_depth}"
            self.db.execute(f"SAVEPOINT {savepoint}")
            self._tx_depth += 1
            try:
                yield
                self.db.execute(f"RELEASE SAVEPOINT {savepoint}")
            except BaseException:
                try:
                    self.db.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                    self.db.execute(f"RELEASE SAVEPOINT {savepoint}")
                except sqlite3.Error:
                    pass
                raise
            finally:
                self._tx_depth -= 1

    # -- lifecycle -----------------------------------------------------
    def _connect(self):
        if not self._is_uri:
            if self.path.exists() and not self.path.is_file():
                raise DatabaseUnavailableError(
                    f"database path {self.path} is not a regular file; refusing to replace it"
                )
            if self.path.exists():
                if self.path.stat().st_size == 0:
                    raise DatabaseUnavailableError(
                        f"database {self.path} exists but is empty; refusing to "
                        "initialize a new database over it"
                    )
                try:
                    probe = sqlite3.connect(str(self.path))
                    try:
                        check = probe.execute("PRAGMA quick_check").fetchone()[0]
                        violations = probe.execute("PRAGMA foreign_key_check").fetchall()
                    finally:
                        probe.close()
                    if check != "ok":
                        raise DatabaseUnavailableError(
                            f"database {self.path} failed integrity check: {check}; "
                            "restore it from a backup instead of recreating it"
                        )
                    if violations:
                        raise DatabaseUnavailableError(
                            f"database {self.path} has {len(violations)} foreign key "
                            f"violation(s), first: {tuple(violations[0])}; repair it "
                            "before using the queue"
                        )
                except sqlite3.DatabaseError as exc:
                    raise DatabaseUnavailableError(
                        f"database {self.path} cannot be read: {exc}; "
                        "restore it from a backup instead of recreating it"
                    ) from exc
        db = None
        try:
            target = self._raw_path if self._is_uri else str(self.path)
            db = sqlite3.connect(target, timeout=5, uri=self._is_uri)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("PRAGMA busy_timeout = 5000")
            # One write transaction: a concurrent or partial migration fails
            # with an actionable error instead of leaving a half-built schema.
            db.execute("BEGIN IMMEDIATE")
            for statement in SCHEMA.split(";"):
                if statement.strip():
                    db.execute(statement)
            for table, extra in (("task", TASK_COLUMNS), ("attempt", ATTEMPT_COLUMNS)):
                columns = {row["name"] for row in
                           db.execute(f"PRAGMA table_info({table})")}
                for name, declaration in extra.items():
                    if name not in columns:
                        db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {declaration}")
            for row in db.execute("SELECT id, result, state FROM task"):
                payload = loads(row["result"])
                if row["result"] is not None and not isinstance(payload, dict):
                    raise DatabaseUnavailableError(
                        f"database {self.path} task {row['id']} has an invalid "
                        "result payload; repair it before using the queue"
                    )
                if row["state"] == "accepted" and row["result"] is None:
                    raise DatabaseUnavailableError(
                        f"database {self.path} task {row['id']} is accepted but "
                        "has no result; repair it before using the queue"
                    )
            # Existing rows that predate the state column carry their result in
            # ``result``/``recorded_at``.  Derive state without touching results.
            db.execute(
                "UPDATE task SET state = 'accepted' WHERE result IS NOT NULL "
                "AND (state IS NULL OR state IN ('', 'pending'))"
            )
            db.execute(
                "UPDATE task SET state = 'pending' WHERE result IS NULL "
                "AND (state IS NULL OR state = '')"
            )
            # Recover interrupted legacy completions where task remained 'running'
            # with no active_attempt_id (pre-accepting schema).
            stranded = db.execute(
                "SELECT id FROM task WHERE state = 'running' "
                "AND active_attempt_id IS NULL AND result IS NULL"
            ).fetchall()
            for row in stranded:
                latest = db.execute(
                    "SELECT token, state FROM attempt WHERE task_id = ? "
                    "ORDER BY seq DESC, id DESC LIMIT 1",
                    (row["id"],),
                ).fetchone()
                if latest is not None and latest["state"] in ("succeeded", "running", "accepting"):
                    db.execute(
                        "UPDATE attempt SET state = 'accepting', lease_expires_at = 0.0 "
                        "WHERE token = ?",
                        (latest["token"],),
                    )
                    db.execute(
                        "UPDATE task SET active_attempt_id = ? "
                        "WHERE id = ? AND active_attempt_id IS NULL",
                        (latest["token"], row["id"]),
                    )
                else:
                    db.execute(
                        "UPDATE task SET state = 'pending' "
                        "WHERE id = ? AND active_attempt_id IS NULL AND result IS NULL",
                        (row["id"],),
                    )
            grouped_wt = {}
            for wt_row in db.execute("SELECT * FROM worktree_state").fetchall():
                canon = canonical_worktree(wt_row["worktree"])
                if not canon:
                    continue
                grouped_wt.setdefault(canon, []).append(wt_row)
            for canon, rows in grouped_wt.items():
                if len(rows) == 1:
                    row = rows[0]
                    if row["worktree"] != canon:
                        db.execute(
                            "UPDATE worktree_state SET worktree = ? WHERE worktree = ?",
                            (canon, row["worktree"]),
                        )
                    continue
                non_free = [r for r in rows if r["state"] != "free"]
                held_tokens = {
                    r["token"] for r in rows if r["state"] == "held" and r["token"]
                }
                has_reconcile = any(r["state"] == "needs_reconciliation" for r in rows)
                updated_vals = [r["updated_at"] for r in rows if r["updated_at"]]
                latest_updated = max(updated_vals) if updated_vals else None
                if not non_free:
                    winner = (None, "free", None, latest_updated)
                elif len(non_free) == 1:
                    r = non_free[0]
                    winner = (r["token"], r["state"], r["expires_at"],
                              r["updated_at"] or latest_updated)
                elif not has_reconcile and len(held_tokens) <= 1:
                    held_rows = [r for r in non_free if r["state"] == "held"]
                    r = max(
                        held_rows,
                        key=lambda item: (item["expires_at"] is None,
                                          item["expires_at"] or 0.0),
                    )
                    winner = (r["token"], "held", r["expires_at"],
                              r["updated_at"] or latest_updated)
                else:
                    # Distinct active/quarantined aliases collided: preserve all
                    # running attempts and quarantine the canonical worktree.
                    winner = (None, "needs_reconciliation", None, latest_updated)
                for r in rows:
                    db.execute(
                        "DELETE FROM worktree_state WHERE worktree = ?",
                        (r["worktree"],),
                    )
                db.execute(
                    "INSERT INTO worktree_state (worktree, token, state, expires_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (canon, winner[0], winner[1], winner[2], winner[3]),
                )
            live_by_canon = {}
            for att_row in db.execute(
                "SELECT token, worktree, lease_expires_at FROM attempt "
                "WHERE state IN ('running', 'accepting') AND worktree IS NOT NULL"
            ).fetchall():
                canon = canonical_worktree(att_row["worktree"])
                if canon:
                    live_by_canon.setdefault(canon, []).append(att_row)
            for canon, att_rows in live_by_canon.items():
                existing = db.execute(
                    "SELECT * FROM worktree_state WHERE worktree = ?", (canon,)
                ).fetchone()
                distinct_tokens = {r["token"] for r in att_rows}
                if len(distinct_tokens) > 1:
                    db.execute(
                        "INSERT INTO worktree_state (worktree, token, state, expires_at, updated_at) "
                        "VALUES (?, NULL, 'needs_reconciliation', NULL, ?) "
                        "ON CONFLICT(worktree) DO UPDATE SET "
                        "token = NULL, state = 'needs_reconciliation', expires_at = NULL",
                        (canon, existing["updated_at"] if existing else None),
                    )
                elif existing is None or existing["state"] == "free":
                    sole = att_rows[0]
                    db.execute(
                        "INSERT INTO worktree_state (worktree, token, state, expires_at, updated_at) "
                        "VALUES (?, ?, 'held', ?, NULL) "
                        "ON CONFLICT(worktree) DO UPDATE SET "
                        "token = excluded.token, state = 'held', expires_at = excluded.expires_at",
                        (canon, sole["token"], sole["lease_expires_at"]),
                    )
            db.commit()
        except (DatabaseUnavailableError, sqlite3.DatabaseError) as exc:
            if db is not None:
                try:
                    db.rollback()
                except sqlite3.Error:
                    pass
                try:
                    db.close()
                except sqlite3.Error:
                    pass
            if isinstance(exc, DatabaseUnavailableError):
                raise
            raise DatabaseUnavailableError(
                f"database {self.path} cannot be migrated: {exc}; "
                "restore it from a backup instead of recreating it"
            ) from exc
        self.db = db

    def close(self):
        # Database teardown is not cleanup confirmation. OS locks remain held
        # until release_launch_lock or process teardown releases the handles.
        if self.db is not None:
            self.db.close()
            self.db = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def now(self):
        return self.clock.now()

    def _effective_now(self, now=None):
        current = self.now()
        return current if now is None else max(now, current)

    def stamp(self, when=None):
        when = self.now() if when is None else when
        return datetime.fromtimestamp(when, tz=timezone.utc).isoformat(timespec="seconds")

    # -- reads ---------------------------------------------------------
    def get_task(self, task_id, *, related=False):
        row = self.db.execute("SELECT * FROM task WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            return None
        task = dict(row)
        task["result"] = loads(task.get("result"))
        task["acceptance"] = loads(task.get("acceptance"))
        task["after"] = [
            item["prerequisite"] for item in self.db.execute(
                "SELECT prerequisite FROM dependency WHERE task_id = ? ORDER BY prerequisite",
                (task_id,),
            )
        ]
        if related:
            task["attempts"] = self.attempts(task_id)
            task["records"] = self.records(task_id)
            task["blockers"] = self.blockers(task_id)
        return task

    def list_tasks(self, *, related=True):
        return [
            self.get_task(row["id"], related=related)
            for row in self.db.execute("SELECT id FROM task ORDER BY rowid")
        ]

    def ready_ids(self):
        return [
            row["id"] for row in self.db.execute(f"""
                SELECT id FROM task WHERE result IS NULL AND state = 'pending'
                  AND NOT EXISTS ({UNRESOLVED}) ORDER BY rowid
            """)
        ]

    def dispatchable(self, now=None, *, cooldowns=None, default_max_attempts=3):
        """Tasks eligible for a new attempt (cooldown filtering done by caller)."""
        now = self.now() if now is None else now
        cooldowns = cooldowns or {}
        rows = self.db.execute(f"""
            SELECT * FROM task WHERE result IS NULL AND state = 'pending'
              AND active_attempt_id IS NULL
              AND attempts_count < CASE WHEN max_attempts > 0
                                        THEN max_attempts ELSE ? END
              AND NOT EXISTS ({UNRESOLVED}) ORDER BY rowid
        """, (int(default_max_attempts),)).fetchall()
        return [
            self._task_from_row(row) for row in rows
            if not (row["agent"] in cooldowns and cooldowns[row["agent"]] > now)
        ]

    def _task_from_row(self, row):
        task = dict(row)
        task["result"] = loads(task.get("result"))
        task["acceptance"] = loads(task.get("acceptance"))
        return task

    def active_counts(self):
        counts = {"total": 0}
        for row in self.db.execute(
            "SELECT COALESCE(attempt.runtime, task.agent) AS runtime, COUNT(*) AS n "
            "FROM task "
            "LEFT JOIN attempt ON attempt.token = task.active_attempt_id "
            "WHERE task.active_attempt_id IS NOT NULL "
            "GROUP BY COALESCE(attempt.runtime, task.agent)"
        ):
            counts[row["runtime"]] = row["n"]
            counts["total"] += row["n"]
        return counts

    def runtime_cooldowns(self, now=None):
        now = self.now() if now is None else now
        return {
            row["runtime"]: row["cooldown_until"]
            for row in self.db.execute(
                "SELECT runtime, cooldown_until FROM runtime_state "
                "WHERE cooldown_until IS NOT NULL AND cooldown_until > ?",
                (now,),
            )
        }

    def attempts(self, task_id):
        rows = self.db.execute(
            "SELECT * FROM attempt WHERE task_id = ? ORDER BY seq, id", (task_id,)
        )
        return [self._attempt_dict(row) for row in rows]

    def _attempt_dict(self, row):
        attempt = dict(row)
        for key in ("command", "acceptance_command", "resource", "result", "pid_identity"):
            attempt[key] = loads(attempt.get(key))
        return attempt

    def attempt_by_token(self, token):
        row = self.db.execute(
            "SELECT * FROM attempt WHERE token = ?", (token,)
        ).fetchone()
        return self._attempt_dict(row) if row else None

    def records(self, task_id):
        return [
            {**dict(row), "payload": loads(row["payload"], row["payload"])}
            for row in self.db.execute(
                "SELECT * FROM record WHERE task_id = ? ORDER BY id", (task_id,)
            )
        ]

    def blockers(self, task_id):
        return [dict(row) for row in self.db.execute(
            "SELECT * FROM blocker WHERE task_id = ? ORDER BY id", (task_id,)
        )]

    def events(self, task_id=None, limit=200):
        if task_id is None:
            rows = self.db.execute(
                "SELECT * FROM event ORDER BY id DESC LIMIT ?", (limit,)
            )
        else:
            rows = self.db.execute(
                "SELECT * FROM event WHERE task_id = ? ORDER BY id DESC LIMIT ?",
                (task_id, limit),
            )
        return [dict(row) for row in rows]

    def worktree_state(self, worktree):
        wt_key = canonical_worktree(worktree)
        if not wt_key:
            return None
        row = self.db.execute(
            "SELECT * FROM worktree_state WHERE worktree = ?", (wt_key,)
        ).fetchone()
        return dict(row) if row else None

    # -- writes --------------------------------------------------------
    def add_task(self, task_id, agent, objective, after=(), *, model=None,
                 worktree=None, prompt=None, acceptance=None, max_attempts=-1,
                 build_location=None, now=None):
        acceptance_json = json.dumps(acceptance) if acceptance is not None else None
        with self._tx():
            effective_now = self._effective_now(now)
            when = self.stamp(effective_now)
            self.db.execute(
                "INSERT INTO task (id, agent, objective, state, model, worktree, "
                "prompt, acceptance, max_attempts, build_location, created_at, updated_at) "
                "VALUES (?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?)",
                (task_id, agent, objective, model, worktree, prompt, acceptance_json,
                 int(max_attempts), build_location, when, when),
            )
            self.db.executemany(
                "INSERT INTO dependency (task_id, prerequisite) VALUES (?, ?)",
                [(task_id, prerequisite) for prerequisite in after],
            )
            self._event(task_id, None, "task_added", {"agent": agent}, effective_now)
        return self.get_task(task_id)

    def configure(self, task_id, **changes):
        allowed = {"agent", "objective", "model", "worktree", "prompt", "acceptance",
                   "max_attempts", "build_location"}
        unknown = set(changes) - allowed
        if unknown:
            raise QueueError(f"unknown configuration fields: {sorted(unknown)}")
        if not changes:
            return False
        if "acceptance" in changes and changes["acceptance"] is not None:
            changes["acceptance"] = json.dumps(changes["acceptance"])
        if "max_attempts" in changes and changes["max_attempts"] is not None:
            value = changes["max_attempts"]
            if not isinstance(value, int) or isinstance(value, bool) or value < -1:
                raise QueueError("max_attempts must be -1 (default) or a positive integer")
        assignments = ", ".join(f"{name} = ?" for name in changes)
        with self._tx():
            changed = self.db.execute(
                f"UPDATE task SET {assignments}, updated_at = ? WHERE id = ?",
                (*changes.values(), self.stamp(), task_id),
            ).rowcount
        return changed == 1

    def _live_worktree_holders(self, wt_key, effective_now, *, exclude_token=None):
        if not wt_key:
            return []
        rows = self.db.execute(
            "SELECT token, worktree, lease_expires_at FROM attempt "
            "WHERE state IN ('running', 'accepting') AND worktree IS NOT NULL "
            "AND (lease_expires_at IS NULL OR lease_expires_at > ?)",
            (effective_now,),
        ).fetchall()
        holders = []
        for row in rows:
            if exclude_token is not None and row["token"] == exclude_token:
                continue
            if canonical_worktree(row["worktree"]) == wt_key:
                holders.append(row)
        return holders

    def claim_attempt(self, task_id, token, *, runtime, model=None, worktree=None,
                      command=None, prompt=None, lease_until=None, now=None,
                      global_limit=None, per_runtime_limit=None,
                      default_max_attempts=3, cooldown_now=None,
                      build_location=None, acceptance_command=None):
        """Claim one attempt, rechecking all limits inside a BEGIN IMMEDIATE write lock."""
        if acceptance_command is not None and (
            not isinstance(acceptance_command, list)
            or not acceptance_command
            or not all(isinstance(part, str) and part for part in acceptance_command)
        ):
            raise QueueError("acceptance_command must be a non-empty list of strings")
        wt_key = canonical_worktree(worktree)
        self._acquire_worktree_lock(wt_key, token)
        try:
            with self._tx():
                effective_now = self._effective_now(now)
                if lease_until is not None and lease_until <= effective_now:
                    raise ConflictError("claim lease already expired")
                if global_limit is not None:
                    total = self.db.execute(
                        "SELECT COUNT(*) FROM task WHERE active_attempt_id IS NOT NULL"
                    ).fetchone()[0]
                    if total >= global_limit:
                        raise ConflictError("global concurrency limit reached")
                if per_runtime_limit is not None:
                    active = self.db.execute(
                        "SELECT COUNT(*) FROM task "
                        "LEFT JOIN attempt ON attempt.token = task.active_attempt_id "
                        "WHERE task.active_attempt_id IS NOT NULL "
                        "AND COALESCE(attempt.runtime, task.agent) = ?", (runtime,)
                    ).fetchone()[0]
                    if active >= per_runtime_limit.get(runtime, global_limit or 1):
                        raise ConflictError(f"runtime {runtime} concurrency limit reached")
                if cooldown_now is not None:
                    effective_cooldown = max(cooldown_now, effective_now)
                    row = self.db.execute(
                        "SELECT cooldown_until FROM runtime_state WHERE runtime = ?",
                        (runtime,),
                    ).fetchone()
                    if row and row["cooldown_until"] and row["cooldown_until"] > effective_cooldown:
                        raise ConflictError(f"runtime {runtime} is cooling down")
                if wt_key:
                    row = self.db.execute(
                        "SELECT state FROM worktree_state WHERE worktree = ?", (wt_key,)
                    ).fetchone()
                    if row and row["state"] in ("held", "needs_reconciliation"):
                        raise ConflictError(f"worktree {worktree} is busy")
                    if self._live_worktree_holders(wt_key, effective_now):
                        raise ConflictError(f"worktree {worktree} is busy")

                changed = self.db.execute(f"""
                    UPDATE task SET active_attempt_id = ?, attempts_count = attempts_count + 1,
                        state = 'running', updated_at = ?,
                        build_location = COALESCE(?, build_location)
                    WHERE id = ? AND agent = ? AND result IS NULL AND active_attempt_id IS NULL
                      AND state = 'pending'
                      AND attempts_count < CASE WHEN max_attempts > 0
                                                THEN max_attempts ELSE ? END
                      AND NOT EXISTS ({UNRESOLVED})
                """, (token, self.stamp(effective_now), build_location, task_id, runtime,
                      int(default_max_attempts))).rowcount
                if changed != 1:
                    raise ConflictError(
                        f"task {task_id} is not eligible for a new attempt "
                        "(missing, reassigned, finished, blocked, or already active)"
                    )
                seq = self.db.execute(
                    "SELECT attempts_count FROM task WHERE id = ?", (task_id,)
                ).fetchone()[0]
                self.db.execute(
                    "INSERT INTO attempt (task_id, token, seq, state, runtime, model, "
                    "worktree, command, acceptance_command, prompt, started_at, lease_expires_at) "
                    "VALUES (?, ?, ?, 'running', ?, ?, ?, ?, ?, ?, ?, ?)",
                    (task_id, token, seq, runtime, model, worktree,
                     json.dumps(command) if command is not None else None,
                     json.dumps(acceptance_command) if acceptance_command is not None else None,
                     prompt, effective_now, lease_until),
                )
                if wt_key:
                    self.db.execute("""
                        INSERT INTO worktree_state (worktree, token, state, expires_at, updated_at)
                        VALUES (?, ?, 'held', ?, ?)
                        ON CONFLICT(worktree) DO UPDATE SET
                            token = excluded.token, state = 'held',
                            expires_at = excluded.expires_at,
                            updated_at = excluded.updated_at
                    """, (wt_key, token, lease_until, self.stamp(effective_now)))
                self._event(task_id, token, "attempt_started", {"runtime": runtime}, effective_now)
        except sqlite3.OperationalError as exc:
            self.release_launch_lock(wt_key, token)
            if "locked" in str(exc).lower():
                raise ConflictError(f"database locked while claiming {task_id}: {exc}") from exc
            raise
        except BaseException:
            self.release_launch_lock(wt_key, token)
            raise
        return seq

    def _fence_launch(self, token, *, worktree=None, expected_state="running", now=None):
        """Revalidate every ownership condition; caller must hold the write lock."""
        effective_now = self._effective_now(now)
        attempt = self.attempt_by_token(token)
        if attempt is None or attempt["state"] != expected_state:
            return False
        if not self._lease_valid(attempt, effective_now):
            return False
        task = self.db.execute(
            "SELECT state, result, active_attempt_id FROM task WHERE id = ?",
            (attempt["task_id"],),
        ).fetchone()
        if (task is None or task["active_attempt_id"] != token
                or task["state"] != "running" or task["result"] is not None):
            return False
        wt_key = canonical_worktree(worktree if worktree is not None else attempt.get("worktree"))
        if wt_key:
            wt = self.db.execute(
                "SELECT token, state, expires_at FROM worktree_state WHERE worktree = ?",
                (wt_key,),
            ).fetchone()
            if (wt is None or wt["token"] != token or wt["state"] != "held"
                    or (wt["expires_at"] is not None and wt["expires_at"] <= effective_now)):
                return False
        return True

    def verify_launch_ownership(self, token, *, worktree=None, expected_state="running", now=None):
        """Fence process launch against live attempt/task/lease/worktree ownership."""
        with self._tx():
            return self._fence_launch(
                token, worktree=worktree, expected_state=expected_state, now=now)

    def _launch_under_lock(self, token, *, spawn, on_spawned, expected_state,
                           worktree=None, now=None, lease_until=None,
                           expected_command=None, deadline=None):
        """Fence, spawn while the caller's write lock is held, register, recheck.

        ``on_spawned(handle)`` runs immediately after the spawn and before any
        fallible DB registration; it returns ``(pid, identity)`` so the caller
        can put the live handle into local tracking first.  A post-spawn fence
        failure rolls the caller's transaction back but returns the handle.
        """
        if lease_until is not None and not self.renew_lease(
                token, lease_until, now=now):
            raise _LaunchAbort(LaunchOutcome(False, None, "lease_not_renewed"))
        if not self._fence_launch(
                token, worktree=worktree, expected_state=expected_state, now=now):
            raise _LaunchAbort(LaunchOutcome(False, None, "ownership_lost"))
        if expected_command is not None:
            attempt = self.attempt_by_token(token)
            bound = attempt.get("acceptance_command") if attempt else None
            if bound is not None and bound != expected_command:
                raise _LaunchAbort(
                    LaunchOutcome(False, None, "acceptance_command_mismatch"))
        if deadline is not None and time.monotonic() >= deadline:
            raise _LaunchAbort(LaunchOutcome(False, None, "launch_deadline_exceeded"))
        try:
            handle = spawn()
        except OSError as exc:
            # No live process exists; the already-claimed attempt stays committed
            # so the caller can record a normal infrastructure failure.
            return LaunchOutcome(False, None, "spawn_failed", exc)
        if handle is None:
            return LaunchOutcome(False, None, "spawn_failed")
        pid_identity = on_spawned(handle) if on_spawned is not None else None
        if deadline is not None and time.monotonic() >= deadline:
            raise _LaunchAbort(LaunchOutcome(False, handle, "launch_deadline_exceeded"))
        # Recheck time and ownership after the spawn, before commit.
        if not self._fence_launch(
                token, worktree=worktree, expected_state=expected_state,
                now=self._effective_now(now)):
            raise _LaunchAbort(
                LaunchOutcome(False, handle, "lease_expired_during_spawn"))
        if isinstance(pid_identity, tuple) and len(pid_identity) == 2:
            pid, identity = pid_identity
            if type(pid) is int and pid > 0:
                self.set_attempt_pid(
                    token, pid, identity=identity,
                    force=expected_state == "accepting")
        return LaunchOutcome(True, handle)

    def claim_and_launch(self, task_id, token, *, spawn, on_spawned, runtime,
                         model=None, worktree=None, command=None, prompt=None,
                         lease_until=None, now=None, global_limit=None,
                         per_runtime_limit=None, default_max_attempts=3,
                         cooldown_now=None, build_location=None,
                         acceptance_command=None):
        """Claim and spawn atomically: recovery cannot interleave between them."""
        wt_key = canonical_worktree(worktree)
        self._acquire_worktree_lock(wt_key, token)
        spawned = []

        def track(handle):
            spawned.append(handle)
            return on_spawned(handle) if on_spawned is not None else None

        try:
            with self._tx():
                self.claim_attempt(
                    task_id, token, runtime=runtime, model=model, worktree=worktree,
                    command=command, prompt=prompt, lease_until=lease_until, now=now,
                    global_limit=global_limit, per_runtime_limit=per_runtime_limit,
                    default_max_attempts=default_max_attempts,
                    cooldown_now=cooldown_now, build_location=build_location,
                    acceptance_command=acceptance_command)
                return self._launch_under_lock(
                    token, spawn=spawn, on_spawned=track,
                    expected_state="running", worktree=worktree, now=now)
        except _LaunchAbort as exc:
            if not spawned:
                self.release_launch_lock(wt_key, token)
            return exc.outcome
        except BaseException:
            if not spawned:
                self.release_launch_lock(wt_key, token)
            raise

    def launch_owned(self, token, *, spawn, on_spawned, worktree=None,
                     expected_state="accepting", now=None, lease_until=None,
                     expected_command=None, deadline=None):
        """Revalidate ownership and spawn an acceptance process atomically."""
        wt_key = canonical_worktree(worktree)
        self._acquire_worktree_lock(wt_key, token)
        spawned = []

        def track(handle):
            spawned.append(handle)
            return on_spawned(handle) if on_spawned is not None else None

        try:
            with self.write_budget(deadline), self._tx():
                return self._launch_under_lock(
                    token, spawn=spawn, on_spawned=track,
                    expected_state=expected_state, worktree=worktree, now=now,
                    lease_until=lease_until, expected_command=expected_command,
                    deadline=deadline)
        except _LaunchAbort as exc:
            if not spawned:
                self.release_launch_lock(wt_key, token)
            return exc.outcome
        except BaseException:
            if not spawned:
                self.release_launch_lock(wt_key, token)
            raise

    def begin_attempt(self, task_id, token, **kwargs):
        """Backward-compatible wrapper around the atomic claim."""
        return self.claim_attempt(task_id, token, **kwargs)

    def _lease_valid(self, attempt, now):
        return (attempt is not None
                and (attempt["lease_expires_at"] is None
                     or attempt["lease_expires_at"] > now))

    def record_terminal(self, token, *, result, structured=None, session=None,
                        final_text=None, log_limit=65536, now=None,
                        acceptance_command=None):
        """Persist a provider terminal result while retaining task ownership."""
        raw_exit = getattr(result, "returncode", None)
        exit_code = raw_exit if type(raw_exit) is int else None
        stdout = bounded(getattr(result, "stdout", ""), log_limit)
        stderr = bounded(getattr(result, "stderr", ""), log_limit)
        payload = structured if isinstance(structured, dict) else getattr(result, "structured", None)
        if acceptance_command is not None and (
            not isinstance(acceptance_command, list)
            or not acceptance_command
            or not all(isinstance(part, str) and part for part in acceptance_command)
        ):
            raise QueueError("acceptance_command must be a non-empty list of strings")
        acc_cmd_json = json.dumps(acceptance_command) if acceptance_command is not None else None
        with self._tx():
            effective_now = self._effective_now(now)
            attempt = self.attempt_by_token(token)
            if attempt is None or attempt["state"] != "running" or not self._lease_valid(attempt, effective_now):
                return False
            task_id = attempt["task_id"]
            fenced = self.db.execute(f"""
                UPDATE task SET state = 'running', updated_at = ?,
                    session_reference = COALESCE(?, session_reference)
                WHERE id = ? AND active_attempt_id = ? AND result IS NULL
                  AND state = 'running'
                  AND EXISTS (SELECT 1 FROM attempt WHERE token = ? AND task_id = ?
                              AND state = 'running'
                              AND (lease_expires_at IS NULL OR lease_expires_at > ?))
            """, (self.stamp(effective_now), session, task_id, token, token, task_id, effective_now)).rowcount
            if fenced != 1:
                self._event(task_id, token, "completion_ignored",
                            {"reason": "stale, expired, or duplicate completion"}, effective_now)
                return False
            # Provider process has exited; clear its PID/identity before acceptance starts.
            self.db.execute(
                "UPDATE attempt SET state = 'accepting', finished_at = ?, exit_code = ?, "
                "stdout = ?, stderr = ?, duration = ?, resource = ?, result = ?, "
                "final_text = ?, session_reference = ?, error = ?, "
                "pid = NULL, pid_identity = NULL, "
                "acceptance_command = COALESCE(acceptance_command, ?) "
                "WHERE token = ? AND state = 'running'",
                (effective_now, exit_code, stdout, stderr, getattr(result, "duration", None),
                 json.dumps(getattr(result, "resource", None))
                 if getattr(result, "resource", None) is not None else None,
                 json.dumps(payload) if payload is not None else None,
                 bounded(final_text or getattr(result, "stdout", ""), log_limit * 8),
                 session, getattr(result, "error", None), acc_cmd_json, token),
            )
            self._event(task_id, token, "terminal_recorded",
                        {"exit_code": exit_code}, effective_now)
        return True

    def finish_attempt(self, token, *, result, log_limit=65536, now=None):
        """Compatibility alias: record terminal evidence, keep ownership."""
        return self.record_terminal(
            token, result=result, structured=getattr(result, "structured", None),
            session=getattr(result, "session_reference", None),
            log_limit=log_limit, now=now)

    def finalize_acceptance(self, token, *, result, accepted, session=None,
                            build_location=None, acceptance=None, exit_code=None,
                            detail=None, task_id=None, agent=None,
                            reconciled=True, now=None):
        """One transaction for acceptance, attempt state, events and release."""
        with self._tx():
            effective_now = self._effective_now(now)
            when = self.stamp(effective_now)
            attempt = self.attempt_by_token(token)
            if attempt is None or attempt["state"] != "accepting" or not self._lease_valid(attempt, effective_now):
                return False
            actual_task_id = attempt["task_id"]
            if task_id is not None and actual_task_id != task_id:
                return False
            task_row = self.db.execute(
                "SELECT agent, acceptance FROM task WHERE id = ?", (actual_task_id,)
            ).fetchone()
            if task_row is None:
                return False
            if agent is not None and task_row["agent"] != agent:
                return False
            if accepted:
                if not isinstance(result, dict):
                    raise QueueError("result must be a JSON object")
                att_exit = attempt.get("exit_code")
                if type(att_exit) is not int or att_exit != 0:
                    return False
                if not isinstance(attempt.get("result"), dict) or not _json_strict_equal(result, attempt["result"]):
                    return False
                if not isinstance(acceptance, dict):
                    return False
                acc_exit = acceptance.get("exit_code")
                if type(acc_exit) is not int or acc_exit != 0:
                    return False
                acc_cmd = acceptance.get("command")
                if not isinstance(acc_cmd, list) or not acc_cmd or not all(
                    isinstance(part, str) and part for part in acc_cmd
                ):
                    return False
                configured_cmd = loads(task_row["acceptance"])
                bound_cmd = attempt.get("acceptance_command")
                # The command selected for this attempt wins; later task
                # configuration or caller substitution cannot replace it.
                expected_cmd = bound_cmd if bound_cmd is not None else configured_cmd
                if not isinstance(expected_cmd, list) or not expected_cmd or not all(
                    isinstance(part, str) and part for part in expected_cmd
                ):
                    return False
                if acc_cmd != expected_cmd:
                    return False
                changed = self.db.execute(f"""
                    UPDATE task SET result = ?, state = 'accepted', recorded_at = ?,
                        accepted_at = ?, updated_at = ?, active_attempt_id = NULL,
                        session_reference = COALESCE(?, session_reference),
                        build_location = COALESCE(?, build_location)
                    WHERE id = ? AND active_attempt_id = ? AND result IS NULL
                      AND state = 'running' AND NOT EXISTS ({UNRESOLVED})
                      AND EXISTS (SELECT 1 FROM attempt WHERE token = ? AND task_id = ?
                                  AND state = 'accepting'
                                  AND exit_code = 0 AND result IS NOT NULL
                                  AND (lease_expires_at IS NULL OR lease_expires_at > ?))
                """, (json.dumps(result), when, when, when, session, build_location,
                      actual_task_id, token, token, actual_task_id, effective_now)).rowcount
                if changed != 1:
                    return False
                self.db.execute(
                    "UPDATE attempt SET state = 'accepted', acceptance_exit_code = ? "
                    "WHERE token = ?", (acc_exit, token))
                self.db.execute(
                    "UPDATE blocker SET resolved = 1 WHERE task_id = ?", (actual_task_id,))
                self.db.execute(
                    "UPDATE runtime_state SET cooldown_until = NULL, "
                    "consecutive_failures = 0 WHERE runtime = ?", (attempt["runtime"],))
                self._event(actual_task_id, token, "accepted", {"result": result}, effective_now)
            else:
                safe_exit = exit_code if type(exit_code) is int else None
                reason = f"acceptance command exited {safe_exit}: {bounded(detail, 2048)}"
                changed = self.db.execute(f"""
                    UPDATE task SET state = 'acceptance_failed', last_error = ?,
                        updated_at = ?, active_attempt_id = NULL
                    WHERE id = ? AND active_attempt_id = ? AND result IS NULL
                      AND state = 'running'
                      AND EXISTS (SELECT 1 FROM attempt WHERE token = ? AND task_id = ?
                                  AND state = 'accepting'
                                  AND (lease_expires_at IS NULL OR lease_expires_at > ?))
                """, (reason, when, actual_task_id, token,
                      token, actual_task_id, effective_now)).rowcount
                if changed != 1:
                    return False
                self.db.execute(
                    "UPDATE attempt SET state = 'acceptance_failed', "
                    "acceptance_exit_code = ?, acceptance_detail = ? WHERE token = ?",
                    (safe_exit, bounded(detail, 4096), token))
                self.add_blocker(actual_task_id, "acceptance", reason, now=effective_now)
                self._event(actual_task_id, token, "acceptance_failed",
                            {"exit_code": safe_exit}, effective_now)
            if acceptance is not None:
                self.db.execute(
                    "INSERT INTO record (task_id, kind, payload, actor, created_at) "
                    "VALUES (?, 'test', ?, 'acceptance', ?)",
                    (actual_task_id, json.dumps(acceptance), when))
            self.release_worktree(attempt["worktree"], token, reconciled=reconciled)
        return True

    def accept(self, task_id, result, *, agent=None, token=None,
               session_reference=None, build_location=None, acceptance=None,
               accepted_by="manual", now=None):
        """Acceptance path shared by the CLI and the dispatcher."""
        if not isinstance(result, dict):
            raise QueueError("result must be a JSON object")
        if token is not None:
            return self.finalize_acceptance(
                token, result=result, accepted=True,
                session=session_reference, build_location=build_location,
                acceptance=acceptance, task_id=task_id, agent=agent, now=now)
        # Human `record`: no live automatic attempt may own the task.
        with self._tx():
            effective_now = self._effective_now(now)
            when = self.stamp(effective_now)
            sql = f"""
                UPDATE task SET result = ?, state = 'accepted', recorded_at = ?,
                    accepted_at = ?, updated_at = ?,
                    session_reference = COALESCE(?, session_reference),
                    build_location = COALESCE(?, build_location)
                WHERE id = ? AND result IS NULL AND state != 'refused'
                  AND active_attempt_id IS NULL
                  AND NOT EXISTS ({UNRESOLVED})
            """
            params = [json.dumps(result), when, when, when,
                      session_reference, build_location, task_id]
            if agent is not None:
                sql += " AND agent = ?"
                params.append(agent)
            changed = self.db.execute(sql, params).rowcount
            if changed != 1:
                return False
            self.db.execute("UPDATE blocker SET resolved = 1 WHERE task_id = ?",
                            (task_id,))
            self._event(task_id, None, "accepted",
                        {"by": accepted_by, "result": result}, effective_now)
        return True

    def mark_acceptance_failed(self, task_id, token, *, exit_code, detail, now=None):
        return self.finalize_acceptance(
            token, result=None, accepted=False,
            exit_code=exit_code, detail=detail, task_id=task_id, now=now)

    def finalize_failure(self, token, *, failure_class, error, retryable=True,
                         cooldown_until=None, default_max_attempts=3,
                         reconciled=True, now=None):
        """Terminal transition including retry state, cooldown and release."""
        with self._tx():
            effective_now = self._effective_now(now)
            attempt = self.attempt_by_token(token)
            if attempt is None or attempt["state"] not in ("running", "accepting") \
                    or not self._lease_valid(attempt, effective_now):
                return False
            task_id = attempt["task_id"]
            task = self.db.execute(
                "SELECT attempts_count, max_attempts FROM task WHERE id = ?",
                (task_id,)).fetchone()
            if task is None:
                return False
            cap = task["max_attempts"] if task["max_attempts"] > 0 else int(default_max_attempts)
            if failure_class == "scope_refusal":
                state = "refused"
            elif not retryable or task["attempts_count"] >= cap:
                state = "failed"
            else:
                state = "pending"
            reason = bounded(error, 2048)
            changed = self.db.execute(f"""
                UPDATE task SET active_attempt_id = NULL, state = ?,
                    last_failure_class = ?, last_error = ?, updated_at = ?
                WHERE id = ? AND active_attempt_id = ? AND result IS NULL
                  AND EXISTS (SELECT 1 FROM attempt WHERE token = ? AND task_id = ?
                              AND state IN ('running', 'accepting')
                              AND (lease_expires_at IS NULL OR lease_expires_at > ?))
            """, (state, failure_class, reason, self.stamp(effective_now),
                  task_id, token, token, task_id, effective_now)).rowcount
            if changed != 1:
                return False
            self.db.execute(
                "UPDATE attempt SET state = 'failed', failure_class = ?, error = ? "
                "WHERE token = ?", (failure_class, bounded(error, 4096), token))
            if cooldown_until is not None:
                # Runtime-wide throttling is applied even for the final attempt.
                self.db.execute("""
                    INSERT INTO runtime_state (runtime, cooldown_until,
                                               consecutive_failures, last_failure_class)
                    VALUES (?, ?, 1, ?)
                    ON CONFLICT(runtime) DO UPDATE SET
                        cooldown_until = excluded.cooldown_until,
                        consecutive_failures = runtime_state.consecutive_failures + 1,
                        last_failure_class = excluded.last_failure_class
                """, (attempt["runtime"], cooldown_until, failure_class))
            if failure_class == "scope_refusal":
                self.add_blocker(task_id, "scope_policy",
                                 f"scope/policy refusal; not reassigned: {reason}",
                                 now=effective_now)
            elif state == "failed":
                self.add_blocker(task_id, failure_class, reason, now=effective_now)
            self._event(task_id, token, "provider_failure",
                        {"class": failure_class, "retryable": retryable,
                         "state": state}, effective_now)
            self.release_worktree(attempt["worktree"], token, reconciled=reconciled)
        return state

    def mark_failure(self, task_id, token, *, failure_class, error,
                     retryable=True, cooldown_until=None,
                     default_max_attempts=3, now=None):
        return self.finalize_failure(
            token, failure_class=failure_class, error=error, retryable=retryable,
            cooldown_until=cooldown_until,
            default_max_attempts=default_max_attempts, now=now)

    def set_cooldown(self, runtime, until, *, failure_class=None, now=None):
        now = self.now() if now is None else now
        with self._tx():
            self.db.execute("""
                INSERT INTO runtime_state (runtime, cooldown_until, consecutive_failures,
                                           last_failure_class)
                VALUES (?, ?, 1, ?)
                ON CONFLICT(runtime) DO UPDATE SET
                    cooldown_until = excluded.cooldown_until,
                    consecutive_failures = runtime_state.consecutive_failures + 1,
                    last_failure_class = excluded.last_failure_class
            """, (runtime, until, failure_class))

    def clear_cooldown(self, runtime):
        with self._tx():
            self.db.execute(
                "UPDATE runtime_state SET cooldown_until = NULL, "
                "consecutive_failures = 0 WHERE runtime = ?", (runtime,))

    def set_attempt_pid(self, token, pid, *, identity=None, force=False):
        identity_json = json.dumps(identity) if identity is not None else None
        with self._tx():
            if force:
                return self.db.execute(
                    "UPDATE attempt SET pid = ?, pid_identity = ? WHERE token = ?",
                    (pid, identity_json, token)).rowcount == 1
            return self.db.execute(
                "UPDATE attempt SET pid = ?, pid_identity = ? WHERE token = ? AND pid IS NULL",
                (pid, identity_json, token)).rowcount == 1

    def renew_lease(self, token, until, *, now=None):
        """Renew ownership only while this token still owns a live attempt."""
        with self._tx():
            effective_now = self._effective_now(now)
            if until is None or until <= effective_now:
                return False
            attempt = self.attempt_by_token(token)
            if attempt is None or attempt["state"] not in ("running", "accepting") \
                    or not self._lease_valid(attempt, effective_now):
                return False
            task = self.db.execute(
                "SELECT active_attempt_id FROM task WHERE id = ?",
                (attempt["task_id"],)).fetchone()
            if task is None or task["active_attempt_id"] != token:
                return False
            updated = self.db.execute(
                "UPDATE attempt SET lease_expires_at = ? WHERE token = ? "
                "AND state IN ('running', 'accepting') "
                "AND (lease_expires_at IS NULL OR lease_expires_at > ?)",
                (until, token, effective_now)).rowcount
            if updated != 1:
                return False
            self.db.execute(
                "UPDATE worktree_state SET expires_at = ?, updated_at = ? "
                "WHERE token = ? AND state = 'held'",
                (until, self.stamp(effective_now), token),
            )
            return True

    def expire_stale_leases(self, now=None, *, detailed=False,
                            confirm_termination=True, default_max_attempts=3):
        """Recover expired attempts using conditional writes under a write lock."""
        tasks, tokens, worktrees, pids = [], [], [], []
        pid_identities = {}
        with self._tx():
            effective_now = self._effective_now(now)
            stale = self.db.execute(
                "SELECT * FROM attempt WHERE state IN ('running', 'accepting') "
                "AND lease_expires_at IS NOT NULL AND lease_expires_at <= ? "
                "ORDER BY seq, id", (effective_now,)
            ).fetchall()
            for row in stale:
                task_id, token = row["task_id"], row["token"]
                changed_attempt = self.db.execute(
                    "UPDATE attempt SET state = 'stale', finished_at = ?, "
                    "error = 'lease expired; recovered after restart' "
                    "WHERE id = ? AND token = ? AND state IN ('running', 'accepting') "
                    "AND lease_expires_at <= ?",
                    (effective_now, row["id"], token, effective_now)).rowcount
                if not changed_attempt:
                    continue
                task = self.db.execute(
                    "SELECT attempts_count, max_attempts FROM task WHERE id = ?",
                    (task_id,)).fetchone()
                cap = (task["max_attempts"] if task and task["max_attempts"] > 0
                       else int(default_max_attempts))
                exhausted = task is not None and task["attempts_count"] >= cap
                reason = ("attempt budget exhausted during lease recovery"
                          if exhausted else "lease expired; recover on next cycle")
                changed_task = self.db.execute(
                    "UPDATE task SET active_attempt_id = NULL, state = ?, "
                    "last_error = ?, updated_at = ? WHERE id = ? "
                    "AND active_attempt_id = ? AND result IS NULL "
                    "AND state = 'running'",
                    ("failed" if exhausted else "pending", reason,
                     self.stamp(effective_now), task_id, token)).rowcount
                if changed_task:
                    tasks.append(task_id)
                    tokens.append(token)
                    if exhausted:
                        self.add_blocker(task_id, "lease_expired", reason, now=effective_now)
                    self._event(task_id, token, "lease_expired",
                                {"exhausted": exhausted}, effective_now)
                if row["worktree"]:
                    self.release_worktree(row["worktree"], token,
                                          reconciled=confirm_termination)
                    worktrees.append(row["worktree"])
                if changed_task and row["pid"]:
                    pids.append((row["pid"], row["worktree"], token))
                    pid_identities[token] = loads(row["pid_identity"])
        if detailed:
            return {"tasks": tasks, "tokens": tokens, "worktrees": worktrees,
                    "pids": pids, "pid_identities": pid_identities}
        return tasks

    def release_worktree(self, worktree, token, *, reconciled=True):
        wt_key = canonical_worktree(worktree)
        if not wt_key:
            return False
        with self._tx():
            effective_now = self._effective_now()
            when = self.stamp(effective_now)
            others = self._live_worktree_holders(
                wt_key, effective_now, exclude_token=token
            )
            if reconciled:
                if others:
                    row = self.db.execute(
                        "SELECT state FROM worktree_state WHERE worktree = ?",
                        (wt_key,),
                    ).fetchone()
                    if row and row["state"] == "needs_reconciliation":
                        return False
                    other = others[0]
                    self.db.execute(
                        "UPDATE worktree_state SET state = 'held', token = ?, "
                        "expires_at = ?, updated_at = ? "
                        "WHERE worktree = ? AND (token = ? OR token IS NULL OR state = 'free')",
                        (other["token"], other["lease_expires_at"], when, wt_key, token),
                    )
                    return False
                released = self.db.execute(
                    "UPDATE worktree_state SET state = 'free', token = NULL, "
                    "expires_at = NULL, updated_at = ? "
                    "WHERE worktree = ? AND (token = ? OR (token IS NULL AND state != 'needs_reconciliation'))",
                    (when, wt_key, token)).rowcount == 1
                if released:
                    self.release_launch_lock(wt_key, token)
                return released
            if others:
                return self.db.execute(
                    "UPDATE worktree_state SET state = 'needs_reconciliation', "
                    "token = NULL, expires_at = NULL, updated_at = ? "
                    "WHERE worktree = ? AND (token = ? OR token IS NULL)",
                    (when, wt_key, token)).rowcount == 1
            return self.db.execute(
                "UPDATE worktree_state SET state = 'needs_reconciliation', "
                "updated_at = ? WHERE worktree = ? AND token = ?",
                (when, wt_key, token)).rowcount == 1

    def reconcile_worktree(self, worktree, *, now=None):
        wt_key = canonical_worktree(worktree)
        if not wt_key:
            return False
        with self._tx():
            effective_now = self._effective_now(now)
            if self._live_worktree_holders(wt_key, effective_now):
                return False
            released = self.db.execute(
                "UPDATE worktree_state SET state = 'free', token = NULL, "
                "expires_at = NULL, updated_at = ? "
                "WHERE worktree = ? AND (state = 'needs_reconciliation' "
                "OR (state = 'held' AND expires_at IS NOT NULL AND expires_at <= ?)) "
                "AND NOT EXISTS ("
                "    SELECT 1 FROM attempt "
                "    WHERE attempt.token = worktree_state.token "
                "      AND attempt.state IN ('running', 'accepting') "
                "      AND (attempt.lease_expires_at IS NULL OR attempt.lease_expires_at > ?)"
                ")",
                (self.stamp(effective_now), wt_key, effective_now, effective_now)).rowcount == 1
            if released:
                self.release_launch_lock(wt_key)
            return released

    def add_record(self, task_id, kind, payload, *, actor=None, now=None):
        if kind not in ("test", "review", "refinement", "acceptance"):
            raise QueueError(f"unknown record kind: {kind}")
        if not isinstance(payload, dict):
            raise QueueError("record payload must be a JSON object")
        now = self.now() if now is None else now
        with self._tx():
            self.db.execute(
                "INSERT INTO record (task_id, kind, payload, actor, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (task_id, kind, json.dumps(payload), actor, self.stamp(now)),
            )
            self._event(task_id, None, "record_added", {"kind": kind}, now)

    def add_blocker(self, task_id, kind, reason, *, now=None):
        now = self.now() if now is None else now
        with self._tx():
            self.db.execute(
                "INSERT INTO blocker (task_id, kind, reason, created_at) "
                "VALUES (?, ?, ?, ?)",
                (task_id, kind, bounded(reason, 2048), self.stamp(now)),
            )

    def resolve_blockers(self, task_id, *, now=None):
        with self._tx():
            return self.db.execute(
                "UPDATE blocker SET resolved = 1 WHERE task_id = ?", (task_id,)
            ).rowcount

    def block_task(self, task_id, kind, reason, *, state="failed", now=None):
        """Persist a blocking condition that has no associated attempt."""
        now = self.now() if now is None else now
        with self._tx():
            self.add_blocker(task_id, kind, reason, now=now)
            changed = self.db.execute(
                "UPDATE task SET state = ?, last_error = ?, updated_at = ? "
                "WHERE id = ? AND result IS NULL AND state = 'pending'",
                (state, bounded(reason, 2048), self.stamp(now), task_id),
            ).rowcount
            if changed:
                self._event(task_id, None, "task_blocked", {"kind": kind}, now)
        return changed == 1

    def _event(self, task_id, token, event_type, detail=None, now=None):
        now = self.now() if now is None else now
        self.db.execute(
            "INSERT INTO event (task_id, attempt_token, type, detail, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (task_id, token, event_type,
             json.dumps(detail, sort_keys=True) if detail is not None else None, now),
        )


def _accept_json(raw):
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise argparse.ArgumentTypeError("result must be a JSON object")
    return value


def _argv_json(raw):
    value = json.loads(raw)
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise argparse.ArgumentTypeError("expected a JSON array of strings")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    commands = parser.add_subparsers(dest="command", required=True)

    add = commands.add_parser("add")
    add.add_argument("id")
    add.add_argument("agent")
    add.add_argument("objective")
    add.add_argument("--after", action="append", default=[])
    add.add_argument("--model")
    add.add_argument("--worktree")
    add.add_argument("--prompt")
    add.add_argument("--accept", type=_argv_json)
    add.add_argument("--build-location")
    add.add_argument("--max-attempts", type=int, default=-1)

    configure = commands.add_parser("configure")
    configure.add_argument("id")
    configure.add_argument("--agent")
    configure.add_argument("--objective")
    configure.add_argument("--model")
    configure.add_argument("--worktree")
    configure.add_argument("--prompt")
    configure.add_argument("--accept", type=_argv_json)
    configure.add_argument("--build-location")
    configure.add_argument("--max-attempts", type=int)

    record = commands.add_parser("record")
    record.add_argument("id")
    record.add_argument("agent")
    record.add_argument("result", type=_accept_json)
    record.add_argument("--session-reference")
    record.add_argument("--build-location")

    note = commands.add_parser("note")
    note.add_argument("id")
    note.add_argument("kind", choices=("test", "review", "refinement", "acceptance"))
    note.add_argument("payload", type=_accept_json)
    note.add_argument("--actor")

    block = commands.add_parser("block")
    block.add_argument("id")
    block.add_argument("reason")
    block.add_argument("--kind", default="manual")

    reconcile = commands.add_parser("reconcile")
    reconcile.add_argument("worktree")

    commands.add_parser("ready")
    commands.add_parser("status")

    args = parser.parse_args(argv)
    try:
        with closing(TaskStore(args.database)) as store:
            if args.command == "add":
                store.add_task(
                    args.id, args.agent, args.objective, args.after,
                    model=args.model, worktree=args.worktree, prompt=args.prompt,
                    acceptance=args.accept, max_attempts=args.max_attempts,
                    build_location=args.build_location,
                )
            elif args.command == "configure":
                changes = {
                    key: value for key, value in vars(args).items()
                    if key in ("agent", "objective", "model", "worktree", "prompt",
                               "acceptance", "max_attempts", "build_location")
                    and value is not None
                }
                if not store.configure(args.id, **changes):
                    parser.error("task does not exist")
            elif args.command == "record":
                if not store.accept(
                    args.id, args.result, agent=args.agent,
                    session_reference=args.session_reference,
                    build_location=args.build_location, accepted_by="manual-record",
                ):
                    parser.error("task must exist, be ready, and match the assigned agent")
            elif args.command == "note":
                if store.get_task(args.id) is None:
                    parser.error("task does not exist")
                store.add_record(args.id, args.kind, args.payload, actor=args.actor)
            elif args.command == "block":
                if store.get_task(args.id) is None:
                    parser.error("task does not exist")
                store.add_blocker(args.id, args.kind, args.reason)
            elif args.command == "reconcile":
                if not store.reconcile_worktree(args.worktree):
                    parser.error("worktree has no reconciliation record")
            elif args.command == "ready":
                print(json.dumps(store.ready_ids()))
            else:
                print(json.dumps(store.list_tasks(), indent=2))
    except (sqlite3.IntegrityError, QueueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
