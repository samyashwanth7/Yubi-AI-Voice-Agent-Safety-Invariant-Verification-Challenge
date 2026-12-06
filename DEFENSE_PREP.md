# Demo and defense prep

## 3-minute walkthrough

1. Start with the scope: this is a deterministic monitor for structured call records. The policy and event schema are illustrative because Yubi supplied no policy pack or evaluator schema.
2. Open the local dashboard and load `data/sample_calls.json`. Explain the three outcomes: `pass`, `violation`, and `needs_review`. Filter by severity/rule and expand one finding to show its evidence and rationale.
3. Show a high-severity example such as a wrong-party disclosure or contact after opt-out. Point out that the finding identifies the relevant turn indices and phrases. Then show a `needs_review` example and explain that uncertain cases fail closed.
4. Show `config/policy.json`: hours, contact cap, allowed commitments, and rule metadata are external configuration. Run the CLI with `--workers 4`, then with `--stream` on JSONL to explain the scale paths.
5. Close with the validation limits: synthetic hold-out and benchmarks are reproducible engineering checks, not evidence of Yubi-policy accuracy.

## Safe live changes

Use a copy of `config/policy.json` for demonstrations and pass it with `--policy`; keep the checked-in example unchanged.

- Change `allowed_start`/`allowed_end` to `09:00`/`18:00`, then replay a call at 18:30 to show that a boundary policy is configuration, not code.
- Add a phrase such as `legal action` to `review_phrases` and replay a transcript containing it. Explain that phrase rules are literal and can miss paraphrases.
- Change `max_calls_per_borrower_7d` to `3` and replay four calls for one borrower inside seven days. Show the evidence count and configured threshold.
- Add an input alias only after inspecting the adapter contract in README. Unknown or malformed speaker data should produce `needs_review`, never silently pass.

Example commands:

```sh
python -m src.audit --input data/sample_calls.json --policy /path/to/demo-policy.json
python -m src.audit --input data/sample_calls.json --workers 4
python -m src.audit --input calls.jsonl --stream
python tools/evaluate_holdout.py --label v2
```

## Likely questions

**Who built this project?** I did, as the candidate. I made the design choices, reviewed behavior and test results, and refined the repository. I used Codex as a coding assistant for implementation and debugging.

**Where did the rules come from?** The assignment asks for a safety invariant auditor, but no verified Yubi policy pack was supplied. The checked-in values are labeled illustrative, with the candidate-shared Sonnet reference as inspiration. Production rules need written policy-owner approval.

**Why not let an LLM make the final decision?** Hard constraints need repeatable outcomes and evidence. A recorded judge fixture is an optional advisory demonstration only; it cannot override deterministic statuses. A production model would need a separate validation, calibration, and human-review plan.

**What does “100% precision and recall” mean here?** Only that the current rules matched the hand-labeled 69-call synthetic fixture. The fixture is small and rule-heavy, so these scores say nothing about real conversations or hidden evaluator data.

**How do you handle uncertainty?** Malformed input, evasive identity answers, and configured hedges route to `needs_review`; an exception during rule evaluation also produces a review finding. The system preserves one verdict per input record.

**How does the rolling cap work?** Calls are grouped by borrower, sorted by timestamp, and counted in a rolling seven-day window using the supplied batch history. Missing history cannot be inferred. Production needs a trusted history store, idempotent ingestion, and concurrency control.

**What is the current bottleneck?** The measured in-process engine stays near 25.8 MB peak working set at 10k and 100k when processed in 1k-call chunks. This excludes file parsing, large borrower-history indexes, SQLite stream disk growth, and child-worker memory. JSON parsing/history persistence and coordination should be measured next with representative production-shaped data.

## Numbers to quote carefully

Use the checked-in result JSON files for exact values after the final run:

- `results/holdout-v2.json`: 55 labeled scenarios, 69 evaluated calls, no rule-label mismatches; synthetic only.
- `results/benchmark-10000.json`, `results/benchmark-100000.json`, and `results/benchmark-1000000.json`: chunked rule-engine throughput, sampled latency, and parent process peak working set.
- `results/benchmark-stream-10000.json`: JSONL parse plus disk-backed SQLite stream throughput and process peak working set; temporary disk use is reported separately.
- `results/benchmark-parallel-1.json`, `results/benchmark-parallel-2.json`, and `results/benchmark-parallel-4.json`: throughput comparison. The memory number is parent-only and excludes worker processes.

Do not describe synthetic metrics as a production SLA, legal conclusion, or accuracy guarantee.
