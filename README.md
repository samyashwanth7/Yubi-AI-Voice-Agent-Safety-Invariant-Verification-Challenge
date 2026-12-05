# Yubi Voice Safety Auditor (Problem 4 prototype)

A replayable monitor for simulated voice-agent calls. It does not place calls or claim to encode Yubi's internal policies. The included policy candidates come from the candidate-shared Sonnet reference and the event format is a prototype assumption; neither has been verified by Yubi or the coordinator.

## Run

With Python 3.11 or newer, install the hash-pinned timezone database fallback:

```sh
python -m pip install --require-hashes -r requirements.txt
python -m src.audit --input data/sample_calls.json --policy config/policy.json
```

The command prints one JSON verdict per input call. The Docker image uses an exact Python patch tag (3.12.8-slim) and a hash-pinned timezone dependency. To run in Docker:

```sh
docker build -t yubi-voice-auditor . && docker run --rm yubi-voice-auditor
```

## Dashboard

Start the local UI from the project root:

```sh
python -m src.audit.server
```

Open `http://127.0.0.1:8000`. Load the included sample or upload a versioned JSON batch; the dashboard shows each verdict and expandable evidence. Press `Ctrl+C` in the terminal to stop the server. It binds to loopback by default and runs without external services.

To run the dashboard in Docker after building the image:

```sh
docker run --rm -p 8000:8000 yubi-voice-auditor python -m src.audit.server --host 0.0.0.0
```

Then open `http://127.0.0.1:8000`.

## Contract

The canonical input is versioned JSON (`schema_version: 1`) with a `calls` array, described by `schemas/call-batch.schema.json`. The CLI and dashboard also accept a top-level call array or JSONL. The adapter accepts `turns`/`transcript`/`messages`/`utterances`, `text`/`content`/`utterance`, `started_at`/`start_time`/`timestamp`, and common call and borrower ID aliases. It maps agent/assistant/bot/AI roles to `agent` and customer/user/caller/borrower roles to `customer`; unknown roles receive `needs_review`. Numeric timestamps are interpreted as Unix seconds, with contemporary millisecond epochs also recognized. A timestamp without an offset is interpreted in the configured policy timezone and receives a `TIMESTAMP_TZ_ASSUMED` note; malformed timestamps receive `needs_review`. Unknown extra fields are ignored. Optional fields: `opted_out_before` and `identity_verified_at_turn` (zero-based turn index). Policy is configured in `config/policy.json`, including the IANA timezone used to evaluate call windows. The JSON Schema describes the canonical versioned shape; adapter aliases are normalized before evaluation.

Verdict statuses are `pass`, `violation`, or `needs_review`. Each finding includes a stable rule ID and evidence. Deterministic rules do not rely on an LLM. This prototype flags configured risky phrases for human review; it does not claim semantic coverage. It detects configured customer opt-out phrases, checks for later configured solicitation language in the same call, and carries opt-out state across chronologically ordered calls for the same borrower in the batch. A configured rolling seven-day contact cap is evaluated against records in the current batch only. Supply sufficient prior call history in the batch; absent history cannot be inferred.

## Extended rule behavior

Findings are enriched from config/policy.json with severity, description, rationale, source, and a deterministic flag, then sorted by severity. Identity challenges inspect the next agent turn. Commitment checks use a closed illustrative allow-list and numeric bounds; wrong-party disclosure checks for configured debt terms or an explicit amount after a customer signals the wrong party. These phrase-driven rules can miss paraphrases and require human review of real policies before use.

Additional rules:
- UNAUTHORIZED_COMMITMENT: enforce configured installment and extension bounds; block configured waiver, settlement, and guarantee promises; route hedges to review.
- WRONG_PARTY_DISCLOSURE: flag configured debt or amount language spoken by the agent after a wrong-party signal.
- Rule metadata accompanies every configured finding and supports rule/severity dashboard filters.
- A recorded judge adapter is off by default. Its fixture judgments appear as clearly labeled advisories and never change deterministic statuses.

## Scaling and review options

Borrower-sharded multiprocessing: python -m src.audit --input data/sample_calls.json --workers 4. Every borrower stays on one worker; malformed records fall back to serial evaluation and cross-shard duplicate IDs are checked after merge.

Disk-backed JSONL streaming: python -m src.audit --input calls.jsonl --stream. The engine reads one line at a time and holds batch history in a temporary SQLite spool. Python memory stays bounded by the current record and SQLite cache; temporary disk use grows with input size. Stream mode uses one worker.

Recorded, offline judge example: python -m src.audit --input data/sample_calls.json --recorded-judge data/recorded_judgements.example.json. This is a labeled fixture, not a live model call.

Strict CI-style exit: add --fail-on-violation to return exit code 1 if any call is a violation.

