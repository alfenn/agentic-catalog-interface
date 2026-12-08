# Historical offline regrade

`historical-regrade.yml` is manual, model-free, and independent of the live matrix concurrency group.
It never receives a model key or launches an agent. It downloads only the `heldout-combined` artifact from
explicit, completed `alfenn/agentic-catalog-interface` `heldout-matrix.yml` run IDs; GitHub's SHA-256
artifact digest and ZIP paths are checked before extracting. The corrected release, task package, image
digest, verifier archive, candidate seal and grader runtime are pinned. An absent digest or an unexpected
runtime is a hard failure, not an invitation to assume equivalence.

Commit a manifest with one exact accepted source record per slot:

```json
{
  "schema": "historical-regrade-slots/1",
  "slots": [
    {
      "source_run_id": 123,
      "run_id": "0123456789abcdef",
      "condition": "codex-luna",
      "replicate": 1,
      "project": "airbnb",
      "task_id": "t_example"
    }
  ]
}
```

Once the workflow exists on the default branch, run:

```sh
gh workflow run historical-regrade.yml --ref <branch> \
  -f source_runs=123,456 -f slot_manifest=path/to/manifest.json
```

The manifest is a filter, not a staleness override. It rejects duplicate requested slots, conflicting
accepted records and mismatched IDs. Existing fingerprint decisions apply unchanged: `reuse`, `regrade`
or `rerun`. Missing legacy fingerprints require rerun/manual handling; no exceptions are stamped.
Regrades require intact bundle hashes and protected-snapshot/1 evidence, with no applied owner audit
and no owner-value change between hash-verified snapshots. Applied-owner, unknown evidence derivation,
or inconsistent snapshots require manual audit regeneration, never silent reuse. The artifact contains
only linked regrade records, source artifact digest receipts, and a per-slot accounting/diff report; it
does not include the downloaded raw trials. A secret-pattern scan runs before publication. `rerun`
decisions make the workflow fail while preserving the report for review.
