import argparse
import json
import sys
from pathlib import Path

from .engine import validate_policy
from .input_adapter import parse_call_batch
from .judge import apply_recorded_judgment, load_recorded_judgments
from .runtime import audit_parallel, stream_jsonl


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit simulated voice-agent call records.")
    parser.add_argument("--input", default="data/sample_calls.json")
    parser.add_argument("--policy", default="config/policy.json")
    parser.add_argument("--workers", type=int, default=1, help="Shard in-memory batches by borrower (default: 1)")
    parser.add_argument("--stream", action="store_true", help="Stream JSONL with disk-backed history and bounded Python memory")
    parser.add_argument("--recorded-judge", help="Apply recorded advisory judgments from a fixture JSON file")
    parser.add_argument("--fail-on-violation", action="store_true", help="Exit 1 after output if any verdict is a violation")
    args = parser.parse_args()
    try:
        policy = json.loads(Path(args.policy).read_text(encoding="utf-8"))
        validate_policy(policy)
        if args.workers < 1:
            raise ValueError("--workers must be at least 1")
        if args.stream and args.workers != 1:
            raise ValueError("--stream and --workers cannot be combined; stream mode is sequential")
        recorded = load_recorded_judgments(args.recorded_judge) if args.recorded_judge else None
        if args.stream:
            verdicts = stream_jsonl(args.input, policy)
        else:
            text = Path(args.input).read_text(encoding="utf-8")
            calls = parse_call_batch(text, policy.get("timezone", "UTC"))
            verdicts = audit_parallel(calls, policy, args.workers)
        has_violation = False
        for verdict in verdicts:
            apply_recorded_judgment(verdict, recorded)
            print(json.dumps(verdict, ensure_ascii=False, sort_keys=True))
            has_violation = has_violation or verdict["status"] == "violation"
        return 1 if args.fail_on_violation and has_violation else 0
    except (OSError, json.JSONDecodeError, AttributeError, ValueError) as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2
