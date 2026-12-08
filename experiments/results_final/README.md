# Held-out results (stage 0, provisional)

| Directory | GitHub run | Contents |
|---|---|---|
| `stage0_gha_47973629147/` | 47973629147 | Steward and deterministic arms on `heldout_first10.json`. Its Codex rows are infra_error (Codex binary missing) and are superseded. |
| `stage0_gha_codex_47980365367/` | 47980365367 | Codex arms on `heldout_first10.json`, canary first. `t_33e43a00a706__codex-luna__r1` (stream disconnect, scored invalid_final before the classification fix) is superseded. |
| `stage0_gha_codex_47983257233/` | 47983257233 | Rerun of `t_33e43a00a706__codex-luna__r1`. |

Run 47977544242 is excluded: every Codex command failed in the sandbox (bwrap namespaces). See the protocol Deviations.

All stage-0 rewards come from the verifier before the owner-evidence fix. They must be regraded with `python -m catalog_steward.fingerprints regrade` once the fixed verifier lands, and they stay provisional until then.
