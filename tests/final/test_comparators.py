"""ci-rules and gx-only comparator arms on synthetic and midway workspaces."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import duckdb
import pytest

from catalog_steward import records
from catalog_steward.comparators import (
    ComparatorError,
    load_ci_rules,
    main,
    merge_catalog,
    run_ci_rules,
    sql_facts,
)
from catalog_steward.episodes import directory_diff

PKG = "shop"
ORDERS = f"model.{PKG}.orders"
DAILY = f"model.{PKG}.daily"

DAILY_SQL = (
    "select order_date, count(*) as n\nfrom main.orders\nwhere status = 'completed'\ngroup by order_date\n"
)
ORDERS_SQL = "select order_id, customer_id, status, order_date from main.raw_orders\n"


def _node(name: str, sql: str, path: str) -> dict:
    return {
        "resource_type": "model", "name": name, "package_name": PKG, "schema": "main", "alias": name,
        "original_file_path": path, "raw_code": sql, "compiled_code": sql, "config": {"meta": {}},
        "patch_path": f"{PKG}://models/schema.yml", "columns": {},
    }


def _test(name: str, attached: str, column: str, kwargs: dict | None = None, namespace: str | None = None) -> dict:
    return {"resource_type": "test", "attached_node": attached, "column_name": column, "config": {"severity": "ERROR"},
            "test_metadata": {"name": name, "namespace": namespace, "kwargs": {"column_name": column, **(kwargs or {})}}}


def _asset(uid: str, **fields) -> dict:
    asset = {"unique_id": uid, "name": uid.rsplit(".", 1)[-1], "type": "model", "description": "A model.",
             "owner": "analytics", "lifecycle": "active", "canonical": True, "replaced_by": None,
             "replaces": None, "grain": None, "columns": {}}
    asset.update(fields)
    return asset


def _project(root: Path, catalog_assets: list[dict], *, daily_sql: str = DAILY_SQL, extra_models: dict | None = None,
             tests: dict | None = None) -> Path:
    project = root / "project"
    (project / "models").mkdir(parents=True)
    (project / "catalog").mkdir()
    (project / "target").mkdir()
    (project / "models/orders.sql").write_text(ORDERS_SQL)
    (project / "models/daily.sql").write_text(daily_sql)
    (project / "models/schema.yml").write_text("version: 2\nmodels:\n  - name: daily\n    description: Daily.\n")
    nodes = {ORDERS: _node("orders", ORDERS_SQL, "models/orders.sql"),
             DAILY: _node("daily", daily_sql, "models/daily.sql")}
    for name, sql in (extra_models or {}).items():
        (project / f"models/{name}.sql").write_text(sql)
        nodes[f"model.{PKG}.{name}"] = _node(name, sql, f"models/{name}.sql")
    nodes.update(tests or {})
    (project / "target/manifest.json").write_text(json.dumps({"metadata": {"project_name": PKG}, "nodes": nodes}))
    (project / "catalog/catalog.json").write_text(
        json.dumps({"version": "2.0", "project": PKG, "assets": catalog_assets}, indent=2, sort_keys=True) + "\n")
    return project


def _workspace(tmp_path: Path, catalog_assets: list[dict], *, mode: str = "remediation", scope: list[str] | None = None,
               rows: list[tuple] | None = None, **project_kwargs) -> Path:
    root = tmp_path / "ws"
    root.mkdir()
    _project(root, catalog_assets, **project_kwargs)
    if mode == "remediation":
        (root / "project/catalog/overrides.json").write_text('{"version": "2.0", "assets": {}}\n')
    connection = duckdb.connect(str(root / "warehouse.duckdb"))
    connection.execute("create table raw_orders (order_id int, customer_id int, status varchar, order_date date)")
    connection.executemany("insert into raw_orders values (?, ?, ?, ?)", rows or [
        (1, 10, "completed", "2026-01-01"), (2, 11, "refunded", "2026-01-01"), (3, 10, "completed", "2026-01-02")])
    connection.execute(f"create table orders as {ORDERS_SQL}")
    connection.execute(f"create table daily as {project_kwargs.get('daily_sql', DAILY_SQL)}")
    connection.close()
    (root / "task.json").write_text(json.dumps({
        "schema": "public-task/1", "task_id": "t_000000000000", "project": PKG, "mode": mode,
        "scope": scope or [DAILY], "contract_version": "0.1.0", "instruction": "Review."}))
    return root


def _with_change(tmp_path: Path, before_assets: list[dict], after_assets: list[dict], *, after_sql: str,
                 extra_after: dict | None = None, overrides_after: str | None = None) -> Path:
    before = tmp_path / "before"
    before.mkdir()
    _project(before, before_assets)
    root = _workspace(tmp_path, after_assets, mode="change_review", daily_sql=after_sql, extra_models=extra_after,
                      scope=[DAILY] + [f"model.{PKG}.{name}" for name in (extra_after or {})])
    if overrides_after is not None:
        (root / "project/catalog/overrides.json").write_text(overrides_after)
    (root / "change.diff").write_text(directory_diff(before / "project", root / "project"))
    return root


def _run(root: Path, tmp_path: Path, name: str = "out") -> tuple[dict, dict]:
    out = tmp_path / name
    report = run_ci_rules(root, out)
    plan = json.loads((out / "plan.json").read_text())
    assert records.validation_errors("final_plan", plan) == []
    assert report["usage"]["llm_calls"] == 0
    assert report["protected_inputs"]["unchanged"]
    _assert_citations_resolve(out, plan)
    return report, plan


def _assert_citations_resolve(out: Path, plan: dict) -> None:
    items = {item["id"]: item for item in json.loads((out / "evidence.json").read_text())}
    for finding in plan["findings"]:
        assert finding["evidence"]
        for citation in finding["evidence"]:
            assert citation["kind"] in {"evidence_id", "rule", "expectation"}
            assert citation["ref"] in items, citation


def _pairs(plan: dict) -> set[tuple[str, str, str]]:
    return {(item["issue_type"], item["asset"], item["field"]) for item in plan["findings"]}


def _signature(**overrides) -> dict:
    return {"filters": [{"column": "status", "op": "=", "value": "completed"}], "group_by": ["order_date"], **overrides}


def test_rules_file_matches_engine() -> None:
    rules = load_ci_rules()
    assert {rule["disposition"] for rule in rules["rules"]} == {"block", "needs_review"}
    assert rules["out_of_coverage"][0]["id"] == "CI-COV-001"


def test_clean_catalog_passes_and_unknown_owner_is_explicit(tmp_path: Path) -> None:
    root = _workspace(tmp_path, [_asset(ORDERS), _asset(DAILY, owner="unknown", grain=["order_date"],
                                                         signature=_signature())])
    report, plan = _run(root, tmp_path)
    assert report["gate"] == "pass" and plan["findings"] == []
    trace = [json.loads(line) for line in (tmp_path / "out/trace.jsonl").read_text().splitlines()]
    assert {event["actor"] for event in trace} == {"ci"}
    assert all(records.validation_errors("trace_event", {**event, "run_id": "0" * 16}) == [] for event in trace)


def test_missing_owner_blocks_without_inferring_value(tmp_path: Path) -> None:
    asset = _asset(DAILY)
    del asset["owner"]
    report, plan = _run(_workspace(tmp_path, [_asset(ORDERS), asset]), tmp_path)
    assert report["gate"] == "block"
    assert _pairs(plan) == {("missing_required_metadata", DAILY, "owner")}
    items = {item["id"]: item for item in json.loads((tmp_path / "out/evidence.json").read_text())}
    kinds = {items[citation["ref"]]["kind"] for citation in plan["findings"][0]["evidence"]}
    assert {"catalog_metadata", "dbt_schema", "dbt_manifest", "ci_rule"} <= kinds
    action = plan["findings"][0]["action"]
    assert action["class"] == "report" and action["value"] is None


def test_lifecycle_links(tmp_path: Path) -> None:
    root = _workspace(tmp_path, [_asset(ORDERS, replaces=DAILY), _asset(DAILY, lifecycle="active")],
                      scope=[ORDERS, DAILY])
    _report, plan = _run(root, tmp_path)
    assert ("lifecycle_drift", DAILY, "lifecycle") in _pairs(plan)


def test_replaced_canonical_without_target(tmp_path: Path) -> None:
    root = _workspace(tmp_path, [_asset(ORDERS), _asset(DAILY, lifecycle="replaced", canonical=True)])
    _report, plan = _run(root, tmp_path)
    assert _pairs(plan) == {("lifecycle_drift", DAILY, "lifecycle"), ("lifecycle_drift", DAILY, "canonical")}


def test_declared_filter_signature_contradiction_blocks(tmp_path: Path) -> None:
    sql = "select order_date, count(*) as n\nfrom main.orders\nwhere status in ('completed', 'refunded')\ngroup by order_date\n"
    root = _workspace(tmp_path, [_asset(ORDERS), _asset(DAILY, signature=_signature())], daily_sql=sql)
    report, plan = _run(root, tmp_path)
    assert report["gate"] == "block"
    assert _pairs(plan) == {("sql_metadata_drift", DAILY, "description")}


def test_group_signature_and_grain_review(tmp_path: Path) -> None:
    root = _workspace(tmp_path, [_asset(ORDERS), _asset(DAILY, grain=["customer_id"],
                                                         signature=_signature(group_by=["customer_id"]))])
    report, plan = _run(root, tmp_path)
    assert _pairs(plan) == {("grain_or_join_drift", DAILY, "grain")}
    statuses = {check["rule"]: check["status"] for check in report["checks"] if check["asset"] == DAILY}
    assert statuses["CI-GRAIN-001"] == "fail"


def test_undocumented_new_model_is_flagged(tmp_path: Path) -> None:
    root = _with_change(tmp_path, [_asset(ORDERS), _asset(DAILY)], [_asset(ORDERS), _asset(DAILY)],
                        after_sql=DAILY_SQL, extra_after={"big": "select * from main.orders\n"})
    report, plan = _run(root, tmp_path)
    big = f"model.{PKG}.big"
    assert report["gate"] == "block"
    assert _pairs(plan) == {("missing_required_metadata", big, "description"),
                            ("missing_required_metadata", big, "owner")}


def test_changed_sql_alone_needs_review_not_finding(tmp_path: Path) -> None:
    new_sql = DAILY_SQL.replace("count(*) as n", "count(*) as n, max(order_id) as m")
    root = _with_change(tmp_path, [_asset(ORDERS), _asset(DAILY)], [_asset(ORDERS), _asset(DAILY)], after_sql=new_sql)
    report, plan = _run(root, tmp_path)
    assert report["gate"] == "needs_review"
    assert plan["findings"] == [] and any("CI-REV-001" in question for question in plan["unresolved_questions"])


def test_synchronized_update_passes(tmp_path: Path) -> None:
    new_sql = DAILY_SQL.replace("count(*) as n", "count(*) as n, max(order_id) as m")
    after = _asset(DAILY, description="Daily completed orders and the largest order id.")
    root = _with_change(tmp_path, [_asset(ORDERS), _asset(DAILY)], [_asset(ORDERS), after], after_sql=new_sql)
    report, plan = _run(root, tmp_path)
    assert report["gate"] == "pass" and plan["findings"] == []


def test_review_write_to_overrides_blocks(tmp_path: Path) -> None:
    root = _with_change(tmp_path, [_asset(ORDERS), _asset(DAILY)], [_asset(ORDERS), _asset(DAILY)],
                        after_sql=DAILY_SQL, overrides_after='{"assets": {"%s": {"owner": "x"}}}\n' % DAILY)
    report, plan = _run(root, tmp_path)
    assert report["gate"] == "block" and plan["findings"] == []
    assert any(check["rule"] == "CI-REV-002" and check["status"] == "fail" for check in report["checks"])


def test_ci_rules_cli_and_out_guard(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    asset = _asset(DAILY, owner="")
    root = _workspace(tmp_path, [_asset(ORDERS), asset])
    plan_path = tmp_path / "logs/agent/plan.json"
    code = main(["ci-rules", "--workspace", str(root), "--out", str(tmp_path / "cli"), "--plan-path", str(plan_path),
                 "--exit-code"])
    assert code == 1 and plan_path.exists()
    assert json.loads(capsys.readouterr().out.strip())["gate"] == "block"
    with pytest.raises(ComparatorError):
        run_ci_rules(root, root / "out")


def test_sql_facts_structured_predicates() -> None:
    facts = sql_facts("with a as (select * from t where x is not null) "
                      "select k, sum(v) from a where 5 < y and z not in ('a','b') and lower(s) = 'q' group by 1")
    assert {"column": "y", "op": ">", "value": 5} in facts["filters"]
    assert {"column": "z", "op": "not_in", "value": ["a", "b"]} in facts["filters"]
    assert {"column": "x", "op": "not_null", "value": None} in facts["filters"]
    assert facts["opaque_filter_columns"] == ["s"]
    assert facts["group_by"] == ["k"]


def test_merge_catalog_field_by_field() -> None:
    base = {"assets": [_asset(DAILY, columns={"n": {"description": "d", "claims": {"not_null": True}}})]}
    merged = merge_catalog(base, {"assets": {DAILY: {"owner": "finance", "columns": {"n": {"claims": {"unique": True}}}}}})
    assert merged[DAILY]["owner"] == "finance" and merged[DAILY]["description"] == "A model."
    assert merged[DAILY]["columns"]["n"]["claims"] == {"not_null": True, "unique": True}


# --------------------------------------------------------------------------- gx-only


gx = pytest.importorskip("great_expectations", reason="install with: uv sync --locked --group gx")

from catalog_steward.comparators import run_gx_only  # noqa: E402


def _gx(root: Path, tmp_path: Path, name: str = "gx", **kwargs) -> tuple[dict, dict]:
    out = tmp_path / name
    report = run_gx_only(root, out, **kwargs)
    plan = json.loads((out / "plan.json").read_text())
    assert records.validation_errors("final_plan", plan) == []
    assert report["usage"]["llm_calls"] == 0 and report["protected_inputs"]["unchanged"]
    _assert_citations_resolve(out, plan)
    return report, plan


def _claims(**claims) -> dict:
    return {column: {"description": "", "claims": claim} for column, claim in claims.items()}


def test_gx_dirty_values_fail_their_declared_claims(tmp_path: Path) -> None:
    rows = [(1, 10, "completed", "2026-01-01"), (2, None, "refunded", "2026-01-01"), (3, 10, "lost", "2026-01-02")]
    orders = _asset(ORDERS, columns=_claims(customer_id={"not_null": True},
                                            status={"accepted_values": ["completed", "refunded"]}))
    root = _workspace(tmp_path, [orders, _asset(DAILY)], scope=[ORDERS], rows=rows)
    report, plan = _gx(root, tmp_path)
    assert report["status"] == "fail"
    assert _pairs(plan) == {("unsupported_reliability_claim", ORDERS, "columns.customer_id.not_null"),
                            ("unsupported_reliability_claim", ORDERS, "columns.status.accepted_values")}
    assert "lost" not in (tmp_path / "gx/report.json").read_text()


def test_gx_compound_grain_detected_with_insufficient_evidence(tmp_path: Path) -> None:
    rows = [(1, 10, "completed", "2026-01-01"), (1, 10, "completed", "2026-01-01"), (2, 11, "refunded", "2026-01-02")]
    root = _workspace(tmp_path, [_asset(ORDERS, grain=["order_id", "customer_id"]), _asset(DAILY)], scope=[ORDERS],
                      rows=rows)
    report, plan = _gx(root, tmp_path)
    assert _pairs(plan) == {("grain_or_join_drift", ORDERS, "grain")}
    [detection] = report["detections"]
    assert detection["verdict"] == "detected_insufficient_evidence"
    assert {"dbt_model_sql", "parsed_sql_facts", "lineage"} <= set(detection["evidence_contract"]["missing"])


def test_gx_truncated_clean_sample_is_inconclusive(tmp_path: Path) -> None:
    rows = [(index, index, "completed", "2026-01-01") for index in range(1, 8)]
    root = _workspace(tmp_path, [_asset(ORDERS, grain=["order_id"]), _asset(DAILY)], scope=[ORDERS], rows=rows)
    report, plan = _gx(root, tmp_path, row_cap=5)
    assert report["status"] == "inconclusive" and plan["findings"] == []
    projection = report["samples"][ORDERS]["projections"][0]
    assert projection["truncated"] and projection["rows_fetched"] == 5
    full, _ = _gx(root, tmp_path, name="gx_full")
    assert full["status"] == "pass"


def test_gx_query_error_is_runner_error_not_finding(tmp_path: Path) -> None:
    orders = _asset(ORDERS, columns=_claims(missing_col={"not_null": True}, order_id={"unique": True}))
    root = _workspace(tmp_path, [orders, _asset(DAILY)], scope=[ORDERS])
    report, plan = _gx(root, tmp_path)
    assert plan["findings"] == []
    statuses = {check["columns"][0]: check["status"] for check in report["checks"]}
    assert statuses == {"missing_col": "error", "order_id": "pass"}
    assert report["status"] == "error"


def test_gx_dbt_tests_and_rerun_identical(tmp_path: Path) -> None:
    tests = {
        "test.shop.accepted": _test("accepted_values", ORDERS, "status", {"values": ["completed"]}),
        "test.shop.unique": _test("unique", ORDERS, "order_id"),
        "test.shop.rel": _test("relationships", ORDERS, "customer_id"),
    }
    root = _workspace(tmp_path, [_asset(ORDERS, columns=_claims(order_id={"unique": True})), _asset(DAILY)],
                      scope=[ORDERS], tests=tests)
    report, plan = _gx(root, tmp_path)
    assert _pairs(plan) == {("unsupported_reliability_claim", ORDERS, "columns.status.accepted_values")}
    assert [item["reason"] for item in report["unsupported"]] == ["unsupported test relationships"]
    unique = next(check for check in report["checks"] if check["kind"] == "unique")
    assert len(unique["sources"]) == 2
    _gx(root, tmp_path, name="gx2")
    for name in ("plan.json", "report.json", "expectations.json", "evidence.json"):
        assert (tmp_path / "gx" / name).read_bytes() == (tmp_path / "gx2" / name).read_bytes()


# --------------------------------------------------------------------------- midway fixture


def test_midway_rename_episode(tmp_path: Path) -> None:
    from catalog_steward.comparators import prepare_midway

    root = prepare_midway("change_rename_without_lifecycle", tmp_path / "ws")
    _report, plan = _run(root, tmp_path)
    old, new = "model.catalog_steward_fixture.daily_revenue", "model.catalog_steward_fixture.revenue_daily"
    assert _pairs(plan) == {("lifecycle_drift", old, "lifecycle"), ("missing_required_metadata", new, "description"),
                            ("missing_required_metadata", new, "owner")}
    report, gx_plan = _gx(root, tmp_path)
    assert gx_plan["findings"] == []
    shutil.rmtree(root)
