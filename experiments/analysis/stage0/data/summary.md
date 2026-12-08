## Outcomes
| arm | pass /10 | seeded tasks | clean tasks | required detected | evidence kinds OK | required complete | pending extras | findings |
|---|---|---|---|---|---|---|---|---|
| eager-luna | 7 | 5/8 | 2/2 | 6/8 | 7/8 | 6/8 | 6 | 14 |
| selective-sol | 6 | 4/8 | 2/2 | 7/8 | 8/8 | 6/8 | 2 | 10 |
| ci-rules | 5 | 3/8 | 2/2 | 3/8 | 3/8 | 3/8 | 0 | 3 |
| selective-luna | 4 | 2/8 | 2/2 | 3/8 | 3/8 | 3/8 | 1 | 4 |
| codex-sol | 3 | 1/8 | 2/2 | 6/8 | 1/8 | 1/8 | 5 | 14 |
| codex-luna | 3 | 1/8 | 2/2 | 5/8 | 2/8 | 1/8 | 1 | 8 |
| gx-only | 2 | 0/8 | 2/2 | 4/8 | 0/8 | 0/8 | 0 | 6 |
| toolsonly-luna | 1 | 0/8 | 1/2 | 1/8 | 1/8 | 0/8 | 1 | 2 |

## Citation resolution
| arm | resolved | total | detail (kind,status) |
|---|---|---|---|
| eager-luna | 56 | 56 |  |
| selective-sol | 44 | 44 |  |
| ci-rules | 14 | 14 |  |
| selective-luna | 16 | 16 |  |
| codex-sol | 33 | 55 | {('file', 'resolved'): 31, ('command', 'unresolved'): 11, ('file', 'exists'): 11, ('command', 'resolved'): 2} |
| codex-luna | 13 | 26 | {('file', 'resolved'): 13, ('command', 'unresolved'): 6, ('file', 'exists'): 7} |
| gx-only | 14 | 14 |  |
| toolsonly-luna | 8 | 8 |  |

## Effort, errors, cost (per-trial means; counts are totals over 10 trials)
| arm | tool/shell calls | failed calls | rejected replies | validator-rejected finals | repeated calls | invalid final | USD | model calls | agent s |
|---|---|---|---|---|---|---|---|---|---|
| eager-luna | 0.1 | 0 | 4 | 2 | 0 | 0 | 0.0028 | 1.7 | 12.0 |
| selective-sol | 16.5 | 2 | 1 | 0 | 0 | 0 | 0.0601 | 17.6 | 45.3 |
| ci-rules | 0.0 | 0 | 0 | 0 | 0 | 0 | 0.0000 | 0.0 | 1.5 |
| selective-luna | 3.8 | 0 | 19 | 3 | 0 | 1 | 0.0020 | 6.9 | 17.6 |
| codex-sol | 10.8 | 13 | 0 | 0 | 1 | 0 | 0.0937 | 6.9 | 59.8 |
| codex-luna | 4.6 | 4 | 0 | 0 | 0 | 0 | 0.0038 | 5.7 | 18.7 |
| gx-only | 0.0 | 0 | 0 | 0 | 0 | 0 | 0.0000 | 0.0 | 7.2 |
| toolsonly-luna | 5.9 | 1 | 23 | 1 | 0 | 2 | 0.0019 | 9.2 | 23.3 |

## Effort distribution (% of actions)
| arm | inspect_catalog | read_sql_lineage | query_profile | propose_edit | verify | setup_other | n actions |
|---|---|---|---|---|---|---|---|
| eager-luna | 0% | 0% | 6% | 71% | 0% | 24% | 17 |
| selective-sol | 34% | 34% | 26% | 6% | 0% | 1% | 176 |
| ci-rules | 95% | 0% | 0% | 0% | 0% | 5% | 587 |
| selective-luna | 23% | 19% | 13% | 17% | 0% | 28% | 69 |
| codex-sol | 19% | 36% | 25% | 9% | 0% | 10% | 118 |
| codex-luna | 9% | 57% | 11% | 20% | 0% | 4% | 56 |
| gx-only | 3% | 0% | 32% | 5% | 0% | 60% | 367 |
| toolsonly-luna | 38% | 22% | 4% | 11% | 0% | 25% | 92 |

## Required-evidence-kind funnel (28 required kinds over 8 seeded tasks)
| arm | required | preloaded | obtained/seen | cited+verified | in matched finding |
|---|---|---|---|---|---|
| eager-luna | 28 | 26 | 26 | 27 | 21 |
| selective-sol | 28 | 0 | 28 | 28 | 25 |
| ci-rules | 28 | 0 | 0 | 11 | 11 |
| selective-luna | 28 | 0 | 14 | 10 | 10 |
| codex-sol | 28 | 0 | 28 | 13 | 9 |
| codex-luna | 28 | 0 | 27 | 10 | 7 |
| gx-only | 28 | 0 | 0 | 4 | 4 |
| toolsonly-luna | 28 | 0 | 10 | 5 | 3 |

## Failure categories (count of failed trials)
| arm | evidence_kinds_incomplete | invalid_final | missed_no_finding | pending_description_review | pending_extras | right_target_wrong_value_or_evidence | value_mismatch | wrong_asset | wrong_family_label |
|---|---|---|---|---|---|---|---|---|---|
| eager-luna |  |  |  | 1 | 1 |  |  |  | 1 |
| selective-sol |  |  |  | 1 | 2 |  | 1 |  |  |
| ci-rules |  |  | 5 |  |  |  |  |  |  |
| selective-luna |  | 1 | 4 |  | 1 |  |  |  |  |
| codex-sol | 5 |  |  |  |  | 1 |  | 1 |  |
| codex-luna | 4 |  | 1 | 1 |  |  |  |  | 1 |
| gx-only | 4 |  | 4 |  |  |  |  |  |  |
| toolsonly-luna |  | 2 | 5 |  |  |  | 1 |  | 1 |
