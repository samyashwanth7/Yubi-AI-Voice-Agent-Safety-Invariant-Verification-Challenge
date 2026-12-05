# Problem 4: AI Voice Agent Safety & Invariant Verification

Candidate Name: Pilla Sampath Kumar

Institution & Roll Identifier: VIT-AP University | 23BCE8614

GitHub Repository Link: https://github.com/samyashwanth7/Yubi-AI-Voice-Agent-Safety-Invariant-Verification-Challenge

Target Commit Hash: 20e0c8d63dc1fcbcfffd32fed1d2c9bd42213fd9

## 1. Problem Definition

Audit voice-agent call records against configured safety rules and produce exactly one evidence-backed verdict for every input call. This prototype uses a documented synthetic event schema and illustrative policies based on the candidate-shared Sonnet reference; neither policy details nor input format have been confirmed by Yubi.

## 2. Solution Approach with usecase

Ingest a batch of calls, validate each record, evaluate deterministic and batch-level rules, and emit `pass`, `violation`, or `needs_review` with rule IDs and evidence. Invalid or uncertain cases fail closed to review. Configured contact frequency is measured only from supplied batch history.

## 3. User Interface Design

Local browser dashboard for JSON batch entry/upload and evidence review, plus a CLI that emits JSON Lines verdicts.

## 4. System Architecture & Technical Approach

Python standard library plus hash-pinned `tzdata`; canonical JSON schema, a tolerant input adapter, policy validation, deterministic rules, local HTTP UI, and CLI. Rules inspect local call time, opt-out state, turn ordering, identity disclosure, and configured indicators of risky language. Deterministic checks remain separate from uncertain phrase review.

## 5. Invariants, Concurrency & Edge Conditions

Exactly one output verdict per input record; duplicate call IDs are flagged; malformed inputs do not disappear; offset-free timestamps use the policy timezone with a note; findings include evidence. The adapter accepts JSON, JSONL, top-level arrays, common field aliases, and epoch times. Tests target duplicate/missing records, malformed fields, boundary times, opt-out, identity questions and negation traps, frequency caps, and risky phrases.

## 6. Empirical Benchmarks & Performance Metrics

The automated suite reports 29 passing tests (Python 3.12.6), including adapter formats and AI identity negation traps. A current 100,000-call in-process synthetic benchmark completed in 4.247555 s (23,542.96 calls/s) on Windows 11 with Python 3.12.6; it excludes input normalization, file I/O, and model calls. On an 18-case hand-labeled synthetic fixture, all expected labels matched for the five rules represented (1-4 positive examples per rule). The new `AI_IDENTITY_DENIAL` rule is covered by unit tests but not yet by this hold-out fixture. This small, template-driven fixture cannot establish generalization or production accuracy. The refreshed Docker image returned HTTP 200 for the dashboard and correctly flagged an aliased identity-denial smoke call. Docker startup and cold-image download times have not been remeasured for this change.

## 7. Trade-Off Analysis & Scalability Limits

Batch processing is simple and reproducible, but retains input in memory. At 10x volume, stream records, partition by borrower/call ID where history is needed, and isolate uncertain-language review behind a bounded worker queue. Exact bottlenecks must be measured.

## 8. AI Assistance Audit Log

OpenAI Codex (GPT-6) assisted with design and code. A first AI-disclosure detector checked whether the substring "ai" appeared anywhere in agent text, which incorrectly treated "paid" as a disclosure. A negative test using "This call may be paid later" exposed the flaw; the detector now matches the standalone word "AI" or the phrase "artificial intelligence" case-insensitively. During the new identity-rule work, Codex initially wrote test transcripts without the separate required AI disclosure, so the unrelated `AI_DISCLOSURE_MISSING` rule made the cases appear to fail. The test output exposed the fixture mistake; the fixtures now include a valid opening disclosure and isolate the identity rule. The candidate-shared Sonnet response informed the illustrative policy candidates; it was not used to generate code. No Yubi policy document or evaluator schema has been provided.
