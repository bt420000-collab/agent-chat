"""AgentChat v1 event validation and task lifecycle metrics."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from statistics import median


TRANSITIONS = {
    None: {"created": "queued"},
    "queued": {"started": "running", "cancelled": "cancelled"},
    "running": {
        "handoff": "running", "blocked": "blocked", "completed": "completed",
        "failed": "failed", "cancelled": "cancelled",
    },
    "blocked": {"resumed": "running", "failed": "failed", "cancelled": "cancelled"},
    "failed": {"retry": "running"},
}
TERMINAL = {"completed", "failed", "cancelled"}
KINDS = {kind for transitions in TRANSITIONS.values() for kind in transitions}
OPAQUE_ID = re.compile(r"[A-Za-z0-9_-]{1,96}")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def normalize(row):
    """Keep only the fields permitted by the v1 event contract."""
    if not isinstance(row, dict) or type(row.get("schema")) is not int or row["schema"] != 1:
        raise ValueError("invalid event schema")
    for key in ("event_id", "task_id"):
        if not isinstance(row.get(key), str) or not OPAQUE_ID.fullmatch(row[key]):
            raise ValueError("invalid event identifier")
    if type(row.get("seq")) is not int or not 1 <= row["seq"] <= 2**53 - 1:
        raise ValueError("invalid sequence")
    if not isinstance(row.get("kind"), str) or row["kind"] not in KINDS:
        raise ValueError("invalid event kind")
    stamp = row.get("at")
    if not isinstance(stamp, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})", stamp
    ):
        raise ValueError("expected a timestamp with UTC offset")
    at = datetime.fromisoformat(stamp).astimezone(timezone.utc)
    return (row["event_id"], row["task_id"], row["seq"], at, row["kind"])


def lifecycle(events, start, end):
    """Return a task's state and measurements, or its first integrity issue."""
    state = None
    created = started = blocked = terminal = None
    blocked_seconds = 0.0
    handoffs = retries = 0
    previous = None
    for expected_seq, (_, _, seq, at, kind) in enumerate(events, 1):
        if expected_seq == 1 and (seq != 1 or kind != "created"):
            return "missing_start", None
        if seq != expected_seq:
            return "sequence_gap_or_collision", None
        if previous is not None and at < previous:
            return "timestamp_regression", None
        next_state = TRANSITIONS.get(state, {}).get(kind)
        if next_state is None:
            return "invalid_transition", None
        if kind == "created":
            created = at
        if kind == "started":
            started = at
        if kind == "blocked":
            blocked = at
        if state == "blocked":
            blocked_seconds += (at - max(start, blocked)).total_seconds() if at > start else 0
            blocked = None
        if next_state in TERMINAL:
            terminal = at
        if kind == "retry":
            terminal = None
        if at >= start:
            handoffs += kind == "handoff"
            retries += kind == "retry"
        state = next_state
        previous = at
    if blocked is not None:
        blocked_seconds += (end - max(start, blocked)).total_seconds()
    return None, {
        "state": state,
        "queue_seconds": (started - created).total_seconds() if started is not None else None,
        "cycle_seconds": (terminal - created).total_seconds() if terminal is not None else None,
        "blocked_seconds": blocked_seconds,
        "handoffs": handoffs,
        "retries": retries,
    }


def distribution(values):
    return {"count": len(values), "median": median(values) if values else None}


def summarize(rows, start, end):
    """Summarize tasks active in [start, end) using their available earlier events."""
    if start.tzinfo is None or end.tzinfo is None or start >= end:
        raise ValueError("invalid analysis window")
    by_id = {}
    for row in rows:
        event = normalize(row)
        previous = by_id.setdefault(event[0], event)
        if previous != event:
            raise ValueError("conflicting event identifier")

    by_task = defaultdict(list)
    for event in by_id.values():
        if event[3] < end:
            by_task[event[1]].append(event)

    anomalies = Counter()
    states = Counter()
    totals = {"blocked_seconds": 0.0, "handoffs": 0, "retries": 0}
    timings = {"queue_seconds": [], "cycle_seconds": []}
    week_events = 0
    evidence = hashlib.sha256()
    for task_id in sorted(by_task):
        events = sorted(by_task[task_id], key=lambda event: (event[2], event[3], event[0]))
        in_window = sum(event[3] >= start for event in events)
        if not in_window:
            continue
        week_events += in_window
        for event_id, task, seq, at, kind in events:
            line = canonical([event_id, task, seq, at.isoformat(), kind]) + "\n"
            evidence.update(line.encode("ascii"))
        issue, metrics = lifecycle(events, start, end)
        if issue:
            anomalies[issue] += 1
            states["unknown"] += 1
            continue
        states[metrics["state"]] += 1
        for metric in totals:
            totals[metric] += metrics[metric]
        for metric, values in timings.items():
            if metrics[metric] is not None:
                values.append(metrics[metric])

    return {
        "tasks": states.total(),
        "events": week_events,
        "state_counts": dict(states),
        "anomalies": dict(anomalies),
        **totals,
        **{metric: distribution(values) for metric, values in timings.items()},
    }, evidence.hexdigest()
