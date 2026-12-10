"""Bounded automatic dispatch of queued tasks to the real provider CLIs.

Process execution and time are injectable so unit tests exercise the exact
adapter argv and full dispatch/ingestion flows with a deterministic local
fake.  No provider job is started by the test suite.  Provider I/O is streamed
into bounded buffers and the dispatcher drains or terminates jobs it owns
before it exits.
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
import inspect
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time

from queue_cli import (
    ConflictError, DatabaseUnavailableError, QueueError, SystemClock, TaskStore,
    new_token,
)


DEFAULT_MODELS = {
    "codex": "gpt-6.2-sol",
    "gemini": "gemini-4-hydrogen-high",
    "nemotron": "openrouter/nvidia/nemotron-3.5-super-vl:free",
    "flash": "opencode/hy4-flash-free",
}
SUPPORTED_RUNTIMES = frozenset(DEFAULT_MODELS)
RETRYABLE = frozenset(
    ("infrastructure", "rate_limit", "temporary_outage", "implementation")
)
CONFIG_PATH = Path(__file__).resolve().with_name("orchestration.json")


class _StoppedBeforeSpawn(Exception):
    """Internal signal: stop/drain arrived inside an atomic launch transaction."""


@dataclass
class Config:
    worktrees: dict = field(default_factory=dict)
    models: dict = field(default_factory=lambda: dict(DEFAULT_MODELS))
    acceptance: dict = field(default_factory=dict)
    global_concurrency: int = 2
    per_runtime_concurrency: dict = field(default_factory=lambda: {
        "codex": 1, "gemini": 1, "nemotron": 1, "flash": 1,
    })
    max_attempts: int = 3
    lease_seconds: float = 300.0
    cooldown_seconds: dict = field(default_factory=lambda: {
        "rate_limit": 60.0, "temporary_outage": 20.0,
        "infrastructure": 10.0, "implementation": 5.0,
    })
    cooldown_default: float = 5.0
    cycle_limit: int = 25
    max_cycles: int = 25
    log_limit: int = 65536
    process_timeout: float = 900.0
    acceptance_timeout: float = 120.0
    shutdown_timeout: float = 30.0
    cleanup_timeout: float = 5.0
    result_limit: int = 1_000_000
    last_message: str = "LAST_MESSAGE"
    build_root: str = "build"
    # Gemini-only opt-in for the documented headless read_file workflow.  It is
    # false by default and never affects any other runtime's argv.
    gemini_skip_permissions: bool = False

    def validate(self):
        for name in ("log_limit", "result_limit", "global_concurrency",
                     "max_attempts", "cycle_limit", "max_cycles"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
                raise QueueError(f"configuration {name} must be a positive integer")
        for name in ("process_timeout", "acceptance_timeout", "shutdown_timeout",
                     "cleanup_timeout", "lease_seconds", "cooldown_default"):
            value = getattr(self, name)
            if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
                raise QueueError(f"configuration {name} must be a positive number")
        if not isinstance(self.gemini_skip_permissions, bool):
            raise QueueError("configuration gemini_skip_permissions must be a boolean")

    @classmethod
    def load(cls, path=None):
        path = Path(path) if path is not None else CONFIG_PATH
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if not isinstance(data, dict):
            raise QueueError(f"configuration {path} must be a JSON object")
        root = path.resolve().parent
        worktrees = {}
        for runtime, value in data.get("worktrees", {}).items():
            candidate = Path(value)
            worktrees[runtime] = str(
                candidate.resolve() if candidate.is_absolute()
                else (root / candidate).resolve()
            )
        models = dict(DEFAULT_MODELS)
        models.update(data.get("models", {}))
        cooldowns = {
            "rate_limit": 60.0, "temporary_outage": 20.0,
            "infrastructure": 10.0, "implementation": 5.0,
        }
        cooldowns.update(data.get("cooldown_seconds", {}))
        allowed = {key: value for key, value in data.items()
                   if key in cls().__dict__ and key not in ("worktrees", "models",
                                                            "cooldown_seconds")}
        config = cls(worktrees=worktrees, models=models, cooldown_seconds=cooldowns,
                     **allowed)
        config.validate()
        return config


def default_worktree(runtime):
    """Sibling worktree next to this one, used only as a local default."""
    return str(Path(__file__).resolve().parent.parent / runtime)


def build_command(runtime, *, prompt, worktree=None, config=None, model=None,
                  last_message=None):
    """Return ``(argv, stdin)``; argv is always a list, never a shell string."""
    config = config or Config()
    worktree = worktree or config.worktrees.get(runtime) or default_worktree(runtime)
    worktree = str(worktree)
    model = model or config.models.get(runtime, "")
    if runtime == "codex":
        argv = [
            "codex", "exec", "-C", worktree, "--sandbox", "workspace-write",
            "-m", model or DEFAULT_MODELS["codex"], "-c",
            'model_reasoning_effort="medium"', "--json", "-o",
            last_message or config.last_message, "-",
        ]
        return argv, prompt
    if runtime == "gemini":
        prefix = ["agy", "--sandbox"]
        if config.gemini_skip_permissions:
            prefix.append("--dangerously-skip-permissions")
        return prefix + [
            "--mode", "accept-edits", "--model", model or DEFAULT_MODELS["gemini"],
            "--effort", "high", "--output-format", "json", "--print-timeout", "0",
            "--print=" + prompt,
        ], None
    if runtime in ("nemotron", "flash"):
        return [
            "opencode", "run", "--standalone", "--auto", "--format", "json",
            "--model", model or DEFAULT_MODELS[runtime], prompt,
        ], None
    raise QueueError(f"unknown runtime: {runtime}")


def _split_cmd_tokens(line):
    """Split a Windows batch command line into tokens respecting double quotes."""
    tokens = []
    buf = []
    in_quote = False
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == '"':
            in_quote = not in_quote
        elif ch.isspace() and not in_quote:
            if buf:
                tokens.append("".join(buf))
                buf = []
        else:
            buf.append(ch)
        i += 1
    if in_quote:
        return None
    if buf:
        tokens.append("".join(buf))
    return tokens


def _resolve_native_exe(name):
    """Resolve an executable name or path to a native Windows binary (.exe/.com)."""
    candidate = shutil.which(name)
    if candidate is None:
        return None
    if Path(candidate).suffix.lower() in (".exe", ".com"):
        return candidate
    return None


def resolve_executable_argv(argv):
    """Resolve Windows npm .cmd/.bat shims into a safe native list-argv without a shell.

    ``build_command`` keeps canonical tool names (``codex``, ``agy``, ``opencode``).
    On Windows, ``CreateProcessW`` (shell=False) cannot directly execute npm
    ``.cmd`` shims.  This helper inspects standard npm shims (native ``.exe``
    wrappers like ``opencode.CMD`` and ``node`` + ``.js`` wrappers like
    ``codex.CMD``), expands ``%dp0%``/``%_prog%`` deterministically, verifies the
    target files exist, and returns a list-argv rooted at a native ``.exe``.
    Unrecognized or unsafe batch shims fail closed with ``OSError``.
    """
    argv = list(argv)
    if not argv or os.name != "nt":
        return argv
    exe = str(argv[0])
    rest = argv[1:]
    resolved = shutil.which(exe)
    if resolved is None:
        raise FileNotFoundError(f"executable not found: {exe}")
    suffix = Path(resolved).suffix.lower()
    if suffix in (".exe", ".com"):
        return [resolved, *rest]
    if suffix not in (".cmd", ".bat"):
        raise OSError(f"unsupported executable extension for shell-free launch: {resolved}")

    shim_path = Path(resolved).resolve()
    dp0 = str(shim_path.parent)
    text = shim_path.read_text(encoding="utf-8", errors="replace")[:65536]
    prog_var = None
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        match = re.match(r'^SET\s+"?_prog=([^"]+)"?$', stripped, flags=re.IGNORECASE)
        if match and "%dp0%" not in match.group(1).lower():
            prog_var = match.group(1).strip()

    target_line = None
    for raw_line in reversed(text.splitlines()):
        if "%*" in raw_line:
            segments = [seg.strip() for seg in raw_line.split("&") if "%*" in seg]
            if segments:
                target_line = segments[-1]
                break
    if not target_line:
        raise OSError(f"cannot safely resolve Windows shim {resolved} without a shell")

    tokens = _split_cmd_tokens(target_line)
    if not tokens or tokens[-1] != "%*":
        raise OSError(f"unsupported Windows shim argument pattern in {resolved}")
    prefix_tokens = tokens[:-1]
    if not prefix_tokens:
        raise OSError(f"empty command target in Windows shim {resolved}")

    expanded = []
    for tok in prefix_tokens:
        low = tok.lower()
        if low == "%_prog%":
            local_node = shim_path.parent / "node.exe"
            if local_node.is_file():
                expanded.append(str(local_node))
            else:
                prog_name = prog_var or "node"
                native = _resolve_native_exe(prog_name)
                if not native:
                    raise FileNotFoundError(
                        f"shim {resolved} requires native executable {prog_name!r}"
                    )
                expanded.append(native)
        else:
            val = re.sub(r"%~?dp0%?", lambda _: dp0 + os.sep, tok, flags=re.IGNORECASE)
            val = os.path.normpath(val)
            expanded.append(val)

    head = expanded[0]
    head_native = _resolve_native_exe(head) if not Path(head).is_file() else head
    if not head_native or Path(head_native).suffix.lower() not in (".exe", ".com"):
        raise OSError(f"shim {resolved} did not resolve to a native executable: {head}")
    expanded[0] = head_native
    for extra in expanded[1:]:
        if not Path(extra).is_file():
            raise FileNotFoundError(f"shim {resolved} target missing: {extra}")
    return [*expanded, *rest]


def extract_json(text):
    """Parse a JSON object from whole output or from an embedded object."""
    if not isinstance(text, str) or not text.strip():
        return None
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        pass
    decoder = json.JSONDecoder()
    start = text.find("{")
    while start != -1:
        try:
            parsed, _ = decoder.raw_decode(text, start)
        except ValueError:
            start = text.find("{", start + 1)
            continue
        if isinstance(parsed, dict):
            return parsed
        start = text.find("{", start + 1)
    return None


EVENT_TYPES = frozenset((
    "thread.started", "turn.started", "item.started", "item.updated",
    "step_start", "step_finish", "tool_use", "tool_result", "thinking",
))
PROTOCOL_EVENT_TYPES = EVENT_TYPES | frozenset((
    "turn.completed", "turn.failed", "item.completed", "error", "text",
    "result", "final", "assistant", "message", "output",
))
SESSION_KEYS = ("session_reference", "session_id", "sessionID", "thread_id",
                "threadId", "conversation_id")
USAGE_KEYS = frozenset((
    "input", "output", "reasoning", "cache", "read", "write", "total", "cost",
    "input_tokens", "output_tokens", "cached_input_tokens", "reasoning_tokens",
    "total_tokens", "prompt_tokens", "completion_tokens",
))


@dataclass
class TerminalParse:
    structured: dict | None = None
    session_reference: str | None = None
    final_text: str | None = None
    error_structured: dict | None = None


def _json_lines(text):
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            yield value


def _is_protocol_envelope(obj):
    if not isinstance(obj, dict):
        return True
    kind = str(obj.get("type", "")).lower()
    if kind in PROTOCOL_EVENT_TYPES:
        return True
    if "conversation_id" in obj and any(
        k in obj for k in ("response", "denied_actions", "status", "usage")
    ):
        return True
    if "error" in obj and set(obj).issubset({
        "type", "error", "timestamp", "status", "message", *SESSION_KEYS
    }):
        return True
    if obj and set(obj).issubset(USAGE_KEYS) and (
        ("input" in obj and "output" in obj)
        or any(k in obj for k in (
            "input_tokens", "output_tokens", "prompt_tokens", "completion_tokens"
        ))
    ):
        return True
    return set(obj).issubset({"type", "item", "part", "timestamp", "event", "usage", *SESSION_KEYS})


def _extract_standalone_json(text):
    """Extract a top-level JSON dict, rejecting fragments sliced from broken JSON."""
    if not isinstance(text, str) or not text.strip():
        return None
    if text.lstrip().startswith("[truncated "):
        return None
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        pass
    decoder = json.JSONDecoder()
    start = text.find("{")
    while start != -1:
        before = text[:start].rstrip()
        if before.endswith((":", ",", "[", '"')):
            start = text.find("{", start + 1)
            continue
        try:
            parsed, end = decoder.raw_decode(text, start)
        except ValueError:
            start = text.find("{", start + 1)
            continue
        after = text[end:].lstrip()
        if after.startswith(("}", "]", ",", '"')):
            start = text.find("{", start + 1)
            continue
        if isinstance(parsed, dict) and not _is_protocol_envelope(parsed):
            return parsed
        start = text.find("{", start + 1)
    return None


def _extract_session(event, current):
    for key in SESSION_KEYS:
        if isinstance(event.get(key), str):
            current = event[key]
    part = event.get("part")
    if isinstance(part, dict):
        for key in SESSION_KEYS:
            if isinstance(part.get(key), str):
                current = part[key]
    return current


def parse_provider_result(runtime, stdout, *, last_message_text=None, truncated=False):
    """Select a provider's terminal answer, rejecting non-answer or truncated envelopes."""
    session = None
    final = None
    saw_protocol_stream = False
    terminal_error = False
    errors = []

    def note_error(event):
        """Collect every provider error; priority is applied after the stream."""
        nonlocal terminal_error, final, saw_protocol_stream
        saw_protocol_stream = True
        terminal_error = True
        errors.append(event)
        final = None

    is_truncated = bool(
        truncated
        or (isinstance(stdout, str) and stdout.lstrip().startswith("[truncated "))
    )

    if runtime == "gemini":
        parsed_doc = None
        if not is_truncated and isinstance(stdout, str) and stdout.strip():
            try:
                candidate = json.loads(stdout)
                if isinstance(candidate, dict):
                    parsed_doc = candidate
            except ValueError:
                parsed_doc = None
        if parsed_doc is not None:
            session = _extract_session(parsed_doc, session)
            if (
                "conversation_id" in parsed_doc
                or "response" in parsed_doc
                or "denied_actions" in parsed_doc
                or parsed_doc.get("error")
                or parsed_doc.get("status") not in (None, "SUCCESS", "success", "ok")
            ):
                saw_protocol_stream = True
                if parsed_doc.get("status") not in (None, "SUCCESS", "success", "ok") or parsed_doc.get("error"):
                    terminal_error = True
                    note_error(parsed_doc)
                    final = None
                else:
                    response = parsed_doc.get("response")
                    if parsed_doc.get("denied_actions") and (
                        not isinstance(response, str) or not response.strip()
                    ):
                        terminal_error = True
                        note_error(parsed_doc)
                        final = None
                    elif isinstance(response, str) and response.strip():
                        parsed = extract_json(response)
                        if parsed is not None:
                            final = (parsed, response)
                    elif isinstance(response, dict):
                        final = (response, json.dumps(response))
            elif not _is_protocol_envelope(parsed_doc):
                final = (parsed_doc, stdout)
        else:
            for event in _json_lines(stdout):
                session = _extract_session(event, session)
                kind = str(event.get("type", "")).lower()
                if kind in ("error", "turn.failed") or (
                    event.get("error") and _is_protocol_envelope(event)
                ):
                    saw_protocol_stream = True
                    terminal_error = True
                    note_error(event)
                    final = None
                elif "conversation_id" in event or "response" in event or "denied_actions" in event:
                    saw_protocol_stream = True
                    if event.get("status") not in (None, "SUCCESS", "success", "ok") or event.get("error"):
                        terminal_error = True
                        note_error(event)
                        final = None
                    elif event.get("denied_actions") and (
                        not isinstance(event.get("response"), str)
                        or not event.get("response").strip()
                    ):
                        terminal_error = True
                        note_error(event)
                        final = None
                    elif not is_truncated and not terminal_error:
                        response = event.get("response")
                        if isinstance(response, str) and response.strip():
                            parsed = extract_json(response)
                            if parsed is not None:
                                final = (parsed, response)
                        elif isinstance(response, dict):
                            final = (response, json.dumps(response))
    else:
        for event in _json_lines(stdout):
            session = _extract_session(event, session)
            kind = str(event.get("type", "")).lower()
            if kind in ("error", "turn.failed"):
                saw_protocol_stream = True
                terminal_error = True
                note_error(event)
                final = None
                continue
            if runtime == "codex":
                if kind in PROTOCOL_EVENT_TYPES:
                    saw_protocol_stream = True
                if event.get("error") and _is_protocol_envelope(event):
                    terminal_error = True
                    note_error(event)
                    final = None
                    continue
                item = event.get("item") if isinstance(event.get("item"), dict) else {}
                item_type = str(item.get("type", "")).lower()
                if (terminal_error or kind in EVENT_TYPES
                        or item_type in ("command_execution", "reasoning", "tool_call", "mcp_tool_call")):
                    continue
                if kind == "item.completed":
                    text = item.get("text") or item.get("content")
                    if isinstance(text, str):
                        parsed = extract_json(text)
                        if parsed is not None:
                            final = (parsed, text)
                elif kind in ("result", "final"):
                    text = event.get("text") or event.get("content") or event.get("result")
                    parsed = extract_json(text) if isinstance(text, str) else (
                        text if isinstance(text, dict) else None)
                    if parsed is not None and not _is_protocol_envelope(parsed):
                        final = (parsed, text if isinstance(text, str) else json.dumps(parsed))
            elif runtime in ("nemotron", "flash"):
                if kind in PROTOCOL_EVENT_TYPES:
                    saw_protocol_stream = True
                if event.get("error") and _is_protocol_envelope(event):
                    terminal_error = True
                    note_error(event)
                    final = None
                    continue
                if terminal_error or kind in EVENT_TYPES:
                    continue
                if kind in ("text", "result", "final", "assistant", "message", "output"):
                    part = event.get("part") if isinstance(event.get("part"), dict) else {}
                    text = (part.get("text") or event.get("result") or event.get("text")
                            or event.get("content") or event.get("output"))
                    parsed = extract_json(text) if isinstance(text, str) else (
                        text if isinstance(text, dict) else None)
                    if parsed is not None:
                        final = (parsed, text if isinstance(text, str) else json.dumps(parsed))

    if runtime == "codex" and last_message_text and not terminal_error:
        parsed = extract_json(last_message_text)
        if parsed is not None and not _is_protocol_envelope(parsed):
            final = (parsed, last_message_text)
            session = _extract_session(parsed, session)
    if final is None and not saw_protocol_stream and not terminal_error and not is_truncated:
        parsed = _extract_standalone_json(stdout)
        if parsed is not None and not _is_protocol_envelope(parsed):
            final = (parsed, stdout)
    # Explicit priority, never last-error-wins: an actionable error survives a
    # later generic error or answer.
    error_structured = max(errors, key=_error_priority) if errors else None
    if error_structured is not None:
        final = None
    return TerminalParse(
        final[0] if final else None,
        session,
        final[1] if final else None,
        error_structured,
    )


