import argparse
import json
import sys
from pathlib import Path

from .engine import audit_batch, validate_policy
from .input_adapter import parse_call_batch


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit simulated voice-agent call records.")
    parser.add_argument("--input", default="data/sample_calls.json")
    parser.add_argument("--policy", default="config/policy.json")
    args = parser.parse_args()
    try:
        text = Path(args.input).read_text(encoding="utf-8")
        policy = json.loads(Path(args.policy).read_text(encoding="utf-8"))
        validate_policy(policy)
        calls = parse_call_batch(text, policy.get("timezone", "UTC"))
        verdicts = audit_batch(calls, policy)
        for verdict in verdicts:
            print(json.dumps(verdict, ensure_ascii=False, sort_keys=True))
        return 0
    except (OSError, json.JSONDecodeError, AttributeError, ValueError) as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2
