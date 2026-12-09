"""Read-only resource recommendations for the manual RE1 task queue.

Optional task metadata is a JSON object keyed by queue task ID. Fields are
competence (from ROLES), complexity (routine/advanced), urgency (normal/urgent),
and policy (allowed/refused/restricted).

The JSONL ledger uses execution_completed events with event_id, route_id,
occurred_at, and nonnegative total tokens or null.

Operator-verified telemetry is a JSON object keyed by route ID. Each entry
contains a sanitized source, observed_at, optional restricted and max_cost_usd,
and windows with name, remaining_percent and optional reset_at. Include every
applicable quota window. The cost bound must apply to every proposed task in
this run on that route. Use timestamps with UTC offsets in all inputs.
"""

import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3


# Local scheduling roles, independent of a provider's prices or subscription tiers.
ROLES = {
    "A0": (True, {"engineering": "advanced", "architecture": "advanced", "visual_qa": "advanced"}),
    "A1": (True, {"engineering": "advanced", "review": "advanced"}),
    "A2": (True, {"engineering": "advanced", "reconstruction": "advanced"}),
    "A3": (False, {"visual_qa": "advanced", "engineering": "routine"}),
    "A4": (False, {"engineering": "routine", "automation": "routine", "metadata": "routine"}),
}
WINDOWS = {"hour": timedelta(hours=1), "day": timedelta(days=1), "week": timedelta(days=7)}
COMPLEXITY = {"routine": 0, "advanced": 1}
TOKEN_BANDS = {"routine": (1000, 8000), "advanced": (8000, 64000)}
AGY_WINDOWS = {"Weekly": "week", "Five Hour": "five_hour"}
AGY_LINE = re.compile(
    r"Gemini Models\s+(Weekly|Five Hour) Limit Remaining\s+(\d{1,3})%\s+(\S+)"
)


def timestamp(value):
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("timestamps require a UTC offset")
    return parsed.astimezone(timezone.utc)


def utc(value):
    return value.isoformat().replace("+00:00", "Z")


def evidence(status, value, source, observed_at, **details):
    return {"status": status, "value": value, "source": source, "observed_at": observed_at, **details}


def unknown(source, observed_at, reason):
    return evidence("unavailable", None, source, observed_at, reason=reason)


def capture(path):
    try:
        return utc(datetime.fromtimestamp(path.stat().st_mtime, timezone.utc))
    except FileNotFoundError:
        return None


def finite_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def current(observation, now, max_age, expires_at=None):
    if observation["status"] != "verified":
        return observation
    observed = timestamp(observation["observed_at"])
    if observed > now:
        reason = "future_capture"
    elif expires_at and now >= expires_at:
        reason = "reset_passed_refresh_required"
    elif now - observed > max_age:
        reason = "stale_capture"
    else:
        return observation
    expired = unknown(observation["source"], observation["observed_at"], reason)
    expired["previous_observation"] = observation
    return expired


def quota_window(percent, reset, source, observed_at, now, max_age):
    if not finite_number(percent) or not 0 <= percent <= 100:
        raise ValueError("remaining_percent must be in [0, 100]")
    if reset is not None:
        reset_time = timestamp(reset)
        if reset_time <= timestamp(observed_at):
            raise ValueError("reset_at must be after its capture")
        reset_field = current(evidence("verified", utc(reset_time), source, observed_at),
                              now, max_age, reset_time)
    else:
        reset_time = None
        reset_field = unknown(source, observed_at, "reset_not_reported")
    allowance = current(evidence("verified", percent, source, observed_at),
                        now, max_age, reset_time)
    return {"remaining_percent": allowance, "reset_at": reset_field}