REFUSAL_MARKERS = (
    "scope refusal", "out of scope", "policy refusal", "policy violation",
    "refused to", "cannot assist with", "not permitted by policy",
)
RATE_MARKERS = (
    "rate limit", "quota exceeded", "free usage limit", "too many requests",
    "throttled", "throttling",
)
OUTAGE_MARKERS = (
    "temporarily unavailable", "temporary outage", "service unavailable",
    "connection reset", "timed out", "timeout occurred", "bad gateway",
    "gateway timeout",
)
RATE_STATUS_RE = re.compile(
    r"\b(?:http(?:/\d(?:\.\d)?)?\s+429|status(?:\s*code)?\s*[:=]\s*429|"
    r"error\s+429|429\s+(?:too many requests|rate[- ]limit))\b"
)
OUTAGE_STATUS_RE = re.compile(
    r"\b(?:http(?:/\d(?:\.\d)?)?\s+(?:502|503|504)|"
    r"status(?:\s*code)?\s*[:=]\s*(?:502|503|504)|"
    r"(?:502|503|504)\s+(?:bad gateway|service unavailable|gateway timeout))\b"
)


def _http_status(structured):
    """Strict integer HTTP status from nested or top-level fields.

    A null value falls through to the next candidate. Booleans and floats are
    never coerced into statuses.
    """
    if not isinstance(structured, dict):
        return None
    candidates = [structured]
    payload = structured.get("error")
    if isinstance(payload, dict):
        candidates.append(payload)
    for obj in candidates:
        for key in ("status", "status_code", "code"):
            value = obj.get(key)
            if type(value) is int and value > 0:
                return value
    return None


