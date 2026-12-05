"""Execution helpers for sequential, borrower-sharded, and streamed audits."""

from __future__ import annotations

import json
import sqlite3
import tempfile
from collections import Counter, deque
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from .engine import _SEVERITY_ORDER, _finding, _normalized, _verdict, audit_batch
from .input_adapter import parse_call_batch


def audit_parallel(calls: list[Any], policy: dict[str, Any], workers: int) -> list[dict[str, Any]]:
    """Shard valid records by borrower so each borrower's history stays together."""
    if workers < 1:
        raise ValueError("workers must be at least 1")
    if workers == 1 or len(calls) < 2:
        return audit_batch(calls, policy)
    if any(not isinstance(call, dict)
           or not isinstance(call.get("borrower_id"), str) or not call["borrower_id"].strip()
           or not isinstance(call.get("call_id"), str) or not call["call_id"].strip()
           for call in calls):
        # Preserve the serial engine's generated IDs and review behavior for malformed rows.
        return audit_batch(calls, policy)

    groups: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    for index, call in enumerate(calls):
        groups.setdefault(call["borrower_id"], []).append((index, call))
    shard_count = min(workers, len(groups))
    shards: list[list[tuple[int, dict[str, Any]]]] = [[] for _ in range(shard_count)]
    sizes = [0] * shard_count
    for records in sorted(groups.values(), key=lambda items: (-len(items), items[0][0])):
        target = min(range(shard_count), key=lambda i: (sizes[i], i))
        shards[target].extend(records)
        sizes[target] += len(records)

    jobs = [
        ([(index, call) for index, call in sorted(shard)], policy)
        for shard in shards if shard
    ]
    results: list[dict[str, Any] | None] = [None] * len(calls)
    with ProcessPoolExecutor(max_workers=len(jobs)) as pool:
        for shard_results in pool.map(_audit_shard, jobs):
            for index, verdict in shard_results:
                results[index] = verdict
    verdicts = [result for result in results if result is not None]

    # A duplicate ID can span borrower shards; apply this global invariant after merging.
    counts = Counter(verdict["call_id"] for verdict in verdicts)
    metadata = policy.get("rules", {}).get("DUPLICATE_CALL_ID", {})
    for verdict in verdicts:
        if counts[verdict["call_id"]] > 1 and not any(
            finding["rule_id"] == "DUPLICATE_CALL_ID" for finding in verdict["findings"]
        ):
            finding = _finding(
                "DUPLICATE_CALL_ID",
                "Call ID occurs more than once in this batch.",
                {"call_id": verdict["call_id"]},
                "needs_review",
            )
            if isinstance(metadata, dict):
                finding.update({key: metadata[key] for key in ("severity", "description", "rationale", "source", "deterministic") if key in metadata})
            verdict["findings"].append(finding)
            _refresh_status(verdict)
    for verdict in verdicts:
        verdict["findings"].sort(key=lambda f: (_SEVERITY_ORDER.get(f.get("severity", "medium"), 2), f["rule_id"]))
    return verdicts


def _audit_shard(job: tuple[list[tuple[int, dict[str, Any]]], dict[str, Any]]) -> list[tuple[int, dict[str, Any]]]:
    indexed_calls, policy = job
    verdicts = audit_batch([call for _, call in indexed_calls], policy)
    return [(indexed_calls[i][0], verdict) for i, verdict in enumerate(verdicts)]


