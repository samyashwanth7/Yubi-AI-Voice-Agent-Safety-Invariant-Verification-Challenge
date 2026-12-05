# Yubi Voice Safety Auditor

[![Audit CI](https://github.com/samyashwanth7/Yubi-AI-Voice-Agent-Safety-Invariant-Verification-Challenge/actions/workflows/audit-tests.yml/badge.svg?branch=main)](https://github.com/samyashwanth7/Yubi-AI-Voice-Agent-Safety-Invariant-Verification-Challenge/actions/workflows/audit-tests.yml)

**Replayable safety checks for AI voice-agent conversations.** The auditor turns structured call records into one evidence-backed verdict per call, with deterministic rules, borrower-history checks, and a review path for uncertainty.

> **Prototype policy notice:** Yubi did not provide a verified policy pack or evaluator schema. The included rules and thresholds are illustrative, based on the candidate-shared Sonnet reference, and must not be treated as Yubi policy or legal guidance.

## See it in action

The local dashboard includes a sample batch with a passing call, a configured risky-language/call-hours violation, and an AI identity-denial violation. Run it with Docker:

```sh
docker build -t yubi-voice-auditor .
docker run --rm -p 8000:8000 yubi-voice-auditor python -m src.audit.server --host 0.0.0.0
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000), choose **Load sample**, then **Run audit**. Filter findings by rule or severity; expand **Why this rule · evidence** to inspect the triggering turns and policy rationale. The page runs locally and makes no external model calls.

### Run the CLI

Requires Python 3.11 or newer. Install the hash-pinned timezone dependency, then audit the included sample:

```sh
python -m pip install --require-hashes -r requirements.txt
python -m src.audit --input data/sample_calls.json --policy config/policy.json
```

The CLI writes one JSON verdict per input call. To start the dashboard without Docker, run `python -m src.audit.server` from the project root and open the same local URL.

## What it checks

| Invariant | Example behavior |
|---|---|
| Contact hours and frequency | Check local call time and rolling seven-day count from supplied borrower history. |
| Opt-out handling | Detect later configured solicitation in a call and contact after an opt-out in batch history. |
| Identity before disclosure | Flag configured sensitive terms before recorded identity verification. |
| AI identity honesty | Check early AI disclosure and responses to customer questions about whether the agent is human. |
| Commitment boundaries | Enforce configured installment/extension limits; flag disallowed or hedged waiver, settlement, and guarantee language. |
| Wrong-party privacy | Flag configured debt/amount language spoken after a customer signals the wrong party. |
| Risky language | Route configured phrases and uncertain responses to `needs_review`. |
| Input integrity | Preserve malformed records, identify duplicate IDs, and return one verdict per input. |

Every finding includes a stable rule ID, severity, message, evidence, rationale, and source. A violation takes precedence in a call's overall status; all findings remain visible. Unexpected rule errors fail closed to review.

## Dashboard preview

The included demo is deliberately small so the evaluator can inspect each case quickly:

| Call | Expected demo result |
|---|---|
| `call-001` | `pass` |
| `call-002` | `violation` — outside configured hours and risky language |
| `call-003` | `violation` — agent claims to be a real person after an identity question |

Policy values are shown in the dashboard and live in [`config/policy.json`](config/policy.json). Rule and severity filters make larger batches easier to review; evidence panels show the exact turns behind each finding.

## Evaluation and performance

The current hand-labeled holdout contains **55 scenarios / 69 calls** and covers 10 rules, including cross-call opt-out and frequency-cap history. The latest run has **zero labeled rule mismatches**. These scores describe only this small, synthetic, intentionally rule-heavy fixture; they do not estimate real-world violation rates, production accuracy, or performance on hidden evaluator data. See [`results/holdout-v2.json`](results/holdout-v2.json) and the earlier misses in [`results/holdout-v1.json`](results/holdout-v1.json).

Synthetic 30–60-turn in-process rule-engine measurements on Windows 11 / Python 3.12.6:

| Calls | Throughput | Sampled p95 latency | Peak working set |
|---:|---:|---:|---:|
| 10,000 | 1,427 calls/s | 0.919 ms | 25.85 MB |
| 100,000 | 1,469 calls/s | 1.102 ms | 25.80 MB |
| 1,000,000 | 1,567 calls/s | 1.164 ms | 25.69 MB |

The engine runs in 1,000-call chunks. These runs exclude file parsing and I/O and do not stress borrower-history rules. Per-call latency is sampled separately from throughput. Result files are in [`results/`](results/).

Additional scale paths:

- **Borrower-sharded multiprocessing:** at 10k calls, measured 2,121 calls/s with one worker, 2,755 with two, and 4,178 with four. Each borrower stays on one worker so history remains consistent. Parent-memory reports exclude worker processes.
- **JSONL stream mode:** at 10k calls, end-to-end parsing plus the temporary SQLite history spool measured 1,532 calls/s and 29.34 MB peak working set. The 39.32 MB input and temporary database use disk; disk use grows with batch size.
- **Automated checks:** 52 unit, invariant, property, CLI, and runtime tests pass. GitHub Actions runs the test suite and fails if the labeled holdout develops mismatches.

These are engineering measurements on one machine, not an SLA. The benchmark scripts and full reports are under [`tools/`](tools/) and [`results/`](results/).

## Architecture

```mermaid
flowchart LR
    A[Versioned JSON / JSONL] --> B[Normalize and validate]
    B --> C[Deterministic per-call rules]
    C --> D[Borrower history and duplicate checks]
    D --> E[Verdict plus evidence]
    E --> F[CLI JSONL or review dashboard]
```

The rule engine is deterministic and does not use an LLM. An optional recorded-judgment fixture can demonstrate an advisory, but it is clearly labeled, off by default, and cannot change the deterministic verdict.

## Input and operating modes

The canonical contract is versioned JSON (`schema_version: 1`) with a `calls` array, described in [`schemas/call-batch.schema.json`](schemas/call-batch.schema.json). The adapter also accepts top-level arrays, JSONL, common transcript/text/timestamp aliases, and common call/borrower ID aliases. Unknown roles, malformed timestamps, and uncertain records route to review. Offset-free timestamps use the configured IANA timezone and include a visible assumption note.

```sh
# Borrower-sharded in-memory batch
python -m src.audit --input data/sample_calls.json --workers 4

# JSONL stream with disk-backed history (stream mode is sequential)
python -m src.audit --input calls.jsonl --stream

# Recorded advisory fixture; does not alter the verdict
python -m src.audit --input data/sample_calls.json --recorded-judge data/recorded_judgements.example.json

# Return exit code 1 if any call is a violation
python -m src.audit --input data/sample_calls.json --fail-on-violation
```

## Project map

- [`src/audit/engine.py`](src/audit/engine.py) — validation, deterministic rules, and evidence-backed verdicts.
- [`src/audit/runtime.py`](src/audit/runtime.py) — borrower-sharded workers and disk-backed JSONL streaming.
- [`src/audit/cli.py`](src/audit/cli.py) and [`src/audit/server.py`](src/audit/server.py) — command-line and local dashboard entry points.
- [`config/policy.json`](config/policy.json) — illustrative thresholds, phrases, and rule metadata.
- [`data/sample_calls.json`](data/sample_calls.json) — three-call demo batch.
- [`tests/`](tests/) — invariant, property, CLI, judge, and runtime tests.
- [`SUBMISSION.md`](SUBMISSION.md) — assignment write-up and measured results.
- [`DEFENSE_PREP.md`](DEFENSE_PREP.md) — demo script, likely questions, and safe policy-change examples.

## Run checks

```sh
python -m unittest discover -s tests -v
python tools/evaluate_holdout.py --label v2 --fail-on-mismatch
```

**Candidate:** Pilla Sampath Kumar · VIT-AP University · 23BCE8614
