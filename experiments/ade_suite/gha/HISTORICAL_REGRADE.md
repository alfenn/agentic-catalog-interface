# Historical offline regrade

`historical-regrade.yml` is manual or release-triggered, model-free, and independent of the live matrix concurrency group.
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

## Explicit release-triggered regrades

Only a published release whose tag begins `heldout-verifier-` starts the release path. The workflow
checks out the **default branch**, not the release tag's code, then looks for the tracked file
`experiments/ade_suite/gha/release_manifests/<exact-release-tag>.json`. Missing, untracked,
malformed, mismatched or unsupported manifests fail closed. Other releases skip this job. The tracked
manifest pins exact source run IDs and artifact digests, every selected slot and run ID, the bundle tag
and package, verifier image digest and archive checksum, candidate seal checksum, and full grader
runtime commit. Values are validated before being used in a workflow output or environment variable.

The currently supported pin is the corrected C4 bundle. The guard supports only the known
`c4-no-applied-owner-v1` evidence-derivation case; future verifier or evidence derivations require
an explicitly reviewed implementation and new allowlisted pins, not merely a new manifest.

The smoke pointer manifest for `heldout-verifier-c4fix2-smoke-20261208` selects the existing single
trial from run 47983257233 and points to the already-published
`heldout-bundle-taskbank5-c4fix2-8a63d19f` assets. **Do not publish it before review and merge.**
Once the manifest and workflow are on the default branch, an authorized person can publish this
new pointer release without changing either existing bundle:

```sh
gh release create heldout-verifier-c4fix2-smoke-20261208 --repo alfenn/agentic-catalog-interface \
  --target main --title "Historical regrade smoke pointer" \
  --notes "Pointer to the default-branch tracked historical regrade smoke manifest."
```

Create/publish the release using an authorized human CLI or GitHub UI identity. Events created with
the workflow `GITHUB_TOKEN` generally do not trigger another workflow, so that token must not be
used to emit the pointer release. No new bundle assets are uploaded in the pointer release.