def _error_priority(error):
    """Actionable provider errors outrank generic backend errors."""
    kind = classify_failure(structured=error)
    return {"scope_refusal": 4, "rate_limit": 3, "temporary_outage": 2}.get(kind, 1)


def classify_failure(*, returncode=None, stdout="", stderr="", error=None,
                     exception=None, structured=None):
    """Narrow classification: structured code/status first, then explicit markers.

    A bare word such as ``scope`` or ``policy`` or an assertion number such as
    ``pixel offset 429`` or ``pixel offset 503`` is classified as an ordinary
    implementation failure, not a refusal or runtime-wide throttle.
    """
    code = ""
    structured_text = ""
    if isinstance(structured, dict):
        payload = structured.get("error", structured)
        if isinstance(payload, dict):
            code = str(payload.get("code", payload.get("type", "")) or "").lower()
            code = code.replace("_", " ").replace("-", " ")
            structured_text = str(payload.get("message", "") or "").lower()
        else:
            structured_text = str(payload or "").lower()
            code = str(structured.get("code", "") or "").lower().replace("_", " ").replace("-", " ")
    status_code = _http_status(structured)
    text = " ".join(str(part or "") for part in
                    (stdout, stderr, error, structured_text)).lower()
    if isinstance(exception, OSError):
        return "infrastructure"
    if any(marker in code or marker in text for marker in REFUSAL_MARKERS):
        return "scope_refusal"
    if status_code == 429 or RATE_STATUS_RE.search(text) or any(
        marker in code or marker in text for marker in RATE_MARKERS
    ):
        return "rate_limit"
    if status_code in (502, 503, 504) or OUTAGE_STATUS_RE.search(text) or any(
        marker in code or marker in text for marker in OUTAGE_MARKERS
    ):
        return "temporary_outage"
    if returncode in (126, 127, 137):
        return "infrastructure"
    return "implementation"


@dataclass
class ProcessResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""
    duration: float = 0.0
    resource: dict | None = None
    session_reference: str | None = None
    structured: dict | None = None
    error: str | None = None
    exception: BaseException | None = None
    stream_text: str = ""
    stream_truncated: bool = False
    tree_confirmed: bool = True

    @classmethod
    def from_exception(cls, exception, duration=0.0, resource=None):
        return cls(returncode=127, stderr=str(exception), duration=duration,
                   resource=resource, error=str(exception), exception=exception)


class TailBuffer:
    """Strictly bounded streaming tail buffer; never retains more than ``limit`` chars."""

    def __init__(self, limit):
        self.limit = max(1, int(limit))
        self.parts = []
        self.length = 0
        self.total = 0

    def append(self, data):
        if not data:
            return
        self.total += len(data)
        if len(data) >= self.limit:
            self.parts = [data[-self.limit:]]
            self.length = self.limit
            return
        self.parts.append(data)
        self.length += len(data)
        while self.length > self.limit and self.parts:
            excess = self.length - self.limit
            if len(self.parts[0]) <= excess:
                self.length -= len(self.parts.pop(0))
            else:
                self.parts[0] = self.parts[0][excess:]
                self.length -= excess

    def raw(self):
        return "".join(self.parts)

    def text(self):
        raw = self.raw()
        if self.total > self.limit:
            return f"[truncated {self.total - self.limit} chars]\n" + raw
        return raw


def _resource_snapshot():
    snapshot = {"cpu_seconds": time.process_time()}
    try:
        import resource  # Unix only; unavailable on Windows.
        usage = resource.getrusage(resource.RUSAGE_CHILDREN)
        snapshot["maxrss"] = usage.ru_maxrss
        snapshot["child_cpu_seconds"] = usage.ru_utime + usage.ru_stime
    except ImportError:
        pass
    return snapshot


def _resource_delta(before, after):
    return {key: value - before.get(key, value)
            for key, value in after.items()}


if os.name == "nt":
    class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _IO_COUNTERS(ctypes.Structure):
        _fields_ = [("v", ctypes.c_uint64)] * 6

    class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", _IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    class _JOBOBJECT_BASIC_PROCESS_ID_LIST(ctypes.Structure):
        _fields_ = [
            ("NumberOfAssignedProcesses", wintypes.DWORD),
            ("NumberOfProcessIdsInList", wintypes.DWORD),
            ("ProcessIdList", ctypes.c_size_t * 64),
        ]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _ntdll = ctypes.WinDLL("ntdll")
    _FILETIME = wintypes.FILETIME
else:
    _kernel32 = None
    _ntdll = None
    _FILETIME = None


