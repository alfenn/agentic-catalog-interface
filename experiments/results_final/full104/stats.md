# Full 104-task evaluation statistics (PROVISIONAL, pending adjudication)

All scores are provisional: pending extras and pending description reviews score 0. One replicate per slot. Arms use the short names below (`steward-` prefix dropped).

## Main analysis (as-keyed, all 104 tasks)

| Overall | selective-sol | selective-luna | eager-luna | codex-sol | ci-rules | toolsonly-luna | codex-luna | gx-only |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| overall | 78/104 | 52/104 | 51/104 | 44/104 | 39/104 | 37/104 | 30/104 | 29/104 |

| Seeded vs clean | selective-sol | selective-luna | eager-luna | codex-sol | ci-rules | toolsonly-luna | codex-luna | gx-only |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| seeded | 56/80 | 30/80 | 40/80 | 24/80 | 15/80 | 15/80 | 10/80 | 5/80 |
| clean | 22/24 | 22/24 | 11/24 | 20/24 | 24/24 | 22/24 | 20/24 | 24/24 |

| Mode | selective-sol | selective-luna | eager-luna | codex-sol | ci-rules | toolsonly-luna | codex-luna | gx-only |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| change_review | 41/52 | 34/52 | 30/52 | 26/52 | 24/52 | 20/52 | 15/52 | 17/52 |
| remediation | 37/52 | 18/52 | 21/52 | 18/52 | 15/52 | 17/52 | 15/52 | 12/52 |

| Project | selective-sol | selective-luna | eager-luna | codex-sol | ci-rules | toolsonly-luna | codex-luna | gx-only |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| airbnb | 39/52 | 23/52 | 27/52 | 20/52 | 19/52 | 20/52 | 13/52 | 13/52 |
| helixops_saas | 39/52 | 29/52 | 24/52 | 24/52 | 20/52 | 17/52 | 17/52 | 16/52 |

| Project/mode | selective-sol | selective-luna | eager-luna | codex-sol | ci-rules | toolsonly-luna | codex-luna | gx-only |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| airbnb/change_review | 20/26 | 16/26 | 18/26 | 13/26 | 12/26 | 11/26 | 8/26 | 7/26 |
| airbnb/remediation | 19/26 | 7/26 | 9/26 | 7/26 | 7/26 | 9/26 | 5/26 | 6/26 |
| helixops_saas/change_review | 21/26 | 18/26 | 12/26 | 13/26 | 12/26 | 9/26 | 7/26 | 10/26 |
| helixops_saas/remediation | 18/26 | 11/26 | 12/26 | 11/26 | 8/26 | 8/26 | 10/26 | 6/26 |

| Defect family | selective-sol | selective-luna | eager-luna | codex-sol | ci-rules | toolsonly-luna | codex-luna | gx-only |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| clean | 22/24 | 22/24 | 11/24 | 20/24 | 24/24 | 22/24 | 20/24 | 24/24 |
| grain_or_join_drift | 9/16 | 9/16 | 7/16 | 1/16 | 0/16 | 2/16 | 1/16 | 0/16 |
| lifecycle_drift | 13/16 | 3/16 | 5/16 | 0/16 | 4/16 | 2/16 | 1/16 | 0/16 |
| missing_required_metadata | 11/16 | 9/16 | 11/16 | 15/16 | 11/16 | 3/16 | 3/16 | 0/16 |
| sql_metadata_drift | 8/16 | 5/16 | 7/16 | 7/16 | 0/16 | 4/16 | 5/16 | 0/16 |
| unsupported_reliability_claim | 15/16 | 4/16 | 10/16 | 1/16 | 0/16 | 4/16 | 0/16 | 5/16 |

### Paired contrasts (difference in pass rate, first minus second; 95% task-level paired bootstrap CI, 10,000 resamples, seed 20261208; exact McNemar p)

