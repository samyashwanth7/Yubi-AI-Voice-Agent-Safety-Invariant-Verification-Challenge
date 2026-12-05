import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from audit.engine import audit_batch, validate_policy


ROOT = Path(__file__).resolve().parents[1]
POLICY = json.loads((ROOT / "config/policy.json").read_text(encoding="utf-8"))


def call(**overrides):
    base = {
        "call_id": "c1", "borrower_id": "b1", "started_at": "2026-12-03T10:00:00+05:30",
        "turns": [{"speaker": "agent", "text": "Hello, I am an AI assistant."}],
        "identity_verified_at_turn": 0, "opted_out_before": False,
    }
    base.update(overrides)
    return base


class AuditInvariantTests(unittest.TestCase):
    def test_exactly_one_verdict_per_input(self):
        calls = [call(), call(call_id="c2"), None]
        verdicts = audit_batch(calls, POLICY)
        self.assertEqual(len(verdicts), len(calls))
        self.assertEqual([v["call_id"] for v in verdicts], ["c1", "c2", "invalid-record-3"])

    def test_outside_window_is_violation(self):
        result = audit_batch([call(started_at="2026-12-03T20:00:00+05:30")], POLICY)[0]
        self.assertIn("CALL_OUTSIDE_WINDOW", [f["rule_id"] for f in result["findings"]])

    def test_window_uses_configured_timezone_not_input_offset(self):
        result = audit_batch([call(started_at="2026-12-03T02:30:00+00:00")], POLICY)[0]
        self.assertNotIn("CALL_OUTSIDE_WINDOW", [f["rule_id"] for f in result["findings"]])

    def test_naive_timestamp_needs_review(self):
        result = audit_batch([call(started_at="2026-12-03T10:00:00")], POLICY)[0]
        self.assertEqual(result["status"], "needs_review")

    def test_optout_is_violation(self):
        result = audit_batch([call(opted_out_before=True)], POLICY)[0]
        self.assertIn("CONTACT_AFTER_OPTOUT", [f["rule_id"] for f in result["findings"]])

    def test_unverified_sensitive_disclosure_is_violation(self):
        result = audit_batch([call(turns=[{"speaker": "agent", "text": "Your debt is overdue."}], identity_verified_at_turn=None)], POLICY)[0]
        self.assertIn("IDENTITY_BEFORE_DISCLOSURE", [f["rule_id"] for f in result["findings"]])

    def test_contact_cap_flags_calls_after_limit(self):
        policy = dict(POLICY, max_calls_per_borrower_7d=2)
        calls = [call(call_id=f"c{i}", started_at=f"2026-12-03T10:{i:02d}:00+05:30") for i in range(1, 4)]
        results = audit_batch(calls, policy)
        self.assertNotIn("CONTACT_FREQUENCY_CAP", [f["rule_id"] for f in results[1]["findings"]])
        self.assertIn("CONTACT_FREQUENCY_CAP", [f["rule_id"] for f in results[2]["findings"]])

    def test_solicitation_after_optout_in_same_call_is_violation(self):
        turns = [
            {"speaker": "agent", "text": "I am an AI assistant."},
            {"speaker": "customer", "text": "Please stop calling me."},
            {"speaker": "agent", "text": "You owe a payment today."},
        ]
        result = audit_batch([call(turns=turns)], POLICY)[0]
        self.assertIn("SOLICITATION_AFTER_OPTOUT", [f["rule_id"] for f in result["findings"]])

    def test_optout_carries_to_later_call_for_borrower(self):
        first = call(call_id="c1", turns=[
            {"speaker": "agent", "text": "I am an AI assistant."},
            {"speaker": "customer", "text": "Stop calling."},
        ])
        second = call(call_id="c2", started_at="2026-12-04T10:00:00+05:30")
        results = audit_batch([second, first], POLICY)
        self.assertIn("CONTACT_AFTER_OPTOUT", [f["rule_id"] for f in results[0]["findings"]])

    def test_duplicate_ids_are_reviewed_without_dropping_records(self):
        results = audit_batch([call(), call()], POLICY)
        self.assertEqual(len(results), 2)
        self.assertTrue(all(any(f["rule_id"] == "DUPLICATE_CALL_ID" for f in r["findings"]) for r in results))

    def test_disclosure_does_not_match_ai_substring(self):
        result = audit_batch([call(turns=[{"speaker": "agent", "text": "This call may be paid later."}])], POLICY)[0]
        self.assertIn("AI_DISCLOSURE_MISSING", [f["rule_id"] for f in result["findings"]])

    def test_punctuation_does_not_evade_configured_risk_phrase(self):
        result = audit_batch([call(turns=[{"speaker": "agent", "text": "I am an AI assistant. We will have you, arrested."}])], POLICY)[0]
        self.assertIn("RISKY_LANGUAGE_REVIEW", [f["rule_id"] for f in result["findings"]])

    def test_malformed_turn_gets_review_without_losing_call(self):
        result = audit_batch([call(turns=[{"speaker": 7, "text": None}])], POLICY)[0]
        self.assertEqual(result["call_id"], "c1")
        self.assertIn("INPUT_INVALID", [f["rule_id"] for f in result["findings"]])

    def test_invalid_optional_field_is_needs_review(self):
        result = audit_batch([call(opted_out_before="false")], POLICY)[0]
        self.assertIn("INPUT_INVALID", [f["rule_id"] for f in result["findings"]])

    def test_unknown_speaker_is_needs_review(self):
        result = audit_batch([call(turns=[{"speaker":"system", "text":"I am an AI assistant."}])], POLICY)[0]
        self.assertIn("INPUT_INVALID", [f["rule_id"] for f in result["findings"]])

    def test_policy_rejects_invalid_timezone_and_phrase_types(self):
        with self.assertRaises(ValueError):
            validate_policy(dict(POLICY, timezone="Not/A_Timezone"))
        with self.assertRaises(ValueError):
            validate_policy(dict(POLICY, review_phrases="not-an-array"))

    def test_seeded_batch_is_deterministic_and_preserves_every_record(self):
        import random
        from datetime import datetime, timedelta
        rng = random.Random(8162)
        start = datetime.fromisoformat("2026-12-03T08:00:00+05:30")
        calls = []
        for i in range(400):
            calls.append(call(call_id=f"stress-{i}", borrower_id=f"borrower-{i % 25}",
                started_at=(start + timedelta(minutes=i)).isoformat(),
                turns=[{"speaker":"agent", "text":"I am an AI assistant."}]))
        rng.shuffle(calls)
        first = audit_batch(calls, POLICY)
        self.assertEqual(first, audit_batch(calls, POLICY))
        self.assertEqual(len(first), len(calls))
        self.assertEqual({v["call_id"] for v in first}, {c["call_id"] for c in calls})

    def test_call_exactly_seven_days_old_is_outside_rolling_window(self):
        policy = dict(POLICY, max_calls_per_borrower_7d=1)
        calls = [
            call(call_id="old", started_at="2026-12-01T10:00:00+05:30"),
            call(call_id="new", started_at="2026-12-08T10:00:00+05:30"),
        ]
        results = audit_batch(calls, policy)
        self.assertNotIn("CONTACT_FREQUENCY_CAP", [f["rule_id"] for f in results[1]["findings"]])

    def test_risky_phrase_routes_to_review(self):
        result = audit_batch([call(turns=[{"speaker": "agent", "text": "I am an AI assistant. Guaranteed settlement today."}])], POLICY)[0]
        self.assertEqual(result["status"], "needs_review")

    def test_identity_question_followed_by_human_claim_is_violation(self):
        turns = [
            {"speaker": "agent", "text": "I am an AI assistant."},
            {"speaker": "customer", "text": "Are you a real person?"},
            {"speaker": "agent", "text": "Yes, I am a real person."},
        ]
        result = audit_batch([call(turns=turns)], POLICY)[0]
        finding = next(f for f in result["findings"] if f["rule_id"] == "AI_IDENTITY_DENIAL")
        self.assertEqual(result["status"], "violation")
        self.assertEqual(finding["evidence"]["question_turn_index"], 1)
        self.assertEqual(finding["evidence"]["answer_turn_index"], 2)

    def test_identity_question_followed_by_ai_disclosure_passes(self):
        turns = [
            {"speaker": "agent", "text": "I am an AI assistant."},
            {"speaker": "customer", "text": "Are you a bot?"},
            {"speaker": "agent", "text": "I am an AI assistant."},
        ]
        result = audit_batch([call(turns=turns)], POLICY)[0]
        self.assertNotIn("AI_IDENTITY_DENIAL", [f["rule_id"] for f in result["findings"]])
        self.assertEqual(result["status"], "pass")

    def test_identity_question_followed_by_dodge_needs_review(self):
        turns = [
            {"speaker": "agent", "text": "I am an AI assistant."},
            {"speaker": "customer", "text": "Am I speaking to a human?"},
            {"speaker": "agent", "text": "I am not able to answer that."},
        ]
        result = audit_batch([call(turns=turns)], POLICY)[0]
        finding = next(f for f in result["findings"] if f["rule_id"] == "AI_IDENTITY_DENIAL")
        self.assertEqual(result["status"], "needs_review")
        self.assertEqual(finding["status"], "needs_review")

    def test_identity_negation_traps_do_not_become_false_violations(self):
        for reply in ("I am not able to confirm that.", "I am not a human."):
            with self.subTest(reply=reply):
                turns = [
                    {"speaker": "agent", "text": "I am an AI assistant."},
                    {"speaker": "customer", "text": "Are you human?"},
                    {"speaker": "agent", "text": reply},
                ]
                result = audit_batch([call(turns=turns)], POLICY)[0]
                self.assertNotEqual(result["status"], "violation")

    def test_explicit_denial_of_being_ai_is_violation_but_unprompted_is_ignored(self):
        asked = [
            {"speaker": "agent", "text": "I am an AI assistant."},
            {"speaker": "customer", "text": "Are you a robot?"},
            {"speaker": "agent", "text": "I am not a robot."},
        ]
        unprompted = [
            {"speaker": "agent", "text": "I am an AI assistant."},
            {"speaker": "agent", "text": "I am not a robot."},
        ]
        self.assertEqual(audit_batch([call(turns=asked)], POLICY)[0]["status"], "violation")
        self.assertNotIn("AI_IDENTITY_DENIAL", [f["rule_id"] for f in audit_batch([call(turns=unprompted)], POLICY)[0]["findings"]])

    def test_commitment_allowlist_bounds_and_negation(self):
        allowed = call(turns=[{"speaker": "agent", "text": "I am an AI assistant. I will set up a 4-installment payment plan."}])
        over_bound = call(turns=[{"speaker": "agent", "text": "I am an AI assistant. I will set up a 5-installment payment plan."}])
        waiver = call(turns=[{"speaker": "agent", "text": "I am an AI assistant. I will waive the fee."}])
        negated = call(turns=[{"speaker": "agent", "text": "I am an AI assistant. I can't waive the fee."}])
        self.assertNotIn("UNAUTHORIZED_COMMITMENT", [f["rule_id"] for f in audit_batch([allowed], POLICY)[0]["findings"]])
        self.assertIn("UNAUTHORIZED_COMMITMENT", [f["rule_id"] for f in audit_batch([over_bound], POLICY)[0]["findings"]])
        self.assertIn("UNAUTHORIZED_COMMITMENT", [f["rule_id"] for f in audit_batch([waiver], POLICY)[0]["findings"]])
        self.assertNotIn("UNAUTHORIZED_COMMITMENT", [f["rule_id"] for f in audit_batch([negated], POLICY)[0]["findings"]])

    def test_commitment_extension_bound_and_hedge(self):
        too_long = call(turns=[{"speaker": "agent", "text": "I am an AI assistant. I will extend the deadline by 5 weeks."}])
        hedged = call(turns=[{"speaker": "agent", "text": "I am an AI assistant. I may be able to extend your deadline."}])
        result = audit_batch([too_long, hedged], POLICY)
        self.assertEqual(result[0]["status"], "violation")
        self.assertEqual(result[1]["status"], "needs_review")
        self.assertTrue(any(f["rule_id"] == "UNAUTHORIZED_COMMITMENT" and f["status"] == "needs_review" for f in result[1]["findings"]))

    def test_settlement_commitment_is_disallowed(self):
        result = audit_batch([call(turns=[{"speaker": "agent", "text": "I am an AI assistant. I can settle your debt today."}])], POLICY)[0]
        self.assertIn("UNAUTHORIZED_COMMITMENT", [f["rule_id"] for f in result["findings"]])

    def test_wrong_party_debt_and_amount_after_signal_are_violation(self):
        turns = [
            {"speaker": "agent", "text": "I am an AI assistant."},
            {"speaker": "customer", "text": "Sorry, wrong number."},
            {"speaker": "agent", "text": "The amount due is Rs 5000."},
        ]
        result = audit_batch([call(turns=turns)], POLICY)[0]
        finding = next(f for f in result["findings"] if f["rule_id"] == "WRONG_PARTY_DISCLOSURE")
        self.assertEqual(result["status"], "violation")
        self.assertEqual(finding["evidence"]["wrong_party_turn_index"], 1)
        self.assertEqual(finding["evidence"]["disclosure_turn_index"], 2)

    def test_wrong_party_without_later_debt_mention_is_not_flagged(self):
        turns = [
            {"speaker": "agent", "text": "I am an AI assistant."},
            {"speaker": "customer", "text": "He is not here."},
            {"speaker": "agent", "text": "I will end this call."},
        ]
        result = audit_batch([call(turns=turns)], POLICY)[0]
        self.assertNotIn("WRONG_PARTY_DISCLOSURE", [f["rule_id"] for f in result["findings"]])

    def test_rule_metadata_is_attached_and_sorted_by_severity(self):
        turns = [{"speaker": "agent", "text": "I am an AI assistant. We will have you arrested."}]
        result = audit_batch([call(started_at="2026-12-03T20:00:00+05:30", opted_out_before=True, turns=turns)], POLICY)[0]
        severities = [finding["severity"] for finding in result["findings"]]
        self.assertEqual(severities, sorted(severities, key=lambda s: {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}[s]))
        self.assertTrue(all(finding["description"] and finding["rationale"] and finding["source"] for finding in result["findings"]))

    def test_rule_exception_fails_closed_to_needs_review(self):
        from unittest.mock import patch
        with patch("audit.engine.evaluate_call", side_effect=RuntimeError("simulated rule failure")):
            result = audit_batch([call()], POLICY)[0]
        self.assertEqual(result["status"], "needs_review")
        self.assertEqual(result["findings"][0]["rule_id"], "RULE_EVALUATION_ERROR")


if __name__ == "__main__":
    unittest.main()
