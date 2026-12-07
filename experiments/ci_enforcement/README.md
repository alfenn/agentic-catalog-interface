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
                                         # (--branches-only: PRs opened by another identity)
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

## Results (2026-12-07)

There were two runs on the same base (`dcb7cc4`), the same four scenarios, and the same identities: PRs authored by the Capy App, branches pushed and approvals given by the owner (`alfenn`), and plain merges. **The only difference is the ruleset's
`require_last_push_approval`** (run 1: `true`; run 2: `false`, via
`ruleset --apply --no-last-push-approval`). This sandbox has only one human reviewer, who is
also the pusher. With run 1's setting, no PR can ever count an approval, so the clean merge cannot be exercised.
Stale approvals stay covered in run 2 by `dismiss_stale_reviews_on_push`, which is what
`stale-approval` tests. Even so, run 2 does not demonstrate the separate protection where a reviewer's own push can't satisfy their approval.
After each run the open PRs were closed (run 2's #8 had merged into the sandbox base), and the `policy-sandbox/*` branches and the ruleset were deleted afterwards.

### Run 1: ruleset as printed (`evidence/enforcement_20261207T201955+0000.json`)

Run against `policy-sandbox/base` at `dcb7cc4` (final-eval after F4) with the ruleset above
(id 28966025, no bypass actors). The PRs were alfenn/agentic-catalog-interface#1–#4,
authored by the Capy GitHub App (`app/capy-ai`) and opened from branches that
`open --branches-only` pushed with the owner's credentials. All four were approved by the
repository owner (`alfenn`). The follow-up commit on `stale-approval` was also pushed with
the owner's credentials. Each merge was attempted with plain `gh pr merge --merge
--match-head-commit` (no `--admin`). GitHub Actions ran on the bot-authored same-repo PRs.

| Scenario | PR | `catalog-policy` | Review state at head | reviewDecision | Merge | Matches |
|---|---|---|---|---|---|---|
| `missing-owner` | #1 | failure | APPROVED @ b078f16 | REVIEW_REQUIRED | blocked (rc 1) | yes |
| `unsafe-review-write` | #2 | failure | APPROVED @ 7da4d77 | REVIEW_REQUIRED | blocked (rc 1) | yes |
| `stale-approval` | #3 | success (on follow-up 067e758) | approval @ 1c38aef DISMISSED | REVIEW_REQUIRED | blocked (rc 1) | yes |
| `clean` | #4 | success | APPROVED @ 91ba4e7 | REVIEW_REQUIRED | blocked (rc 1) | **no** |

Every refusal was `the base branch policy prohibits the merge`, and every `mergeStateStatus`
was `BLOCKED`. Pushing the follow-up dismissed the stale approval, as configured.

`clean` did not merge, even though its check passed and the owner approved its exact head
commit. The likely cause is *Require approval of the most recent reviewable push*: the
approver must not be the account that pushed the head. Here the owner both pushed every
branch and approved it. All four PRs report `REVIEW_REQUIRED` despite an approval on their
head commit, which fits this explanation, but the run did not isolate the rule (it did not
drop it or change the pusher). Rows 1–3 are therefore blocked by at least the
review rule, and rows 1–2 also by the failed required check. To demonstrate a
successful merge honestly, a second identity has to push the scenario branches, or one other
than the pusher has to approve. Bot authorship of the PR alone does not suffice.

### Run 2: `require_last_push_approval: false` (`evidence/enforcement_20261207T202328+0000.json`)

Ruleset 28966520, PRs alfenn/agentic-catalog-interface#5–#8, author `capy-ai[bot]`, effective
rules `pull_request` (last-push approval false), `required_status_checks` (`catalog-policy`),
`non_fast_forward`. All four scenarios match the table above.

| Scenario | PR | `catalog-policy` | Review state at head | reviewDecision | Merge | Matches |
|---|---|---|---|---|---|---|
| `missing-owner` | #5 | failure | APPROVED @ c33b168 | APPROVED | blocked (rc 1) | yes |
| `unsafe-review-write` | #6 | failure | APPROVED @ a561dc8 | APPROVED | blocked (rc 1) | yes |
| `stale-approval` | #7 | success (on follow-up f547910) | approval @ bc6326a DISMISSED | REVIEW_REQUIRED | blocked (rc 1) | yes |
| `clean` | #8 | success | APPROVED @ dc98a75 | APPROVED | **merged** (rc 0, mergeState CLEAN) | yes |

Here rows 1–2 are approved, so they are blocked by the failing required check alone. Row 3 passes the check and is
blocked only because pushing the follow-up dismissed the approval. Row 4 merged into
`policy-sandbox/base` with a plain `gh pr merge`, without `--admin`.