class _WinJob:
    """Windows Job Object wrapper to contain and verify process-tree termination."""

    def __init__(self):
        self.handle = None
        if _kernel32 is None:
            return
        job = _kernel32.CreateJobObjectW(None, None)
        if not job:
            return
        info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not _kernel32.SetInformationJobObject(
            job, 9, ctypes.byref(info), ctypes.sizeof(info)
        ):
            _kernel32.CloseHandle(job)
            return
        self.handle = job

    def assign(self, process_handle):
        if not self.handle or _kernel32 is None:
            return False
        return bool(_kernel32.AssignProcessToJobObject(self.handle, int(process_handle)))

    def active_count(self):
        if not self.handle or _kernel32 is None:
            return 0
        pids = _JOBOBJECT_BASIC_PROCESS_ID_LIST()
        ok = _kernel32.QueryInformationJobObject(
            self.handle, 3, ctypes.byref(pids), ctypes.sizeof(pids), None
        )
        if not ok:
            # ERROR_MORE_DATA (234) means >64 processes are still alive in the job.
            if ctypes.get_last_error() == 234:
                return max(1, pids.NumberOfAssignedProcesses)
            return 1
        return int(pids.NumberOfAssignedProcesses)

    def terminate(self, timeout=1.0):
        if not self.handle or _kernel32 is None:
            return False
        deadline = time.monotonic() + max(0.0, float(timeout))
        if time.monotonic() >= deadline:
            return False
        if not _kernel32.TerminateJobObject(self.handle, 1):
            return False
        while time.monotonic() < deadline:
            if self.active_count() == 0:
                return True
            rem = deadline - time.monotonic()
            if rem <= 0.0:
                break
            time.sleep(min(0.01, rem))
        if time.monotonic() >= deadline:
            return False
        return self.active_count() == 0

    def close(self):
        if self.handle and _kernel32 is not None:
            try:
                _kernel32.CloseHandle(self.handle)
            finally:
                self.handle = None


def _is_pid_alive(pid):
    if not pid or pid <= 0:
        return False
    if os.name == "nt" and _kernel32 is not None:
        h = _kernel32.OpenProcess(0x00101000, False, int(pid))
        if not h:
            err = ctypes.get_last_error()
            # ERROR_INVALID_PARAMETER (87): process does not exist.
            return err != 87
        try:
            res = _kernel32.WaitForSingleObject(h, 0)
            return res != 0  # WAIT_OBJECT_0 == 0 means exited
        finally:
            _kernel32.CloseHandle(h)
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _get_process_identity(pid, *, handle=None):
    """Capture an OS-level process-instance identity token to defeat PID recycling."""
    if not pid or pid <= 0:
        return None
    pid = int(pid)
    if os.name == "nt":
        if _kernel32 is None or _FILETIME is None:
            return None
        own_handle = False
        proc_h = int(handle) if handle is not None else None
        if proc_h is None:
            proc_h = _kernel32.OpenProcess(0x00101000, False, pid)
            if not proc_h:
                return None
            own_handle = True
        try:
            if handle is None and _kernel32.WaitForSingleObject(proc_h, 0) == 0:
                return None
            ct, et, kt, ut = _FILETIME(), _FILETIME(), _FILETIME(), _FILETIME()
            if not _kernel32.GetProcessTimes(
                proc_h, ctypes.byref(ct), ctypes.byref(et),
                ctypes.byref(kt), ctypes.byref(ut),
            ):
                return None
            creation_time = (int(ct.dwHighDateTime) << 32) | int(ct.dwLowDateTime)
            return {"kind": "win32_creation_time", "pid": pid, "creation_time": creation_time}
        finally:
            if own_handle:
                _kernel32.CloseHandle(proc_h)
    try:
        stat_path = Path(f"/proc/{pid}/stat")
        if not stat_path.is_file():
            return None
        text = stat_path.read_text(encoding="utf-8", errors="replace")
        rparen = text.rfind(")")
        if rparen == -1:
            return None
        fields = text[rparen + 1:].split()
        if len(fields) <= 19:
            return None
        pgid = os.getpgid(pid)
        return {
            "kind": "proc_stat_starttime", "pid": pid,
            "starttime": fields[19], "pgid": pgid,
        }
    except OSError:
        return None


def _process_identity_matches(expected, current):
    if not isinstance(expected, dict) or not isinstance(current, dict):
        return False
    if expected.get("kind") != current.get("kind") or expected.get("pid") != current.get("pid"):
        return False
    kind = expected.get("kind")
    if kind == "win32_creation_time":
        return (expected.get("creation_time") is not None
                and expected.get("creation_time") == current.get("creation_time"))
    if kind == "proc_stat_starttime":
        return (expected.get("starttime") is not None
                and expected.get("starttime") == current.get("starttime"))
    return False


def _terminate_tree(pid, timeout, *, expected_identity=None, deadline=None):
    """Fail closed: never signal an unowned process by numeric PID/PGID.

    An identity lookup cannot close the PID-reuse race between validation and
    signalling. Recovery leaves the attempt and worktree for explicit
    reconciliation; only a tracked ``ProcessHandle`` (job object, unreaped
    child or owned process group) may cancel a live process.
    """
    return False


