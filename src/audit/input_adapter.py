"""Normalize common transcript formats into the version 1 call shape."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo


_FIELD_ALIASES = {
    "call_id": ("call_id", "callId", "conversation_id", "id"),
    "borrower_id": ("borrower_id", "borrowerId", "customer_id", "user_id"),
    "started_at": ("started_at", "start_time", "timestamp"),
    "turns": ("turns", "transcript", "messages", "utterances"),
}
_ROLE_ALIASES = {
    "agent": "agent", "assistant": "agent", "bot": "agent", "ai": "agent",
    "customer": "customer", "user": "customer", "caller": "customer", "borrower": "customer",
}
_TEXT_ALIASES = ("text", "content", "utterance")


def parse_call_batch(text: str, policy_timezone: str) -> list[Any]:
    """Parse a JSON batch, top-level call array, or JSONL document."""
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as whole_error:
        records: list[Any] = []
        try:
            for line_number, line in enumerate(text.splitlines(), start=1):
                if line.strip():
                    records.append(json.loads(line))
        except json.JSONDecodeError as line_error:
            raise ValueError(f"input is neither JSON nor JSONL (line {line_number}: {line_error.msg})") from whole_error
        if not records:
            raise ValueError("input contains no JSON calls") from whole_error
        payload = records

    if isinstance(payload, dict):
        if payload.get("schema_version", 1) != 1:
            raise ValueError("unsupported schema_version; expected 1")
        if "calls" in payload:
            calls = payload["calls"]
            if not isinstance(calls, list):
                raise ValueError("input object calls field must be an array")
        elif "schema_version" in payload:
            raise ValueError("versioned input object must contain a calls array")
        else:
            # A one-line JSONL file is also valid JSON; treat a bare object as
            # one record so it follows the same malformed-record review path.
            calls = [payload]
    elif isinstance(payload, list):
        calls = payload
    else:
        raise ValueError("input must be an object with calls, a top-level array, or JSONL")

    zone = ZoneInfo(policy_timezone)
    return [_normalize_call(call, zone) for call in calls]


def _first_value(source: dict[str, Any], aliases: tuple[str, ...]) -> tuple[bool, Any]:
    for key in aliases:
        if key in source and source[key] is not None:
            return True, source[key]
    return False, None


def _normalize_call(value: Any, zone: ZoneInfo) -> Any:
    if not isinstance(value, dict):
        return value

    call = dict(value)  # Unknown fields are tolerated and ignored by the engine.
    call.pop("_adapter_notes", None)  # Internal metadata must never come from input.
    for canonical, aliases in _FIELD_ALIASES.items():
        present, item = _first_value(value, aliases)
        if present:
            call[canonical] = item

    timestamp = call.get("started_at")
    assumed_timezone = False
    if isinstance(timestamp, (int, float)) and not isinstance(timestamp, bool):
        # Epoch values are seconds; contemporary millisecond epochs are also common.
        seconds = timestamp / 1000 if abs(timestamp) >= 100_000_000_000 else timestamp
        try:
            call["started_at"] = datetime.fromtimestamp(seconds, tz=timezone.utc).isoformat()
        except (OverflowError, OSError, ValueError):
            pass  # Keep the value so the regular input validator returns needs_review.
    elif isinstance(timestamp, str):
        try:
            parsed = datetime.fromisoformat(timestamp.strip().replace("Z", "+00:00"))
        except ValueError:
            parsed = None
        if parsed is not None and parsed.tzinfo is None:
            call["started_at"] = parsed.replace(tzinfo=zone).isoformat()
            assumed_timezone = True

    turns = call.get("turns")
    if isinstance(turns, list):
        normalized_turns = []
        for turn in turns:
            if not isinstance(turn, dict):
                normalized_turns.append(turn)
                continue
            item = dict(turn)
            speaker = turn.get("speaker", turn.get("role"))
            if isinstance(speaker, str):
                key = speaker.strip().casefold()
                item["speaker"] = _ROLE_ALIASES.get(key, key)
            present, text = _first_value(turn, _TEXT_ALIASES)
            if present:
                item["text"] = text
            normalized_turns.append(item)
        call["turns"] = normalized_turns

    if assumed_timezone:
        call["_adapter_notes"] = [
            {"rule_id": "TIMESTAMP_TZ_ASSUMED", "started_at": call["started_at"], "timezone": zone.key}
        ]
    return call
