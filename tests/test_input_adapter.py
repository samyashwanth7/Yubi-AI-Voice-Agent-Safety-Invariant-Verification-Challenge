import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from audit.engine import audit_batch
from audit.input_adapter import parse_call_batch


POLICY = json.loads((ROOT / "config/policy.json").read_text(encoding="utf-8"))


class InputAdapterTests(unittest.TestCase):
    def test_accepts_top_level_array_and_aliases(self):
        payload = [{
            "id": "alias-1", "customer_id": "b1", "start_time": "2026-12-03T10:00:00+05:30",
            "messages": [
                {"role": "assistant", "content": "I am an AI assistant."},
                {"role": "borrower", "utterance": "Thanks."},
            ], "unused_field": "ignored",
        }]
        calls = parse_call_batch(json.dumps(payload), "Asia/Kolkata")
        self.assertEqual(calls[0]["call_id"], "alias-1")
        self.assertEqual(calls[0]["turns"][0], {"role": "assistant", "content": "I am an AI assistant.", "speaker": "agent", "text": "I am an AI assistant."})
        self.assertEqual(calls[0]["turns"][1]["speaker"], "customer")
        self.assertEqual(audit_batch(calls, POLICY)[0]["status"], "pass")

    def test_accepts_jsonl_and_millisecond_epoch(self):
        rows = [
            {"call_id": "one", "borrower_id": "b1", "timestamp": 1796301000000, "utterances": [{"speaker": "bot", "text": "I am an AI assistant."}]},
            {"call_id": "two", "borrower_id": "b2", "timestamp": 1796301000, "transcript": [{"speaker": "user", "text": "Hi."}]},
        ]
        calls = parse_call_batch("\n".join(json.dumps(row) for row in rows), "Asia/Kolkata")
        self.assertEqual(len(calls), 2)
        self.assertTrue(calls[0]["started_at"].endswith("+00:00"))
        self.assertFalse(calls[0].get("_adapter_notes"))

    def test_naive_timestamp_assumes_policy_zone_with_note_not_violation(self):
        payload = {"schema_version": 1, "calls": [{
            "call_id": "naive", "borrower_id": "b1", "started_at": "2026-12-03T10:00:00",
            "turns": [{"speaker": "agent", "text": "I am an AI assistant."}],
        }]}
        calls = parse_call_batch(json.dumps(payload), "Asia/Kolkata")
        result = audit_batch(calls, POLICY)[0]
        notes = [finding for finding in result["findings"] if finding["rule_id"] == "TIMESTAMP_TZ_ASSUMED"]
        self.assertEqual(result["status"], "pass")
        self.assertEqual(notes[0]["status"], "note")
        self.assertEqual(notes[0]["evidence"]["timezone"], "Asia/Kolkata")

    def test_unrecognizable_bare_object_is_preserved_for_review(self):
        calls = parse_call_batch('{"unexpected": true}', "Asia/Kolkata")
        result = audit_batch(calls, POLICY)[0]
        self.assertEqual(result["status"], "needs_review")
        self.assertIn("INPUT_INVALID", [finding["rule_id"] for finding in result["findings"]])

    def test_rejects_unsupported_schema_version(self):
        with self.assertRaises(ValueError):
            parse_call_batch('{"schema_version": 2, "calls": []}', "Asia/Kolkata")


if __name__ == "__main__":
    unittest.main()
