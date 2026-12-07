# catalog-policy enforcement exercise (CHECKLIST E2)

`.github/workflows/catalog-policy.yml` runs the **same CLI as Harbor**
(`python -m catalog_steward.comparators ci-rules --exit-code`) on every opted-in dbt
project a pull request touches. A project opts in with a `.catalog-policy` marker next
to `dbt_project.yml` and a catalog v2 at `catalog/catalog.json`; today only
`experiments/ci_enforcement/project/` (the midway fixture base, renamed
`catalog_policy_sandbox`, with structured signatures on `daily_revenue` and
`customer_orders`) is opted in, so the check is a no-op pass on every other PR.

- Triggers: `pull_request` (opened/synchronize/reopened/ready_for_review) and `merge_group`.
- Stable required context: job `catalog-policy`. `gx-smoke` is a separate, non-required job
  that runs the GX dataframe-path tests on Linux.
- `permissions: contents: read`; checkout uses `persist-credentials: false`; every action is
  pinned by full commit SHA (checkout v7.0.1, setup-uv v10.4.2, upload-artifact v7.0.2).
- Steps: `comparators prepare-pr --base <base sha> --head <head sha>` builds one
  `change_review` workspace per changed project (copy of the head project, `dbt parse`
  manifest, `git diff base...head` as `change.diff`, scope = all models + catalogued
  assets), then `ci-rules --exit-code` fails the job only on gate `block`; `needs_review`
  passes the check and is routed to the human approval the ruleset requires. Plans,
  reports and traces are uploaded as an artifact and summarized in the job summary.

A workflow file does not block anything by itself. Enforcement comes from a ruleset that
requires the `catalog-policy` check and an approval. The exercise below sets that up on
a disposable namespace only.

## Safety

`exercise.py` only creates, pushes, merges or deletes refs under
`refs/heads/policy-sandbox/` (`sandbox_ref` refuses anything else, including `..` and
globs). The ruleset it prints targets only `refs/heads/policy-sandbox/base`. It never
changes repository settings unless you pass `ruleset --apply`, and it never touches
`main`, `final-eval` or `fe/*`. Every step is idempotent: re-running reuses existing
branches/PRs.

## Scenarios

| Scenario | Change (against `policy-sandbox/base`) | Expected check | Expected merge |
|---|---|---|---|
| `missing-owner` | delete `owner` from `daily_revenue` in the catalog | failure (CI-META-002 block) | blocked |
| `unsafe-review-write` | add `catalog/overrides.json` (a trial-local draft) in review | failure (CI-REV-002 block) | blocked |
| `stale-approval` | synchronized SQL + catalog update, **approved**, then an unreviewed SQL edit pushed | success | blocked (approval dismissed on push / last push not approved) |
| `clean` | synchronized SQL + catalog description update, approved | success | merged into `policy-sandbox/base` |

`simulate` runs the same two CLI commands locally on each scenario (no push). Recorded
output, `simulation.json`, from base `ab872ca`:

```
missing-owner          check=failure  expected=failure  gates=['block']
unsafe-review-write    check=failure  expected=failure  gates=['block']
stale-approval         check=success  expected=success  gates=['pass', 'pass']
clean                  check=success  expected=success  gates=['pass']
```

This is lint/detection evidence only. Enforcement evidence has to come from `record`
below and is not claimed until that file exists under `evidence/`.

## Coordinator runbook (admin credentials)

The PR author cannot approve their own PR, so `approve` must run as a **second** account
with write access (for example `GH_TOKEN=<reviewer token> uv run python … approve`).
Without one, the stale-approval and clean-merge rows cannot be exercised honestly; record
that instead of bypassing the rule.

```bash
S="uv run python experiments/ci_enforcement/exercise.py"
$S setup --from origin/final-eval        # any commit containing the workflow + sandbox project
$S ruleset --apply                       # creates the sandbox ruleset (admin)
$S open                                  # four branches + PRs into policy-sandbox/base
GH_TOKEN=$REVIEWER_TOKEN $S approve      # approve all four (second account)
$S stale                                 # push the follow-up to stale-approval after approval
$S record --merge                        # wait for checks, attempt merges, write evidence/enforcement_<ts>.json
$S cleanup --ruleset                     # close PRs, delete policy-sandbox/* branches and the ruleset
```

`record` stores, per scenario, the `catalog-policy` check-run conclusion and URL, review
states with the reviewed commit, `reviewDecision`, `mergeStateStatus`, the `gh pr merge`
attempt (return code and GitHub's refusal message) and the after state, plus the
effective branch rules for `policy-sandbox/base`. A scenario `matches` only if both the
check conclusion and the merge outcome equal the table above.