def read_telemetry(directory, now, normalized=None, *, max_age=timedelta(hours=2)):
    """Read bounded local captures and optionally ingest operator-verified observations."""
    sources = {
        "A0": ("omp-usage.json", "no NVIDIA allowance or reset reported"),
        "A1": ("codex-usage.json", "no Codex allowance or reset adapter"),
        "A2": ("agy-usage.txt", "Gemini window absent from capture"),
        "A3": ("opencode-stats.txt", "aggregate activity has no account allowance or reset"),
        "A4": ("opencode-stats.txt", "aggregate activity has no account allowance or reset"),
    }
    routes = {}
    for route, (filename, reason) in sources.items():
        path = directory / filename
        captured_at = capture(path)
        allowance = unknown(str(path), captured_at, reason if captured_at else "capture_missing")
        names = AGY_WINDOWS.values() if route == "A2" else ("unknown",)
        routes[route] = {
            "windows": {name: {"remaining_percent": allowance, "reset_at": allowance} for name in names},
            "max_cost_usd": unknown(str(path), captured_at, "verified_per_task_cost_bound_missing"),
            "restriction": unknown(None, None, "account_restriction_status_not_supplied"),
        }

    agy_path = directory / "agy-usage.txt"
    agy_capture = capture(agy_path)
    agy_windows = {}
    if agy_capture:
        for line in agy_path.read_text(encoding="utf-8-sig").splitlines():
            match = AGY_LINE.fullmatch(line.strip())
            if not match:
                continue
            label, remaining, reset = match.groups()
            window = AGY_WINDOWS[label]
            if window in agy_windows:
                raise ValueError("duplicate Gemini quota window")
            agy_windows[window] = quota_window(int(remaining), reset, str(agy_path), agy_capture, now, max_age)

    catalog = directory / "omp-kimi-models.json"
    catalog_capture = capture(catalog)
    if catalog_capture:
        for model in json.loads(catalog.read_text(encoding="utf-8-sig"))["models"]:
            if model["selector"] != "nvidia/moonshotai/kimi-k3.1-pro":
                continue
            routes["A0"]["catalog"] = {
                name: evidence("verified", model[key], str(catalog), catalog_capture)
                for name, key in (("context_tokens", "contextWindow"), ("max_output_tokens", "maxTokens"),
                                  ("pricing_status", "pricingStatus"))
                if key in model
            }
            routes["A0"]["max_cost_usd"] = unknown(str(catalog), catalog_capture, "verified_price_bound_missing")
            break

    for route, snapshot in (normalized or {}).items():
        if route not in routes:
            raise ValueError("normalized telemetry contains an unregistered route")
        source = snapshot["source"]
        if not isinstance(source, str) or not source.strip():
            raise ValueError("normalized telemetry requires a source reference")
        observed_at = utc(timestamp(snapshot["observed_at"]))
        if "max_cost_usd" in snapshot and snapshot["max_cost_usd"] is not None:
            cost = snapshot["max_cost_usd"]
            if not finite_number(cost) or cost < 0:
                raise ValueError("max_cost_usd must be nonnegative")
            routes[route]["max_cost_usd"] = current(
                evidence("verified", cost, source, observed_at), now, max_age)
        if "restricted" in snapshot:
            restricted = snapshot["restricted"]
            if type(restricted) is not bool:
                raise ValueError("restricted must be a boolean")
            restriction = evidence("verified", restricted, source, observed_at)
            # A known restriction persists until an authorized fresh snapshot clears it.
            routes[route]["restriction"] = restriction if restricted else current(restriction, now, max_age)
        windows = {}
        for entry in snapshot.get("windows", []):
            name = entry["name"]
            if not isinstance(name, str) or not name or name in windows:
                raise ValueError("normalized windows need unique names")
            windows[name] = quota_window(entry["remaining_percent"], entry.get("reset_at"),
                                         source, observed_at, now, max_age)
        if windows:
            if route == "A2":
                routes[route]["windows"].update(windows)
            else:
                routes[route]["windows"] = windows
    # The native Gemini capture remains authoritative when present for its two windows.
    routes["A2"]["windows"].update(agy_windows)
    return routes


def read_queue(path):
    """Read pending tasks and unmet prerequisites in one SQLite statement."""
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("""
            SELECT task.id, task.agent, prerequisite.id, d.prerequisite
            FROM task
            LEFT JOIN dependency AS d ON d.task_id = task.id
            LEFT JOIN task AS prerequisite ON prerequisite.id = d.prerequisite
                AND prerequisite.result IS NOT NULL
            WHERE task.result IS NULL
            ORDER BY task.rowid, d.prerequisite
        """)
        pending = {}
        for task_id, agent, completed, prerequisite in rows:
            task = pending.setdefault(task_id, {"id": task_id, "agent": agent, "blocked_by": []})
            if prerequisite is not None and completed is None:
                task["blocked_by"].append(prerequisite)
        return list(pending.values())


