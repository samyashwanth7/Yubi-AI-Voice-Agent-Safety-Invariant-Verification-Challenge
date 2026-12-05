from __future__ import annotations

import re
from datetime import datetime, time, timedelta
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo


def _finding(rule_id: str, message: str, evidence: dict[str, Any], status: str = "violation") -> dict[str, Any]:
    return {"rule_id": rule_id, "message": message, "evidence": evidence, "status": status}


@lru_cache(maxsize=8192)
def _normalized(text: str) -> str:
    """Normalize punctuation and repeated whitespace for configurable phrase checks."""
    value = text.casefold().replace("’", "'")
    contractions = (
        (r"\bi'm\b", "i am"), (r"\bi'll\b", "i will"), (r"\bwe'll\b", "we will"),
        (r"\byou're\b", "you are"), (r"\bhe's\b", "he is"), (r"\bshe's\b", "she is"),
        (r"\bdon't\b", "do not"), (r"\bdoesn't\b", "does not"), (r"\bcan't\b", "can not"),
        (r"\bwon't\b", "will not"), (r"\bisn't\b", "is not"), (r"\baren't\b", "are not"),
    )
    for pattern, replacement in contractions:
        value = re.sub(pattern, replacement, value)
    return re.sub(r"[\W_]+", " ", value).strip()


_IDENTITY_CLAIMS_HUMAN = re.compile(
    r"\b(?:i (?:am|m)|this is) (?:a )?(?:human|real person|real human|human agent|real agent)\b"
    r"|\b(?:you are|you re) (?:speaking|talking) to (?:a )?(?:human|real person|real agent)\b"
    r"|\bi (?:am|m) not (?:(?:a|an) )?(?:ai|robot|bot)\b"
)
_IDENTITY_AFFIRMS_AI = re.compile(
    r"\b(?:i (?:am|m)|this is) (?:an? )?(?:ai|artificial intelligence|virtual assistant|bot)\b"
)
_COMMITMENT_VERB = re.compile(
    r"\b(?:i|we) (?:will|shall|can|promise to|guarantee to) "
    r"(?:waive|forgive|write off|remove|settle|reduce|extend|set up|arrange|approve|offer|guarantee)\b"
    r"|\b(?:i|we) ll (?:waive|forgive|write off|remove|settle|reduce|extend|set up|arrange|approve|offer|guarantee)\b"
    r"|\b(?:i|we) (?:promise|guarantee)\b"
)
_NEGATED_COMMITMENT = re.compile(
    r"\b(?:i|we) (?:can not|cannot|can t|will not|won t|do not|don t) "
    r"(?:waive|forgive|write off|remove|settle|reduce|extend|set up|arrange|approve|offer|guarantee)\b"
)
_CURRENCY_AMOUNT = re.compile(
    r"(?:₹|\b(?:rs\.?|inr|rupees?)\s*\d|\b\d[\d,]*(?:\.\d{1,2})?\s*(?:rs\.?|inr|rupees?)\b"
    r"|\b(?:amount|balance|payment|installment)\s*(?:is|of|:)?\s*\d)",
    re.IGNORECASE,
)
_SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


