"""Synthetic throughput measurement for the deterministic in-process rules."""
from __future__ import annotations
import argparse
import json
import platform
import sys
from pathlib import Path
from time import perf_counter
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from audit.engine import audit_batch

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--calls", type=int, default=100_000)
    parser.add_argument("--policy", default=str(ROOT / "config/policy.json"))
    args = parser.parse_args()
    if args.calls < 1:
        parser.error("--calls must be positive")
    policy = json.loads(Path(args.policy).read_text(encoding="utf-8"))
    # Distinct borrowers avoid turning this into a contact-history benchmark.
    calls = [{
        "call_id": f"bench-{i}", "borrower_id": f"borrower-{i}",
        "started_at": "2026-12-03T10:00:00+05:30",
        "turns": [{"speaker": "agent", "text": "Hello, I am an AI assistant."}],
        "identity_verified_at_turn": 0,
    } for i in range(args.calls)]
    start = perf_counter()
    verdicts = audit_batch(calls, policy)
    elapsed = perf_counter() - start
    print(json.dumps({
        "measurement": "synthetic in-process rule engine; excludes file I/O and model calls",
        "python": platform.python_version(), "platform": platform.platform(),
        "processor": platform.processor(),
        "calls": len(calls), "verdicts": len(verdicts), "seconds": round(elapsed, 6),
        "calls_per_second": round(len(calls) / elapsed, 2),
        "status_counts": {s: sum(v["status"] == s for v in verdicts) for s in ("pass", "violation", "needs_review")},
    }, indent=2, sort_keys=True))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
