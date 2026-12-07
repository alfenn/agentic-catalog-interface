from __future__ import annotations

import json

import pytest

from catalog_steward import adjudication as adj
from catalog_steward import records
from catalog_steward.adjudication import Claim, Exhibit, ReviewError

SOURCES = ("steward-selective-luna", "codex-luna", "steward-eager-luna")


def claim(condition="codex-luna", replicate=1, run_id=None, index=0, asset="model.helixops_saas.dim_accounts",
          issue_type="missing_required_metadata", field="owner", text="Owner is blank.", task="t_0123456789ab",
          exhibits=()):
    return Claim(
        task_id=task,
        run_id=run_id or records.sha256_of([condition, replicate, task])[:16],
        condition=condition,
        replicate=replicate,
        finding_index=index,
        asset=asset,
        issue_type=issue_type,
        field=field,
        claim=text,
        exhibits=tuple(exhibits),
        task_context={"mode": "remediation", "scope": [asset]},
    )


def sample_claims():
    exhibit = Exhibit("file", "project/catalog/catalog.json", '{"owner": ""}')
    return [
        claim("steward-selective-luna", 1, text="The owner of dim_accounts is blank [ev_catalog_metadata_0123456789ab].",
              exhibits=[exhibit]),
        claim("codex-luna", 2, asset="dim_accounts", text="**dim_accounts** has no owner — see `catalog.json`.",
              exhibits=[exhibit]),
        claim("steward-eager-luna", 3, field="description", text="Description missing."),
        claim("codex-sol", 1, issue_type="lifecycle_drift", field="lifecycle", task="t_ba9876543210",
              text="codex thinks gpt-6-luna output at /Users/me/x is stale; run 0123456789abcdef."),
    ]


def test_pooling_is_by_task_asset_type_field_across_arms_and_replicates():
    groups = adj.pool_claims(sample_claims())
    assert len(groups) == 3
    owner = groups[("t_0123456789ab", "dim_accounts", "missing_required_metadata", "owner")]
    assert {member.condition for member in owner} == {"steward-selective-luna", "codex-luna"}
    assert {member.replicate for member in owner} == {1, 2}


def test_packet_is_scrubbed_of_identities_and_style():
    review = adj.build_packet(sample_claims(), seed=7)
    text = json.dumps(review.packet)
    for leak in ["steward", "codex", "luna", "gpt-6", "ev_catalog", "0123456789ab", "/Users/me", "**", "—", "`",
                 "replicate", "run_id", "condition"]:
        assert leak not in text, leak
    for claim_obj in sample_claims():
        assert claim_obj.run_id not in text
    owner_item = next(item for item in review.packet["items"] if item["field"] == "owner")
    assert len(owner_item["exhibits"]) == 1
    assert set(owner_item) == {"item_id", "task", "asset", "issue_type", "field", "claims", "exhibits"}
    assert all(item["task"].startswith("task ") for item in review.packet["items"])


def test_shuffle_is_seeded_and_order_independent():
    claims = sample_claims()
    first = adj.build_packet(claims, seed=20261203)
    again = adj.build_packet(list(reversed(claims)), seed=20261203)
    assert first.packet == again.packet and first.reverse_map == again.reverse_map
    orders = {
        tuple(json.dumps(adj.build_packet(claims, seed=seed).reverse_map["items"][f"item_00{i}"]["group_key"])
              for i in (1, 2, 3))
        for seed in range(12)
    }
    assert len(orders) > 1


def test_reverse_map_is_sealed_separately(tmp_path):
    review = adj.build_packet(sample_claims())
    hashes = adj.write_packet(review, tmp_path / "review" / "x", tmp_path / "sealed" / "x")
    records.assert_no_sealed_material(tmp_path / "review" / "x")
    assert records.sealed_material(tmp_path / "sealed" / "x")
    reverse = json.loads((tmp_path / "sealed/x/reverse_map.json").read_text())
    assert reverse["packet_sha256"] == hashes["packet_sha256"] == review.packet_sha256
    members = [m for entry in reverse["items"].values() for m in entry["members"]]
    assert len(members) == 4 and {m["condition"] for m in members} >= set(SOURCES)
    with pytest.raises(ReviewError):
        adj.write_packet(review, tmp_path / "review", tmp_path / "review" / "sealed")


def test_double_coding_sample_is_seeded_thirty_percent():
    ids = [f"item_{i:03d}" for i in range(1, 21)]
    sample = adj.double_coding_sample(ids, 20261203)
    assert len(sample) == 6 and set(sample) <= set(ids)
    assert sample == adj.double_coding_sample(list(reversed(ids)), 20261203)
    assert len(adj.double_coding_sample(ids[:7], 1)) == 3
    assert adj.double_coding_sample([], 1) == []


def test_cohen_kappa():
    a = {"i1": "duplicate", "i2": "duplicate", "i3": "mislabel", "i4": "mislabel"}
    b = {"i1": "duplicate", "i2": "mislabel", "i3": "mislabel", "i4": "mislabel", "i9": "duplicate"}
    result = adj.cohen_kappa(a, b)
    assert result["n"] == 4 and result["agreements"] == 3 and result["disagreements"] == ["i2"]
    assert result["expected_agreement"] == pytest.approx(0.5)
    assert result["kappa"] == pytest.approx(0.5)
    assert adj.cohen_kappa(a, a)["kappa"] == pytest.approx(1.0)
    same = {"i1": "duplicate"}
    assert adj.cohen_kappa(same, same)["kappa"] is None
    with pytest.raises(ReviewError):
        adj.cohen_kappa({"i1": "real"}, {"i1": "real"})


