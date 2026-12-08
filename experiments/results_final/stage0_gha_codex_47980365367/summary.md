## Held-out matrix

- plan digest `c2e50522e71d7382346c8ae8144eb8c0c5e72c31eb754977cbfb504e0ac1d2d4`, 20 planned slots, 20 trials replayed offline, 0 mismatches
- ledger total $0.9842 of $142.81 ceiling

| project | condition | planned | completed | failed | infra | missing | reward=1 | attempts |
|---|---|---|---|---|---|---|---|---|
| airbnb | codex-luna | 5 | 4 | 1 | 0 | 0 | 1 | 5 |
| helixops_saas | codex-luna | 5 | 5 | 0 | 0 | 0 | 1 | 5 |
| helixops_saas | codex-sol | 5 | 5 | 0 | 0 | 0 | 2 | 5 |
| airbnb | codex-sol | 5 | 5 | 0 | 0 | 0 | 1 | 5 |

### Agent health

| arm | trials | mean turns | mean tool calls | sandbox errors | unhealthy | flags |
|---|---|---|---|---|---|---|
| codex-luna | 10 | 5.7 | 4.6 | 0 | 2 | none |
| codex-sol | 10 | 6.9 | 10.8 | 0 | 0 | none |

Problems: 
- a ledger has unknown-cost turns; reconcile with matrix_budget reconcile
- 2 Codex trial(s) failed the agent-health checks
