# Yubi Voice Safety Auditor (Problem 4 prototype)

A replayable monitor for simulated voice-agent calls. It does not place calls or claim to encode Yubi's internal policies. The included policy candidates come from the candidate-shared Sonnet reference and the event format is a prototype assumption; neither has been verified by Yubi or the coordinator.

## Run

With Python 3.11 or newer, install the hash-pinned timezone database fallback:

```sh
python -m pip install --require-hashes -r requirements.txt
python -m src.audit --input data/sample_calls.json --policy config/policy.json
```

The command prints one JSON verdict per input call. The Docker build and sample run have been exercised locally; the cached build-and-run cycle took about three seconds. A first-time image pull can take longer depending on network speed. To run in Docker:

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
- This version handles a batch, not streaming ingestion, persistence, authentication, or a production LLM judge.
- Contact frequency is only as complete as the call history supplied in that batch; production use needs a trusted history store and idempotent ingestion.
- Offset-free timestamps are assumed to use the configured IANA timezone (`Asia/Kolkata` in the sample policy) and receive an explicit note. Offset-aware timestamps are converted to that zone for policy checks. The pinned `tzdata` package supplies timezone rules consistently when the host has no IANA database.

## Development

GitHub Actions runs the invariant suite, sample CLI, and synthetic evaluation on pushes and pull requests.

Run the included invariant suite with `python -m unittest discover -s tests -v`.

Measure synthetic rule-engine throughput with `python tools/benchmark.py --calls 100000`. The report includes the runtime environment and explicitly excludes file I/O and any probabilistic model. Compute per-rule precision and recall against the labeled synthetic cases with `python tools/evaluate.py`. The small hand-labeled fixture demonstrates evaluation mechanics; it is not evidence of production accuracy. Its latest output is saved in `results/evaluation-baseline.json`. The latest saved local result is in `results/benchmark-baseline.json`; rerun before quoting it for another environment.

