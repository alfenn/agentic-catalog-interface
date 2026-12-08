## Held-out matrix

- plan digest `ebba5f6d92b9e9fac284b010b9f0301d225ce7e201ce18c965dd1079109102b4`, 224 planned slots, 224 trials replayed offline, 0 mismatches
- ledger total $4.3878 of $139.65 ceiling

| project | condition | planned | completed | failed | infra | missing | reward=1 | attempts |
|---|---|---|---|---|---|---|---|---|
| helixops_saas | ci-rules | 14 | 14 | 0 | 0 | 0 | 5 | 14 |
| helixops_saas | codex-luna | 14 | 14 | 0 | 0 | 0 | 6 | 14 |
| helixops_saas | codex-sol | 14 | 14 | 0 | 0 | 0 | 9 | 14 |
| helixops_saas | gx-only | 14 | 14 | 0 | 0 | 0 | 5 | 14 |
| helixops_saas | steward-eager-luna | 14 | 13 | 1 | 0 | 0 | 4 | 14 |
| helixops_saas | steward-selective-luna | 14 | 14 | 0 | 0 | 0 | 7 | 14 |
| airbnb | steward-selective-luna | 14 | 12 | 2 | 0 | 0 | 7 | 14 |
| helixops_saas | steward-selective-sol | 14 | 13 | 1 | 0 | 0 | 10 | 14 |
| helixops_saas | steward-toolsonly-luna | 14 | 13 | 1 | 0 | 0 | 4 | 14 |
| airbnb | steward-toolsonly-luna | 14 | 11 | 3 | 0 | 0 | 5 | 14 |
| airbnb | ci-rules | 14 | 14 | 0 | 0 | 0 | 5 | 14 |
| airbnb | codex-luna | 14 | 14 | 0 | 0 | 0 | 3 | 14 |
| airbnb | gx-only | 14 | 14 | 0 | 0 | 0 | 4 | 14 |
| airbnb | steward-eager-luna | 14 | 14 | 0 | 0 | 0 | 9 | 14 |
| airbnb | steward-selective-sol | 14 | 14 | 0 | 0 | 0 | 10 | 14 |
| airbnb | codex-sol | 14 | 14 | 0 | 0 | 0 | 6 | 14 |

### Agent health

| arm | trials | mean turns | mean tool calls | sandbox errors | unhealthy | empty/failed (info) | flags |
|---|---|---|---|---|---|---|---|
| ci-rules | 28 | - | 0.0 | 0 | - | - | none |
| codex-luna | 28 | 6.1 | 5.2 | 0 | 0 | 1 | none |
| codex-sol | 28 | 7.1 | 9.6 | 0 | 0 | 0 | none |
| gx-only | 28 | - | 0.0 | 0 | - | - | none |
| steward-eager-luna | 28 | - | 0.0 | 0 | - | - | none |
| steward-selective-luna | 28 | - | 0.0 | 0 | - | - | none |
| steward-selective-sol | 28 | - | 0.0 | 0 | - | - | none |
| steward-toolsonly-luna | 28 | - | 0.0 | 0 | - | - | none |

Informational (results, not broken agents): Codex trials with an empty plan on a faulty task or a non-completed model-side status:
- t_cbd6610f6335__codex-luna__r1: empty plan on a task that is not clean

Problems: none
