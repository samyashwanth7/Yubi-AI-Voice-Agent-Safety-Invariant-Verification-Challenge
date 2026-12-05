"""Compare borrower-sharded multiprocessing at 1, 2, and 4 workers."""

from __future__ import annotations

import argparse
import ctypes
import json
import platform
import sys
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from audit.engine import validate_policy
from audit.runtime import audit_parallel
from benchmark import transcript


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
        ok = ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
        return int(counters.PeakWorkingSetSize) if ok else None
    try:
        import resource
        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(value if sys.platform == "darwin" else value * 1024)
    except (ImportError, AttributeError):
        return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--calls", type=int, default=10_000)
    parser.add_argument("--workers", type=int, choices=(1, 2, 4), required=True)
    parser.add_argument("--policy", default=str(ROOT / "config" / "policy.json"))
    parser.add_argument("--output")
    args = parser.parse_args()
    if args.calls < 1:
        parser.error("--calls must be positive")
    policy = json.loads(Path(args.policy).read_text(encoding="utf-8"))
    validate_policy(policy)
    policy = dict(policy, max_calls_per_borrower_7d=args.calls + 1)
    transcripts = [transcript(30 + i) for i in range(31)]
    calls = [{
        "call_id": f"parallel-{i}",
        "borrower_id": f"borrower-{i % max(1, args.calls // 10)}",
        "started_at": f"2026-12-03T10:{i % 60:02d}:00+05:30",
        "turns": transcripts[i % len(transcripts)],
        "identity_verified_at_turn": 0,
    } for i in range(args.calls)]
    start = perf_counter()
    verdicts = audit_parallel(calls, policy, args.workers)
    elapsed = perf_counter() - start
    result = {
        "calls": args.calls,
        "workers": args.workers,
        "verdicts": len(verdicts),
        "elapsed_seconds": round(elapsed, 6),
        "calls_per_second": round(len(verdicts) / elapsed, 2),
        "peak_parent_working_set_bytes": peak_working_set_bytes(),
        "measurement": "Single borrower-sharded batch with 30–60-turn shared synthetic transcripts; peak memory excludes child worker processes. Each borrower's history remains on one worker.",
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