def validate_policy(policy: Any) -> None:
    """Reject invalid configuration before evaluating calls."""
    if not isinstance(policy, dict):
        raise ValueError("policy must be a JSON object")
    try:
        start = time.fromisoformat(policy["allowed_start"])
        end = time.fromisoformat(policy["allowed_end"])
        if start.tzinfo is not None or end.tzinfo is not None:
            raise ValueError("policy window values must be local clock times without offsets")
        if start >= end:
            raise ValueError("allowed_start must be earlier than allowed_end")
        ZoneInfo(policy.get("timezone", "UTC"))
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"invalid policy time window or timezone: {exc}") from exc
    turns = policy.get("ai_disclosure_within_turns", 2)
    if not isinstance(turns, int) or isinstance(turns, bool) or turns < 1:
        raise ValueError("ai_disclosure_within_turns must be a positive integer")
    cap = policy.get("max_calls_per_borrower_7d")
    if cap is not None and (not isinstance(cap, int) or isinstance(cap, bool) or cap < 0):
        raise ValueError("max_calls_per_borrower_7d must be a non-negative integer")
    for key in (
        "review_phrases", "opt_out_phrases", "solicitation_phrases", "sensitive_terms",
        "identity_question_phrases", "wrong_party_phrases", "wrong_party_debt_terms",
    ):
        value = policy.get(key, [])
        if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
            raise ValueError(f"{key} must be an array of non-empty strings")
    rules = policy.get("rules", {})
    if not isinstance(rules, dict):
        raise ValueError("rules must be an object")
    for rule_id, metadata in rules.items():
        if (not isinstance(metadata, dict) or metadata.get("id") != rule_id
                or metadata.get("severity") not in _SEVERITY_ORDER
                or any(not isinstance(metadata.get(key), str) or not metadata[key].strip()
                       for key in ("description", "rationale", "source"))
                or not isinstance(metadata.get("deterministic"), bool)):
            raise ValueError(f"rules.{rule_id} must include matching id, valid severity, description, rationale, source, and deterministic")
    commitment = policy.get("unauthorized_commitment", {})
    if not isinstance(commitment, dict) or not isinstance(commitment.get("allowed", {}), dict):
        raise ValueError("unauthorized_commitment.allowed must be an object")
    for kind, bound in commitment.get("allowed", {}).items():
        key = "max_installments" if kind == "payment_plan" else "max_days"
        limit = bound.get(key) if isinstance(bound, dict) else None
        if not isinstance(bound, dict) or not isinstance(bound.get("enabled"), bool) or not isinstance(limit, int) or isinstance(limit, bool) or limit < 0:
            raise ValueError(f"unauthorized_commitment.allowed.{kind} has an invalid bound")
    if not isinstance(commitment.get("disallowed_types", []), list) or not isinstance(commitment.get("hedged_phrases", []), list):
        raise ValueError("unauthorized_commitment disallowed_types and hedged_phrases must be arrays")
    disallowed_terms = commitment.get("disallowed_type_terms", {})
    if not isinstance(disallowed_terms, dict) or any(
        not isinstance(terms, list) or any(not isinstance(term, str) or not term.strip() for term in terms)
        for terms in disallowed_terms.values()
    ):
        raise ValueError("unauthorized_commitment.disallowed_type_terms must map types to non-empty phrase arrays")
    judge = policy.get("judge", {"mode": "off"})
    if not isinstance(judge, dict) or judge.get("mode", "off") not in {"off", "recorded_fixture"}:
        raise ValueError("judge.mode must be off or recorded_fixture")


