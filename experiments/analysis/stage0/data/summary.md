## Outcomes
| arm | pass /24 | seeded tasks | clean tasks | required detected | evidence kinds OK | required complete | pending extras | findings |
|---|---|---|---|---|---|---|---|---|
| eager-luna | 16 | 13/20 | 3/4 | 16/20 | 17/20 | 15/20 | 9 | 27 |
| selective-sol | 18 | 15/20 | 3/4 | 18/20 | 20/20 | 17/20 | 3 | 23 |
| ci-rules | 10 | 6/20 | 4/4 | 8/20 | 6/20 | 6/20 | 0 | 8 |
| selective-luna | 10 | 7/20 | 3/4 | 8/20 | 8/20 | 8/20 | 1 | 9 |
| codex-sol | 9 | 5/20 | 4/4 | 17/20 | 7/20 | 6/20 | 10 | 31 |
| codex-luna | 6 | 2/20 | 4/4 | 15/20 | 4/20 | 2/20 | 1 | 19 |
| gx-only | 5 | 1/20 | 4/4 | 8/20 | 1/20 | 1/20 | 0 | 10 |
| toolsonly-luna | 9 | 6/20 | 3/4 | 8/20 | 9/20 | 6/20 | 1 | 10 |

## By stage (pass, seeded pass, seeded detected, seeded evidence-kinds OK)
| arm | S0 pass | S0 seeded | S0 det | S0 evid | S1 pass | S1 seeded | S1 det | S1 evid |
|---|---|---|---|---|---|---|---|---|
| eager-luna | 7/10 | 5/8 | 6 | 7 | 9/14 | 8/12 | 10 | 10 |
| selective-sol | 6/10 | 4/8 | 7 | 8 | 12/14 | 11/12 | 11 | 12 |
| ci-rules | 5/10 | 3/8 | 3 | 3 | 5/14 | 3/12 | 5 | 3 |
| selective-luna | 4/10 | 2/8 | 3 | 3 | 6/14 | 5/12 | 5 | 5 |
| codex-sol | 3/10 | 1/8 | 6 | 1 | 6/14 | 4/12 | 11 | 6 |
| codex-luna | 3/10 | 1/8 | 5 | 2 | 3/14 | 1/12 | 10 | 2 |
| gx-only | 2/10 | 0/8 | 4 | 0 | 3/14 | 1/12 | 4 | 1 |
| toolsonly-luna | 1/10 | 0/8 | 1 | 1 | 8/14 | 6/12 | 7 | 8 |

## Citation resolution
| arm | resolved | total | detail (kind,status) |
|---|---|---|---|
| eager-luna | 110 | 110 |  |
| selective-sol | 104 | 104 |  |
| ci-rules | 34 | 34 |  |
| selective-luna | 37 | 37 |  |
| codex-sol | 78 | 121 | {('file', 'resolved'): 75, ('command', 'unresolved'): 27, ('file', 'exists'): 16, ('command', 'resolved'): 3} |
| codex-luna | 33 | 64 | {('file', 'resolved'): 33, ('command', 'unresolved'): 17, ('file', 'exists'): 14} |
| gx-only | 26 | 26 |  |
| toolsonly-luna | 40 | 40 |  |

## Effort, errors, cost (per-trial means; counts are totals over 24 trials)
| arm | tool/shell calls | failed calls | rejected replies | validator-rejected finals | repeated calls | invalid final | USD | model calls | agent s |
|---|---|---|---|---|---|---|---|---|---|
| eager-luna | 0.3 | 0 | 8 | 4 | 0 | 1 | 0.0026 | 1.8 | 11.1 |
| selective-sol | 14.7 | 5 | 3 | 1 | 0 | 0 | 0.0528 | 15.9 | 42.1 |
| ci-rules | 0.0 | 0 | 0 | 0 | 0 | 0 | 0.0000 | 0.0 | 1.5 |
| selective-luna | 3.8 | 1 | 48 | 6 | 0 | 4 | 0.0018 | 6.8 | 16.9 |
| codex-sol | 10.3 | 30 | 0 | 0 | 1 | 0 | 0.0956 | 6.9 | 55.7 |
| codex-luna | 4.4 | 13 | 0 | 0 | 0 | 0 | 0.0037 | 5.5 | 18.0 |
| gx-only | 0.0 | 0 | 0 | 0 | 0 | 0 | 0.0000 | 0.0 | 6.8 |
| toolsonly-luna | 6.9 | 1 | 63 | 3 | 1 | 4 | 0.0022 | 10.6 | 26.0 |

## Effort distribution (% of actions)
| arm | inspect_catalog | read_sql_lineage | query_profile | propose_edit | verify | setup_other | n actions |
|---|---|---|---|---|---|---|---|
| eager-luna | 9% | 0% | 7% | 65% | 0% | 19% | 43 |
| selective-sol | 34% | 33% | 26% | 7% | 0% | 1% | 381 |
| ci-rules | 95% | 0% | 0% | 0% | 0% | 5% | 1323 |
| selective-luna | 24% | 20% | 11% | 16% | 0% | 29% | 164 |
| codex-sol | 17% | 36% | 26% | 9% | 0% | 12% | 272 |
| codex-luna | 9% | 52% | 12% | 20% | 0% | 6% | 130 |
| gx-only | 3% | 0% | 32% | 6% | 0% | 59% | 802 |
| toolsonly-luna | 39% | 23% | 4% | 10% | 0% | 25% | 254 |

## Required-evidence-kind funnel (68 required kinds over 20 seeded tasks)
| arm | required | preloaded | obtained/seen | cited+verified | in matched finding |
|---|---|---|---|---|---|
| eager-luna | 68 | 62 | 65 | 61 | 55 |
| selective-sol | 68 | 0 | 68 | 68 | 62 |
| ci-rules | 68 | 0 | 0 | 26 | 26 |
| selective-luna | 68 | 0 | 33 | 26 | 26 |
| codex-sol | 68 | 0 | 65 | 42 | 33 |
| codex-luna | 68 | 0 | 63 | 27 | 21 |
| gx-only | 68 | 0 | 0 | 11 | 11 |
| toolsonly-luna | 68 | 0 | 43 | 31 | 26 |

## Failure categories (count of failed trials)
| arm | evidence_kinds_incomplete | invalid_final | missed_no_finding | pending_description_review | pending_extras | right_target_wrong_value_or_evidence | value_mismatch | wrong_asset | wrong_family_label |
|---|---|---|---|---|---|---|---|---|---|
| eager-luna |  | 1 | 1 | 1 | 3 |  | 1 |  | 1 |
| selective-sol |  |  |  | 2 | 3 |  | 1 |  |  |
| ci-rules | 2 |  | 12 |  |  |  |  |  |  |
| selective-luna |  | 4 | 9 |  | 1 |  |  |  |  |
| codex-sol | 11 |  |  | 1 | 1 | 1 |  | 1 |  |
| codex-luna | 13 |  | 2 | 2 |  |  |  |  | 1 |
| gx-only | 7 |  | 12 |  |  |  |  |  |  |
| toolsonly-luna |  | 4 | 7 | 1 |  |  | 2 |  | 1 |