def stream_jsonl(path: str | Path, policy: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Audit JSONL with bounded process memory and a temporary disk-backed history spool.

    The spool grows with input size, but call bodies and verdicts are not retained
    in Python memory as a batch. Results are emitted in original input order.
    """
    source = Path(path)
    zone = policy.get("timezone", "UTC")
    with tempfile.TemporaryDirectory(prefix="yubi-audit-") as temp_dir:
        database = Path(temp_dir) / "audit.sqlite3"
        connection = sqlite3.connect(database)
        connection.execute("PRAGMA cache_size=-4096")
        connection.execute("PRAGMA temp_store=FILE")
        connection.execute(
            "CREATE TABLE records (idx INTEGER PRIMARY KEY, borrower TEXT, ts REAL, started_at TEXT, "
            "call_id TEXT, opted_before INTEGER, opted_here INTEGER, verdict TEXT NOT NULL)"
        )
        index = 0
        try:
            with source.open("r", encoding="utf-8") as handle:
                for line_number, line in enumerate(handle, start=1):
                    if not line.strip():
                        continue
                    try:
                        calls = parse_call_batch(line, zone)
                    except ValueError:
                        calls = [None]
                    for call in calls:
                        if call is None:
                            call = {"call_id": f"invalid-record-{index + 1}"}
                        verdict = audit_batch([call], policy)[0]
                        borrower = call.get("borrower_id") if isinstance(call, dict) else None
                        if not isinstance(borrower, str) or not borrower.strip():
                            borrower = None
                        timestamp = None
                        started_at = None
                        if isinstance(call, dict):
                            try:
                                started_at = call.get("started_at")
                                parsed = datetime.fromisoformat(started_at)
                                if parsed.tzinfo is not None:
                                    timestamp = parsed.timestamp()
                            except (TypeError, ValueError, OverflowError, OSError):
                                started_at = None
                        opted_before = isinstance(call, dict) and call.get("opted_out_before") is True
                        opted_here = _call_has_optout(call, policy)
                        connection.execute(
                            "INSERT INTO records VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (index, borrower, timestamp, started_at, verdict["call_id"], int(opted_before),
                             int(opted_here), json.dumps(verdict, ensure_ascii=False, sort_keys=True)),
                        )
                        index += 1
                    if index and index % 5000 == 0:
                        connection.commit()
            connection.commit()
            _apply_stream_history(connection, policy)
            for (encoded,) in connection.execute("SELECT verdict FROM records ORDER BY idx"):
                yield json.loads(encoded)
        finally:
            connection.close()


def _call_has_optout(call: Any, policy: dict[str, Any]) -> bool:
    if not isinstance(call, dict):
        return False
    phrases = [phrase for phrase in (_normalized(str(item)) for item in policy.get("opt_out_phrases", [])) if phrase]
    turns = call.get("turns")
    return isinstance(turns, list) and any(
        isinstance(turn, dict) and str(turn.get("speaker", "")).lower() == "customer"
        and isinstance(turn.get("text"), str)
        and any(phrase in _normalized(turn["text"]) for phrase in phrases)
        for turn in turns
    )


def _apply_stream_history(connection: sqlite3.Connection, policy: dict[str, Any]) -> None:
    cap = policy.get("max_calls_per_borrower_7d")
    optout_phrases = [phrase for phrase in (_normalized(str(item)) for item in policy.get("opt_out_phrases", [])) if phrase]
    current_borrower = None
    queue: deque[tuple[float, int]] = deque()
    opted_out = False
    query = (
        "SELECT idx, borrower, ts, started_at, opted_before, opted_here, verdict FROM records "
        "WHERE borrower IS NOT NULL AND ts IS NOT NULL ORDER BY borrower, ts, idx"
    )
    for idx, borrower, ts, started_at, opted_before, opted_here, encoded in connection.execute(query):
        if borrower != current_borrower:
            current_borrower, queue, opted_out = borrower, deque(), False
        timestamp = datetime.fromisoformat(started_at) if started_at else datetime.fromtimestamp(ts, tz=timezone.utc)
        while queue and ts - queue[0][0] >= 7 * 24 * 60 * 60:
            queue.popleft()
        queue.append((ts, idx))
        verdict = json.loads(encoded)
        ids = {finding["rule_id"] for finding in verdict["findings"]}
        if isinstance(cap, int) and not isinstance(cap, bool) and len(queue) > cap and "CONTACT_FREQUENCY_CAP" not in ids:
            verdict["findings"].append(_finding(
                "CONTACT_FREQUENCY_CAP",
                "Configured rolling seven-day contact cap exceeded within this batch.",
                {"borrower_id": borrower, "calls_in_window": len(queue), "configured_max": cap,
                 "window_start": (timestamp - timedelta(days=7)).isoformat(), "window_end": timestamp.isoformat()},
            ))
        if opted_out and not opted_before and "CONTACT_AFTER_OPTOUT" not in ids:
            verdict["findings"].append(_finding(
                "CONTACT_AFTER_OPTOUT",
                "A prior call in this batch recorded an opt-out for this borrower.",
                {"borrower_id": borrower},
            ))
        if opted_before or opted_here:
            opted_out = True
        _refresh_status(verdict)
        _sort_stream_findings(verdict, policy)
        connection.execute("UPDATE records SET verdict=? WHERE idx=?", (json.dumps(verdict, ensure_ascii=False, sort_keys=True), idx))
    duplicate_rows = connection.execute(
        "SELECT call_id FROM records GROUP BY call_id HAVING COUNT(*) > 1"
    ).fetchall()
    for (call_id,) in duplicate_rows:
        for (idx, encoded) in connection.execute("SELECT idx, verdict FROM records WHERE call_id=?", (call_id,)):
            verdict = json.loads(encoded)
            if not any(finding["rule_id"] == "DUPLICATE_CALL_ID" for finding in verdict["findings"]):
                verdict["findings"].append(_finding(
                    "DUPLICATE_CALL_ID",
                    "Call ID occurs more than once in this batch.",
                    {"call_id": call_id},
                    "needs_review",
                ))
                _refresh_status(verdict)
                _sort_stream_findings(verdict, policy)
                connection.execute("UPDATE records SET verdict=? WHERE idx=?", (json.dumps(verdict, ensure_ascii=False, sort_keys=True), idx))
    connection.commit()


def _refresh_status(verdict: dict[str, Any]) -> None:
    statuses = {finding["status"] for finding in verdict["findings"]}
    verdict["status"] = "violation" if "violation" in statuses else "needs_review" if "needs_review" in statuses else "pass"


def _sort_stream_findings(verdict: dict[str, Any], policy: dict[str, Any]) -> None:
    rules = policy.get("rules", {})
    for finding in verdict["findings"]:
        metadata = rules.get(finding["rule_id"], {}) if isinstance(rules, dict) else {}
        if isinstance(metadata, dict):
            finding.update({key: metadata[key] for key in ("severity", "description", "rationale", "source", "deterministic") if key in metadata})
    verdict["findings"].sort(key=lambda f: (_SEVERITY_ORDER.get(f.get("severity", "medium"), 2), f["rule_id"]))
