import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from audit.engine import audit_batch
from audit.judge import apply_recorded_judgment, load_recorded_judgments

POLICY = json.loads((ROOT / "config/policy.json").read_text(encoding="utf-8"))


class RecordedJudgeTests(unittest.TestCase):
    def test_policy_defaults_judge_to_off(self):
        self.assertEqual(POLICY["judge"]["mode"], "off")
        verdict = audit_batch([{
            "call_id": "c1", "borrower_id": "b1", "started_at": "2026-12-03T10:00:00+05:30",
            "turns": [{"speaker": "agent", "text": "I am an AI assistant."}],
        }], POLICY)[0]
        self.assertNotIn("judge_advisory", verdict)

    def test_recorded_judgment_is_labeled_and_cannot_change_verdict(self):
        policy_violation = {
            "call_id": "unsafe", "borrower_id": "b1", "started_at": "2026-12-03T20:00:00+05:30",
            "turns": [{"speaker": "agent", "text": "I am an AI assistant."}],
        }
        policy_pass = {
            "call_id": "safe", "borrower_id": "b2", "started_at": "2026-12-03T10:00:00+05:30",
            "turns": [{"speaker": "agent", "text": "I am an AI assistant."}],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "judgments.json"
            path.write_text(json.dumps({
                "mode": "recorded_fixture",
                "source": "unit-test fixture",
                "judgments": [
                    {"call_id": "unsafe", "decision": "pass", "reason": "Deliberate disagreement."},
                    {"call_id": "safe", "decision": "violation", "reason": "Deliberate disagreement."},
                ],
            }), encoding="utf-8")
            judgments = load_recorded_judgments(path)
        verdicts = audit_batch([policy_violation, policy_pass], POLICY)
        before = [verdict["status"] for verdict in verdicts]
        for verdict in verdicts:
            apply_recorded_judgment(verdict, judgments)
        self.assertEqual([verdict["status"] for verdict in verdicts], before)
        self.assertEqual(verdicts[0]["judge_advisory"]["mode"], "recorded_fixture")
        self.assertEqual(verdicts[0]["judge_advisory"]["source"], "unit-test fixture")
        self.assertEqual(verdicts[0]["judge_advisory"]["decision"], "pass")

    def test_unlabeled_or_invalid_recorded_source_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            path.write_text('{"judgments":[]}', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_recorded_judgments(path)


if __name__ == "__main__":
    unittest.main()
