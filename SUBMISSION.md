# Problem 4: AI Voice Agent Safety & Invariant Verification

Candidate Name: Pilla Sampath Kumar
Institution & Roll Identifier: VIT-AP University | 23BCE8614
GitHub Repository: https://github.com/samyashwanth7/Yubi-AI-Voice-Agent-Safety-Invariant-Verification-Challenge
Target Commit Hash: 122aca5e37bbb1014f709f6bf92bebe12e818ab4

## 1. Problem Definition

Audit structured voice-agent call records against safety invariants and emit exactly one evidence-backed verdict per input: pass, violation, or needs_review.
eeds_review`. Yubi did not provide a verified policy pack or evaluator schema. The included policy values and event format are explicitly illustrative prototype assumptions inspired by the candidate-shared Sonnet reference.

## 2. Solution Approach and Use Case

Validate input, normalize common schema aliases, evaluate deterministic per-call rules, then evaluate borrower history and duplicate IDs across a batch. Return stable rule IDs, severity, rationale, and evidence. Malformed or uncertain records fail closed to review. Example rules cover call hours, contact caps, opt-outs, identity disclosure, AI identity claims, unauthorized commitments, and wrong-party disclosures.

## 3. User Interface Design

The local browser dashboard loads or accepts JSON/JSONL, runs the audit, filters findings by rule and severity, and expands evidence and rule rationale. A JSON Lines CLI supports batch, borrower-sharded, disk-backed stream, recorded-judge advisory, and fail-on-violation modes.

## 4. Architecture and Technical Approach

Python 3.12 standard library plus hash-pinned `tzdata`; canonical JSON Schema, tolerant input adapter, validated policy configuration, deterministic engine, CLI, and local HTTP dashboard. Optional multiprocessing keeps each borrower's history on one worker. JSONL stream mode stores history and verdicts in a temporary SQLite spool. A recorded judge fixture is a labeled advisory only and cannot alter deterministic status.

## 5. Invariants, Concurrency, and Edge Conditions

The suite checks one output per input, duplicate IDs, malformed records and JSONL, timestamp boundaries and timezone assumptions, rolling contact caps, cross-call opt-out history, evidence indices, deterministic output, input-order behavior, policy changes, parallel equivalence, and stream equivalence. Rule exceptions produce a needs_review finding.
eeds_review`. All phrase-based checks are vocabulary-limited and do not establish semantic coverage.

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

OpenAI Codex assisted with design, implementation, test fixtures, and documentation. A first AI-disclosure check matched the substring `ai` inside unrelated words such as “paid”; a negative test exposed it, and the detector now uses standalone `AI` or “artificial intelligence”. Early identity-rule fixtures omitted a required opening disclosure, so an unrelated rule obscured the test; the fixtures were corrected to isolate the target behavior. No real borrower data, verified Yubi policy, or hidden evaluator data was used.
