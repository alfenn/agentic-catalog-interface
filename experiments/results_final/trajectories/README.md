# Raw held-out trajectories

This archive contains the original JSONL transcripts from accepted model trials, grouped by GitHub Actions run ID, evaluation arm, and task ID. Use `manifest.json` to find the original artifact member, trial run ID, and SHA-256 of each file. The transcript bytes match the hashes in the corresponding trial records.

- Steward files contain `steward/transcript.jsonl` from the trial's trusted artifacts.
- Codex files contain `codex_events.jsonl` from the trial's trusted artifacts.
- Deterministic baselines have no model transcript. Infrastructure failures and superseded attempts are excluded; the replacement Codex Luna trial is archived under run `47983257233`.

This snapshot covers 78 tasks across six model arms. It is a transcript archive, not a new result set or a copy of the full Harbor artifacts. Verifier bundles, workspace snapshots, answer keys, and other trial files are not part of this archive. See the [results index](../README.md) for scores and the [trajectory analysis](../../analysis/stage0/ANALYSIS.md) for normalized records and figures.
