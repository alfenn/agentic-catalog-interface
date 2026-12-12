## Held-out matrix

- plan digest `8943f531ed8d9047ca25759676493312c65c476ee6a653ddf105a6f7685649cd`, 56 planned slots, 56 trials replayed offline, 0 mismatches
- ledger total $2.7430 of $109.50 ceiling

| project | condition | planned | completed | failed | infra | missing | reward=1 | attempts |
|---|---|---|---|---|---|---|---|---|
| airbnb | codex-luna | 14 | 14 | 0 | 0 | 0 | 4 | 14 |
| helixops_saas | codex-luna | 14 | 14 | 0 | 0 | 0 | 6 | 14 |
| airbnb | codex-sol | 14 | 14 | 0 | 0 | 0 | 6 | 14 |
| helixops_saas | codex-sol | 14 | 14 | 0 | 0 | 0 | 7 | 14 |

### Agent health

| arm | trials | mean turns | mean tool calls | sandbox errors | unhealthy | empty/failed (info) | flags |
|---|---|---|---|---|---|---|---|
| codex-luna | 28 | 6.1 | 5.9 | 0 | 0 | 1 | none |
| codex-sol | 28 | 7.2 | 9.4 | 0 | 0 | 0 | none |

Informational (results, not broken agents): Codex trials with an empty plan on a faulty task or a non-completed model-side status:
- t_cbd6610f6335__codex-luna__r1: empty plan on a task that is not clean

Problems: none
