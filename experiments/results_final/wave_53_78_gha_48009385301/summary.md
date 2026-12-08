## Held-out matrix

- plan digest `6f24492ec16eed97e6af46e8c4fd5c6c61fd6b057a8f7cb892a65651eb0a4c1c`, 208 planned slots, 208 trials replayed offline, 0 mismatches
- ledger total $4.1901 of $135.26 ceiling

| project | condition | planned | completed | failed | infra | missing | reward=1 | attempts |
|---|---|---|---|---|---|---|---|---|
| helixops_saas | ci-rules | 13 | 13 | 0 | 0 | 0 | 3 | 13 |
| airbnb | codex-luna | 13 | 13 | 0 | 0 | 0 | 2 | 13 |
| helixops_saas | codex-sol | 13 | 13 | 0 | 0 | 0 | 3 | 13 |
| airbnb | codex-sol | 13 | 13 | 0 | 0 | 0 | 5 | 13 |
| airbnb | gx-only | 13 | 13 | 0 | 0 | 0 | 2 | 13 |
| helixops_saas | gx-only | 13 | 13 | 0 | 0 | 0 | 4 | 13 |
| helixops_saas | steward-eager-luna | 13 | 11 | 2 | 0 | 0 | 6 | 13 |
| airbnb | steward-selective-luna | 13 | 12 | 1 | 0 | 0 | 5 | 13 |
| helixops_saas | steward-selective-sol | 13 | 13 | 0 | 0 | 0 | 8 | 13 |
| helixops_saas | steward-toolsonly-luna | 13 | 12 | 1 | 0 | 0 | 4 | 13 |
| airbnb | steward-toolsonly-luna | 13 | 11 | 2 | 0 | 0 | 4 | 13 |
| helixops_saas | codex-luna | 13 | 13 | 0 | 0 | 0 | 4 | 13 |
| airbnb | steward-eager-luna | 13 | 12 | 1 | 0 | 0 | 6 | 13 |
| helixops_saas | steward-selective-luna | 13 | 13 | 0 | 0 | 0 | 7 | 13 |
| airbnb | steward-selective-sol | 13 | 13 | 0 | 0 | 0 | 10 | 13 |
| airbnb | ci-rules | 13 | 13 | 0 | 0 | 0 | 5 | 13 |

### Agent health

| arm | trials | mean turns | mean tool calls | sandbox errors | unhealthy | empty/failed (info) | flags |
|---|---|---|---|---|---|---|---|
| ci-rules | 26 | - | 0.0 | 0 | - | - | none |
| codex-luna | 26 | 5.8 | 5.0 | 0 | 0 | 3 | none |
| codex-sol | 26 | 7.3 | 10.0 | 0 | 0 | 0 | none |
| gx-only | 26 | - | 0.0 | 0 | - | - | none |
| steward-eager-luna | 26 | - | 0.0 | 0 | - | - | none |
| steward-selective-luna | 26 | - | 0.0 | 0 | - | - | none |
| steward-selective-sol | 26 | - | 0.0 | 0 | - | - | none |
| steward-toolsonly-luna | 26 | - | 0.0 | 0 | - | - | none |

Informational (results, not broken agents): Codex trials with an empty plan on a faulty task or a non-completed model-side status:
- t_33a2cf0d8da1__codex-luna__r1: empty plan on a task that is not clean
- t_643e86dad52b__codex-luna__r1: empty plan on a task that is not clean
- t_7019aee4c92c__codex-luna__r1: empty plan on a task that is not clean

Problems: none
