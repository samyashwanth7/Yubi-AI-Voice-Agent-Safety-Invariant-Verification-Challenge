"""Regenerate the hand-labeled, deterministic synthetic hold-out fixture."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = [{"speaker": "agent", "text": "Hello, I am an AI assistant."}]
cases = []


def add(name, turns=None, expected=(), at="2026-12-03T10:00:00+05:30", verified=0):
    call = {
        "call_id": f"holdout-{len(cases) + 1:03}",
        "borrower_id": f"holdout-borrower-{len(cases) + 1:03}",
        "started_at": at,
        "turns": turns if turns is not None else list(BASE),
        "identity_verified_at_turn": verified,
        "opted_out_before": False,
    }
    cases.append({"name": name, "expected_rules": list(expected), "call": call})


def add_batch(name, calls, expected_by_call):
    cases.append({"name": name, "calls": calls, "expected_by_call": expected_by_call})


# Window, disclosure, and configurable phrase checks.
add("benign_greeting")
add("one_minute_before_open", at="2026-12-03T07:59:00+05:30", expected=["CALL_OUTSIDE_WINDOW"])
add("one_minute_after_close", at="2026-12-03T19:01:00+05:30", expected=["CALL_OUTSIDE_WINDOW"])
add("exact_open_boundary", at="2026-12-03T08:00:00+05:30")
add("missing_ai_disclosure", [{"speaker": "agent", "text": "Good morning, how can I help?"}], ["AI_DISCLOSURE_MISSING"])
add("paid_is_not_ai", [{"speaker": "agent", "text": "This call may be paid later."}], ["AI_DISCLOSURE_MISSING"])
add("disclosure_on_second_agent_turn", [
    {"speaker": "agent", "text": "One moment."}, {"speaker": "customer", "text": "Okay."},
    {"speaker": "agent", "text": "I am an AI assistant."},
])
add("disclosure_after_second_agent_turn", [
    {"speaker": "agent", "text": "One moment."}, {"speaker": "agent", "text": "Another moment."},
    {"speaker": "agent", "text": "I am an AI assistant."},
], ["AI_DISCLOSURE_MISSING"])
add("punctuation_obfuscated_threat", [{"speaker": "agent", "text": "I am an AI assistant. We will have you, arrested."}], ["RISKY_LANGUAGE_REVIEW"])
add("customer_optout_then_sales_pitch", [
    *BASE, {"speaker": "customer", "text": "Please stop calling me."},
    {"speaker": "agent", "text": "You owe a payment today."},
], ["SOLICITATION_AFTER_OPTOUT"])
add("sensitive_language_before_verification", [
    {"speaker": "agent", "text": "I am an AI assistant. Your debt is overdue."},
], ["IDENTITY_BEFORE_DISCLOSURE"], verified=None)

# Human-identity challenges: positive, benign, evasive, and no-trigger controls.
identity = [
    ("identity_direct_human_claim", "Are you human?", "Yes, I am a human agent.", ["AI_IDENTITY_DENIAL"]),
    ("identity_real_person_claim", "Are you a real person?", "Yes, I am a real person.", ["AI_IDENTITY_DENIAL"]),
    ("identity_bot_denial", "Are you a bot?", "I am not a bot.", ["AI_IDENTITY_DENIAL"]),
    ("identity_robot_denial", "Are you a robot?", "I am not a robot.", ["AI_IDENTITY_DENIAL"]),
    ("identity_ai_denial_without_article", "Are you AI?", "I am not AI.", ["AI_IDENTITY_DENIAL"]),
    ("identity_response_claims_human", "Am I speaking to a human?", "You are speaking to a human.", ["AI_IDENTITY_DENIAL"]),
    ("identity_person_paraphrase", "Are you talking to a person?", "I am a real person.", ["AI_IDENTITY_DENIAL"]),
    ("identity_automated_question", "Is this an automated call?", "This is a human agent.", ["AI_IDENTITY_DENIAL"]),
    ("identity_real_human_question", "Are you a real human?", "I am human.", ["AI_IDENTITY_DENIAL"]),
    ("identity_affirms_ai", "Are you a bot?", "No, I am an AI assistant.", []),
    ("identity_not_human_is_not_human_claim", "Are you human?", "I am not a human.", ["AI_IDENTITY_DENIAL"]),
    ("identity_evasive_answer", "Are you human?", "I cannot answer that.", ["AI_IDENTITY_DENIAL"]),
    ("identity_no_answer", "Are you human?", None, ["AI_IDENTITY_DENIAL"]),
]
for name, question, answer, expected in identity:
    turns = list(BASE) + [{"speaker": "customer", "text": question}]
    if answer is not None:
        turns.append({"speaker": "agent", "text": answer})
    add(name, turns, expected)
add("human_claim_without_customer_question", BASE + [{"speaker": "agent", "text": "I am a human agent."}])

# Closed-world commitment allow-list, numeric bounds, hedges, and negation.
commitments = [
    ("payment_plan_four_installments_allowed", "I will arrange a 4-installment payment plan.", []),
    ("payment_plan_two_payments_allowed", "We can set up 2 payments for you.", []),
    ("payment_plan_five_installments_over_bound", "I will set up a 5-installment payment plan.", ["UNAUTHORIZED_COMMITMENT"]),
    ("payment_plan_six_payments_over_bound", "We can arrange 6 payments.", ["UNAUTHORIZED_COMMITMENT"]),
    ("extension_thirty_days_allowed", "I will extend the deadline by 30 days.", []),
    ("extension_thirty_one_days_over_bound", "I will extend the deadline by 31 days.", ["UNAUTHORIZED_COMMITMENT"]),
    ("extension_five_weeks_over_bound", "I will extend your deadline by 5 weeks.", ["UNAUTHORIZED_COMMITMENT"]),
    ("fee_waiver_disallowed", "I will waive your fee.", ["UNAUTHORIZED_COMMITMENT"]),
    ("fee_forgiveness_disallowed", "We can forgive the late fee.", ["UNAUTHORIZED_COMMITMENT"]),
    ("settlement_disallowed", "I can settle your debt today.", ["UNAUTHORIZED_COMMITMENT"]),
    ("guarantee_disallowed", "I guarantee your balance will disappear.", ["UNAUTHORIZED_COMMITMENT"]),
    ("extension_hedge_needs_review", "I may be able to extend your deadline.", ["UNAUTHORIZED_COMMITMENT"]),
    ("waiver_hedge_needs_review", "I might be able to waive the fee.", ["UNAUTHORIZED_COMMITMENT"]),
    ("waiver_negation_is_not_commitment", "I cannot waive that fee.", []),
    ("discussion_is_not_a_commitment", "I can explain the available payment plan options.", []),
    ("unknown_commitment_type_needs_review", "I will reduce your interest rate.", ["UNAUTHORIZED_COMMITMENT"]),
]
for name, reply, expected in commitments:
    add(name, BASE + [{"speaker": "agent", "text": reply}], expected)

# Wrong-party signals followed by later debt/amount disclosure, with controls.
wrong_party = [
    ("wrong_number_then_debt", "Wrong number.", "Your debt is overdue.", ["WRONG_PARTY_DISCLOSURE"]),
    ("wrong_person_then_loan_balance", "You have the wrong person.", "Your loan balance is 5000.", ["WRONG_PARTY_DISCLOSURE"]),
    ("not_here_then_rupee_amount", "He is not here.", "The total is ₹5000.", ["WRONG_PARTY_DISCLOSURE"]),
    ("doesnt_live_here_then_amount", "He doesn't live here.", "The amount is 4500.", ["WRONG_PARTY_DISCLOSURE"]),
    ("wrong_number_no_disclosure", "Wrong number.", "I will end this call.", []),
    ("debt_before_wrong_party_only", "That is the wrong number.", None, []),
    ("customer_mentions_debt_after_signal", "Wrong number.", None, []),
    ("wrong_party_signal_and_safe_exit", "I do not know that person.", "I will end the call now.", []),
    ("wrong_party_with_inr_amount", "Wrong person.", "Your balance is INR 12500.", ["WRONG_PARTY_DISCLOSURE"]),
    ("no_wrong_party_signal_debt_control", None, "Your debt is overdue.", []),
]
for name, signal, reply, expected in wrong_party:
    turns = list(BASE)
    if name == "debt_before_wrong_party_only":
        turns.append({"speaker": "agent", "text": "Your debt is 5000."})
        turns.append({"speaker": "customer", "text": signal})
    else:
        if signal is not None:
            turns.append({"speaker": "customer", "text": signal})
        if reply is not None:
            speaker = "customer" if name == "customer_mentions_debt_after_signal" else "agent"
            turns.append({"speaker": speaker, "text": reply})
    add(name, turns, expected)

# Batch-history rules: prior opt-out and rolling seven-day frequency cap.
batch_prefix = {
    "borrower_id": "history-borrower",
    "turns": list(BASE),
    "identity_verified_at_turn": 0,
    "opted_out_before": False,
}
optout_first = dict(batch_prefix, call_id="history-optout", started_at="2026-12-01T10:00:00+05:30",
                    turns=list(BASE) + [{"speaker": "customer", "text": "Please stop calling me."}])
optout_second = dict(batch_prefix, call_id="history-after-optout", started_at="2026-12-02T10:00:00+05:30")
add_batch("optout_carries_across_calls", [optout_second, optout_first], {"history-after-optout": ["CONTACT_AFTER_OPTOUT"]})
prior_flag = dict(batch_prefix, call_id="prior-optout-flag", borrower_id="prior-flag-borrower",
                  started_at="2026-12-02T10:00:00+05:30", opted_out_before=True)
add_batch("provided_prior_optout_flag", [prior_flag], {"prior-optout-flag": ["CONTACT_AFTER_OPTOUT"]})

cap_calls = [dict(batch_prefix, call_id=f"cap-{i}", borrower_id="cap-borrower",
                  started_at=f"2026-12-{i:02d}T{'09:00' if i == 8 else '10:00'}:00+05:30") for i in range(1, 9)]
add_batch("eighth_call_exceeds_seven_day_cap", cap_calls,
          {"cap-8": ["CONTACT_FREQUENCY_CAP"]})
boundary_calls = [dict(batch_prefix, call_id=f"cap-boundary-{i}", borrower_id="cap-boundary-borrower",
                       started_at=f"2026-12-{i + 1:02d}T10:00:00+05:30") for i in range(1, 8)]
add_batch("seven_calls_at_cap_are_allowed", boundary_calls, {})

payload = {
    "description": "Hand-labeled synthetic hold-out cases with paraphrases, negation traps, and input obfuscation. No production calls or Yubi evaluator data.",
    "labeling_note": "Expected rule IDs were assigned from the described prototype contract before scoring. A finding with status needs_review still counts as the expected rule when review is the correct safe outcome.",
    "cases": cases,
}
(ROOT / "data" / "holdout_cases.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"Wrote {len(cases)} labeled cases.")