def rolling_usage(records, now, source):
    """Sum supplied completion records using (now - duration, now] in UTC."""
    totals = {route: {window: [0, 0, 0] for window in WINDOWS} for route in ROLES}
    seen = {}
    for record in records:
        if record["event"] != "execution_completed":
            continue
        event_id = record["event_id"]
        route = record["route_id"]
        tokens = record.get("tokens")
        if not isinstance(event_id, str) or not event_id or not isinstance(route, str) or not route:
            raise ValueError("completion records require event_id and route_id")
        if tokens is not None and (type(tokens) is not int or tokens < 0):
            raise ValueError("completion tokens must be a nonnegative integer or null")
        at = timestamp(record["occurred_at"])
        entry = route, tokens, at
        if event_id in seen:
            if seen[event_id] != entry:
                raise ValueError("conflicting completion records share an event ID")
            continue
        seen[event_id] = entry
        route_totals = totals.setdefault(route, {window: [0, 0, 0] for window in WINDOWS})
        for window, length in WINDOWS.items():
            if now - length < at <= now:
                counts = route_totals[window]
                counts[0] += 1
                counts[1] += tokens or 0
                counts[2] += int(tokens is None)
    return {
        route: {
            window: {
                key: (evidence("verified", count, source, utc(now)) if source else
                      unknown(None, None, "execution_ledger_not_supplied"))
                for key, count in zip(("executions", "recorded_tokens", "unmetered_executions"), counts)
            }
            for window, counts in route_totals.items()
        }
        for route, route_totals in totals.items()
    }


def estimate(metadata, now, source):
    observed_at = utc(now) if source else None
    fields = {}
    for name in ("competence", "complexity", "urgency", "policy"):
        value = metadata.get(name)
        fields[name] = (evidence("verified", value, source, observed_at) if value is not None else
                        unknown(source, observed_at, "task_metadata_not_supplied"))
    if fields["urgency"]["value"] is None:
        fields["urgency"] = evidence("estimate", "normal", "metadata-default-v1", utc(now),
                                     confidence="low", heuristic="metadata-default-v1")
    band = TOKEN_BANDS.get(fields["complexity"]["value"])
    fields["tokens"] = (
        evidence("estimate", {"low": band[0], "high": band[1]}, "task complexity", utc(now),
                 heuristic="complexity-band-v1", confidence="low", unit="total_tokens")
        if band else unknown(source, observed_at, "recognized_complexity_required")
    )
    fields["provider_quota_percent"] = unknown(None, None, "no_verified_token_to_allowance_mapping")
    fields["expected_cost_usd"] = unknown(None, None, "no_task_usage_price_mapping")
    return fields


def assess_route(route, telemetry, competence, complexity, reserve_percent, floor_percent, max_cost_usd):
    premium, capabilities = ROLES[route]
    capacity = capabilities.get(competence)
    reasons = []
    resets = []
    if capacity is None or COMPLEXITY[capacity] < COMPLEXITY.get(complexity, 2):
        reasons.append("competence_mismatch")
    if telemetry["restriction"]["value"] is True:
        reasons.append("account_restriction")
    cost = telemetry["max_cost_usd"]["value"]
    if cost is None:
        reasons.append("cost_unavailable")
    elif cost > max_cost_usd:
        reasons.append("cost_over_ceiling")
    for window in telemetry["windows"].values():
        remaining = window["remaining_percent"]["value"]
        if remaining is None:
            reasons.append("allowance_unavailable")
            continue
        if remaining <= floor_percent:
            reasons.append("allowance_floor")
        elif premium and complexity == "routine" and remaining <= reserve_percent:
            reasons.append("premium_reserve")
        else:
            continue
        reset = window["reset_at"]["value"]
        if reset is not None:
            resets.append(timestamp(reset))
        else:
            reasons.append("reset_unavailable")
    return set(reasons), max(resets, default=None)


