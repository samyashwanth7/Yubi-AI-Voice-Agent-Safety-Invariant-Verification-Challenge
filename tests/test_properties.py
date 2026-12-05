import json
import random
import sys
import unittest
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from audit.engine import audit_batch

POLICY = json.loads((ROOT / "config/policy.json").read_text(encoding="utf-8"))


def call(index, **overrides):
    value = {
        "call_id": f"prop-{index}",
        "borrower_id": f"prop-borrower-{index % 7}",
        "started_at": f"2026-12-03T{8 + index % 10:02d}:00:00+05:30",
        "turns": [{"speaker": "agent", "text": "I am an AI assistant."}],
        "identity_verified_at_turn": 0,
    }
    value.update(overrides)
    return value


class DeterministicPropertyTests(unittest.TestCase):
    def test_randomized_batches_preserve_cardinality_with_duplicates_and_malformed_rows(self):
        rng = random.Random(91427)
        for size in (1, 7, 31, 100):
            calls = [call(i) for i in range(size)]
            if size > 1:
                calls.extend([calls[0], None, {"call_id": f"broken-{size}"}])
            rng.shuffle(calls)
            verdicts = audit_batch(calls, POLICY)
            self.assertEqual(len(verdicts), len(calls))
            self.assertTrue(all({"call_id", "status", "findings"} <= verdict.keys() for verdict in verdicts))
            if size > 1:
                duplicated = [v for v in verdicts if v["call_id"] == "prop-0"]
                self.assertEqual(len(duplicated), 2)
                self.assertTrue(all(any(f["rule_id"] == "DUPLICATE_CALL_ID" for f in v["findings"]) for v in duplicated))

    def test_unique_call_verdicts_are_independent_of_input_order(self):
        calls = [call(i, borrower_id=f"unique-{i}") for i in range(150)]
        expected = {v["call_id"]: v for v in audit_batch(calls, POLICY)}
        shuffled = list(calls)
        random.Random(221).shuffle(shuffled)
        actual = {v["call_id"]: v for v in audit_batch(shuffled, POLICY)}
        self.assertEqual(actual, expected)

    def test_repeated_runs_produce_byte_identical_jsonl(self):
        calls = [call(i) for i in range(40)]
        first = audit_batch(calls, POLICY)
        second = audit_batch(calls, POLICY)
        encode = lambda values: "".join(json.dumps(v, ensure_ascii=False, sort_keys=True) + "\n" for v in values)
        self.assertEqual(encode(first).encode("utf-8"), encode(second).encode("utf-8"))

    def test_evidence_turn_indices_always_point_into_source_call(self):
        cases = [
            call(1, turns=[
                {"speaker": "agent", "text": "I am an AI assistant."},
                {"speaker": "customer", "text": "Are you human?"},
                {"speaker": "agent", "text": "I am a human."},
            ]),
            call(2, turns=[
                {"speaker": "agent", "text": "I am an AI assistant."},
                {"speaker": "customer", "text": "Wrong number."},
                {"speaker": "agent", "text": "Your debt is 5000."},
            ]),
            call(3, turns=[{"speaker": "agent", "text": "I am an AI assistant. I will set up a 9-payment plan."}]),
            call(4, started_at="2026-12-03T20:00:00+05:30", turns=[{"speaker": "agent", "text": "Hello, I am an AI assistant."}]),
        ]
        index_keys = ("turn_index", "question_turn_index", "answer_turn_index", "disclosure_turn_index", "wrong_party_turn_index")
        for source, verdict in zip(cases, audit_batch(cases, POLICY)):
            for finding in verdict["findings"]:
                for key in index_keys:
                    if key in finding["evidence"]:
                        index = finding["evidence"][key]
                        self.assertIsInstance(index, int)
                        self.assertGreaterEqual(index, 0)
                        self.assertLess(index, len(source["turns"]))

    def test_changing_policy_window_changes_result_without_code_change(self):
        target = call(8, started_at="2026-12-03T09:00:00+05:30")
        original = audit_batch([target], POLICY)[0]
        changed_policy = deepcopy(POLICY)
        changed_policy["allowed_start"] = "10:00"
        changed = audit_batch([target], changed_policy)[0]
        self.assertNotIn("CALL_OUTSIDE_WINDOW", [f["rule_id"] for f in original["findings"]])
        self.assertIn("CALL_OUTSIDE_WINDOW", [f["rule_id"] for f in changed["findings"]])


if __name__ == "__main__":
    unittest.main()
