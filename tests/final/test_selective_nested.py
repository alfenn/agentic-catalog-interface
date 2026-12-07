"""D2 on B2's nested multi-YAML fixture: nested paths, aliases, compound keys, catalog v2."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from catalog_steward.episodes import build_dbt_project
from catalog_steward.final_steward import FinalSteward, run_steward_arm
from catalog_steward.llm import ScriptedLM
from tests.final.support import call, evidence_ids, final, finding, plan

FIXTURE = Path(__file__).parent / "fixtures/nested_project"
PACKAGE = "nested_fixture"


def nuid(name: str) -> str:
    return f"model.{PACKAGE}.{name}"


@pytest.fixture(scope="module")
def nested_build(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("nested_final")
    shutil.copytree(FIXTURE, root / "project")
    build_dbt_project(root / "project", root / "warehouse.duckdb")
    return root


def workspace(nested_build: Path, destination: Path, scope: list[str], mode: str = "remediation") -> Path:
    destination.mkdir(parents=True)
    shutil.copytree(nested_build / "project", destination / "project")
    shutil.copy2(nested_build / "warehouse.duckdb", destination / "warehouse.duckdb")
    task = {"schema": "public-task/1", "task_id": "t_111111111111", "project": PACKAGE, "mode": mode,
            "scope": scope, "contract_version": "0.1.0", "instruction": "Review."}
    (destination / "task.json").write_text(json.dumps(task), encoding="utf-8")
    return destination


SCOPE = [nuid("fct_daily_orders"), nuid("stg_orders"), nuid("stg_order_lines")]


def test_index_resolves_nested_paths_and_remediation_claims(nested_build: Path, tmp_path: Path) -> None:
    ws = workspace(nested_build, tmp_path / "ws", SCOPE)
    steward = FinalSteward(ws, "selective", logs_dir=tmp_path / "logs")
    steward.prepare()
    paths = {a["unique_id"]: a["paths"]["sql"] for a in steward.index["assets"]}
    assert paths[nuid("stg_orders")] == "models/staging/orders/stg_orders.sql"
    lines = next(c for c in steward.index["candidates"] if c["asset"] == nuid("stg_order_lines"))
    reads = [r for t in lines["triggers"] for r in t["next_reads"]]
    assert {"tool": "probe_key", "asset": nuid("stg_order_lines"), "columns": ["order_id", "line_no"]} in reads
    orders = next(c for c in steward.index["candidates"] if c["asset"] == nuid("stg_orders"))
    assert any(t["trigger"] == "declared_column_claim" for t in orders["triggers"])


def test_eager_bundle_reads_nested_sql_without_errors(nested_build: Path, tmp_path: Path) -> None:
    ws = workspace(nested_build, tmp_path / "ws", SCOPE)
    steward = FinalSteward(ws, "eager", logs_dir=tmp_path / "logs")
    steward.prepare()
    assert steward.collection_errors == []
    sql_assets = {item.asset for item in steward.store.items if item.kind == "dbt_model_sql"}
    assert sql_assets == set(SCOPE)


def test_selective_compound_key_probe_on_aliased_relation(nested_build: Path, tmp_path: Path) -> None:
    ws = workspace(nested_build, tmp_path / "ws", SCOPE)
    target = nuid("stg_order_lines")

    def grain_plan(messages):
        refs = [evidence_ids(messages, k)[0] for k in ("dbt_model_sql", "parsed_sql_facts", "lineage")]
        refs.append(evidence_ids(messages, "bounded_uniqueness_probe")[0])
        return plan([finding(
            issue_type="grain_or_join_drift", asset=target, field="grain", refs=refs,
            claim="Declared grain (order_id, line_no) checked by a bounded probe.",
            action_class="report", operation="report_only", confidence="low",
        )])

    model = ScriptedLM([
        call("probe_key", asset=target, columns=["order_id", "line_no"], reason="declared compound grain"),
        call("get_model_sql", asset=target),
        call("get_sql_facts", asset=target),
        call("get_lineage", asset=target, direction="downstream", max_hops=1),
        final(grain_plan),
    ])
    result, receipts = run_steward_arm(ws, "selective", model, 1800, logs_dir=tmp_path / "logs")
    assert receipts["status"] == "completed", receipts["error"]
    probe = next(e for e in receipts["retrieval"]["expansions"] if e["tool"] == "probe_key")
    assert probe["trigger"] == "changed_grouping_or_declared_uniqueness"
    assert result["findings"][0]["asset"] == target