def decide(task, metadata, telemetry, usage, now, *, reserve_percent=30, floor_percent=10,
           max_cost_usd=0, fresh_minutes=120, metadata_source="task metadata",
           queue_source="manual SQLite task queue"):
    requirements = estimate(metadata, now, metadata_source)
    competence, complexity, urgency, policy = (
        requirements[name]["value"] for name in ("competence", "complexity", "urgency", "policy")
    )
    options, resets, candidates = [], [], {}
    restricted = False
    for route, snapshot in telemetry.items():
        reasons, reset = assess_route(route, snapshot, competence, complexity, reserve_percent,
                                      floor_percent, max_cost_usd)
        restricted |= "account_restriction" in reasons
        premium, _ = ROLES[route]
        if not reasons:
            options.append((complexity == "routine" and premium, snapshot["max_cost_usd"]["value"], route))
        if reset and reasons <= {"allowance_floor", "premium_reserve"}:
            resets.append(reset)
        candidates[route] = {
            "premium_role": premium, "reasons": sorted(reasons),
            "telemetry": snapshot, "local_usage": usage.get(route),
        }

    selected = None
    recheck = unknown(None, None, "no_scheduled_recheck")
    if policy not in (None, "allowed"):
        decision, reason = "review", "task_policy_hold"
    elif restricted:
        decision, reason = "review", "account_restriction"
    elif task["blocked_by"]:
        decision, reason = "defer", "dependencies_pending"
    elif not competence or complexity not in COMPLEXITY or urgency not in ("normal", "urgent"):
        decision, reason = "review", "task_metadata_missing_or_invalid"
    elif options:
        selected = min(options)[2]
        decision, reason = "delegate", "qualified_route_with_headroom_and_bounded_cost"
    elif urgency == "urgent":
        decision, reason = "escalate", "urgent_task_needs_manual_allocation"
    elif resets:
        decision, reason = "defer", "wait_for_quota_refresh"
        recheck = evidence("estimate", utc(min(resets)), "verified resets on eligible routes", utc(now),
                           heuristic="next-reset-check-v1", confidence="low")
    elif complexity == "advanced":
        decision, reason = "escalate", "advanced_task_needs_manual_allocation"
    else:
        decision, reason = "review", "no_qualified_route_with_verified_telemetry_and_bounded_cost"

    at = utc(now)
    event = {
        "event": "resource_allocation", "schema_version": 1, "occurred_at": at,
        "task_id": task["id"], "queue_agent": task["agent"], "advisory": True,
        "decision": decision, "reason": reason, "route_id": selected, "recheck_at": recheck,
        "blocked_by": evidence("verified", task["blocked_by"], queue_source, at),
        "requirements": requirements, "candidates": candidates,
        "settings": {"reserve_percent": reserve_percent, "floor_percent": floor_percent,
                     "max_cost_usd": max_cost_usd, "fresh_minutes": fresh_minutes,
                     "route_roles_version": 1},
    }
    event["event_id"] = hashlib.sha256(
        json.dumps(event, sort_keys=True, allow_nan=False).encode("utf-8")
    ).hexdigest()
    return event


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--queue", required=True, type=Path, help="Existing queue database, opened read-only")
    parser.add_argument("--telemetry", required=True, type=Path, help="Directory of captured provider telemetry")
    parser.add_argument("--verified-telemetry", type=Path, help="Operator-verified route observations (JSON)")
    parser.add_argument("--metadata", type=Path, help="Task metadata keyed by queue task ID (JSON)")
    parser.add_argument("--ledger", type=Path, help="Supplied execution ledger (JSONL)")
    parser.add_argument("--now", type=timestamp, help="UTC decision time for deterministic replay")
    parser.add_argument("--reserve-percent", type=float, default=30)
    parser.add_argument("--floor-percent", type=float, default=10)
    parser.add_argument("--max-cost-usd", type=float, default=0, help="Per-task recommendation ceiling")
    parser.add_argument("--fresh-minutes", type=float, default=120)
    args = parser.parse_args()
    if not 0 <= args.floor_percent <= args.reserve_percent <= 100:
        parser.error("expected 0 <= floor-percent <= reserve-percent <= 100")
    if not math.isfinite(args.max_cost_usd) or args.max_cost_usd < 0:
        parser.error("max-cost-usd must be finite and nonnegative")
    if not math.isfinite(args.fresh_minutes) or args.fresh_minutes <= 0:
        parser.error("fresh-minutes must be finite and positive")
    now = args.now or datetime.now(timezone.utc)
    try:
        if not args.telemetry.is_dir():
            raise ValueError("telemetry directory does not exist")
        normalized = read_json(args.verified_telemetry) if args.verified_telemetry else None
        routes = read_telemetry(args.telemetry, now, normalized,
                                max_age=timedelta(minutes=args.fresh_minutes))
        metadata = read_json(args.metadata) if args.metadata else {}
        if args.ledger:
            with args.ledger.open(encoding="utf-8-sig") as stream:
                usage = rolling_usage((json.loads(line) for line in stream if line.strip()), now, str(args.ledger))
        else:
            usage = rolling_usage([], now, None)
        events = [
            decide(task, metadata.get(task["id"], {}), routes, usage, now,
                   reserve_percent=args.reserve_percent, floor_percent=args.floor_percent,
                   max_cost_usd=args.max_cost_usd, fresh_minutes=args.fresh_minutes, queue_source=str(args.queue),
                   metadata_source=str(args.metadata) if args.metadata else None)
            for task in read_queue(args.queue)
        ]
        print(json.dumps(events, indent=2, allow_nan=False))
    except (OSError, OverflowError, ValueError, KeyError, TypeError, AttributeError, sqlite3.Error) as exc:
        # Validation errors may include untrusted input values in their exception text.
        parser.error(f"could not read or validate scheduler inputs ({type(exc).__name__})")


if __name__ == "__main__":
    main()
