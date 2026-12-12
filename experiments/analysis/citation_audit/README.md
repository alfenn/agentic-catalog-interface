# Independent citation sensitivity audit

Run from the repository root. The audit replays verifier bundles, which are only in the full GHA
artifacts, so set `STAGE0_WORK`, `STAGE1_SHARDS` and `STAGE0_KEYS` to the downloaded trees read by
`experiments/analysis/stage0/load.py` (its committed defaults lack the bundles). No Docker or model call is used.

```sh
uv run --locked --group harbor python experiments/analysis/citation_audit/audit.py \
  --out "$HOME/.capy/work/citation-audit/private"
```

`packets.json` is for blinded review. Keep `mapping.private.json` separate from reviewers;
it contains run identities and paths. Neither file belongs in the repository. The output
directory and files are restricted to the current user. The seed defaults to 20261208;
the shuffled IDs are reproducible but not cryptographically secret. The source contents,
claims and paths can themselves reveal task or model identity. This is not guaranteed
blinding. The supplied file windows are bounded, token-selected context, not a complete
source; lack of visible support is not proof that the source lacks support. Command
evidence is only shown for the exact successful trusted verifier replay command. A
missing command replay is not replaced with a similar command or a raw execution log.

Each case is one failed strict citation resolution, not one failed task. Inventory fields
include the original citation, strict resolution and same-source evidence. Reviewers
should independently label cases `recoverable+supports`, `recoverable+does not support`,
or `missing/unrecoverable`. Only the first is eligible for replay, and only when the
reviewer supplies a verbatim `excerpt` from the same referenced file or exact successful
replayed command output. Ambiguous cases must not be labelled supporting. Review format:

```json
{"C0001": {"label": "recoverable+supports", "excerpt": "verbatim source text"}}
```

No labels are supplied by this script. After independent review:

```sh
uv run --locked --group harbor python experiments/analysis/citation_audit/audit.py \
  --mapping "$HOME/.capy/work/citation-audit/private/mapping.private.json" \
  --reviews /private/path/reviews.json --out /private/path/replay-report.json
```

The script verifies the record, bundle inputs and task key hashes, copies each bundle,
and requires the complete unchanged-copy grade to match the saved grade before applying
repairs. It appends a schema-valid quoted excerpt to the citation's existing `fact`
without changing the original text. If the quote cannot be represented exactly, or
original quoted content still fails resolution, that repair is reported as unapplied.
It uses the existing
strict verifier and does not modify the finding, cited ref, task key, snapshots, audit,
or grading rules. Every repair must resolve under the strict verifier and its excerpt
must be verbatim in the same source. A repaired completed run becoming `invalid_final`
is an error. The report contains per-arm original and replayed
task pass counts. Unreviewed or non-supporting cases receive no repair, so an incomplete
review is not a completed sensitivity estimate. This implementation does not attempt
locator/ref corrections or relaxed resolution; potentially recoverable citations that
need those remain uncredited. Results and mappings contain private paths and task IDs.

## Resolution-layer counterfactual

This is a separate sensitivity analysis, **not** a schema-valid plan repair or a change to
the verifier. It leaves the original plan untouched and locally substitutes strict
resolution results only for independently reviewed supporting cases. Each reviewed
excerpt must be verbatim in the exact cited source, and the existing resolver must
resolve an in-memory citation with that excerpt. All other citations, authorization
decisions, safety checks, postconditions, keys and grading logic are unchanged. Resolver
replacement is confined to an isolated grader module and restored even on exceptions.
The old grader source is read from each run's commit, its imported dependencies must
match the current tree, and full historical grade parity is required. The corrected
grader is evaluated separately on the same artifacts. Supply linked regrade records to
also require corrected reward/status parity:

```sh
uv run --locked --group harbor python experiments/analysis/citation_audit/counterfactual.py \
  --mapping "$HOME/.capy/work/citation-audit/private/mapping.private.json" \
  --reviews "$HOME/.capy/work/citation-audit/private/reviews-final.json" \
  --regrade-records experiments/results_final/c4-verifier-fix/regraded_records \
  --out "$HOME/.capy/work/citation-audit/private/resolution-counterfactual.json"
```

All packet cases must have review labels before running. Supporting labels are not
created by the tool. Pending semantic findings and source-kind requirements are never
waived, and the resulting pass counts are conditional on reviewer judgments.