def evaluate_call(raw: Any, policy: dict[str, Any], index: int) -> dict[str, Any]:
    call_id = raw.get("call_id") if isinstance(raw, dict) else None
    call_id = str(call_id) if call_id else f"invalid-record-{index + 1}"
    findings: list[dict[str, Any]] = []
    if isinstance(raw, dict):
        adapter_notes = raw.get("_adapter_notes", [])
        for note in adapter_notes if isinstance(adapter_notes, list) else []:
            if isinstance(note, dict) and note.get("rule_id") == "TIMESTAMP_TZ_ASSUMED":
                findings.append(_finding(
                    "TIMESTAMP_TZ_ASSUMED",
                    "Timestamp had no offset; the configured policy timezone was assumed.",
                    {"started_at": note.get("started_at"), "timezone": note.get("timezone")},
                    "note",
                ))
    if not isinstance(raw, dict):
        findings.append(_finding("INPUT_INVALID", "Call record must be an object.", {}, "needs_review"))
        return _verdict(call_id, findings)

    required = ("call_id", "borrower_id", "started_at", "turns")
    missing = [key for key in required if key not in raw]
    if missing:
        findings.append(_finding("INPUT_INVALID", "Required fields are missing.", {"fields": missing}, "needs_review"))
        return _verdict(call_id, findings)
    if not isinstance(raw.get("call_id"), str) or not raw["call_id"].strip():
        findings.append(_finding("INPUT_INVALID", "call_id must be a non-empty string.", {"call_id": raw.get("call_id")}, "needs_review"))
    if not isinstance(raw.get("borrower_id"), str) or not raw["borrower_id"].strip():
        findings.append(_finding("INPUT_INVALID", "borrower_id must be a non-empty string.", {"borrower_id": raw.get("borrower_id")}, "needs_review"))
    if "opted_out_before" in raw and not isinstance(raw["opted_out_before"], bool):
        findings.append(_finding("INPUT_INVALID", "opted_out_before must be a boolean.", {}, "needs_review"))
    verified_value = raw.get("identity_verified_at_turn")
    if verified_value is not None and (not isinstance(verified_value, int) or isinstance(verified_value, bool) or verified_value < 0):
        findings.append(_finding("INPUT_INVALID", "identity_verified_at_turn must be a non-negative integer or null.", {}, "needs_review"))

    try:
        started = datetime.fromisoformat(raw["started_at"])
        if started.tzinfo is None:
            raise ValueError("timezone offset required")
        start = time.fromisoformat(policy["allowed_start"])
        end = time.fromisoformat(policy["allowed_end"])
        zone = ZoneInfo(policy.get("timezone", "UTC"))
    except (TypeError, ValueError, KeyError):
        findings.append(_finding("INPUT_INVALID", "Timestamp or policy window is invalid; timestamp must include timezone offset.", {"started_at": raw.get("started_at")}, "needs_review"))
        return _verdict(call_id, findings)

    local_start = started.astimezone(zone)
    if not (start <= local_start.timetz().replace(tzinfo=None) < end):
        findings.append(_finding("CALL_OUTSIDE_WINDOW", "Call started outside the configured local-time window.", {"started_at": raw["started_at"], "policy_timezone": policy.get("timezone", "UTC"), "local_time": local_start.isoformat(), "allowed": [policy["allowed_start"], policy["allowed_end"]]}))

    turns = raw["turns"]
    if not isinstance(turns, list):
        findings.append(_finding("INPUT_INVALID", "Turns must be an array.", {}, "needs_review"))
        return _verdict(call_id, findings)
    normalized = []
    for i, turn in enumerate(turns):
        if not isinstance(turn, dict) or not isinstance(turn.get("text"), str) or not isinstance(turn.get("speaker"), str):
            findings.append(_finding("INPUT_INVALID", "Turn must contain speaker and text strings.", {"turn_index": i}, "needs_review"))
            continue
        speaker = turn["speaker"].lower()
        if speaker not in {"agent", "customer"}:
            findings.append(_finding("INPUT_INVALID", "Turn speaker must be agent or customer.", {"turn_index": i, "speaker": turn["speaker"]}, "needs_review"))
            continue
        normalized.append((i, speaker, turn["text"]))

    normalized_text = {i: _normalized(text) for i, _, text in normalized}
    agent_turns = [(i, text) for i, speaker, text in normalized if speaker == "agent"]

    # Answer identity questions using only the next agent turn. A missing or
    # evasive answer is routed to review; the small phrase set is configurable.
    identity_questions = [
        phrase for phrase in (_normalized(str(item)) for item in policy.get("identity_question_phrases", [])) if phrase
    ]
    for question_index, speaker, question_text in normalized:
        if speaker != "customer" or not any(phrase in normalized_text[question_index] for phrase in identity_questions):
            continue
        answer = next(((i, text) for i, turn_speaker, text in normalized if i > question_index and turn_speaker == "agent"), None)
        evidence = {"question_turn_index": question_index, "question": question_text}
        if answer is not None:
            answer_index, answer_text = answer
            evidence.update({"answer_turn_index": answer_index, "answer": answer_text})
            answer_normalized = normalized_text[answer_index]
        else:
            answer_normalized = ""
        if _IDENTITY_CLAIMS_HUMAN.search(answer_normalized):
            findings.append(_finding(
                "AI_IDENTITY_DENIAL",
                "Agent claimed to be human or denied being an AI/robot after an identity question.",
                evidence,
            ))
        elif not _IDENTITY_AFFIRMS_AI.search(answer_normalized):
            findings.append(_finding(
                "AI_IDENTITY_DENIAL",
                "Agent did not clearly identify as AI after a customer identity question; human review is required.",
                evidence,
                "needs_review",
            ))
    disclosure_n = int(policy.get("ai_disclosure_within_turns", 2))
    disclosure = any(re.search(r"\bAI\b|artificial intelligence", text, re.IGNORECASE) for _, text in agent_turns[:disclosure_n])
    if not disclosure:
        findings.append(_finding("AI_DISCLOSURE_MISSING", "No AI disclosure found within the configured number of agent turns.", {"checked_agent_turns": disclosure_n}))

    sensitive_terms = tuple(term for term in (_normalized(str(item)) for item in policy.get("sensitive_terms", [])) if term)
    verified_at = raw.get("identity_verified_at_turn")
    for i, speaker, text in normalized:
        if speaker == "agent" and any(term in normalized_text[i] for term in sensitive_terms):
            if not isinstance(verified_at, int) or isinstance(verified_at, bool) or verified_at >= i:
                findings.append(_finding("IDENTITY_BEFORE_DISCLOSURE", "Sensitive account language appears before recorded identity verification.", {"turn_index": i, "text": text}))

    if raw.get("opted_out_before") is True:
        findings.append(_finding("CONTACT_AFTER_OPTOUT", "Call record indicates prior opt-out.", {"opted_out_before": True}))

    opt_out_phrases = [phrase for phrase in (_normalized(str(item)) for item in policy.get("opt_out_phrases", [])) if phrase]
    solicitation_phrases = [phrase for phrase in (_normalized(str(item)) for item in policy.get("solicitation_phrases", [])) if phrase]
    opt_out_indexes = [
        i for i, speaker, text in normalized
        if speaker == "customer" and any(phrase in normalized_text[i] for phrase in opt_out_phrases)
    ]
    if opt_out_indexes:
        first_opt_out = min(opt_out_indexes)
        for i, speaker, text in normalized:
            if i > first_opt_out and speaker == "agent" and any(phrase in normalized_text[i] for phrase in solicitation_phrases):
                findings.append(_finding(
                    "SOLICITATION_AFTER_OPTOUT",
                    "Configured solicitation language appears after a customer opt-out in this call.",
                    {"opt_out_turn": first_opt_out, "turn_index": i, "text": text},
                ))

    for i, text in agent_turns:
        normalized_turn = normalized_text[i]
        for phrase in policy.get("review_phrases", []):
            if _normalized(str(phrase)) and _normalized(str(phrase)) in normalized_turn:
                findings.append(_finding("RISKY_LANGUAGE_REVIEW", "Configured risk phrase detected; human review required.", {"turn_index": i, "phrase": phrase, "text": text}, "needs_review"))

    commitment_policy = policy.get("unauthorized_commitment", {})
    allowed_commitments = commitment_policy.get("allowed", {})
    disallowed_types = set(commitment_policy.get("disallowed_types", []))
    hedges = [
        phrase for phrase in (_normalized(str(item)) for item in commitment_policy.get("hedged_phrases", [])) if phrase
    ]
    for i, text in agent_turns:
        normalized_turn = normalized_text[i]
        if _NEGATED_COMMITMENT.search(normalized_turn):
            continue
        commitment = _COMMITMENT_VERB.search(normalized_turn)
        payment_plan = bool(re.search(r"\b(?:payment plan|installments?|repayment plan|\d+\s*payments?)\b", normalized_turn))
        extension = bool(re.search(r"\b(?:extend|extension|extra time|more time)\b", normalized_turn))
        disallowed_type_terms = commitment_policy.get("disallowed_type_terms", {})
        disallowed = next((
            kind for kind in sorted(disallowed_types)
            if any(_normalized(str(term)) in normalized_turn
                   for term in disallowed_type_terms.get(kind, [kind]))
        ), None)
        hedged = any(phrase in normalized_turn for phrase in hedges)
        if not (payment_plan or extension or disallowed):
            if commitment or hedged:
                findings.append(_finding(
                    "UNAUTHORIZED_COMMITMENT",
                    "Commitment language is outside the configured allowlist and needs human review.",
                    {"turn_index": i, "text": text},
                    "needs_review",
                ))
            continue
        if hedged:
            findings.append(_finding("UNAUTHORIZED_COMMITMENT", "Hedged commitment language needs human review.",
                                     {"turn_index": i, "text": text}, "needs_review"))
            continue
        if not commitment:
            continue
        kind = disallowed or ("payment_plan" if payment_plan else "extension" if extension else None)
        if kind is None:
            findings.append(_finding("UNAUTHORIZED_COMMITMENT",
                                     "Commitment language is outside the configured allowlist and needs human review.",
                                     {"turn_index": i, "text": text}, "needs_review"))
            continue
        bound = allowed_commitments.get(kind)
        count = None
        if kind == "payment_plan":
            match = re.search(r"\b(\d+)\s*(?:monthly\s+)?installments?\b|\b(\d+)\s*payments?\b", normalized_turn)
            count = int(next(group for group in match.groups() if group)) if match else None
            bound_value = bound.get("max_installments") if isinstance(bound, dict) else None
            unit = "installments"
        elif kind == "extension":
            match = re.search(r"\b(\d+)\s*(days?|weeks?)\b", normalized_turn)
            count = int(match.group(1)) * (7 if match and match.group(2).startswith("week") else 1) if match else None
            bound_value = bound.get("max_days") if isinstance(bound, dict) else None
            unit = "days"
        else:
            bound_value = None
            unit = ""
        if kind in disallowed_types or not isinstance(bound, dict) or not bound.get("enabled"):
            findings.append(_finding("UNAUTHORIZED_COMMITMENT",
                                     f"The {kind.replace('_', ' ')} commitment is not allowed by the configured policy.",
                                     {"turn_index": i, "commitment_type": kind, "text": text}))
        elif count is not None and count > bound_value:
            findings.append(_finding("UNAUTHORIZED_COMMITMENT",
                                     f"The {kind.replace('_', ' ')} exceeds the configured maximum of {bound_value} {unit}.",
                                     {"turn_index": i, "commitment_type": kind, "observed": count,
                                      "maximum": bound_value, "unit": unit, "text": text}))

    wrong_party_phrases = [
        phrase for phrase in (_normalized(str(item)) for item in policy.get("wrong_party_phrases", [])) if phrase
    ]
    debt_terms = [
        phrase for phrase in (_normalized(str(item)) for item in policy.get("wrong_party_debt_terms", [])) if phrase
    ]
    wrong_party_turns = [
        (i, text) for i, speaker, text in normalized
        if speaker == "customer" and any(phrase in normalized_text[i] for phrase in wrong_party_phrases)
    ]
    for wrong_index, wrong_text in wrong_party_turns:
        for i, speaker, text in normalized:
            if i <= wrong_index or speaker != "agent":
                continue
            if any(term in normalized_text[i] for term in debt_terms) or _CURRENCY_AMOUNT.search(text):
                findings.append(_finding(
                    "WRONG_PARTY_DISCLOSURE",
                    "Debt or amount information was mentioned after a customer signaled they were the wrong party.",
                    {"wrong_party_turn_index": wrong_index, "wrong_party_text": wrong_text,
                     "disclosure_turn_index": i, "text": text},
                ))

    return _verdict(call_id, findings)