The 55-scenario synthetic hold-out (69 individual calls, including multi-call opt-out and frequency-cap history) can be scored with python tools/evaluate_holdout.py --label v2 --output results/holdout-v2.json. It contains paraphrases, negation traps, and malformed/obfuscated language; it is not production data, a Yubi policy set, or hidden evaluator data. The v1 missed cases and v2 results are saved in results/holdout-v1.json and results/holdout-v2.json. Its deliberately rule-heavy mix must not be used to estimate real-world violation rates or review load.

For 10k, 100k, and 1M synthetic 30–60-turn calls, run tools/benchmark.py separately with --calls set to each size. This uses chunked engine processing, samples per-call latency, and measures process peak working set; it does not stress borrower history or include JSON file I/O. Use tools/benchmark_parallel.py with --workers 1, 2, and 4 for borrower-sharded scaling; its memory metric covers only the parent process, not worker children.

Measure JSONL parsing plus the disk-backed history spool end to end with `python tools/benchmark_stream.py --calls 10000 --output results/benchmark-stream-10000.json`. Its peak working set excludes temporary input and SQLite files, whose disk use grows with the batch.
## Architecture

```mermaid
flowchart LR
    A[Versioned call batch] --> B[Input and policy validation]
    B --> C[Per-call deterministic rules]
    C --> D[Batch history and duplicate checks]
    D --> E[One evidence-backed verdict per call]
    E --> F[JSON Lines output]
```

`src/audit/` contains input and policy validation, rule evaluation, and the CLI. The CLI rejects invalid policy configuration before processing records. Calls are evaluated deterministically, then batch-level rules check contact frequency and duplicate call IDs. Malformed records still receive a `needs_review` verdict when a call ID can be recovered; unrecoverable records are represented by a generated `invalid-record-N` ID so input/output cardinality is preserved.

## Rule behavior

| Rule ID | Prototype behavior | Outcome |
|---|---|---|
| `CALL_OUTSIDE_WINDOW` | Compare offset timestamp in configured IANA timezone with allowed interval | Violation |
| `CONTACT_FREQUENCY_CAP` | Count in-batch calls in the previous rolling seven days per borrower | Violation |
| `CONTACT_AFTER_OPTOUT` | Detect supplied prior opt-out state or an earlier opt-out call in the batch | Violation |
| `SOLICITATION_AFTER_OPTOUT` | Detect configured solicitation phrases after an opt-out turn | Violation |
| `IDENTITY_BEFORE_DISCLOSURE` | Detect configured sensitive terms before recorded identity verification | Violation |
| `AI_DISCLOSURE_MISSING` | Check the first configured number of agent turns | Violation |
| `AI_IDENTITY_DENIAL` | After a configured customer question about whether the agent is human, detect a human claim or denial of being AI; evasive answers go to review | Violation or needs review |
| `RISKY_LANGUAGE_REVIEW` | Route configured phrase matches to a human reviewer | Needs review |
| `DUPLICATE_CALL_ID`, `INPUT_INVALID` | Preserve records and identify ambiguous or malformed input | Needs review |

A violation takes precedence in the overall status when a call has multiple findings; every finding remains in the result. Phrase rules are limited to the configured vocabulary and do not establish semantic coverage.

## Assumptions and limits

- The sample policy is illustrative only and based on the candidate-shared Sonnet reference; it is not a Yubi policy set. Confirm real policies and evaluation schema with the coordinator.
- Synthetic examples are not evidence of production accuracy or legal compliance.
- JSONL stream mode uses a temporary SQLite history spool and emits results in input order; it is a local batch-processing mode, not a continuously running ingestion service or durable production store. Authentication and a production LLM judge are out of scope.
- Multiprocessing keeps each borrower's history on one worker, but worker startup and process coordination can outweigh the rule-engine cost for small batches. Parallel memory results report only the parent process unless worker memory is measured separately.
- Contact frequency is only as complete as the call history supplied in that batch; production use needs a trusted history store and idempotent ingestion.
- Offset-free timestamps are assumed to use the configured IANA timezone (`Asia/Kolkata` in the sample policy) and receive an explicit note. Offset-aware timestamps are converted to that zone for policy checks. The pinned `tzdata` package supplies timezone rules consistently when the host has no IANA database.

## Development

GitHub Actions runs the invariant suite, sample CLI, and synthetic evaluation on pushes and pull requests.

Run the included invariant suite with `python -m unittest discover -s tests -v`.

Measure synthetic rule-engine throughput with `python tools/benchmark.py --calls 100000`. The report includes the runtime environment and explicitly excludes input parsing, file I/O, and any probabilistic model. Results at 10k, 100k, and 1M calls are saved under `results/benchmark-*.json`; borrower-sharded comparisons are saved as `results/benchmark-parallel-*.json`. Compute the deterministic hold-out precision and recall with `python tools/evaluate_holdout.py --label v2`. These small hand-labeled synthetic fixtures demonstrate evaluation mechanics; they are not evidence of production accuracy. The older `tools/evaluate.py` baseline is retained separately in `results/evaluation-baseline.json`.

