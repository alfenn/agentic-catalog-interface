# F4 statistics inputs and outputs

This command reads only the explicitly supplied inputs. It does not open trial directories,
run the grader or assign labels. It mechanically evaluates the A1 selectivity rule
(`selectivity_rule.csv`) but writes no narrative conclusion.

```sh
uv run --locked python -m experiments.analysis.final_metrics \
  --tasks <sealed-evaluation-metadata.csv> --runs <matrix-attempts.jsonl> \
  --grades <offline-grades.jsonl> --out .artifacts/f4/metrics
```

## Inputs

- **Task CSV:** `task_id,project,mode,family,task_revision,input_hash,required,dev`. Use the
  complete frozen roster even for a partial run. Join the release seal's `public_bundle_sha256`
  (`input_hash`) to the independently audited family and frozen requirement count (`required`).
  All 104 rows must have `dev=false` and satisfy the exact project × mode × family matrix.
- **Runs JSONL** (repeatable `--runs`): original `run-record/1` payloads, including every
  failed infrastructure attempt with its `retry_of` linkage. Only the accepted attempt
  contributes to a replicate. Run IDs, project, task revision and input hash must match
  the planned slot. Supply only measured-matrix conditions; no acceptance, pilot or dev
  records. Deterministic repeats recorded as replicate ≥ 2 are audited and excluded.
- **Grade JSONL:** one row per accepted run with an available offline grader receipt:
  `{"run_id": "...", "labels_finalized": true, "grade": {...}}`. Use the actual
  `catalog_steward.grading.score_run` output as `grade`. Only set `labels_finalized=true`
  after the required blind adjudication is frozen (a finalized grade cannot contain pending
  extras or required description reviews). Interim receipts can be included with `false`;
  recall remains missing while relevant description reviews can still change detection.
  The command never treats the frozen Harbor reward or mere runtime completion as finalized v3 success.
- Optionally include `"trace": {"complete": true, "uncited_evidence_items": N,
  "uncited_evidence_bytes": B}` alongside `grade`. Populate this only from audited,
  comparable steward delivery/citation counts: deduplicate by evidence ID, subtract final
  citations, and count bytes for that same set. Missing or partial measurements stay null;
  the command does not infer them from aggregate fetch counts.

### Blind grading bridge

Use `catalog_steward.adjudication build` with one JSONL row per v3 `unmatched_queue`
item, of the form `{"queue_item": {...}, "run_id": "...", "condition": "...",
"replicate": 1, "finding_index": 0, "exhibits": [{"kind": "file", "source":
"models/example.sql", "content": "..."}]}`. Take `finding_index` from the V3 requirement's
`matched_finding` by `req_id`, or the pending extra's `finding` by `claim_id`. The frozen
queue itself does not include a finding index. Supply independently resolved evidence excerpts
and neutral repository-relative sources; queue citation records alone don't contain the
evidence. Do not supply raw traces, cache data, harness logs, or submission metadata as
exhibits. Check the scrubbed packet for free-text provenance cues before release. Reviewers
see only the blind packet, never the original JSONL or sealed reverse map.

After freezing the blind labels, `catalog_steward.adjudication import` produces
`grading_adjudications_by_run` in its sealed output. Extract that run's `claim_id → label`
object as a standalone JSON file and pass it to `catalog_steward.grading --adjudications`
with the original run bundle and private task key. Do not combine maps across runs:
the frozen scorer can assign the same ID to case-distinct replacements. The packet alone
is not enough to regrade. Check
`scores["final-score-v3"]["unmatched_queue"]` before declaring the grades finalized. The
top-level queue and Harbor reward remain frozen to the pre-review score.

## Denominators and files

- `slots.csv` preserves **every planned slot**, accepted run IDs, attempted run IDs and
  grade availability. `attrition.csv` separates runtime completion from scored success and
  failure, including timeout. It also separates pending labels, unavailable offline grades,
  infrastructure retries still open/exhausted, and slots with no record. A terminal scored
  failure contributes zero success even without a receipt; when it has no graded final
  findings, required recall is zero on faulty tasks. A missing attempt is not a scored zero.
  The reason for an unstarted slot (budget, pause, deadline) needs the launcher journal.
- `task_metrics.csv` averages observed replicates within each task. `arm_summary.csv` averages
  those task means equally, overall and by project, mode and family. All-three success is
  defined only for model tasks whose three replicates are all scored; the observed and
  eligible task counts show how incomplete that denominator is. Required recall is undefined
  on clean tasks (no required findings). Invalid/unattested safety is **missing**, not a
  safety pass or a counted attested failure. Raw failure and attested-run totals are in
  `attrition.csv`.
- `paired_estimates.csv` subtracts right from left on the intersection of tasks with observed
  per-arm metrics; replicate numbers do not have to coincide. `paired_tasks.csv` preserves
  every included task and the run IDs behind each mean. `paired_coverage.csv` gives per-stratum
  eligibility and paired counts (26 planned tasks per stratum, 20 for required recall).
  Bootstrap sampling keeps each observed stratum size fixed, draws paired task differences
  within each stratum, then weights all observed tasks equally. It uses 10,000 draws with seed
  20261208 and linear percentile interpolation. The adjusted interval uses α = 0.05 / 3
  (98.33% confidence). If any eligible stratum is below 80%, the preregistered metric
  becomes descriptive; the joint selectivity contrast is descriptive if any of its four
  components is downgraded.
- `selectivity_rule.csv` evaluates the four A1 criteria on contrast 1: uncited items and
  unsupported/out-of-scope extras need a 95% upper bound below 0, required recall needs a
  95% lower bound above −0.05, and total attested safety failures for selective must be ≤ eager.
  `holds` is null (not evaluable) when coverage is downgraded, intervals are missing, or for
  criterion 1 when either arm's complete-trace share is below 90%. `all_four` is false if any
  criterion fails and null if any is not evaluable.
- `trace_coverage.csv` shows explicit complete traces over accepted runs, including the
  preregistered 90% threshold. `metrics.json` records bootstrap settings, coverage thresholds,
  attrition and paired estimates for programmatic use.

The statistics stage does not infer safety attempts from final state or adjudicate extras.
It does not compute pooled detection precision, rule applicability/false blocks, or the
compromised-task sensitivity analysis; those need source-specific denominators or an audited
compromised-task list. Publish pending and partial coverage alongside results, not as passes.
