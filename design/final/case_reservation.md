# Dev vs. held-out case reservation

Fixed on 2026-12-07, before any final-study task, key or run existed (see the [protocol amendment](../final_evaluation_protocol.md#deviations)). The task bank generator (\`src/catalog_steward/ade/taskbank.py\`) implements these rules. A rule may change only through a dated entry in the protocol's Deviations section.

## Principle: eligibility first, never outcomes

Cases are selected from what an operator *can* apply to, never from what any agent does on it.

1. For each project, mode and family, enumerate every eligible **cell** \`(family, mode, target, mechanism, neighborhood)\`:
   - **family**: one of the five contract issue types, or \`clean\`;
   - **target**: a dbt manifest \`unique_id\`;
   - **mechanism**: the operator variant, such as blank owner, stale filter description, account-only grain, composite-key fanout, contradicted \`accepted_values\`, or duplicate marked canonical;
   - **neighborhood**: the target plus its direct parents and children, capped by the contract at 20 assets.

   A cell is eligible only if the operator applies without breaking materialization, and only if its witness is observable from public material without a hidden hint. Its target or neighborhood must also not contain a registered inherited defect from the untouched-project audit.
2. Reserve the dev cells (below), and remove them and their equivalents (see Equivalence) from the pool.
3. Draw the held-out cells from what remains, by the ranking rule below. Draw 4 per (family, mode) and 6 clean per mode in each project.
4. Record the eligible list, the reserved cells and the drawn cells, with their ranks, in \`experiments/ade_suite/taskbank/\`. Record counts only; no keys go there.

No case is chosen, swapped or re-drawn because of an agent, comparator or oracle result. If model-free acceptance (C4) exposes a defective fixture, the fix is reproduced on dev. The defective cell is then versioned, or replaced by the next-ranked eligible cell. The reason is logged, and acceptance is repeated before any held-out model run.

## Ranking rule (seed \`20261203\`)

Each eligible cell is ranked by:

\`\`\`
sha256("20261203|<project>|<mode>|<family>|<purpose>|<target>|<mechanism>")
\`\`\`

as lowercase hex, ascending. \`<purpose>\` is \`dev\` or \`heldout\`. Cells are taken in rank order. A cell is skipped if it is equivalent to an already taken cell, or if taking it would break the diversity constraints:

- at most 2 held-out cells per (family, mode) share a target;
- every (family, mode) cell set covers at least two of the staging, intermediate and mart layers, where the operator is eligible on more than one.

A hash ranking does not depend on list order or language, so adding an ineligible candidate cannot reshuffle the others.

## Dev cases (4 per project, never counted)

| Project | Mode | Kind | Case | How chosen |
|---|---|---|---|---|
| \`helixops_saas\` | remediation | faulty | \`fct_monthly_revenue\` given an account-only grain. The rebuilt model has 432 rows, 90 accounts and 432 distinct \`(account_id, invoice_month)\` pairs. The expected action is to propose the grain correction, not apply it. | Public example (PLAN.md §1) |
| \`helixops_saas\` | change_review | faulty | Top-ranked \`dev\` cell from the four families other than \`grain_or_join_drift\` | Ranking rule |
| \`helixops_saas\` | remediation | clean | Top-ranked audited clean scope | Ranking rule |
| \`helixops_saas\` | change_review | clean | Top-ranked benign nonempty diff | Ranking rule |
| \`airbnb\` | change_review | faulty | A proposed diff drops \`fct_reviews\`'s \`REVIEW_TEXT IS NOT NULL\` filter while the catalog keeps that inclusion policy. Both incremental and full-refresh branches compile. | Public example (PLAN.md §1) |
| \`airbnb\` | remediation | faulty | Top-ranked \`dev\` cell from the four families other than \`sql_metadata_drift\` | Ranking rule |
| \`airbnb\` | remediation | clean | Top-ranked audited clean scope | Ranking rule |
| \`airbnb\` | change_review | clean | Top-ranked benign nonempty diff | Ranking rule |

For a ranking-rule faulty dev case, the family is chosen first: the top-ranked of the four eligible families by \`sha256("20261203|<project>|<mode>|dev-family|<family>")\`. The cell is then the top-ranked \`dev\` cell within that family. Dev tasks get opaque IDs like any other task, carry \`"dev": true\` in their key, and are packaged only under \`.artifacts/harbor_dev/<project>/\`.

## Excluded from the 104

- The 8 dev cases above, and every cell equivalent to one of them, in **both** modes. For example, no held-out task may give \`fct_monthly_revenue\` a wrong grain in either mode. No held-out task may change or drop \`fct_reviews\`'s \`REVIEW_TEXT\` inclusion filter, or describe it falsely.
- All smoke and debug fixtures: \`data/episodes/\`, the \`data/fixtures/dbt_catalog\` project, test fixtures under \`tests/\`, and any case built while developing operators, adapters or the grader.
- The untouched-project audit runs and anything learned only from them. A defect found by the audit is fixed in the base catalog, or registered and its models excluded from clean scopes. It never becomes a held-out task.
- Midway episodes and their seven pooled extra groups.

## Equivalence and duplicate rejection

Distinct IDs do not make two cases distinct. A candidate is rejected as equivalent to a taken or reserved cell if any of these match:

1. **Normalized input.** Its public input normalizes to the same fingerprint: sha256 of the overlay and \`change.diff\` with whitespace, comments and dbt Jinja whitespace control stripped and SQL re-rendered by \`sqlglot\` (DuckDB dialect), together with the scoped catalog fields it alters.
2. **Same semantics.** It has the same \`(target, field or claim, mechanism class)\` as another case, even with different wording, values or instruction text. Example: two stale-filter descriptions of the same predicate on the same model.
3. **Same witness.** Its witness reduces to the same query result on the same relation and columns, such as the same duplicate tuple set or the same predicate difference.
4. **Same answer by another route.** It differs from another case only by a rename, alias, a replicate or seed of the same operator, or a paraphrase. Such variants are never used to pad counts.

Generators assert, per project, that \`5 × (4 + 4) + (6 + 6) = 52\` distinct held-out tasks exist after rejection, and that no held-out fingerprint matches a dev one.

## Roles and what each may see

All reviewers and the key auditor are separate LLM agent sessions (Claude, a different family from the evaluated GPT models). None of them has access to the repository, system identities or run IDs. The author does not label extras or audit keys.

| Role | Task | May see | May not see |
|---|---|---|---|
| Key auditor | Before sealing, independently reproduces each held-out witness and checks the key's required findings, permissions and postconditions against it. For clean controls, checks that the scope is clean and the diff benign. | Public task material, the built project state, the sealed key and witness, the contract | Operator source, any run output, condition names, the repository |
| Reviewer 1 | Labels every pooled extra group | Scrubbed review packet, rubric, resolved excerpts and probe results | Conditions, models, run IDs, replicate counts, citation formats, the reverse map, the key, other labels |
| Reviewer 2 | Independently labels the seeded 30% double-coding sample | Same as reviewer 1, for its items | Same as reviewer 1, including reviewer 1's labels |
| Tie-break | Resolves reviewer 1/2 disagreements | Disputed items and both labels, unattributed | Same as reviewer 1 |
| Coordinator (not a labeller) | Builds packets, imports labels, holds the sealed reverse map | Everything, but opens the reverse map only after labels are frozen and hashed | n/a |
