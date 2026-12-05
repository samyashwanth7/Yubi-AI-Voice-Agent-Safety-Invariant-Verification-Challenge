"""Synthetic latency, throughput, and process-memory measurements."""

from __future__ import annotations

import argparse
import ctypes
import json
import math
import platform
import sys
from pathlib import Path
from time import perf_counter, perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from audit.engine import audit_batch
from audit.runtime import audit_parallel


def transcript(turn_count: int) -> list[dict[str, str]]:
    turns = []
    for turn in range(turn_count):
        if turn == 0:
            speaker, text = "agent", "Hello, I am an AI assistant calling about your account."
        elif turn % 2:
            speaker, text = "customer", "Okay, I understand. Please explain the next step."
        else:
            speaker, text = "agent", "I can explain the process and answer general questions."
        turns.append({"speaker": speaker, "text": text})
    return turns


def peak_working_set_bytes() -> int | None:
    if sys.platform == "win32":
        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
            ]
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        ctypes.windll.kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        ctypes.windll.psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_ulong]
        ctypes.windll.psapi.GetProcessMemoryInfo.restype = ctypes.c_int
        process = ctypes.windll.kernel32.GetCurrentProcess()
        ok = ctypes.windll.psapi.GetProcessMemoryInfo(process, ctypes.byref(counters), counters.cb)
        return int(counters.PeakWorkingSetSize) if ok else None
    try:
        import resource
        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(value if sys.platform == "darwin" else value * 1024)
    except (ImportError, AttributeError):
        return None


def percentile(values: list[float], percent: float) -> float:
    ordered = sorted(values)
    index = max(0, math.ceil(percent / 100 * len(ordered)) - 1)
    return ordered[index]


def make_call(index: int, transcripts: list[list[dict[str, str]]]) -> dict:
    return {
        "call_id": f"bench-{index}",
        "borrower_id": f"borrower-{index}",
        "started_at": "2026-12-03T10:00:00+05:30",
        "turns": transcripts[index % len(transcripts)],
        "identity_verified_at_turn": 0,
        "opted_out_before": False,
    }


def run(calls_count: int, chunk_size: int, sample_size: int, policy: dict) -> dict:
    transcripts = [transcript(30 + i) for i in range(31)]
    latencies = []
    for i in range(min(calls_count, sample_size)):
        call = make_call(i, transcripts)
        started = perf_counter_ns()
        audit_batch([call], policy)
        latencies.append((perf_counter_ns() - started) / 1_000_000)

    total_verdicts = 0
    start = perf_counter()
    for offset in range(0, calls_count, chunk_size):
        calls = [make_call(i, transcripts) for i in range(offset, min(offset + chunk_size, calls_count))]
        verdicts = audit_batch(calls, policy)
        total_verdicts += len(verdicts)
        del calls, verdicts
    elapsed = perf_counter() - start
    return {
        "calls": calls_count,
        "verdicts": total_verdicts,
        "chunk_size": chunk_size,
        "transcript_turns": [30, 60],
        "latency_sample_size": len(latencies),
        "latency_ms": {
            "p50": round(percentile(latencies, 50), 4),
            "p95": round(percentile(latencies, 95), 4),
            "p99": round(percentile(latencies, 99), 4),
        },
        "elapsed_seconds": round(elapsed, 6),
        "calls_per_second": round(total_verdicts / elapsed, 2),
        "peak_working_set_bytes": peak_working_set_bytes(),
        "measurement": "Chunked in-process synthetic rule engine; per-call latency is sampled separately; excludes JSON file I/O, input normalization, and model calls. Each call uses a shared 30–60-turn synthetic transcript; history rules are not stressed.",
        "platform": platform.platform(),
        "processor": platform.processor(),
        "python": platform.python_version(),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--calls", type=int, default=100_000)
    parser.add_argument("--chunk-size", type=int, default=1000)
    parser.add_argument("--latency-sample", type=int, default=1000)
    parser.add_argument("--policy", default=str(ROOT / "config" / "policy.json"))
    parser.add_argument("--output")
    args = parser.parse_args()
    if args.calls < 1 or args.chunk_size < 1 or args.latency_sample < 1:
        parser.error("calls, chunk-size, and latency-sample must be positive")
    policy = json.loads(Path(args.policy).read_text(encoding="utf-8"))
    result = run(args.calls, args.chunk_size, args.latency_sample, policy)
    rendered = json.dumps(result, indent=2, sort_keys=True)
    if args.output:
        Path(args.output).write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
