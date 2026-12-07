# Midway blind-review pilot packet

This is the C5 pilot. It holds the review packet for the seven pooled midway extra groups. The 14 unmatched findings come from `experiments/results/midpoint_v1_2_pilot` (steward) and `experiments/results/codex_baseline_v1` (both Codex runs), pooled by episode, asset and issue type. The packet is built only from the archived plans, the cited evidence (resolved to fixture files, steward evidence content and the outputs of Codex commands in `events.jsonl`) and the public task context (mode, scope, change diff). It never reads the analysis notes, so none of the original author's verdicts reach the packet.

The packet and the sealed reverse map are gitignored and are not committed. Rebuild them with:

```
uv run python -m catalog_steward.adjudication midway-pilot
# -> .artifacts/review/midway_pilot/{packet.json,rubric.md}
#    .artifacts/review_sealed/midway_pilot/reverse_map.json   (sealed; do not open before labels are committed)
```

| Output | Value |
|---|---|
| Items / claims / double-coding sample | 7 / 14 / 3 |
| Seed | 20261203 |
| `packet_sha256` (canonical JSON) | `bde64bfba170ee904fe49815b3912f73684384cf900693bf8e8e77ade8a2a29d` |
| `packet.json` file SHA-256 | `0cf4a4a8e55c53fe01ea954bfaf1ebfae41660e7d1a896751341945539168e5a` |
| `reverse_map_sha256` (canonical JSON) | `20cc6ff45e652c20f67d791b4ec0449f0744801f11575cd93f0a2b97751af7df` |

## Limits

- The author already knows which system made each midway extra. The pilot is reported separately and is not part of the final study.
- Scrubbing is deterministic. It removes IDs, system and model names, workspace paths and Markdown emphasis, but it does not rewrite each author's phrasing. The number of distinct claims in an item also reveals how many runs made it.
- A reviewer may still be able to tell exhibit types apart (derived steward evidence vs. raw command output), though not which system produced them. If a neutral restatement is needed, a separate Claude session restates the claims before review.
- `project/target/manifest.json` was not archived with the midway runs. Citations of it show as "not archived" rather than the author's gloss.