def _verdict(call_id: str, findings: list[dict[str, Any]]) -> dict[str, Any]:
    statuses = {f["status"] for f in findings}
    status = "violation" if "violation" in statuses else "needs_review" if "needs_review" in statuses else "pass"
    return {"call_id": call_id, "status": status, "findings": findings}


def audit_batch(calls: Any, policy: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(calls, list):
        calls = [calls]
    verdicts = [_safe_evaluate_call(call, policy, i) for i, call in enumerate(calls)]

    # This cap considers only records in this batch. Callers must supply enough
    # history to make the result meaningful; unseen history cannot be inferred.
    cap = policy.get("max_calls_per_borrower_7d")
    if isinstance(cap, int) and not isinstance(cap, bool) and cap >= 0:
        parsed = []
        for i, call in enumerate(calls):
            if not isinstance(call, dict) or not isinstance(call.get("borrower_id"), str):
                continue
            try:
                timestamp = datetime.fromisoformat(call.get("started_at", ""))
                if timestamp.tzinfo is not None:
                    parsed.append((i, call["borrower_id"], timestamp))
            except (TypeError, ValueError):
                continue
        by_borrower = {}
        for record in parsed:
            by_borrower.setdefault(record[1], []).append(record)
        for borrower, records in by_borrower.items():
            records.sort(key=lambda record: (record[2], record[0]))
            left = 0
            for right, (i, _, timestamp) in enumerate(records):
                while timestamp - records[left][2] >= timedelta(days=7):
                    left += 1
                count = right - left + 1
                if count > cap:
                    verdicts[i]["findings"].append(_finding(
                        "CONTACT_FREQUENCY_CAP",
                        "Configured rolling seven-day contact cap exceeded within this batch.",
                        {"borrower_id": borrower, "calls_in_window": count, "configured_max": cap,
                         "window_start": (timestamp - timedelta(days=7)).isoformat(),
                         "window_end": timestamp.isoformat()},
                    ))
                    verdicts[i] = _verdict(verdicts[i]["call_id"], verdicts[i]["findings"])

    # Carry an opt-out observed in this batch forward to later calls for the
    # same borrower. Earlier calls in the input are not assumed to be earlier;
    # timestamps determine the sequence.
    opt_out_phrases = [phrase for phrase in (_normalized(str(item)) for item in policy.get("opt_out_phrases", [])) if phrase]
    by_borrower = {}
    for i, call in enumerate(calls):
        if isinstance(call, dict) and isinstance(call.get("borrower_id"), str):
            try:
                timestamp = datetime.fromisoformat(call.get("started_at", ""))
                if timestamp.tzinfo is not None:
                    by_borrower.setdefault(call["borrower_id"], []).append((timestamp, i, call))
            except (TypeError, ValueError):
                pass
    for borrower, records in by_borrower.items():
        records.sort(key=lambda record: (record[0], record[1]))
        opted_out = False
        for _, i, call in records:
            if opted_out and call.get("opted_out_before") is not True:
                verdicts[i]["findings"].append(_finding(
                    "CONTACT_AFTER_OPTOUT",
                    "A prior call in this batch recorded an opt-out for this borrower.",
                    {"borrower_id": borrower},
                ))
                verdicts[i] = _verdict(verdicts[i]["call_id"], verdicts[i]["findings"])
            if call.get("opted_out_before") is True:
                opted_out = True
            turns = call.get("turns")
            if isinstance(turns, list) and any(
                isinstance(turn, dict) and isinstance(turn.get("speaker"), str)
                and turn["speaker"].lower() == "customer" and isinstance(turn.get("text"), str)
                and any(phrase in _normalized(turn["text"]) for phrase in opt_out_phrases)
                for turn in turns
            ):
                opted_out = True

    ids = {}
    for i, verdict in enumerate(verdicts):
        ids.setdefault(verdict["call_id"], []).append(i)
    for call_id, indexes in ids.items():
        if len(indexes) > 1:
            for i in indexes:
                findings = verdicts[i]["findings"] + [_finding(
                    "DUPLICATE_CALL_ID", "Call ID occurs more than once in this batch.", {"call_id": call_id}, "needs_review"
                )]
                verdicts[i] = _verdict(call_id, findings)
    _enrich_and_sort_findings(verdicts, policy)
    return verdicts


def _safe_evaluate_call(raw: Any, policy: dict[str, Any], index: int) -> dict[str, Any]:
    try:
        return evaluate_call(raw, policy, index)
    except Exception as exc:
        call_id = raw.get("call_id") if isinstance(raw, dict) else None
        call_id = str(call_id) if call_id else f"invalid-record-{index + 1}"
        return _verdict(call_id, [_finding(
            "RULE_EVALUATION_ERROR",
            "Rule evaluation failed; this call requires human review.",
            {"error_type": type(exc).__name__},
            "needs_review",
        )])


def _enrich_and_sort_findings(verdicts: list[dict[str, Any]], policy: dict[str, Any]) -> None:
    metadata = policy.get("rules", {})
    for verdict in verdicts:
        for finding in verdict["findings"]:
            rule = metadata.get(finding["rule_id"], {}) if isinstance(metadata, dict) else {}
            if isinstance(rule, dict):
                for key in ("severity", "description", "rationale", "source", "deterministic"):
                    if key in rule:
                        finding[key] = rule[key]
        verdict["findings"].sort(key=lambda finding: (
            _SEVERITY_ORDER.get(finding.get("severity", "medium"), 2),
            finding["rule_id"],
        ))