class ProcessHandle:
    """A live process whose stdin, stdout and stderr are drained as it runs."""

    def __init__(self, popen, argv, stdin, started, deadline, runner,
                 log_limit=65536, result_limit=1_000_000, job=None):
        self.popen = popen
        self.argv = argv
        self.stdin = stdin
        self.started = started
        self.deadline = deadline
        self.runner = runner
        self._job = job
        self._pgid = popen.pid if os.name != "nt" else None
        self._process_identity = getattr(popen, "process_identity", None)
        if self._process_identity is None and getattr(popen, "pid", None):
            if os.name == "nt":
                if getattr(popen, "_handle", None) is not None:
                    self._process_identity = _get_process_identity(
                        popen.pid, handle=popen._handle)
            else:
                self._process_identity = _get_process_identity(popen.pid)
        self._tree_containment = (
            job is not None and getattr(job, "handle", None) is not None
            if os.name == "nt" else self._pgid is not None
        )
        self._cancelled = False
        self._cancel_confirmed = False
        self._timed_out = False
        self.tree_confirmed = True
        self.out_tail = TailBuffer(log_limit)
        self.err_tail = TailBuffer(log_limit)
        self.out_full = TailBuffer(result_limit)
        self.err_full = TailBuffer(result_limit)
        self._threads = []
        if stdin is not None and popen.stdin is not None:
            self._threads.append(threading.Thread(target=self._write_stdin,
                                                  daemon=True))
        if popen.stdout is not None:
            self._threads.append(threading.Thread(
                target=self._drain, args=(popen.stdout, self.out_tail, self.out_full),
                daemon=True))
        if popen.stderr is not None:
            self._threads.append(threading.Thread(
                target=self._drain, args=(popen.stderr, self.err_tail, self.err_full),
                daemon=True))
        for thread in self._threads:
            thread.start()

    def _write_stdin(self):
        try:
            self.popen.stdin.write(self.stdin)
            self.popen.stdin.flush()
        except (OSError, ValueError):
            pass
        finally:
            try:
                self.popen.stdin.close()
            except OSError:
                pass

    @staticmethod
    def _drain(stream, tail, full):
        try:
            while True:
                chunk = stream.readline(4096)
                if not chunk:
                    break
                tail.append(chunk)
                full.append(chunk)
        except (OSError, ValueError):
            pass
        finally:
            try:
                stream.close()
            except OSError:
                pass

    def _join(self, timeout=None):
        wait = self.runner.cleanup_timeout if timeout is None else timeout
        deadline = time.monotonic() + max(0.0, wait)
        for thread in self._threads:
            thread.join(max(0.0, deadline - time.monotonic()))
        return not any(thread.is_alive() for thread in self._threads)

    def _tree_has_live_processes(self):
        if self._job is not None and self._job.handle is not None:
            return self._job.active_count() > 0
        if os.name == "nt":
            # Without a live Job Object, descendant absence cannot be confirmed.
            return True
        try:
            os.killpg(self._pgid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True

    def _kill_tree(self, deadline):
        """Cancel only the process we own, using one caller-owned deadline."""
        if deadline - time.monotonic() <= 0.0:
            return False
        if self._job is not None and self._job.handle is not None:
            return self._job.terminate(max(0.0, deadline - time.monotonic()))
        if os.name == "nt":
            # Without a live Job Object, descendants cannot be independently
            # confirmed. Terminate the direct child through its stored handle,
            # never through a recycled numeric PID/taskkill; reconciliation
            # stays quarantined because the tree is not confirmed empty.
            try:
                self.popen.kill()
            except (OSError, AttributeError):
                return False
            try:
                self.popen.wait(timeout=max(0.0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                return False
            return False
        # A reaped leader's former numeric PGID can already name an unrelated
        # group. Automatic launches require Windows; legacy POSIX handles fail closed.
        if self.popen.poll() is not None:
            return False
        try:
            os.killpg(self._pgid, getattr(signal, "SIGKILL", 9))
        except ProcessLookupError:
            return True
        except OSError:
            return False
        if self.popen.poll() is None:
            rem_wait = deadline - time.monotonic()
            if rem_wait <= 0.0:
                return False
            try:
                self.popen.wait(timeout=rem_wait)
            except subprocess.TimeoutExpired:
                return False
        while time.monotonic() < deadline:
            if not self._tree_has_live_processes():
                return True
            rem_sleep = deadline - time.monotonic()
            if rem_sleep <= 0.0:
                break
            time.sleep(min(0.01, rem_sleep))
        return not self._tree_has_live_processes()

    def _build_result(self, *, returncode, confirmed, error=None):
        return ProcessResult(
            returncode=returncode,
            stdout=self.out_tail.text(), stderr=self.err_tail.text(),
            stream_text=self.out_full.raw(),
            stream_truncated=self.out_full.total > self.out_full.limit,
            duration=max(0.0, self.runner.monotonic() - self.started),
            resource=_resource_delta(self.runner.snapshot, _resource_snapshot()),
            error=error,
            tree_confirmed=confirmed,
        )

    def poll(self, timeout=None):
        budget = self.runner.cleanup_timeout if timeout is None else max(0.0, float(timeout))
        op_deadline = time.monotonic() + budget
        if self.popen.poll() is None:
            if self._cancelled:
                threads_done = self._join(timeout=0.0)
                confirmed = self._cancel_confirmed and threads_done
                self.tree_confirmed = confirmed
                rc = 124 if (self._timed_out or self.popen.returncode is None) else self.popen.returncode
                err = "process timed out" if self._timed_out else None
                return self._build_result(returncode=rc, confirmed=confirmed, error=err)
            if self.runner.monotonic() < self.deadline:
                return None
            self._timed_out = True
            cancel_ok = self.cancel(deadline=op_deadline)
            return self._build_result(
                returncode=124, confirmed=cancel_ok, error="process timed out")
        if self._cancelled:
            threads_done = self._join(timeout=0.0)
            confirmed = self._cancel_confirmed and threads_done
            self.tree_confirmed = confirmed
            rc = 124 if self._timed_out else self.popen.returncode
            err = "process timed out" if self._timed_out else None
            return self._build_result(returncode=rc, confirmed=confirmed, error=err)

        # Allow briefly flushed pipes to hit EOF cleanly; if any descendant
        # survived the root process or kept pipes open, terminate the tree.
        threads_done = self._join(timeout=min(0.05, max(0.0, op_deadline - time.monotonic())))
        if not self._tree_containment:
            if not threads_done:
                if op_deadline - time.monotonic() > 0.0:
                    self._kill_tree(op_deadline)
                self._join(timeout=max(0.0, op_deadline - time.monotonic()))
            confirmed = False
        elif not threads_done or self._tree_has_live_processes():
            killed = self._kill_tree(op_deadline)
            threads_done = self._join(timeout=max(0.0, op_deadline - time.monotonic()))
            confirmed = killed and threads_done and not self._tree_has_live_processes()
        else:
            confirmed = True
        self.tree_confirmed = confirmed
        if self._job is not None and confirmed:
            self._job.close()
        return self._build_result(returncode=self.popen.returncode, confirmed=confirmed)

    def cancel(self, timeout=None, *, deadline=None):
        if self._cancelled and self._cancel_confirmed:
            return True
        if deadline is None:
            budget = self.runner.cleanup_timeout if timeout is None else max(0.0, float(timeout))
            deadline = time.monotonic() + budget
        op_deadline = deadline
        if time.monotonic() >= op_deadline:
            return False
        if os.name != "nt" and self.popen.poll() is not None:
            return False
        confirmed = True
        running = self.popen.poll() is None
        if time.monotonic() >= op_deadline:
            return False
        if running or self._tree_has_live_processes():
            killed = self._kill_tree(op_deadline)
            if time.monotonic() >= op_deadline:
                self._cancelled = True
                self._cancel_confirmed = False
                self.tree_confirmed = False
                return False
            if self.popen.poll() is None:
                rem_wait = op_deadline - time.monotonic()
                if rem_wait > 0.0:
                    try:
                        self.popen.wait(timeout=rem_wait)
                    except subprocess.TimeoutExpired:
                        confirmed = False
                else:
                    confirmed = False
            if time.monotonic() >= op_deadline:
                # The child wait already consumed the whole cleanup budget.
                # Querying/closing the owned Job now would start work after the
                # deadline; leave the handle for a later bounded cleanup.
                self._cancelled = True
                self._cancel_confirmed = False
                self.tree_confirmed = False
                return False
            if os.name != "nt":
                reaped = self.popen.poll() is not None
                live = self._tree_has_live_processes()
                confirmed = confirmed and reaped and not live
            else:
                confirmed = confirmed and killed and not self._tree_has_live_processes()
        threads_done = self._join(timeout=max(0.0, op_deadline - time.monotonic()))
        if time.monotonic() >= op_deadline:
            # The output-reader join consumed the remaining cleanup budget.
            # Confirming here could let the caller drop the worktree lock while
            # the owned Job is still open, so leave it for a later bounded
            # cleanup instead.
            self._cancelled = True
            self._cancel_confirmed = False
            self.tree_confirmed = False
            return False
        confirmed = confirmed and threads_done and self._tree_containment
        self._cancelled = True
        self._cancel_confirmed = confirmed
        self.tree_confirmed = confirmed
        if self._job is not None and confirmed:
            self._job.close()
        return confirmed


class SubprocessRunner:
    """Real process execution: list argv, no shell, bounded streamed IO."""

    def __init__(self, clock=None, log_limit=65536, result_limit=1_000_000,
                 cleanup_timeout=5.0):
        self.monotonic = getattr(clock or SystemClock(), "monotonic", time.monotonic)
        self.snapshot = _resource_snapshot()
        self.log_limit = log_limit
        self.result_limit = result_limit
        self.cleanup_timeout = cleanup_timeout

    def start(self, argv, cwd=None, input=None, timeout=None):
        if os.name != "nt":
            raise OSError("automatic process dispatch requires Windows Job Object containment")
        resolved_argv = resolve_executable_argv(argv)
        deadline = self.monotonic() + (timeout or 900.0)
        job = _WinJob()
        if job.handle is None or _ntdll is None:
            job.close()
            raise OSError("could not create a Windows kill-on-close Job Object")
        creationflags = (
            getattr(subprocess, "CREATE_SUSPENDED", 0x00000004)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        )
        popen = None
        try:
            popen = subprocess.Popen(
                resolved_argv, cwd=cwd,
                stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace",
                start_new_session=False,
                creationflags=creationflags,
            )
            if not job.assign(popen._handle):
                raise OSError("could not assign provider to its Windows Job Object")
            status = _ntdll.NtResumeProcess(int(popen._handle))
            if type(status) is int and status < 0:
                raise OSError(status, "NtResumeProcess failed")
            return ProcessHandle(popen, resolved_argv, input, self.monotonic(),
                                 deadline, self, self.log_limit, self.result_limit,
                                 job=job)
        except BaseException:
            if popen is not None:
                try:
                    popen.kill()
                except (OSError, AttributeError):
                    pass
                try:
                    popen.wait(timeout=self.cleanup_timeout)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            job.close()
            raise

    def start_check(self, argv, cwd=None, timeout=None):
        return self.start(argv, cwd=cwd, timeout=timeout)

    def poll(self, handle, timeout=None):
        return _call_with_optional_timeout(handle.poll, timeout=timeout)

    def cancel(self, handle, token=None, timeout=None):
        return _call_with_optional_timeout(handle.cancel, timeout=timeout)

    def check(self, argv, cwd=None, timeout=None):
        before = _resource_snapshot()
        handle = self.start(argv, cwd=cwd, timeout=timeout)
        deadline = self.monotonic() + (timeout or 900.0)
        while True:
            result = self.poll(handle)
            if result is not None:
                result.resource = _resource_delta(before, _resource_snapshot())
                return result
            if self.monotonic() >= deadline:
                confirmed = self.cancel(handle)
                return ProcessResult(returncode=124,
                                     stderr="acceptance command timed out",
                                     error="acceptance command timed out",
                                     tree_confirmed=confirmed)
            time.sleep(0.01)


def _call_with_optional_kwarg(fn, kw_name, kw_val, *args, **kwargs):
    if kw_val is not None:
        try:
            sig = inspect.signature(fn)
            if kw_name in sig.parameters or any(
                p.kind == inspect.Parameter.VAR_KEYWORD
                for p in sig.parameters.values()
            ):
                kwargs[kw_name] = kw_val
        except (TypeError, ValueError):
            pass
    return fn(*args, **kwargs)


def _call_with_optional_timeout(fn, *args, timeout=None, **kwargs):
    return _call_with_optional_kwarg(fn, "timeout", timeout, *args, **kwargs)


@dataclass
class InFlight:
    token: str
    task_id: str
    runtime: str
    worktree: str | None
    handle: object
    phase: str = "running"
    structured: dict | None = None
    session: str | None = None
    build_location: str | None = None
    acceptance_cmd: list | None = None
    lease_until: float | None = None
    last_renewed_mono: float = 0.0


class Dispatcher:
    def __init__(self, store, config=None, runner=None, clock=None):
        self.store = store
        self.config = config if config is not None else Config.load()
        self.clock = clock or store.clock
        self.runner = runner if runner is not None else SubprocessRunner(
            clock=self.clock, log_limit=self.config.log_limit,
            result_limit=self.config.result_limit,
            cleanup_timeout=self.config.cleanup_timeout)
        self.handles = {}
        self._recovery_pending = {}
        self._recovery_events = []
        self._stop = threading.Event()
        self._draining = False
        self.sleep = time.sleep

    def _note_recovery(self, token, reason):
        """Record why an owned launch was abandoned instead of losing it."""
        self._recovery_pending[token] = reason
        self._recovery_events.append({"token": token, "reason": reason})

    # -- control -------------------------------------------------------
    def stop(self):
        self._stop.set()

    @property
    def stopped(self):
        return self._stop.is_set()

    def recover(self):
        report = self.store.expire_stale_leases(
            self.clock.now(), detailed=True, confirm_termination=False,
            default_max_attempts=self.config.max_attempts)
        # Return task IDs for compatibility; keep tokens for handle cancellation.
        self._last_recovery = report
        confirmed_tokens = set()
        for token in report["tokens"]:
            if token in self.handles and self._drop(token):
                confirmed_tokens.add(token)
        # Recovery never signals a numeric PID/PGID: an identity check cannot
        # defeat PID reuse. Only handles we still own can be cancelled safely;
        # every other worktree stays quarantined for explicit reconciliation.
        for _pid, worktree, token in report["pids"]:
            if worktree and token in confirmed_tokens:
                self.store.release_worktree(worktree, token, reconciled=True)
        return report["tasks"]

    def _drop(self, token, timeout=None):
        inflight = self.handles.get(token)
        if inflight is None:
            return True
        cancel = getattr(self.runner, "cancel", None)
        if cancel is None:
            confirmed = not hasattr(inflight.handle, "popen")
        else:
            res = _call_with_optional_timeout(
                cancel, inflight.handle, token=token, timeout=timeout)
            confirmed = res if isinstance(res, bool) else not hasattr(inflight.handle, "popen")
        if confirmed:
            self.handles.pop(token, None)
            self.store.release_launch_lock(inflight.worktree, token)
        return confirmed

    def _drop_orphans(self):
        for token in list(self.handles):
            attempt = self.store.attempt_by_token(token)
            if attempt is None or attempt["state"] not in ("running", "accepting", "stale"):
                self._drop(token)

    def _renew(self, now=None, *, force=True):
        if self._stop.is_set() or self._draining:
            return
        mono_now = time.monotonic()
        half_lease = self.config.lease_seconds * 0.5
        renew_interval = self.config.lease_seconds * 0.25
        for token in list(self.handles):
            if not force and self.store._tx_deadline is not None and time.monotonic() >= self.store._tx_deadline:
                raise ConflictError("shutdown write budget exhausted")
            inflight = self.handles.get(token)
            if inflight is None:
                continue
            current = self.clock.now()
            if not force:
                if inflight.lease_until is not None:
                    if (current < inflight.lease_until - half_lease
                            and mono_now - inflight.last_renewed_mono < renew_interval):
                        continue
                elif mono_now - inflight.last_renewed_mono < renew_interval:
                    continue
            new_until = current + self.config.lease_seconds
            w0 = time.monotonic()
            renewed = self.store.renew_lease(token, new_until, now=current)
            now_m = time.monotonic()
            if renewed:
                inflight.lease_until = new_until
                inflight.last_renewed_mono = now_m
            if (not force and self.store._tx_deadline is not None
                    and now_m >= self.store._tx_deadline and (now_m - w0) > 0.01):
                raise ConflictError("shutdown write budget exhausted")

    # -- one bounded pass ----------------------------------------------
    def tick(self, max_dispatches=None):
        if self._stop.is_set() or self._draining:
            # A stopped/draining supervisor starts no recovery write, renewal,
            # collection or dispatch; ownership is left for next-start recovery.
            return {"started": 0, "completed": 0, "recovered": 0,
                    "misses": 0, "skipped_unsupported": 0}
        recovered = self.recover()
        self._drop_orphans()
        self._renew()
        completed = self._collect_ready()
        limit = self.config.cycle_limit if max_dispatches is None else max_dispatches
        started, misses, skipped = 0, 0, 0
        counts = self.store.active_counts()
        while started < limit and not self._stop.is_set() and not self._draining:
            if counts["total"] >= self.config.global_concurrency:
                break
            now = self.clock.now()
            cooldowns = self.store.runtime_cooldowns(now)
            candidates = self.store.dispatchable(
                now, cooldowns=cooldowns,
                default_max_attempts=self.config.max_attempts)
            progressed = False
            for task in candidates:
                runtime = task["agent"]
                if runtime not in SUPPORTED_RUNTIMES or runtime not in self.config.worktrees:
                    self._skip_unsupported(task)
                    skipped += 1
                    continue
                per_runtime = self.config.per_runtime_concurrency.get(
                    runtime, self.config.global_concurrency)
                if counts.get(runtime, 0) >= per_runtime:
                    continue
                if not self._start(task, now):
                    misses += 1
                    continue
                counts[runtime] = counts.get(runtime, 0) + 1
                counts["total"] += 1
                started += 1
                progressed = True
                break
            if not progressed:
                break
        if started or self.handles:
            completed += self._collect_ready()
        return {"started": started, "completed": completed,
                "recovered": len(recovered), "misses": misses,
                "skipped_unsupported": skipped}

    def _skip_unsupported(self, task):
        blockers = self.store.blockers(task["id"])
        if any(item["kind"] == "unsupported_assignment" and not item["resolved"]
               for item in blockers):
            return
        self.store.block_task(
            task["id"], "unsupported_assignment",
            f"runtime {task['agent']} has no automatic adapter; "
            "left pending for the supervised workflow", state="pending")

    def _collect_waiting(self, timeout=None):
        """Normal bounded completion wait; never used while stopping/draining."""
        budget = max(0.0, float(
            self.config.shutdown_timeout if timeout is None else timeout))
        deadline = time.monotonic() + budget
        completed = 0
        while self.handles and time.monotonic() < deadline and not self._stop.is_set():
            completed += self._collect(deadline=deadline)
            if self._stop.is_set() or self._draining:
                break
            if time.monotonic() >= deadline:
                break
            if self.handles:
                # Normal (non-shutdown) waiting keeps owned leases alive, but
                # each renewal -- including SQLite's busy wait -- must stay
                # inside the same collection budget. A competing writer or an
                # exhausted budget ends this pass instead of starting a fresh
                # transaction after the deadline.
                try:
                    with self.store.write_budget(deadline):
                        self._renew(force=False)
                except (ConflictError, sqlite3.OperationalError):
                    break
                rem = deadline - time.monotonic()
                if rem <= 0:
                    break
                self.sleep(min(0.01, rem))
        return completed

    def run_once(self):
        report = self.tick()
        report["completed"] += self._collect_waiting()
        finalized = self.finalize()
        report["finalized"] = finalized
        return report

    def run_cycles(self, cycles):
        reports = []
        for _ in range(max(0, min(int(cycles), self.config.max_cycles))):
            if self._stop.is_set():
                break
            reports.append(self.tick())
            if self.handles:
                self.sleep(0.05)
        if reports or self.handles:
            completed = self._collect_waiting()
            if reports:
                reports[-1]["completed"] += completed
            finalized = self.finalize()
            if reports:
                reports[-1]["finalized"] = finalized
        return reports

    def finalize(self, timeout=None):
        """Only poll/cancel/reap owned handles; leave queue state for recovery."""
        # Draining is a temporary scheduling pause: a dispatcher instance may
        # be reused after a bounded run, while SIGINT/SIGTERM stop is durable.
        self._draining = True
        drained = 0
        terminated = []
        try:
            # Real wall clock: an injected test clock may be frozen, and
            # shutdown must still be bounded in real time.
            total_budget = max(0.0, float(
                self.config.shutdown_timeout if timeout is None else timeout))
            deadline = time.monotonic() + total_budget
            cancel_reserve = min(0.05, total_budget * 0.5) if total_budget > 0 else 0.0
            reap_deadline = deadline - cancel_reserve
            # Reaping is not ingestion: no acceptance, publication, renewal or
            # terminal/failure DB write may start during a drain.
            while self.handles and time.monotonic() < reap_deadline:
                drained += self._collect(deadline=reap_deadline, publish=False)
                if self.handles:
                    rem = reap_deadline - time.monotonic()
                    if rem <= 0:
                        break
                    self.sleep(min(0.01, rem))
            for token in list(self.handles):
                rem = deadline - time.monotonic()
                if rem <= 0.0:
                    break
                self._drop(token, timeout=rem)
                terminated.append(token)
            return {"terminated": len(terminated), "drained": drained,
                    "remaining": len(self.handles),
                    "recovery_events": list(self._recovery_events)}
        finally:
            self._draining = False

    # -- process lifecycle --------------------------------------------
    def _pid_identity(self, handle):
        pid = getattr(handle, "pid", None)
        if pid is None:
            popen = getattr(handle, "popen", None)
            pid = getattr(popen, "pid", None)
        identity = getattr(handle, "_process_identity", None) or getattr(
            handle, "process_identity", None)
        if identity is None and pid:
            popen = getattr(handle, "popen", None)
            if os.name != "nt" or getattr(popen, "_handle", None) is not None:
                identity = _get_process_identity(
                    pid, handle=getattr(popen, "_handle", None))
        return pid, identity

    def _start(self, task, now):
        task_id, runtime = task["id"], task["agent"]
        worktree = task.get("worktree") or self.config.worktrees.get(runtime)
        prompt = task.get("prompt") or task["objective"]
        token = new_token()
        last_message = (f"{self.config.last_message}-{token}"
                        if runtime == "codex" else None)
        argv, stdin = build_command(
            runtime, prompt=prompt, worktree=worktree, config=self.config,
            model=task.get("model"), last_message=last_message)
        location = task.get("build_location") or str(
            Path(worktree) / self.config.build_root)
        acceptance = task.get("acceptance") or self.config.acceptance.get(runtime)
        lease_until = now + self.config.lease_seconds
        if self._stop.is_set() or self._draining:
            return False

        def spawn():
            if self._stop.is_set() or self._draining:
                raise _StoppedBeforeSpawn()
            return self.runner.start(
                argv, cwd=worktree, input=stdin,
                timeout=self.config.process_timeout)

        def on_spawned(handle):
            # Register the live handle locally before any fallible DB write.
            self.handles[token] = InFlight(
                token, task_id, runtime, worktree, handle,
                lease_until=lease_until, last_renewed_mono=time.monotonic())
            return self._pid_identity(handle)

        try:
            outcome = self.store.claim_and_launch(
                task_id, token, spawn=spawn, on_spawned=on_spawned,
                runtime=runtime, model=task.get("model"), worktree=worktree,
                command=argv, prompt=prompt,
                global_limit=self.config.global_concurrency,
                per_runtime_limit=self.config.per_runtime_concurrency,
                default_max_attempts=self.config.max_attempts, cooldown_now=now,
                build_location=location, acceptance_command=acceptance,
                lease_until=lease_until, now=now)
        except _StoppedBeforeSpawn:
            self.store.release_launch_lock(worktree, token)
            return False
        except ConflictError:
            if token in self.handles:
                self._drop(token, timeout=self.config.cleanup_timeout)
            else:
                self.store.release_launch_lock(worktree, token)
            return False
        except sqlite3.Error as exc:
            self._note_recovery(token, f"provider_launch_error: {exc.__class__.__name__}")
            if token in self.handles:
                self._drop(token, timeout=self.config.cleanup_timeout)
            else:
                self.store.release_launch_lock(worktree, token)
            return False
        if not outcome.ok:
            if outcome.handle is not None:
                # The atomic registration rolled back, but we still own a live
                # process. Cancel it through its handle and keep evidence that
                # the launch was abandoned rather than dropping it silently.
                self._note_recovery(token, outcome.reason)
                self._drop(token, timeout=self.config.cleanup_timeout)
            if outcome.reason == "spawn_failed":
                self.store.finalize_failure(
                    token, failure_class="infrastructure",
                    error=str(outcome.exception), retryable=False,
                    default_max_attempts=self.config.max_attempts,
                    now=self.clock.now())
                return True
            return False
        return True

    def _collect(self, deadline=None, *, publish=True):
        completed = 0
        for token, inflight in list(self.handles.items()):
            remaining = None
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
            if token in self._recovery_pending:
                # An abandoned atomic launch: cancel and reap the owned handle
                # without publishing or starting any new DB work.
                self._recovery_pending.pop(token, None)
                self._drop(token, timeout=remaining)
                continue
            result = _call_with_optional_timeout(
                self.runner.poll, inflight.handle, timeout=remaining)
            if result is None:
                continue
            if not getattr(result, "tree_confirmed", True):
                self._note_recovery(token, "unconfirmed_process_cleanup")
                continue
            del self.handles[token]
            if not publish or self._stop.is_set() or self._draining:
                # Drain only reaps; attempt and worktree stay for recovery.
                completed += 1
                continue
            now = self.clock.now()
            if inflight.phase == "accepting":
                if self._finish_acceptance(inflight, result, now, deadline=deadline):
                    completed += 1
            elif self._ingest(inflight, result, now, deadline=deadline):
                completed += 1
        return completed

    def _collect_ready(self, deadline=None, *, publish=True):
        """Drain every immediately available provider/acceptance phase."""
        completed = 0
        while self.handles:
            before = [(token, item.phase, id(item.handle))
                      for token, item in self.handles.items()]
            completed += self._collect(deadline=deadline, publish=publish)
            after = [(token, item.phase, id(item.handle))
                     for token, item in self.handles.items()]
            if before == after:
                break
            if deadline is not None and time.monotonic() >= deadline:
                break
        return completed

    def _read_last_message(self, inflight):
        if inflight.runtime != "codex":
            return None, False
        attempt = self.store.attempt_by_token(inflight.token)
        command = attempt.get("command") if attempt else None
        if not isinstance(command, list) or "-o" not in command:
            return None, False
        path = Path(command[command.index("-o") + 1])
        if not path.is_absolute():
            path = Path(inflight.worktree or ".") / path
        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                text = handle.read(self.config.result_limit + 1)
                truncated = len(text) > self.config.result_limit
                return text[:self.config.result_limit], truncated
        except OSError:
            return None, False

    def _last_message_text(self, inflight):
        text, _ = self._read_last_message(inflight)
        return text

    def _ingest(self, inflight, result, now, deadline=None):
        token, task_id, runtime = inflight.token, inflight.task_id, inflight.runtime
        if self._stop.is_set() or self._draining:
            return False
        # A poll may confirm a result only after the collection budget expired.
        # No terminal/failure/acceptance write may start from such a late poll;
        # the attempt stays live for the next recovery pass.
        if deadline is not None and time.monotonic() >= deadline:
            return False
        task = self.store.get_task(task_id)
        if task is None:
            return False
        if deadline is not None and time.monotonic() >= deadline:
            return False
        # Reading LAST_MESSAGE and parsing the stream can consume the rest of
        # the budget after the poll was confirmed in time. Every write below
        # runs under that same budget, so a late read can no longer start a
        # terminal transaction; a lock conflict ends this pass instead of
        # propagating an error or committing past the deadline.
        try:
            with self.store.write_budget(deadline):
                return self._finish_ingest(
                    inflight, result, now, task, deadline)
        except (ConflictError, sqlite3.OperationalError) as exc:
            self._note_recovery(
                token, f"terminal_write_error: {exc.__class__.__name__}")
            return False

    def _finish_ingest(self, inflight, result, now, task, deadline=None):
        token, task_id, runtime = inflight.token, inflight.task_id, inflight.runtime
        if not getattr(result, "tree_confirmed", True):
            self.store.finalize_failure(
                token, failure_class="infrastructure",
                error="process tree or output readers did not terminate cleanly",
                retryable=True, default_max_attempts=self.config.max_attempts,
                reconciled=False, now=self.clock.now())
            return False
        last_msg, lm_truncated = self._read_last_message(inflight)
        parsed = parse_provider_result(
            runtime, result.stream_text or result.stdout,
            last_message_text=None if lm_truncated else last_msg,
            truncated=getattr(result, "stream_truncated", False),
        )
        structured = parsed.structured
        if (not isinstance(structured, dict) and parsed.error_structured is None
                and isinstance(result.structured, dict)):
            structured = result.structured
        session = (parsed.session_reference or result.session_reference
                   or (structured.get("session_reference") if isinstance(structured, dict) else None))
        if not isinstance(structured, dict):
            for key in SESSION_KEYS:
                if isinstance(structured, dict) and isinstance(structured.get(key), str):
                    session = session or structured[key]
        attempt = self.store.attempt_by_token(token)
        acceptance = (attempt.get("acceptance_command") if attempt else None) \
            or task.get("acceptance") or self.config.acceptance.get(runtime)
        now = self.clock.now()
        if not self.store.record_terminal(
            token, result=result, structured=structured, session=session,
            final_text=parsed.final_text, log_limit=self.config.log_limit, now=now,
            acceptance_command=acceptance):
            return False
        if self._stop.is_set() or self._draining:
            return False
        if deadline is not None and time.monotonic() >= deadline:
            return False
        if type(result.returncode) is not int or result.returncode != 0:
            err_structured = (
                parsed.error_structured if parsed.error_structured is not None
                else (structured if isinstance(structured, dict) else None)
            )
            failure = classify_failure(
                returncode=result.returncode if type(result.returncode) is int else None,
                stdout=result.stdout,
                stderr=result.stderr, error=result.error,
                exception=result.exception, structured=err_structured)
            detail = result.error or result.stderr or result.stdout or (
                f"provider exited {result.returncode}")
            return bool(self._handle_failure(
                task_id, token, runtime, failure, detail, err_structured, now))
        if not isinstance(structured, dict) or parsed.error_structured is not None:
            failure = "implementation"
            detail = "provider stream did not contain a final JSON result"
            if parsed.error_structured is not None:
                failure = classify_failure(
                    returncode=result.returncode, stdout=result.stdout,
                    stderr=result.stderr, error=result.error,
                    exception=result.exception, structured=parsed.error_structured)
                detail = result.error or result.stderr or result.stdout or detail
            return bool(self._handle_failure(
                task_id, token, runtime, failure, detail, parsed.error_structured, now))
        if not acceptance:
            return bool(self.store.finalize_acceptance(
                token, result=None, accepted=False, exit_code=-1,
                detail="no deterministic acceptance command configured", now=now))
        if self._stop.is_set() or self._draining:
            # Shutdown/drain never launches acceptance nor starts new writes;
            # the attempt and lease stay for next-start recovery.
            return False
        acc_timeout = self.config.acceptance_timeout
        if deadline is not None:
            rem = deadline - time.monotonic()
            if rem <= 0.0:
                return False
            acc_timeout = min(acc_timeout, rem)
        renew_now = self.clock.now()
        new_until = renew_now + self.config.lease_seconds
        if not callable(getattr(self.runner, "start_check", None)):
            # Synchronous checks cannot be fenced against a rival worktree owner.
            return False

        def spawn_check():
            if self._stop.is_set() or self._draining:
                raise _StoppedBeforeSpawn()
            check_timeout = acc_timeout
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0.0:
                    raise _StoppedBeforeSpawn()
                check_timeout = min(check_timeout, remaining)
            return self.runner.start_check(
                acceptance, cwd=inflight.worktree, timeout=check_timeout)

        def on_check_spawned(acc_handle):
            # Track the live acceptance handle before any fallible DB write.
            self.handles[token] = InFlight(
                token, task_id, runtime, inflight.worktree, acc_handle,
                phase="accepting", structured=structured, session=session,
                build_location=task.get("build_location"),
                acceptance_cmd=acceptance,
                lease_until=new_until, last_renewed_mono=time.monotonic())
            return self._pid_identity(acc_handle)

        try:
            outcome = self.store.launch_owned(
                token, spawn=spawn_check, on_spawned=on_check_spawned,
                worktree=inflight.worktree, expected_state="accepting",
                now=renew_now, lease_until=new_until,
                expected_command=acceptance, deadline=deadline)
        except _StoppedBeforeSpawn:
            return False
        except (ConflictError, sqlite3.OperationalError) as exc:
            self._note_recovery(
                token, f"acceptance_launch_error: {exc.__class__.__name__}")
            if token in self.handles:
                self._drop(token, timeout=self.config.cleanup_timeout)
            return False
        if not outcome.ok:
            self._note_recovery(
                token, outcome.reason or "acceptance_launch_failed")
            if outcome.handle is not None:
                self._drop(token, timeout=self.config.cleanup_timeout)
            elif outcome.reason == "spawn_failed":
                return bool(self.store.finalize_acceptance(
                    token, result=None, accepted=False, exit_code=127,
                    detail=f"acceptance command failed to start: {outcome.exception}",
                    now=self.clock.now()))
            return False
        return False

    def _finish_acceptance(self, inflight, check, checked_at, deadline=None):
        task = self.store.get_task(inflight.task_id)
        if task is None:
            return False
        return self._record_acceptance_outcome(
            inflight.token, task, inflight.acceptance_cmd,
            inflight.structured, inflight.session, check, checked_at,
            deadline=deadline)

    def _record_acceptance_outcome(self, token, task, acceptance, structured,
                                   session, check, checked_at, deadline=None):
        if self._stop.is_set() or self._draining:
            return False
        if deadline is not None and time.monotonic() >= deadline:
            return False
        confirmed = getattr(check, "tree_confirmed", True)
        evidence = {
            "command": acceptance, "exit_code": check.returncode,
            "stdout": check.stdout[-self.config.log_limit:],
            "stderr": check.stderr[-self.config.log_limit:],
        }
        if not self.store.renew_lease(token, checked_at + self.config.lease_seconds,
                                      now=checked_at):
            return False
        if self._stop.is_set() or self._draining:
            return False
        if deadline is not None and time.monotonic() >= deadline:
            return False
        if not confirmed:
            self.store.finalize_acceptance(
                token, result=None, accepted=False,
                exit_code=check.returncode if (type(check.returncode) is int and check.returncode != 0) else 127,
                detail=check.stderr or "acceptance process tree did not terminate cleanly",
                acceptance=evidence, reconciled=False, now=checked_at)
            return False
        if type(check.returncode) is not int or check.returncode != 0:
            return bool(self.store.finalize_acceptance(
                token, result=None, accepted=False,
                exit_code=check.returncode if type(check.returncode) is int else 127,
                detail=check.stderr or check.stdout or "acceptance command failed",
                acceptance=evidence, reconciled=True, now=checked_at))
        return bool(self.store.finalize_acceptance(
            token, result=structured, accepted=True, session=session,
            build_location=task.get("build_location"), acceptance=evidence,
            reconciled=True, now=checked_at))

    def _handle_failure(self, task_id, token, runtime, failure_class, error,
                        structured, now):
        if self._stop.is_set() or self._draining:
            return False
        cooldown_until = None
        if failure_class in RETRYABLE:
            delay = self.config.cooldown_seconds.get(
                failure_class, self.config.cooldown_default)
            cooldown_until = now + delay
        return self.store.finalize_failure(
            token, failure_class=failure_class, error=error,
            retryable=failure_class in RETRYABLE, cooldown_until=cooldown_until,
            default_max_attempts=self.config.max_attempts, now=now)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("--once", action="store_true")
    run.add_argument("--cycles", type=int, default=1)
    run.add_argument("--config")
    recover = commands.add_parser("recover")
    recover.add_argument("--config")
    args = parser.parse_args(argv)

    try:
        config = Config.load(args.config) if args.config else Config.load()
        store = TaskStore(args.database, clock=SystemClock())
        dispatcher = Dispatcher(store, config=config)
    except (DatabaseUnavailableError, QueueError, OSError, ValueError) as exc:
        print(f"storage/configuration error: {exc}", file=sys.stderr)
        return 2

    if hasattr(signal, "SIGINT"):
        signal.signal(signal.SIGINT, lambda *_: dispatcher.stop())
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, lambda *_: dispatcher.stop())

    try:
        if args.command == "recover":
            tasks = dispatcher.recover()
            report = {"recovered": len(tasks), "tasks": tasks}
        elif args.once:
            report = dispatcher.run_once()
        else:
            report = dispatcher.run_cycles(args.cycles)
        print(json.dumps(report, sort_keys=True))
        return 0
    except (QueueError, OSError) as exc:
        print(f"dispatch error: {exc}", file=sys.stderr)
        return 1
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main())
