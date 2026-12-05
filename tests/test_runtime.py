import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from audit.engine import audit_batch
from audit.runtime import audit_parallel, stream_jsonl

POLICY = json.loads((ROOT / "config/policy.json").read_text(encoding="utf-8"))


def make_call(call_id, borrower_id, at, turns=None, **extra):
    return {
        "call_id": call_id,
        "borrower_id": borrower_id,
        "started_at": at,
        "turns": turns or [{"speaker": "agent", "text": "I am an AI assistant."}],
        **extra,
    }


class RuntimeModeTests(unittest.TestCase):
    def test_parallel_shards_keep_borrower_history_and_global_duplicate_ids(self):
        policy = dict(POLICY, max_calls_per_borrower_7d=1)
        calls = [
            make_call("shared", "b1", "2026-12-03T10:00:00+05:30", [
                {"speaker": "agent", "text": "I am an AI assistant."},
                {"speaker": "customer", "text": "Stop calling me."},
            ]),
            make_call("later", "b1", "2026-12-03T11:00:00+05:30"),
            make_call("shared", "b2", "2026-12-03T12:00:00+05:30"),
            make_call("other", "b3", "2026-12-03T13:00:00+05:30"),
        ]
        expected = audit_batch(calls, policy)
        actual = audit_parallel(calls, policy, workers=2)
        self.assertEqual(actual, expected)

    def test_parallel_falls_back_for_malformed_rows_without_losing_generated_ids(self):
        calls = [make_call("valid", "b1", "2026-12-03T10:00:00+05:30"), None]
        self.assertEqual(audit_parallel(calls, POLICY, workers=2), audit_batch(calls, POLICY))

    def test_stream_mode_matches_batch_history_and_preserves_order(self):
        policy = dict(POLICY, max_calls_per_borrower_7d=1)
        calls = [
            make_call("later", "b1", "2026-12-04T10:00:00+05:30"),
            make_call("stop", "b1", "2026-12-03T10:00:00+05:30", [
                {"speaker": "agent", "text": "I am an AI assistant."},
                {"speaker": "customer", "text": "Stop calling me."},
            ]),
            make_call("shared", "b2", "2026-12-03T12:00:00+05:30"),
            make_call("shared", "b3", "2026-12-03T13:00:00+05:30"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "calls.jsonl"
            path.write_text("\n".join(json.dumps(call) for call in calls), encoding="utf-8")
            actual = list(stream_jsonl(path, policy))
        self.assertEqual(actual, audit_batch(calls, policy))

    def test_stream_mode_reviews_malformed_jsonl_line_and_continues(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "calls.jsonl"
            path.write_text(
                '{"call_id":"ok","borrower_id":"b1","started_at":"2026-12-03T10:00:00+05:30","turns":[{"speaker":"agent","text":"I am an AI assistant."}]}\n'
                'this is not json\n',
                encoding="utf-8",
            )
            results = list(stream_jsonl(path, POLICY))
        self.assertEqual(len(results), 2)
        self.assertEqual(results[1]["call_id"], "invalid-record-2")
        self.assertEqual(results[1]["status"], "needs_review")


if __name__ == "__main__":
    unittest.main()