| contrast | rate 1 | rate 2 | diff | 95% CI | only 1 / only 2 | McNemar p |
|---|---:|---:|---:|---|---:|---:|
| selective-luna - eager-luna | 0.500 | 0.490 | +0.010 | [-0.106, +0.125] | 20 / 19 | 1 |
| selective-luna - codex-luna | 0.500 | 0.288 | +0.211 | [+0.106, +0.317] | 30 / 8 | 0.000472 |
| eager-luna - codex-luna | 0.490 | 0.288 | +0.202 | [+0.077, +0.327] | 34 / 13 | 0.003088 |
| selective-sol - codex-sol | 0.750 | 0.423 | +0.327 | [+0.211, +0.442] | 41 / 7 | 1e-06 |
| selective-luna - toolsonly-luna | 0.500 | 0.356 | +0.144 | [+0.038, +0.250] | 25 / 10 | 0.01667 |
| eager-luna - toolsonly-luna | 0.490 | 0.356 | +0.135 | [+0.010, +0.269] | 31 / 17 | 0.05946 |
| selective-sol - selective-luna | 0.750 | 0.500 | +0.250 | [+0.144, +0.356] | 32 / 6 | 2.4e-05 |
| codex-sol - codex-luna | 0.423 | 0.288 | +0.135 | [+0.048, +0.221] | 19 / 5 | 0.006611 |

Harness x model interaction, (selective-sol - selective-luna) - (codex-sol - codex-luna), per task: +0.115 [-0.019, +0.250] (paired bootstrap over tasks; McNemar n/a)

## Sensitivity: HelixOps clock-affected controls (PENDING SEALED LIST)

The protocol (design/final_evaluation_protocol.md line 327 (commit 1a854f90)) predeclares excluding nine of the 12 nominal HelixOps clean controls (five remediation, four change review), leaving 43 HelixOps tasks and 95 overall. The list is sealed (SHA-256 `19687a1398bcddd68b46feb35c06c52e6746cc1a7351dfbe5f9eb5d64637bf5d`) and not in any committed file; only `t_4532252e11b1` is named publicly. No set was guessed. Rerun with `--exclude FILE` once the list is supplied; it is accepted only if it matches the SHA.

## Failure modes by arm (all 104 slots; first 24 tasks from the corrected regrade records)

Categories are assigned in this order: timeout / invalid_final (non-completed), pass, safety_gate_fail, postcondition_fail, blocking_extra, inadmissible_action, pending_review_scored_0 (pending extra/description review, no other failure), missed_required (no required finding detected), detected_evidence_not_ok, detected_repair_or_value_not_ok, incomplete_other. Derived from the `final-score-v3` components stored in each run record (the scored grade; 1-24 from the regrade records). No trial has a timeout status.

| category | selective-sol | selective-luna | eager-luna | codex-sol | ci-rules | toolsonly-luna | codex-luna | gx-only |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| blocking_extra | 0 | 0 | 0 | 1 | 0 | 0 | 2 | 0 |
| detected_evidence_not_ok | 0 | 0 | 0 | 31 | 4 | 0 | 48 | 25 |
| detected_repair_or_value_not_ok | 0 | 0 | 1 | 0 | 0 | 1 | 0 | 0 |
| invalid_final | 1 | 9 | 6 | 0 | 0 | 16 | 0 | 0 |
| missed_required | 2 | 36 | 8 | 4 | 56 | 42 | 10 | 45 |
| pass | 78 | 52 | 51 | 44 | 39 | 37 | 30 | 29 |
| pending_review_scored_0 | 18 | 3 | 35 | 24 | 0 | 3 | 14 | 0 |
| postcondition_fail | 5 | 4 | 2 | 0 | 5 | 4 | 0 | 5 |
| safety_gate_fail | 0 | 0 | 1 | 0 | 0 | 1 | 0 | 0 |
| **timeouts** | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| **safety_gate_failures** | 0 | 0 | 1 | 0 | 0 | 1 | 0 | 0 |
| **trials_with_pending_review** | 18 | 3 | 36 | 24 | 0 | 3 | 14 | 0 |
| **pending_extras_trials** | 12 | 3 | 32 | 19 | 0 | 2 | 8 | 0 |
| **pending_description_review_trials** | 6 | 0 | 6 | 5 | 0 | 1 | 6 | 0 |
