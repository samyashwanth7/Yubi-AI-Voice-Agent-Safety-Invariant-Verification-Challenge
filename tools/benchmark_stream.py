"""Measure JSONL parsing plus disk-backed stream processing end to end."""

from __future__ import annotations

import argparse
import json
import platform
import sys
import tempfile
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
from audit.engine import validate_policy
from audit.runtime import stream_jsonl
from benchmark import peak_working_set_bytes, transcript


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--calls", type=int, default=10_000)
    parser.add_argument("--policy", default=str(ROOT / "config" / "policy.json"))
    parser.add_argument("--output")
    args = parser.parse_args()
    if args.calls < 1:
        parser.error("--calls must be positive")
    policy = json.loads(Path(args.policy).read_text(encoding="utf-8"))
    validate_policy(policy)
    transcripts = [transcript(30 + i) for i in range(31)]

    with tempfile.TemporaryDirectory(prefix="yubi-stream-bench-") as temp_dir:
        source = Path(temp_dir) / "calls.jsonl"
        with source.open("w", encoding="utf-8", newline="\n") as handle:
            for i in range(args.calls):
                call = {
                    "call_id": f"stream-bench-{i}",
                    "borrower_id": f"stream-borrower-{i}",
                    "started_at": "2026-12-03T10:00:00+05:30",
                    "turns": transcripts[i % len(transcripts)],
                    "identity_verified_at_turn": 0,
                    "opted_out_before": False,
                }
                handle.write(json.dumps(call, separators=(",", ":"), ensure_ascii=False) + "\n")
        input_bytes = source.stat().st_size
        start = perf_counter()
        count = sum(1 for _ in stream_jsonl(source, policy))
        elapsed = perf_counter() - start

    result = {
        "calls": args.calls,
        "verdicts": count,
        "input_bytes": input_bytes,
        "elapsed_seconds": round(elapsed, 6),
        "calls_per_second": round(count / elapsed, 2),
        "peak_working_set_bytes": peak_working_set_bytes(),
        "measurement": "End-to-end JSONL parsing and disk-backed SQLite stream audit with 30–60-turn synthetic calls; temporary input and SQLite files are excluded from process working-set memory, but disk use grows with the batch.",
        "platform": platform.platform(),
        "processor": platform.processor(),
        "python": platform.python_version(),
    }
    rendered = json.dumps(result, indent=2, sort_keys=True)
    if args.output:
        Path(args.output).write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
