## Held-out matrix

- plan digest `62be1a15bbb12fc096061fb5c463d41dd61f42898d8c76e433a671c2779daa27`, 48 planned slots, 48 trials replayed offline, 0 mismatches
- ledger total $2.2802 of $112.00 ceiling

| project | condition | planned | completed | failed | infra | missing | reward=1 | attempts |
|---|---|---|---|---|---|---|---|---|
| airbnb | codex-luna | 12 | 12 | 0 | 0 | 0 | 2 | 12 |
| helixops_saas | codex-sol | 12 | 12 | 0 | 0 | 0 | 4 | 12 |
| helixops_saas | codex-luna | 12 | 12 | 0 | 0 | 0 | 2 | 12 |
| airbnb | codex-sol | 12 | 12 | 0 | 0 | 0 | 4 | 12 |

### Agent health

| arm | trials | mean turns | mean tool calls | sandbox errors | unhealthy | empty/failed (info) | flags |
|---|---|---|---|---|---|---|---|
| codex-luna | 24 | 6.0 | 5.0 | 0 | 0 | 2 | none |
| codex-sol | 24 | 6.7 | 9.3 | 0 | 0 | 0 | none |

Informational (results, not broken agents): Codex trials with an empty plan on a faulty task or a non-completed model-side status:
- t_b669ba690b34__codex-luna__r1: empty plan on a task that is not clean
- t_d1e2478a08d8__codex-luna__r1: empty plan on a task that is not clean

Problems: none
