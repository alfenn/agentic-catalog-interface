# Matched Harbor F2 dev pilot

Use both four-task **taskbank-5 dev** roots, their packer seals, and their
source `bank.json` files. Run from the clean checkout used to build the
verifier (`652a51f` for this candidate); the tooling can live in a separate
checkout. The same inputs, scoring implementation and runtime SHA must apply
to every arm. This script does not discover or launch held-out tasks.

```bash
cd "$PINNED_RUNTIME_CHECKOUT"
args=(
  --dataset "$PACKED_DEV/helixops_saas" --dataset "$PACKED_DEV/airbnb"
  --seal "$HELIXOPS_SEAL" --seal "$AIRBNB_SEAL"
  --bank "$BANK/helixops_saas/bank.json" --bank "$BANK/airbnb/bank.json"
  --runtime-sha 652a51f71e0a1abf702cdb60e053520cf4cb8618
  --verifier-id sha256:2e23053c043b4bf788a702cf9aee4c3ae30b1e58356aa46b6fbed4de7e9d2247
  --verifier-mapping "$PACKAGE/verifier-mapping.json" --verifier-files "$PACKAGE/verifier-files.json"
  --out "$NEW_F2_RECEIPTS_DIRECTORY"
)
f2() {
  uv run --locked --group harbor --group gx \
    python "$TOOLING_CHECKOUT/experiments/ade_suite/run_f2_dev.py" "$1" "${args[@]}" "${@:2}"
}
f2 plan
# Only once Docker is assigned to the pilot:
f2 deterministic
# Only with operator approval for the existing $200 OpenRouter key:
f2 steward --use-verified-existing-key --host-dotenv "$PROJECT_DOTENV"
f2 check
```

Use one `--seal` for both projects if they share a packer seal. `plan` and
`check` do not use Docker. The run is serial, with seeded project×mode
interleaving. The paid phase rechecks all deterministic receipts before
requesting a model, and refuses to reuse a previous paid ledger. Offline
replay must match both Harbor reward and the full grade per trial. The oracle
must score 1 without pending adjudication; empty plan scores 1 only on clean
tasks and nop always scores 0. Required-description reviews must remain in
the blind queue and cannot earn a reward before adjudication.

The paid phase uses one shared SQLite admission ledger capped at $2, with
reservations of $0.05 per Luna attempt and $0.75 per Sol attempt. Eight
older (pre-taskbank-5) selective-Luna dev traces cost $0.015914 total; the
largest trace repriced at the configured Sol rate ($2/M input, $10/M output)
is $0.379068. This is a reserve estimate, not a measured Sol price or a
whole-run limit. The pinned steward still checks its configured local
preflight eligibility floor ($0.25 Luna, $5.00 Sol) without enabling any
per-call abort. Admission, settlement, and unknown-spend stops use the shared
$2 ledger instead. The authorized key has a verified $200 provider limit.
The runner reads its metadata over HTTPS from OpenRouter and admits no new dev
attempt when observed key spend plus the dev headroom reaches $140, below the
authorized $150 ceiling. It saves only numeric key-usage metadata. The $2
shared dev ledger is not a provider-side cap: an admitted run can cost more
than its reservation, in which case stop and report. A paid failure or unknown
spend is not retried automatically.

The report never declares full F2 passed: live Codex remains disabled.
