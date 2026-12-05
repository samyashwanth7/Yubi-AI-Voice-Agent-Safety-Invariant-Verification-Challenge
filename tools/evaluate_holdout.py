"""Score deterministic rule IDs against a hand-labeled synthetic hold-out."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from audit.engine import audit_batch, validate_policy


def evaluate(dataset: dict, policy: dict, label: str) -> dict:
    cases = dataset["cases"]
    observations = []
    for case in cases:
        calls = case["calls"] if "calls" in case else [case["call"]]
        verdicts = audit_batch(calls, policy)
        if "expected_by_call" in case:
            expected_by_call = case["expected_by_call"]
        else:
            expected_by_call = {case["call"]["call_id"]: case["expected_rules"]}
        for call, verdict in zip(calls, verdicts):
            observations.append((f"{case['name']}:{call.get('call_id', 'unknown')}",
                                 set(expected_by_call.get(call.get("call_id"), [])), verdict))
    rules = sorted(
        {rule for _, expected, _ in observations for rule in expected}
        | {finding["rule_id"] for _, _, verdict in observations for finding in verdict["findings"]}
    )
    metrics = {}
    for rule in rules:
        tp = fp = fn = 0
        for _, expected_rules, verdict in observations:
            expected = rule in expected_rules
            predicted = rule in {finding["rule_id"] for finding in verdict["findings"]}
            tp += int(expected and predicted)
            fp += int(not expected and predicted)
            fn += int(expected and not predicted)
        metrics[rule] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None,
        }
    misses = []
    for name, expected, verdict in observations:
        predicted = {finding["rule_id"] for finding in verdict["findings"]}
        if expected != predicted:
            misses.append({
                "case": name,
                "expected": sorted(expected),
                "predicted": sorted(predicted),
                "expected_but_missing": sorted(expected - predicted),
                "unexpected_findings": sorted(predicted - expected),
            })
    status_counts = {status: sum(verdict["status"] == status for _, _, verdict in observations)
                     for status in ("pass", "violation", "needs_review")}
    return {
        "evaluation_version": label,
        "cases": len(cases),
        "calls_evaluated": len(observations),
        "dataset": dataset.get("description"),
        "caveat": "Hand-labeled synthetic hold-out only; not production calls, Yubi policy, or hidden evaluator data.",
        "label_mismatches": misses,
        "known_misses": misses,
        "status_counts": status_counts,
        "status_mix_caveat": "Synthetic examples are intentionally rule-heavy and must not be used to estimate a production violation rate or review queue.",
        "rules": metrics,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=str(ROOT / "data" / "holdout_cases.json"))
    parser.add_argument("--policy", default=str(ROOT / "config" / "policy.json"))
    parser.add_argument("--label", default="current")
    parser.add_argument("--output")
    parser.add_argument("--fail-on-mismatch", action="store_true",
                        help="Exit non-zero if any expected rule IDs differ from the audit output")
    args = parser.parse_args()
    dataset = json.loads(Path(args.input).read_text(encoding="utf-8"))
    policy = json.loads(Path(args.policy).read_text(encoding="utf-8"))
    validate_policy(policy)
    report = evaluate(dataset, policy, args.label)
    rendered = json.dumps(report, indent=2, sort_keys=True)
    if args.output:
        Path(args.output).write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 1 if args.fail_on_mismatch and report["label_mismatches"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
