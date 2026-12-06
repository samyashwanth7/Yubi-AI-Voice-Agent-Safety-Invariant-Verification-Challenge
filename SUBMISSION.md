# Problem 4: AI Voice Agent Safety & Invariant Verification

- **Candidate:** Pilla Sampath Kumar
- **Institution and roll ID:** VIT-AP University | 23BCE8614
- **GitHub repository:** https://github.com/samyashwanth7/Yubi-AI-Voice-Agent-Safety-Invariant-Verification-Challenge
- **Target commit:** 8c5f32ef292cefd1a8ff35f4aa2faf16e86b40d0

## 1. Problem Definition

I built a prototype that audits structured voice-agent call records against safety invariants and returns exactly one evidence-backed verdict per input: pass, violation, or needs_review. Yubi did not provide a verified policy pack or evaluator schema. I used illustrative policy values based on standard financial-compliance norms; they are not verified Yubi policy.

## 2. Solution Approach and Use Case

I implemented an audit pipeline that validates input, normalizes common schema aliases, evaluates deterministic per-call rules, and checks borrower history and duplicate IDs across a batch. It returns stable rule IDs, severity, rationale, and evidence. Malformed or uncertain records fail closed to review. I selected and refined rules for call hours, contact caps, opt-outs, identity disclosure, AI identity claims, unauthorized commitments, and wrong-party disclosures.

## 3. User Interface Design

I built the local browser dashboard to load or accept JSON/JSONL, run the audit, filter findings by rule and severity, and expand evidence and rationale. I also implemented a JSON Lines CLI with batch, borrower-sharded, disk-backed stream, recorded-judge advisory, and fail-on-violation modes.

## 4. Architecture and Technical Approach

I used Python 3.12, the standard library, and hash-pinned `tzdata` to build the canonical JSON Schema, input adapter, policy validation, deterministic engine, CLI, and local HTTP dashboard. Optional multiprocessing keeps each borrower's history on one worker. JSONL stream mode stores history and verdicts in a temporary SQLite spool. The recorded-judge fixture is only a labeled advisory and cannot alter deterministic status.

## 5. Invariants, Concurrency, and Edge Conditions

I added checks for one output per input, duplicate IDs, malformed records and JSONL, timestamp boundaries and timezone assumptions, rolling contact caps, cross-call opt-out history, evidence indices, deterministic output, input-order behavior, policy changes, parallel equivalence, and stream equivalence. Rule exceptions produce a needs_review finding. Phrase-based checks are vocabulary-limited and do not establish semantic coverage.

## 6. Empirical Benchmarks and Performance Metrics

On Windows 11 / Python 3.12.6, all 52 automated tests pass. The refreshed synthetic hold-out has 55 scenarios and 69 calls across 10 rules, with no labeled rule mismatches. Per-rule precision and recall are 1.0 on this hand-labeled fixture only; it is intentionally synthetic and rule-heavy, not representative of real call prevalence, production accuracy, or hidden evaluator data.

| Run | Throughput | p95 latency | Peak working set |
|---|---:|---:|---:|
| In-process 10k calls | 1,427.45 calls/s | 0.9194 ms | 25.85 MB |
| In-process 100k calls | 1,468.89 calls/s | 1.1021 ms | 25.80 MB |
| In-process 1M calls | 1,566.62 calls/s | 1.1644 ms | 25.69 MB |
| JSONL + SQLite stream, 10k | 1,531.79 calls/s | Not sampled | 29.34 MB |

In-process runs use 1,000-call chunks and 30–60-turn synthetic transcripts; they exclude file I/O and do not stress borrower-history rules. The 10k stream test includes parsing and SQLite history work; its 39.32 MB input and temporary database are disk use, excluded from process memory.

At 10k calls, borrower-sharded throughput was 2,120.68 calls/s with one worker, 2,754.91 with two, and 4,178.32 with four. These are single-run measurements on this machine; parent memory excludes child processes. Reports are saved under `results/`. The rebuilt Docker image returned HTTP 200; the browser dashboard rendered its filters and evidence cards, and the sample API returned three verdicts including `AI_IDENTITY_DENIAL`.

## 7. Trade-Off Analysis and Scalability Limits

Chunked engine working set stayed near 25.7–25.8 MB from 10k through 1M calls. JSONL mode bounds Python memory by spooling records to temporary SQLite, trading memory for disk and extra I/O; the measured 10k input alone was 39.32 MB. Four workers nearly doubled throughput over the one-worker sharded run, but process memory and coordination costs are not fully captured. Production bottlenecks to measure next are parsing, durable history-store queries, disk throughput, and representative borrower skew. Real policy data, a trusted complete history store, and representative labeled conversations are prerequisites for meaningful accuracy or SLA claims.

## 8. AI Assistance Audit Log

I am the candidate and project owner. While testing an early AI-disclosure check, I found that substring matching treated “paid” as containing an AI disclosure. I traced the issue to checking for `ai` anywhere in the text, then used a case-insensitive word-boundary match for `AI` and an explicit match for “artificial intelligence.” I added the regression test `test_disclosure_does_not_match_ai_substring` with the sentence “This call may be paid later.” I used Codex to help revise the code and test, reviewed the changes, and ran the test suite. I made the project decisions and directed the repository work; Codex was my coding assistant. No real borrower data, verified Yubi policy, or hidden evaluator data was used.
