# Reproduce the trajectory figures

F5 reads `runs.csv` and `events.jsonl` produced by [F1](TRAJECTORIES.md). The plotter does not
run agents, discover Harbor trials, grade findings, or read task keys. Use the existing `report`
dependency group. Outputs are PDFs so long heatmaps and distribution panels can use several pages.

```sh
uv run --locked --group report python -m experiments.analysis.trajectories export \
  --midway --out .artifacts/f5/normalized-pilot
uv run --locked --group report python -m experiments.analysis.trajectory_figures \
  --cohort pilot --tables .artifacts/f5/normalized-pilot --out .artifacts/f5 \
  --task-id change_rename_without_lifecycle
```

The pilot labels come from the archived midway score, not final v3. The selected case shows
both an archived success and a static run with one missed required issue. It does not demonstrate
that the final protocol or write policy has passed.

For evaluation results, use a **separate input directory** with the F1 export of the sealed evaluation
task set (no dev, oracle or smoke runs). The `study` column distinguishes midway and final-v1,
but final-v1 alone cannot distinguish dev from evaluation tasks. Supply finalized v3 outcomes if they
are available. `--scores` accepts these CSV columns:

```text
run_id,outcome,score_version,source_artifact,source_line,required_missed
```

`outcome` is `success` or `failure`, and `score_version` is `final-score-v3` for evaluation tasks
(`midpoint-score-v1` for a supplied pilot CSV). `source_line` and `required_missed` may be blank;
the latter is the count of missed frozen requirements, not the number of optional discoveries.
Missing scores remain `unknown`: a completed runner or a frozen Harbor reward is not an
adjudicated v3 pass. A scored timeout gets its own group; infrastructure attempts are retained
as `unscored`. The plotter does not add planned slots absent from the normalized run table.

```sh
uv run --locked --group report python -m experiments.analysis.trajectory_figures \
  --cohort heldout --tables <heldout-f1-export> --out .artifacts/f5 \
  --scores <finalized-v3.csv> --task-id <opaque-task-id>
```

Use repeated `--run-id` flags to select specific runs for the timeline. They must share a task,
project, revision and input hash. The CLI rejects mixed midway/final-v1 input and writes
`pilot/` and `heldout/` separately.

## What each figure counts

| PDF and backing CSV | Numerator, denominator and provenance |
|---|---|
| `activity` | Number of native calls/steps in each F1 category divided by all classifiable calls/steps for that condition and project. Failed calls are included and shown separately from successful calls. Deterministic steps have their own panel. Preload and external verifier events have separate counts, not a share. `activity_sources.csv` gives the native event source for each contribution. |
| `popularity` | Native tool, shell pattern, CI rule or GX expectation events that contain the named item, divided by all observed invocations/evaluations in that panel. Compound shell calls count each pattern at most once; a structured Codex `file_change` is not a shell invocation. `popularity_sources.csv` lists numerator and denominator contributions separately. A zero denominator is unavailable, not a zero share. |
| `timeline` | Within-stream call/step ordinal. Repair and final markers do not advance the ordinal. A repeat matches the tool and F1 input fingerprint, and compares with the previous completed call with that fingerprint in the same run. Two failures mark a repeated error, not necessarily the same error. Same/changed output requires both fingerprints. Use `previous_seq` and the F1 `(run_id, seq)` to locate both events. Native event order does not imply time, and a repeat does not imply a stall. |
| `distributions` | One point per attempt when available. Model replies, CLI turns, shell invocations and deterministic steps are different units. Each timed Harbor phase requires explicit start and end timestamps; archived pilot runner duration is in a separately labeled panel. `distributions.csv` cites the native event or the relevant archive/trial along with the F1 `runs.csv` row and outcome source. `distribution_coverage.csv` contains the counts shown on each axis. |

Activity and popularity coverage is observed native traces over eligible rows; for separate
telemetry it is rows with a logged event over eligible rows. Distribution coverage is measured
values over applicable rows. With partial traces, a recorded count can be a lower bound; an
absent native trace is not treated as a measured zero.

## Provenance still needed

- The current F1 inputs have no event linking a call or time to the **first evidence-backed**
  finding. Both panels expose that missingness. F1 also does not identify the distinct assets
  cited, and cited evidence-ID counts are not comparable to the number of source citations in
  the other arms. Absent metrics are not imputed.
- The checked-in midway traces do not contain a fingerprint-matched repeat pair under this
  classifier. The test fixture exercises repeat overlays, including changed outputs and errors.
  For the final audit, select one apparent stall and one useful repeat from evaluation traces and
  inspect both source locators by hand before interpreting either.
- The pilot has no CI-rules or GX validation streams; those panels are exercised with fixtures
  and require measured evaluation traces for the report.
