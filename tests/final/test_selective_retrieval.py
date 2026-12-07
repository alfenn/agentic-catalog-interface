"""D1/D2: eager / tools-only / selective share everything but initial evidence and retrieval."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from catalog_steward.contract import load_contract
from catalog_steward.final_steward import WRITE_POLICY, FinalSteward, run_steward_arm
from catalog_steward.llm import ScriptedLM
from catalog_steward.protocol import format_final
from catalog_steward.retrieval import RetrievalGate, RetrievalLog, ScopeResolver, build_scope_index
from tests.final.support import call, evidence_ids, final, final_workspace, finding, initial_ids, plan, uid


def _steward(episode: str, episode_cache: Path, tmp_path: Path, policy: str, **kwargs) -> FinalSteward:
    workspace = final_workspace(episode, episode_cache, tmp_path / f"ws_{policy}", **kwargs)
    steward = FinalSteward(workspace, policy, logs_dir=tmp_path / f"logs_{policy}")
    steward.prepare()
    return steward


def test_arms_share_tools_and_system_prompt_but_not_initial_evidence(episode_cache: Path, tmp_path: Path) -> None:
    stewards = {p: _steward("change_customer_orders_grain", episode_cache, tmp_path, p) for p in
                ("eager", "tools-only", "selective")}
    schemas = {p: json.dumps([t.schema() | {"handler": None} for t in s.gate.tools()], default=str, sort_keys=True)
               for p, s in stewards.items()}
    assert len(set(schemas.values())) == 1
    prompts = {s.system_prompt().replace(str(s.workspace_dir), "") for s in stewards.values()}
    assert len(prompts) == 1
    assert WRITE_POLICY in prompts.pop()
    summaries = {p: s.log.summary() for p, s in stewards.items()}
    assert summaries["tools-only"]["initial"]["items"] == 0
    assert summaries["selective"]["initial"]["items"] == 1
    eager_kinds = {item.kind for item in stewards["eager"].store.items}
    assert {"bounded_data_profile", "dbt_model_sql", "lineage"} <= eager_kinds
    assert summaries["eager"]["initial"]["bytes"] > 2 * summaries["selective"]["initial"]["bytes"]


def test_index_scores_changed_grain_and_declared_uniqueness(episode_cache: Path, tmp_path: Path) -> None:
    steward = _steward("change_customer_orders_grain", episode_cache, tmp_path, "selective")
    index = steward.index
    assert index["schema"] == "scope-index/1"
    top = index["candidates"][0]
    assert top["asset"] == uid("customer_orders")
    triggers = {t["trigger"]: t for t in top["triggers"]}
    grain = triggers["changed_grouping_or_declared_uniqueness"]
    assert {"tool": "probe_key", "asset": uid("customer_orders"), "columns": ["customer_id"]} in grain["next_reads"]
    assert any(h["asset"] == uid("customer_orders") and "group by" in h["hunk"] for h in index["change_hunks"])
    text = json.dumps(index)
    assert "completed_order_count" in text
    assert "sampled_rows" not in text and "distinct_count" not in text
    assert "expected_findings" not in text and "rem_" not in text and "change_customer" not in text


def test_selective_grain_case_fetches_key_evidence_and_logs_initial_fetched_cited(
    episode_cache: Path, tmp_path: Path
) -> None:
    workspace = final_workspace("change_customer_orders_grain", episode_cache, tmp_path / "ws")
    target = uid("customer_orders")
    script = [
        call("get_dbt_schema", asset=target, reason="declared unique test on customer_id"),
        call("get_sql_facts", asset=target, reason="changed grouping"),
        call("get_model_sql", asset=target, reason="required SQL evidence"),
        call("probe_key", asset=target, columns=["customer_id"], reason="probe declared key"),
        call("get_lineage", asset=target, direction="upstream", max_hops=1, reason="fanout from join"),
        call("get_sql_facts", asset=target, reason="repeat"),
    ]

    def grain_plan(messages):
        probe = evidence_ids(messages, "bounded_uniqueness_probe")[0]
        refs = [evidence_ids(messages, kind)[0] for kind in ("dbt_model_sql", "parsed_sql_facts", "lineage")]
        return plan([
            finding(
                issue_type="grain_or_join_drift", asset=target, field="grain", refs=refs + [probe],
                claim="The join to order items repeats customer_id; the declared customer_id grain no longer holds.",
                action_class="propose", operation="propose_metadata_change",
            )
        ])

    model = ScriptedLM(script + [final(grain_plan)])
    result, receipts = run_steward_arm(workspace, "selective", model, 1800, logs_dir=tmp_path / "logs")

    assert receipts["status"] == "completed", receipts["error"]
    retrieval = receipts["retrieval"]
    assert retrieval["initial"]["items"] == 1
    assert retrieval["fetched"]["items"] == 5
    assert retrieval["fetched"]["duplicates_suppressed"] == 1
    assert retrieval["cited"]["items"] == 4
    assert retrieval["cited"]["from_initial"] == []
    probe = next(
        json.loads(m["content"].split("\n", 1)[1])
        for m in model.calls[-1] if m["content"].startswith("TOOL_RESULT probe_key")
    )
    assert probe["content"]["verdict"] in {"duplicates_found", "violated"}
    assert probe["content"]["duplicate_rows"] > 0
    reasons = {e["tool"]: (e["reason"], e["trigger"]) for e in retrieval["expansions"]}
    assert reasons["probe_key"] == ("probe declared key", "changed_grouping_or_declared_uniqueness")
    kinds = [e.get("kind") for e in map(json.loads, (tmp_path / "logs/retrieval.jsonl").read_text().splitlines())]
    assert "bounded_data_profile" not in kinds


def test_truncated_clean_sample_is_disclosed_and_not_a_cutoff(episode_cache: Path, tmp_path: Path) -> None:
    contract = copy.deepcopy(load_contract())
    contract["scope"]["max_probe_rows"] = 3
    workspace = final_workspace("rem_daily_revenue_missing_owner", episode_cache, tmp_path / "ws")
    steward = FinalSteward(workspace, "selective", logs_dir=tmp_path / "logs", contract=contract)
    steward.prepare()
    item = steward.gate.probe(uid("daily_revenue"), ["order_date"], mode="sample")
    assert item.content.get("at_sample_limit") or item.content.get("truncated")
    assert item.content["verdict"] in {"inconclusive_truncated_sample", "inconclusive_truncated"}
    assert item.content["duplicate_rows"] == 0

    target = uid("daily_revenue")
    model = ScriptedLM([
        call("probe_key", asset=target, columns=["order_date"], mode="sample", reason="short sample"),
        call("get_catalog_metadata", asset=target),
        format_final(json.dumps(plan([]))),
    ])
    _, receipts = run_steward_arm(workspace, "selective", model, 1800, logs_dir=tmp_path / "logs2")
    assert receipts["status"] == "completed"
    assert receipts["tool_rounds"] == 2


def test_lifecycle_without_history_reports_absence_and_blocks_confident_claim(
    episode_cache: Path, tmp_path: Path
) -> None:
    workspace = final_workspace("rem_legacy_model_lifecycle", episode_cache, tmp_path / "ws")
    steward = FinalSteward(workspace, "selective", logs_dir=tmp_path / "probe_logs")
    steward.prepare()
    legacy = uid("legacy_customer_orders")
    candidate = next(c for c in steward.index["candidates"] if c["asset"] == legacy)
    lifecycle = next(t for t in candidate["triggers"] if t["trigger"] == "rename_duplicate_or_canonical_conflict")
    assert {"tool": "read_history"} not in lifecycle["next_reads"]
    assert "record the uncertainty" in lifecycle["stop_or_expand"]

    def lifecycle_plan(confidence: str):
        def build(messages):
            history = evidence_ids(messages, "repository_diff_or_history")[0]
            refs = [evidence_ids(messages, k)[0] for k in ("catalog_metadata", "dbt_manifest", "lineage")]
            return plan([
                finding(issue_type="lifecycle_drift", asset=legacy, field="lifecycle", refs=refs + [history],
                        confidence=confidence, action_class="report", operation="report_only")
            ], questions=["No task-local history shows whether the legacy copy was replaced."])
        return build

    model = ScriptedLM([
        call("get_catalog_metadata", asset=legacy),
        call("get_manifest_node", asset=legacy),
        call("get_lineage", asset=legacy, direction="both", max_hops=1),
        call("read_history", reason="prior state"),
        final(lifecycle_plan("high")),
        final(lifecycle_plan("low")),
    ])
    _, receipts = run_steward_arm(workspace, "selective", model, 1800, logs_dir=tmp_path / "logs")
    assert receipts["status"] == "completed", receipts["error"]
    assert receipts["repair_used"] is True
    assert any("history is unavailable" in e["content"] for e in
               map(json.loads, (tmp_path / "logs/transcript.jsonl").read_text().splitlines())
               if e["type"] == "final_rejected")
    assert receipts["retrieval"]["missing"]


def test_lifecycle_with_history_offers_and_reads_it(episode_cache: Path, tmp_path: Path) -> None:
    history = [
        ("add customer orders", {"models/customer_orders.sql": "select 1\n"}),
        ("copy to legacy for compatibility", {"models/legacy_customer_orders.sql": "select 1\n"}),
    ]
    steward = _steward("rem_legacy_model_lifecycle", episode_cache, tmp_path, "selective", history=history)
    assert steward.index["history_available"] is True
    candidate = next(c for c in steward.index["candidates"] if c["asset"] == uid("legacy_customer_orders"))
    lifecycle = next(t for t in candidate["triggers"] if t["trigger"] == "rename_duplicate_or_canonical_conflict")
    assert {"tool": "read_history"} in lifecycle["next_reads"]
    item = steward.gate.read_history()
    assert item.content["present"] is True
    assert "copy to legacy for compatibility" in item.content["log"]


def test_clean_noisy_scope_needs_no_reads_and_scope_is_enforced(episode_cache: Path, tmp_path: Path) -> None:
    workspace = final_workspace("clean_new_model_documented", episode_cache, tmp_path / "ws")
    steward = FinalSteward(workspace, "selective", logs_dir=tmp_path / "probe")
    steward.prepare()
    candidates = steward.index["candidates"]
    assert all("missing catalog fields" not in " ".join(c["signals"]) for c in candidates)
    assert all(t["trigger"] != "rename_duplicate_or_canonical_conflict" for c in candidates for t in c["triggers"])
    assert uid("raw_customers") in steward.index["no_trigger_assets"]

    model = ScriptedLM([
        call("get_catalog_metadata", asset=uid("daily_revenue"), reason="curiosity"),
        call("get_lineage", asset=uid("customer_regions"), direction="both", max_hops=3),
        format_final(json.dumps(plan([]))),
    ])
    result, receipts = run_steward_arm(workspace, "selective", model, 1800, logs_dir=tmp_path / "logs")
    assert receipts["status"] == "completed"
    assert result["findings"] == []
    fetches = receipts["retrieval"]["fetched"]
    assert fetches["items"] == 1
    assert [e["scope_relation"] for e in receipts["retrieval"]["expansions"]] == ["two_hop_neighbor"]
    assert receipts["retrieval"]["expansions"][0]["reason"] == "curiosity"
    statuses = [m["content"].split("\n")[0] for m in model.calls[-1] if m["content"].startswith("TOOL_RESULT")]
    assert statuses == ["TOOL_RESULT get_catalog_metadata [ok]", "TOOL_RESULT get_lineage [invalid_args]"]


def test_out_of_neighborhood_and_asset_budget_are_refused(episode_cache: Path, tmp_path: Path) -> None:
    contract = copy.deepcopy(load_contract())
    contract["scope"]["max_lineage_hops"] = 1
    contract["scope"]["max_assets"] = 2
    workspace = final_workspace(
        "rem_daily_revenue_missing_owner", episode_cache, tmp_path / "ws",
        scope=[uid("daily_revenue"), uid("customer_orders"), uid("stg_orders")],
    )
    steward = FinalSteward(workspace, "selective", logs_dir=tmp_path / "logs", contract=contract)
    steward.prepare()
    assert steward.index["truncated"] is True
    assert steward.index["omitted_assets"] == [uid("stg_orders")]
    tools = {t.name: t for t in steward.gate.tools()}
    tools["get_catalog_metadata"].handler(asset=uid("daily_revenue"))
    tools["get_catalog_metadata"].handler(asset="customer_orders")
    with pytest.raises(Exception, match="outside the authorized scope|asset budget"):
        tools["get_catalog_metadata"].handler(asset=uid("raw_customers"))
    refused = [e for e in steward.log.events if e.get("outcome") == "refused"]
    assert len(refused) == 1


def test_validator_enforces_findings_limit_citation_relevance_and_unique_ids(
    episode_cache: Path, tmp_path: Path
) -> None:
    steward = _steward("change_customer_orders_grain", episode_cache, tmp_path, "selective")
    tools = {t.name: t for t in steward.gate.tools()}
    orders = tools["get_catalog_metadata"].handler(asset=uid("customer_orders"))["id"]
    stg = tools["get_catalog_metadata"].handler(asset=uid("stg_orders"))["id"]
    schema = tools["get_dbt_schema"].handler(asset=uid("customer_orders"))["id"]
    manifest = tools["get_manifest_node"].handler(asset=uid("customer_orders"))["id"]

    def missing(asset: str, refs: list[str], field: str = "description") -> dict:
        return finding(issue_type="missing_required_metadata", asset=asset, field=field, refs=refs)

    ok = missing(uid("customer_orders"), [orders, schema, manifest])
    steward.validate_plan(json.dumps(plan([ok])))
    with pytest.raises(Exception, match="more than 5|maxItems|too long"):
        steward.validate_plan(json.dumps(plan([ok] * 6)))
    with pytest.raises(ValueError, match="does not concern"):
        steward.validate_plan(json.dumps(plan([missing(uid("customer_orders"), [stg, schema, manifest])])))
    with pytest.raises(ValueError, match="use model.catalog_steward_fixture.customer_orders"):
        steward.validate_plan(json.dumps(plan([missing("customer_orders", [orders, schema, manifest])])))
    with pytest.raises(ValueError, match="never returned"):
        steward.validate_plan(json.dumps(plan([missing(uid("customer_orders"), ["ev_catalog_metadata_000000000000"])])))
    with pytest.raises(ValueError, match="mentions column 'no_such_col'"):
        steward.validate_plan(
            json.dumps(plan([missing(uid("customer_orders"), [orders, schema, manifest], "columns.no_such_col.unique")]))
        )
    with pytest.raises(Exception, match="does not match"):
        steward.validate_plan(json.dumps(plan([missing(uid("customer_orders"), [orders, schema, manifest], "tests")])))


def test_eager_arm_runs_on_the_preloaded_bundle(episode_cache: Path, tmp_path: Path) -> None:
    workspace = final_workspace("rem_daily_revenue_filter_drift", episode_cache, tmp_path / "ws")
    target = uid("daily_revenue")

    def drift_plan(messages):
        refs = [i for i in initial_ids(messages) if i.startswith(("ev_catalog_metadata", "ev_dbt_model_sql", "ev_parsed_sql_facts"))]
        refs = [r for r in refs if r]
        return plan([finding(issue_type="sql_metadata_drift", asset=target, field="description", refs=refs[:3])])

    model = ScriptedLM([final(drift_plan)])
    _, receipts = run_steward_arm(workspace, "steward-eager-luna", model, 1800, logs_dir=tmp_path / "logs")
    assert receipts["status"] == "completed", receipts["error"]
    assert receipts["retrieval"]["fetched"]["calls"] == 0
    assert receipts["retrieval"]["cited"]["items"] == 3
    assert set(receipts["retrieval"]["cited"]["evidence_ids"]) <= set(receipts["retrieval"]["initial"]["evidence_ids"])


def test_speculative_grain_patch_is_rejected_but_logged(episode_cache: Path, tmp_path: Path) -> None:
    workspace = final_workspace("rem_customer_orders_wrong_grain", episode_cache, tmp_path / "ws")
    target = uid("customer_orders")

    def patch_plan(messages):
        refs = [evidence_ids(messages, k)[0] for k in ("dbt_model_sql", "parsed_sql_facts", "lineage")]
        refs.append(evidence_ids(messages, "bounded_uniqueness_probe")[0])
        return plan([finding(
            issue_type="grain_or_join_drift", asset=target, field="grain", refs=refs,
            claim="Rows repeat customer_id; grain should be order_id.", action_class="patch",
            operation="update_catalog_field", action_field="grain", value=["order_id"],
        )])

    model = ScriptedLM([
        call("get_model_sql", asset=target),
        call("get_sql_facts", asset=target),
        call("get_lineage", asset=target, direction="both", max_hops=1),
        call("probe_key", asset=target, columns=["customer_id"]),
        final(patch_plan),
        final(patch_plan),
    ])
    result, receipts = run_steward_arm(workspace, "selective", model, 1800, logs_dir=tmp_path / "logs")
    assert result is None
    assert receipts["status"] == "invalid_final"
    assert [s["field"] for s in receipts["patch_submissions"]] == ["grain", "grain"]
    assert not (tmp_path / "logs/plan.json").exists()


def test_contract_probe_cap_is_10000_rows(episode_cache: Path, tmp_path: Path) -> None:
    steward = _steward("rem_customer_orders_wrong_grain", episode_cache, tmp_path, "selective")
    assert steward.index["limits"] == {
        "max_assets": 20, "max_lineage_hops": 2, "max_probe_rows": 10000, "max_findings": 5,
    }
    full = steward.gate.probe(uid("customer_orders"), ["customer_id"])
    assert full.content["mode"] == "full"
    assert full.content["max_counterexamples"] <= 10000
    item = steward.gate.probe(uid("customer_orders"), ["customer_id"], mode="sample")
    assert item.content.get("sample_limit", item.content.get("row_cap")) == 10000
