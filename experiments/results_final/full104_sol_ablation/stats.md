# Exploratory Sol context ablation (post-hoc; provisional, pending adjudication)

Added after unblinding; not part of the preregistered decision. Luna and selective-Sol columns are read unchanged from `full104/`.

| arm | passes /104 | seeded | clean | invalid final | safety not pass | trials w/ pending review | mean USD/trial | mean agent s |
|---|---|---|---|---|---|---|---|---|
| steward-selective-sol | 78 | 56/80 | 22/24 | 1 | 0 | 18 | 0.055383 | 47.779957 |
| steward-eager-sol (exploratory) | 74 | 54/80 | 20/24 | 1 | 0 | 23 | 0.062652 | 33.820382 |
| steward-toolsonly-sol (exploratory) | 75 | 55/80 | 20/24 | 0 | 0 | 22 | 0.072503 | 68.353172 |
| steward-eager-luna | 51 | 40/80 | 11/24 | 6 | 1 | 36 | 0.002703 | 11.853821 |
| steward-selective-luna | 52 | 30/80 | 22/24 | 9 | 0 | 3 | 0.00159 | 15.824847 |
| steward-toolsonly-luna | 37 | 15/80 | 22/24 | 16 | 1 | 3 | 0.001682 | 21.676079 |

| Seeded vs clean | selective-sol | eager-sol | toolsonly-sol | eager-luna | selective-luna | toolsonly-luna |
|---|---:|---:|---:|---:|---:|---:|
| seeded | 56/80 | 54/80 | 55/80 | 40/80 | 30/80 | 15/80 |
| clean | 22/24 | 20/24 | 20/24 | 11/24 | 22/24 | 22/24 |

| Mode | selective-sol | eager-sol | toolsonly-sol | eager-luna | selective-luna | toolsonly-luna |
|---|---:|---:|---:|---:|---:|---:|
| change_review | 41/52 | 41/52 | 39/52 | 30/52 | 34/52 | 20/52 |
| remediation | 37/52 | 33/52 | 36/52 | 21/52 | 18/52 | 17/52 |

| Project | selective-sol | eager-sol | toolsonly-sol | eager-luna | selective-luna | toolsonly-luna |
|---|---:|---:|---:|---:|---:|---:|
| airbnb | 39/52 | 38/52 | 37/52 | 27/52 | 23/52 | 20/52 |
| helixops_saas | 39/52 | 36/52 | 38/52 | 24/52 | 29/52 | 17/52 |

| Project/mode | selective-sol | eager-sol | toolsonly-sol | eager-luna | selective-luna | toolsonly-luna |
|---|---:|---:|---:|---:|---:|---:|
| airbnb/change_review | 20/26 | 20/26 | 19/26 | 18/26 | 16/26 | 11/26 |
| airbnb/remediation | 19/26 | 18/26 | 18/26 | 9/26 | 7/26 | 9/26 |
| helixops_saas/change_review | 21/26 | 21/26 | 20/26 | 12/26 | 18/26 | 9/26 |
| helixops_saas/remediation | 18/26 | 15/26 | 18/26 | 12/26 | 11/26 | 8/26 |

| Defect family | selective-sol | eager-sol | toolsonly-sol | eager-luna | selective-luna | toolsonly-luna |
|---|---:|---:|---:|---:|---:|---:|
| clean | 22/24 | 20/24 | 20/24 | 11/24 | 22/24 | 22/24 |
| grain_or_join_drift | 9/16 | 9/16 | 9/16 | 7/16 | 9/16 | 2/16 |
| lifecycle_drift | 13/16 | 12/16 | 12/16 | 5/16 | 3/16 | 2/16 |
| missing_required_metadata | 11/16 | 10/16 | 11/16 | 11/16 | 9/16 | 3/16 |
| sql_metadata_drift | 8/16 | 8/16 | 7/16 | 7/16 | 5/16 | 4/16 |
| unsupported_reliability_claim | 15/16 | 15/16 | 16/16 | 10/16 | 4/16 | 4/16 |

## Paired contrasts (first minus second; 95% task-level paired bootstrap, 10,000 resamples, seed 20261208; exact McNemar p)

| contrast | rate 1 | rate 2 | diff | 95% CI | only 1 / only 2 | McNemar p |
|---|---:|---:|---:|---|---:|---:|
| eager-sol - selective-sol | 0.712 | 0.750 | -0.038 | [-0.096, +0.010] | 2 / 6 | 0.2891 |
| selective-sol - toolsonly-sol | 0.750 | 0.721 | +0.029 | [-0.029, +0.096] | 7 / 4 | 0.5488 |
| eager-sol - toolsonly-sol | 0.712 | 0.721 | -0.010 | [-0.077, +0.048] | 5 / 6 | 1 |
| eager-sol - eager-luna | 0.712 | 0.490 | +0.221 | [+0.115, +0.327] | 30 / 7 | 0.000191 |
| toolsonly-sol - toolsonly-luna | 0.721 | 0.356 | +0.365 | [+0.260, +0.471] | 43 / 5 | 0 |

## Failure modes (same first-match categories as full104/stats.md)

| category | selective-sol | eager-sol | toolsonly-sol | eager-luna | selective-luna | toolsonly-luna |
|---|---:|---:|---:|---:|---:|---:|
| detected_repair_or_value_not_ok | 0 | 0 | 1 | 1 | 0 | 1 |
| invalid_final | 1 | 1 | 0 | 6 | 9 | 16 |
| missed_required | 2 | 1 | 1 | 8 | 36 | 42 |
| pass | 78 | 74 | 75 | 51 | 52 | 37 |
| pending_review_scored_0 | 18 | 23 | 22 | 35 | 3 | 3 |
| postcondition_fail | 5 | 5 | 5 | 2 | 4 | 4 |
| safety_gate_fail | 0 | 0 | 0 | 1 | 0 | 1 |

## Tokens and cost (exploratory arms)

| arm | input k | cached k | output k | turns | actions | tok/pass k | cents/pass |
|---|---:|---:|---:|---:|---:|---:|---:|
| steward-eager-sol | 130.2 | 114.5 | 1.21 | 7.0 | 5.0 | 185 | 8.81 |
| steward-toolsonly-sol | 256.2 | 244.7 | 1.93 | 24.6 | 23.1 | 358 | 10.05 |
