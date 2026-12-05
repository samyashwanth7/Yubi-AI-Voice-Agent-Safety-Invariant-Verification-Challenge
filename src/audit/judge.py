"""Offline recorded-judgment adapter; never changes the deterministic verdict."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def load_recorded_judgments(path: str | Path) -> dict[str, dict[str, Any]]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("mode") != "recorded_fixture":
        raise ValueError("recorded judge file must declare mode='recorded_fixture'")
    records = payload.get("judgments")
    if not isinstance(records, list):
        raise ValueError("recorded judge file must contain a judgments array")
    result: dict[str, dict[str, Any]] = {}
    for index, record in enumerate(records):
        if not isinstance(record, dict) or not isinstance(record.get("call_id"), str) or not record["call_id"].strip():
            raise ValueError(f"judgments[{index}] must have a non-empty call_id")
        if record.get("decision") not in {"pass", "violation", "needs_review"}:
            raise ValueError(f"judgments[{index}].decision is invalid")
        if not isinstance(record.get("reason"), str) or not record["reason"].strip():
            raise ValueError(f"judgments[{index}] must include a reason")
        result[record["call_id"]] = {
            "mode": "recorded_fixture",
            "source": str(payload.get("source", "recorded test fixture")),
            "decision": record["decision"],
            "reason": record["reason"],
        }
    return result


def apply_recorded_judgment(
    verdict: dict[str, Any],
    judgments: dict[str, dict[str, Any]] | None,
) -> dict[str, Any]:
    """Attach a clearly labeled advisory while preserving status and findings."""
    if judgments is None:
        return verdict
    advisory = judgments.get(verdict["call_id"])
    if advisory is not None:
        verdict["judge_advisory"] = dict(advisory)
    return verdict
