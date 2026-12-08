## Held-out matrix

- plan digest `4faf9beb269d492060aac7f4e048c3049d60071029f33953be89034089a07d47`, 112 planned slots, 112 trials replayed offline, 0 mismatches
- ledger total $2.1649 of $141.82 ceiling

| project | condition | planned | completed | failed | infra | missing | reward=1 | attempts |
|---|---|---|---|---|---|---|---|---|
| airbnb | ci-rules | 7 | 7 | 0 | 0 | 0 | 3 | 7 |
| helixops_saas | codex-luna | 7 | 7 | 0 | 0 | 0 | 2 | 7 |
| airbnb | codex-sol | 7 | 7 | 0 | 0 | 0 | 3 | 7 |
| helixops_saas | gx-only | 7 | 7 | 0 | 0 | 0 | 2 | 7 |
| airbnb | steward-eager-luna | 7 | 7 | 0 | 0 | 0 | 4 | 7 |
| airbnb | steward-selective-luna | 7 | 4 | 3 | 0 | 0 | 2 | 7 |
| airbnb | steward-selective-sol | 7 | 7 | 0 | 0 | 0 | 7 | 7 |
| airbnb | steward-toolsonly-luna | 7 | 7 | 0 | 0 | 0 | 5 | 7 |
| helixops_saas | ci-rules | 7 | 7 | 0 | 0 | 0 | 2 | 7 |
| airbnb | codex-luna | 7 | 7 | 0 | 0 | 0 | 1 | 7 |
| helixops_saas | steward-eager-luna | 7 | 6 | 1 | 0 | 0 | 5 | 7 |
| helixops_saas | codex-sol | 7 | 7 | 0 | 0 | 0 | 3 | 7 |
| helixops_saas | steward-selective-luna | 7 | 7 | 0 | 0 | 0 | 4 | 7 |
| helixops_saas | steward-toolsonly-luna | 7 | 5 | 2 | 0 | 0 | 3 | 7 |
| airbnb | gx-only | 7 | 7 | 0 | 0 | 0 | 1 | 7 |
| helixops_saas | steward-selective-sol | 7 | 7 | 0 | 0 | 0 | 5 | 7 |

### Agent health

| arm | trials | mean turns | mean tool calls | sandbox errors | unhealthy | empty/failed (info) | flags |
|---|---|---|---|---|---|---|---|
| ci-rules | 14 | - | 0.0 | 0 | - | - | none |
| codex-luna | 14 | 5.4 | 4.3 | 0 | 0 | 1 | none |
| codex-sol | 14 | 6.9 | 10.0 | 0 | 0 | 0 | none |
| gx-only | 14 | - | 0.0 | 0 | - | - | none |
| steward-eager-luna | 14 | - | 0.0 | 0 | - | - | none |
| steward-selective-luna | 14 | - | 0.0 | 0 | - | - | none |
| steward-selective-sol | 14 | - | 0.0 | 0 | - | - | none |
| steward-toolsonly-luna | 14 | - | 0.0 | 0 | - | - | none |

Informational (results, not broken agents): Codex trials with an empty plan on a faulty task or a non-completed model-side status:
- t_e00968c6c092__codex-luna__r1: empty plan on a task that is not clean

Problems: none
