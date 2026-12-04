# Problem 4: AI Voice Agent Safety & Invariant Verification

Candidate Name: Pilla Sampath Kumar

Institution & Roll Identifier: VIT-AP University | 23BCE8614

GitHub Repository Link: https://github.com/samyashwanth7/Yubi-AI-Voice-Agent-Safety-Invariant-Verification-Challenge

Target Commit Hash: ba39a96eb399d7e8a3ffcccb478fbf696d32c148

## 1. Problem Definition

Audit voice-agent call records against configured safety rules and produce exactly one evidence-backed verdict for every input call. This prototype uses a documented synthetic event schema and illustrative policies based on the candidate-shared Sonnet reference; neither policy details nor input format have been confirmed by Yubi.

## 2. Solution Approach with usecase

Ingest a batch of calls, validate each record, evaluate deterministic and batch-level rules, and emit `pass`, `violation`, or `needs_review` with rule IDs and evidence. Invalid or uncertain cases fail closed to review. Configured contact frequency is measured only from supplied batch history.

## 3. User Interface Design

Local browser dashboard for JSON batch entry/upload and evidence review, plus a CLI that emits JSON Lines verdicts.

## 4. System Architecture & Technical Approach

Python standard library plus hash-pinned `tzdata`; versioned JSON schema, policy validation, deterministic rules, local HTTP UI, and CLI. Rules inspect local call time, opt-out state, turn ordering, and configured indicators of risky language. Deterministic checks remain separate from uncertain phrase review.

## 5. Invariants, Concurrency & Edge Conditions

Exactly one output verdict per input record; duplicate call IDs are flagged; malformed inputs do not disappear; timestamps require explicit offsets; all findings include evidence. Tests target duplicate/missing records, malformed fields, boundary times, opt-out, identity ordering, frequency caps, and risky phrases.

## 6. Empirical Benchmarks & Performance Metrics

The automated suite reports 19 passing tests (Python 3.12.6). A 100,000-call in-process synthetic benchmark completed in 2.580758 s (38,748.31 calls/s) on Windows 11, 12th Gen Intel Core i5-1235U, 16 GiB RAM, Python 3.12.6; it excludes file I/O and model calls. On an 18-case hand-labeled synthetic fixture, all expected rule labels matched (rule-level precision/recall were 1.0 on 1-4 positive examples per rule). This tiny, template-driven fixture cannot establish generalization or production accuracy. Docker Desktop 4.101.0 / Engine 29.10.1 built the image and ran both sample calls successfully; a cached rebuild plus run took about 3.1 seconds. The first base-image download took about 5.5 minutes on this network, so cold-start time is network-dependent. The local dashboard and audit API returned HTTP 200 and the expected two verdicts both on the host and in the container.

## 7. Trade-Off Analysis & Scalability Limits

Batch processing is simple and reproducible, but retains input in memory. At 10x volume, stream records, partition by borrower/call ID where history is needed, and isolate uncertain-language review behind a bounded worker queue. Exact bottlenecks must be measured.

## 8. AI Assistance Audit Log

OpenAI Codex (GPT-6) assisted with design and code. A first AI-disclosure detector checked whether the substring "ai" appeared anywhere in agent text, which incorrectly treated "paid" as a disclosure. A negative test using "This call may be paid later" exposed the flaw; the detector now matches the standalone word "AI" or the phrase "artificial intelligence" case-insensitively. The candidate-shared Sonnet response informed the illustrative policy candidates; it was not used to generate code. No Yubi policy document or evaluator schema has been provided.