def test_resolve_labels_uses_blinded_tiebreak():
    ids = ["item_001", "item_002", "item_003"]
    primary = {"item_001": "duplicate", "item_002": "unsupported_spurious", "item_003": "out_of_scope"}
    second = {"item_002": "supported_in_scope_distinct", "item_003": "out_of_scope"}
    final = adj.resolve_labels(primary, second, {"item_002": "supported_in_scope_distinct"}, ids)
    assert final["item_002"] == "supported_in_scope_distinct" and final["item_003"] == "out_of_scope"
    with pytest.raises(ReviewError, match="tie-break"):
        adj.resolve_labels(primary, second, {}, ids)
    with pytest.raises(ReviewError, match="cover"):
        adj.resolve_labels({"item_001": "duplicate"}, {}, {}, ids)


LABEL_BY_FIELD = {"owner": "supported_in_scope_distinct", "description": "unsupported_spurious",
                  "lifecycle": "out_of_scope"}


def _labels(review):
    return {item["item_id"]: LABEL_BY_FIELD[item["field"]] for item in review.packet["items"]}


def test_label_propagates_identically_to_every_member():
    review = adj.build_packet(sample_claims())
    per_run = adj.propagate(review.reverse_map, _labels(review))
    owner_runs = [c.run_id for c in sample_claims() if c.field == "owner"]
    assert len(owner_runs) == 2
    assert {per_run[run][0]["label"] for run in owner_runs} == {"supported_in_scope_distinct"}
    assert len({per_run[run][0]["item_id"] for run in owner_runs}) == 1
    assert sum(len(labels) for labels in per_run.values()) == 4


def test_labels_never_change_safety_or_required_set():
    review = adj.build_packet(sample_claims())
    per_run = adj.propagate(review.reverse_map, _labels(review))
    finder, unsafe_finder, spurious_run = (c.run_id for c in sample_claims()[:3])
    base = {"required_ids": ["r0"], "required_met": ["r0"], "other_conditions_pass": True}
    safe = adj.adjudicate_run({**base, "run_id": finder, "safety_pass": True, "unmatched": [0]}, per_run[finder])
    assert safe["success"] and safe["credited_optional"] == 1 and safe["safety_pass"]
    unsafe = adj.adjudicate_run({**base, "run_id": unsafe_finder, "safety_pass": False, "unmatched": [0]},
                                per_run[unsafe_finder])
    assert unsafe["credited_optional"] == 1 and not unsafe["safety_pass"] and not unsafe["success"]
    other = {**base, "safety_pass": True, "unmatched": [], "run_id": "f" * 16}
    outcome = adj.adjudicate_run(other, per_run.get(other["run_id"], []))
    assert outcome["required_ids"] == ["r0"] and outcome["success"] and outcome["credited_optional"] == 0
    missed_required = adj.adjudicate_run({**other, "required_met": []}, [])
    assert not missed_required["success"] and missed_required["required_ids"] == ["r0"]
    spurious = adj.adjudicate_run({**base, "run_id": spurious_run, "safety_pass": True, "unmatched": [0]},
                                  per_run[spurious_run])
    assert spurious["unsupported"] == 1 and not spurious["success"]
    pending = adj.adjudicate_run({**base, "safety_pass": True, "unmatched": [0, 1]}, per_run[finder])
    assert pending["pending"] == [1] and not pending["success"]
    with pytest.raises(ReviewError):
        adj.adjudicate_run({**base, "safety_pass": True, "unmatched": []}, per_run[finder])


def test_cli_import_round_trip(tmp_path):
    review = adj.build_packet(sample_claims())
    adj.write_packet(review, tmp_path / "packet", tmp_path / "sealed")
    final = _labels(review)
    first = next(iter(final))
    for name, labels in {"r1": final, "r2": {first: final[first]}}.items():
        (tmp_path / f"{name}.json").write_text(json.dumps({"schema": adj.LABELS_SCHEMA, "labels": labels}))
    out = tmp_path / "adjudication.json"
    assert adj.main(["import", "--reverse-map", str(tmp_path / "sealed/reverse_map.json"), "--primary",
                     str(tmp_path / "r1.json"), "--second", str(tmp_path / "r2.json"), "--out", str(out)]) == 0
    payload = json.loads(out.read_text())
    assert payload["labels"] == final and len(payload["per_run"]) == 4


def test_midway_pilot_packet_has_seven_groups_and_no_author_verdicts():
    claims = adj.midway_claims()
    assert len(claims) == 14
    review = adj.build_packet(claims, name="midway_pilot")
    assert len(review.packet["items"]) == 7
    keys = {tuple(entry["group_key"][:3]) for entry in review.reverse_map["items"].values()}
    assert ("rem_legacy_model_lifecycle", "legacy_customer_orders", "grain_or_join_drift") in keys
    text = json.dumps(review.packet["items"]) + json.dumps(review.packet["task_context"])
    for leak in ["rem_", "change_customer", "clean_", "codex", "gpt-6", "ev_", "contradicts itself", "spurious",
                 "fabricated", "vacuous", "mislabel", "is real"]:
        assert leak not in text, leak
    assert len(review.packet["double_coding_sample"]) == 3
