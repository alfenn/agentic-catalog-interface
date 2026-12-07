from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

import pytest

from catalog_steward.ade.catalog import CATALOGS_DIR, Catalog, build_base_catalog, load_catalog
from catalog_steward.contract import load_contract
from catalog_steward.episodes import build_dbt_project, project_workspace, reset_episode
from catalog_steward.evidence import EvidenceStore, ade_evidence_tools

FIXTURE = Path(__file__).parent / "fixtures/nested_project"
PACKAGE = "nested_fixture"


def uid(name: str) -> str:
    return f"model.{PACKAGE}.{name}"


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    root = tmp_path_factory.mktemp("nested")
    project = root / "project"
    shutil.copytree(FIXTURE, project)
    warehouse = root / "warehouse.duckdb"
    build_dbt_project(project, warehouse)
    return project, warehouse


@pytest.fixture
def store(built: tuple[Path, Path]) -> EvidenceStore:
    project, warehouse = built
    return EvidenceStore(project_workspace(project, warehouse))


def small_store(built: tuple[Path, Path], rows: int) -> EvidenceStore:
    contract = copy.deepcopy(load_contract())
    contract["scope"]["max_probe_rows"] = rows
    project, warehouse = built
    return EvidenceStore(project_workspace(project, warehouse), contract=contract)


def test_layout_detection_keeps_midway_v1(tmp_path: Path, store: EvidenceStore) -> None:
    midway = EvidenceStore(reset_episode("rem_daily_revenue_filter_drift", destination=tmp_path / "episode"))
    assert midway.layout == "v1"
    assert midway.catalog_metadata("daily_revenue").asset == "daily_revenue"
    assert store.layout == "v2"


def test_resolution_by_unique_id_name_and_alias(store: EvidenceStore) -> None:
    assert store.resolve("stg_orders") == uid("stg_orders")
    assert store.resolve(uid("stg_orders")) == uid("stg_orders")
    assert store.resolve("orders_clean") == uid("stg_orders")
    assert store.resolve("raw_orders") == f"seed.{PACKAGE}.raw_orders"
    with pytest.raises(KeyError):
        store.resolve("no_such_model")
    unique_id, node = store.resolve_node("stg_orders")
    assert store.node_relation(node) == '"main"."orders_clean"'


def test_catalog_v2_metadata_merges_overrides_by_unique_id(built: tuple[Path, Path], tmp_path: Path) -> None:
    project, warehouse = built
    copy_dir = tmp_path / "project"
    shutil.copytree(project / "catalog", copy_dir / "catalog")
    shutil.copytree(project / "target", copy_dir / "target")
    overrides = {"version": "2.0", "assets": {uid("stg_orders"): {"owner": "sales-ops", "columns": {"order_id": {"description": "Order key."}}}}}
    (copy_dir / "catalog/overrides.json").write_text(json.dumps(overrides), encoding="utf-8")
    store = EvidenceStore(project_workspace(copy_dir, warehouse))

    by_name = store.catalog_metadata("stg_orders")
    by_id = store.catalog_metadata(uid("stg_orders"))

    assert by_name.id == by_id.id
    assert by_name.asset == uid("stg_orders")
    assert by_name.content["owner"] == "sales-ops"
    assert by_name.content["columns"]["order_id"] == {"description": "Order key.", "claims": {"not_null": True, "unique": True, "accepted_values": None}}
    assert "catalog/overrides.json" in by_name.source
    missing = store.catalog_metadata("orders_clean")
    assert missing.content["present"] is True
    absent = store.catalog_metadata("raw_orders")
    assert absent.content == {"present": False, "asset": f"seed.{PACKAGE}.raw_orders"}


def test_catalog_reader_rejects_duplicates_and_records_unresolved_overrides() -> None:
    base = json.loads((FIXTURE / "catalog/catalog.json").read_text(encoding="utf-8"))
    catalog = Catalog.from_documents(base, {"assets": {"stg_orders": {"owner": "x"}, "ghost": {"owner": "y"}}})
    assert catalog.get(uid("stg_orders"))["owner"] == "x"
    assert catalog.unresolved_overrides == ["ghost"]
    duplicated = {**base, "assets": base["assets"] + base["assets"][:1]}
    with pytest.raises(ValueError, match="duplicate"):
        Catalog.from_documents(duplicated)
    with pytest.raises(ValueError, match="version"):
        Catalog.from_documents({"version": "1.0", "assets": []})


def test_schema_uses_patch_path_across_multiple_yamls(store: EvidenceStore) -> None:
    orders = store.dbt_schema("stg_orders")
    daily = store.dbt_schema("fct_daily_orders")
    lines = store.dbt_schema("stg_order_lines")

    assert orders.content["path"] == "models/staging/staging.yml"
    assert orders.content["line"] == 4
    assert daily.content["path"] == "models/marts/marts.yml"
    assert daily.content["description"] == "Completed-order revenue at one row per order date."
    assert lines.content["present"] is False
    tests = {(item["column_name"], item["test"]): item for item in orders.content["declared_tests"]}
    assert set(tests) == {("order_id", "unique"), ("order_id", "not_null"), ("customer_id", "not_null"), ("status", "accepted_values")}
    assert tests[("status", "accepted_values")]["kwargs"]["values"] == ["completed", "refunded", "cancelled"]


def test_nested_raw_and_compiled_sql(store: EvidenceStore) -> None:
    raw = store.model_sql("stg_orders")
    compiled = store.model_sql("fct_daily_orders", compiled=True)

    assert raw.content["path"] == "models/staging/orders/stg_orders.sql"
    assert "{{ cents_to_dollars" in raw.content["sql"]
    assert "{%" not in compiled.content["sql"]
    assert "in ('completed')" in compiled.content["sql"]
    assert compiled.source.startswith("project/target/compiled/")


def test_sql_facts_from_compiled_sql_are_scoped_and_resolved(store: EvidenceStore) -> None:
    facts = store.sql_facts("fct_daily_orders").content

    assert facts["sources"] == [uid("stg_order_lines"), uid("stg_orders")]
    assert facts["ctes"] == ["orders", "lines"]
    assert {"scope": "final", "clause": "where", "predicate": "o.status IN ('completed')"} in facts["filters"]
    assert facts["group_by"] == ["order_date"]
    assert {"scope": "lines", "group_by": ["order_id"]} in facts["groupings"]
    join = facts["joins"][0]
    assert (join["scope"], join["relation"], join["kind"], join["alias"]) == ("final", "lines", "left", "l")
    assert {"scope": "final", "expression": "SUM(o.amount)"} in facts["aggregations"]
    assert facts["materialized"] == "table"
    assert store.sql_facts("fct_daily_orders").id == store.sql_facts(uid("fct_daily_orders")).id


def test_lineage_uses_unique_ids_and_excludes_tests(store: EvidenceStore) -> None:
    up = store.lineage("fct_daily_orders", direction="upstream", max_hops=2).content
    down = store.lineage("stg_orders", direction="downstream", max_hops=2).content

    assert {(item["unique_id"], item["distance"]) for item in up["upstream"]} == {
        (uid("stg_orders"), 1),
        (uid("stg_order_lines"), 1),
        (f"seed.{PACKAGE}.raw_orders", 2),
        (f"seed.{PACKAGE}.raw_order_lines", 2),
    }
    assert [item["unique_id"] for item in down["downstream"]] == [uid("fct_daily_orders")]
    with pytest.raises(ValueError, match="between 0 and 2"):
        store.lineage("stg_orders", max_hops=3)


def test_compound_key_probe_finds_counterexample(store: EvidenceStore) -> None:
    probe = store.key_probe("stg_order_lines", ["order_id", "line_no"])

    assert probe.kind == "bounded_uniqueness_probe"
    assert probe.asset == uid("stg_order_lines")
    assert probe.content["mode"] == "full"
    assert probe.content["verdict"] == "violated"
    assert (probe.content["rows_scanned"], probe.content["distinct_keys"]) == (7, 6)
    assert probe.content["counterexamples"] == [{"key": {"order_id": 3, "line_no": 2}, "rows": 2}]
    assert probe.content["counterexamples_truncated"] is False
    assert store.key_probe("stg_order_lines", ["order_id", "line_no", "sku"]).content["verdict"] == "holds_full_relation"
    assert store.key_probe("orders_clean", ["order_id"]).content["establishes_uniqueness"] is True
    sample = store.key_probe("stg_order_lines", ["order_id", "line_no"], mode="sample").content
    assert (sample["mode"], sample["verdict"], sample["truncated"]) == ("sample", "violated", False)
    assert store.key_probe("stg_orders", ["order_id"], mode="sample").content["verdict"] == "unique"
    with pytest.raises(KeyError):
        store.key_probe("stg_order_lines", ["nope"])


def test_truncated_clean_probe_is_inconclusive(built: tuple[Path, Path]) -> None:
    store = small_store(built, 3)
    clean = store.key_probe("stg_orders", ["order_id"], mode="sample").content
    assert (clean["truncated"], clean["rows_examined"], clean["verdict"], clean["establishes_uniqueness"]) == (
        True,
        3,
        "inconclusive_truncated",
        False,
    )
    dirty = small_store(built, 6).key_probe("stg_order_lines", ["order_id", "line_no"], mode="sample").content
    assert dirty["truncated"] is True
    assert dirty["verdict"] == "violated"
    full = store.key_probe("stg_orders", ["order_id"]).content
    assert (full["verdict"], full["rows_scanned"], full["truncated"]) == ("holds_full_relation", 6, False)


def test_column_claim_profile(store: EvidenceStore, built: tuple[Path, Path]) -> None:
    customer = store.claim_profile("stg_orders", "customer_id").content
    status = store.claim_profile("stg_orders", "status", accepted_values=["completed", "refunded", "cancelled"]).content

    assert customer["null_count"] == 1
    assert customer["mode"] == "full" and customer["rows_scanned"] == 6
    assert customer["verdicts"]["not_null"] == "violated"
    assert customer["verdicts"]["unique"] == "violated"
    assert status["accepted_values"]["violations"] == [{"value": "weird", "rows": 1}]
    assert status["verdicts"]["accepted_values"] == "violated"
    truncated = small_store(built, 2).claim_profile("stg_orders", "order_id", mode="sample").content
    assert truncated["verdicts"] == {"not_null": "inconclusive_truncated", "unique": "inconclusive_truncated", "accepted_values": None}
    full = small_store(built, 2).claim_profile("stg_orders", "order_id").content
    assert full["verdicts"] == {"not_null": "holds_full_relation", "unique": "holds_full_relation", "accepted_values": None}
    assert store.claim_profile("stg_orders", "status", accepted_values=["completed"], max_counterexamples=1).content["accepted_values"]["violations_truncated"] is True


def test_full_probe_counterexamples_are_capped_and_ordered(store: EvidenceStore, built: tuple[Path, Path]) -> None:
    probe = store.key_probe("stg_order_lines", ["order_id"], max_counterexamples=1).content
    assert probe["counterexamples"] == [{"key": {"order_id": 3}, "rows": 3}]
    assert probe["counterexamples_truncated"] is True
    assert probe["duplicate_key_groups"] == 2
    with pytest.raises(ValueError, match="max_counterexamples"):
        small_store(built, 3).key_probe("stg_order_lines", ["order_id"], max_counterexamples=4)
    with pytest.raises(ValueError, match="probe mode"):
        store.key_probe("stg_order_lines", ["order_id"], mode="everything")


def test_full_probe_reports_guard_errors(store: EvidenceStore, monkeypatch: pytest.MonkeyPatch) -> None:
    import duckdb

    def interrupted(queries):
        raise duckdb.InterruptException("INTERRUPT Error: Interrupted!")

    monkeypatch.setattr(store, "_guarded_queries", interrupted)
    probe = store.key_probe("stg_orders", ["order_id"]).content
    profile = store.claim_profile("stg_orders", "status").content
    assert (probe["verdict"], probe["mode"]) == ("error", "full")
    assert "Interrupted" in probe["error"]
    assert profile["verdict"] == "error"
    assert "establishes_uniqueness" not in probe


def test_probe_timeout_interrupts_long_queries(store: EvidenceStore) -> None:
    store.probe_timeout_s = 0.2
    import duckdb

    with pytest.raises(duckdb.InterruptException):
        store._guarded_queries(["select count(*) from range(100000000000) a, range(1000) b"])


def test_profile_model_uses_resolved_alias(store: EvidenceStore) -> None:
    profile = store.profile_model("stg_orders", columns=["order_id"]).content
    assert profile["relation"] == '"main"."orders_clean"'
    assert profile["columns"]["order_id"]["distinct_count"] == 6


def test_ade_tools_extend_midway_tools(store: EvidenceStore) -> None:
    names = [tool.name for tool in ade_evidence_tools(store)]
    assert names[-3:] == ["get_compiled_sql", "probe_key", "profile_column"]
    tools = {tool.name: tool for tool in ade_evidence_tools(store)}
    default = tools["probe_key"].handler(asset="stg_order_lines", columns=["order_id", "line_no"])["content"]
    assert (default["verdict"], default["mode"]) == ("violated", "full")
    sample = tools["probe_key"].handler(asset="stg_orders", columns=["order_id"], mode="sample")["content"]
    assert sample["mode"] == "sample"
    profile = tools["profile_column"].handler(asset="stg_orders", column="status", accepted_values=None)["content"]
    assert profile["mode"] == "full"


def test_base_catalog_builder_on_fixture(built: tuple[Path, Path]) -> None:
    project, warehouse = built
    result = build_base_catalog(PACKAGE, project, warehouse, descriptions={"stg_order_lines": "Order lines."})
    assets = {entry["name"]: entry for entry in result.catalog["assets"]}
    fields = {name: result.provenance["assets"][uid(name)]["fields"] for name in assets}

    assert assets["stg_orders"]["description"] == "One row per source order, all statuses."
    assert fields["stg_orders"]["description"]["kind"] == "nested_fixture_schema_yaml"
    assert all(entry["owner"] == "unknown" for entry in assets.values())
    assert fields["stg_orders"]["owner"]["kind"] == "explicit_unknown"
    assert assets["fct_daily_orders"]["grain"] == ["order_date"]
    assert fields["fct_daily_orders"]["grain"]["kind"] == "derived_from_sql+key_probe"
    assert assets["stg_order_lines"]["grain"] is None
    assert fields["stg_order_lines"]["grain"]["key_probe"]["verdict"] == "violated"
    assert assets["stg_orders"]["columns"]["status"]["claims"]["accepted_values"] == ["completed", "refunded", "cancelled"]
    assert fields["stg_orders"]["columns.status.accepted_values"]["kind"] == "dbt_schema_test"
    with pytest.raises(ValueError, match="no description source"):
        build_base_catalog(PACKAGE, project, warehouse)


@pytest.fixture(scope="module", params=["helixops_saas", "airbnb"])
def ade_build(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> tuple[str, Path]:
    from catalog_steward.ade import project as ade_project
    from catalog_steward.ade import resources

    name = request.param
    try:
        resources.verify()
    except Exception as exc:
        pytest.skip(f"ADE cache unavailable: {exc}")
    destination = tmp_path_factory.mktemp(name)
    ade_project.build_project(name, destination)
    return name, destination


def test_real_projects_rebuild_to_committed_catalog(ade_build: tuple[str, Path], tmp_path: Path) -> None:
    from catalog_steward.ade.catalog import write_base_catalog

    name, destination = ade_build
    shutil.copy(CATALOGS_DIR / name / "descriptions.yaml", tmp_path / "descriptions.yaml")
    (tmp_path / name).mkdir()
    shutil.copy(CATALOGS_DIR / name / "descriptions.yaml", tmp_path / name / "descriptions.yaml")
    built = write_base_catalog(name, destination, tmp_path)
    committed = json.loads((CATALOGS_DIR / name / "catalog.json").read_text(encoding="utf-8"))
    assert built.catalog == committed
    assert len(committed["assets"]) == {"helixops_saas": 28, "airbnb": 12}[name]
    provenance = json.loads((CATALOGS_DIR / name / "provenance.json").read_text(encoding="utf-8"))
    assert built.provenance == provenance


def test_real_project_evidence_resolution(ade_build: tuple[str, Path]) -> None:
    name, destination = ade_build
    store = EvidenceStore(project_workspace(destination / "project", destination / "warehouse.duckdb"))
    assert store.layout == "v2"
    if name == "helixops_saas":
        probe = store.key_probe("fct_monthly_revenue", ["account_id"]).content
        assert probe["verdict"] == "violated" and probe["rows_scanned"] == 432
        assert (probe["distinct_keys"], len(probe["counterexamples"]), probe["counterexamples_truncated"]) == (90, 20, True)
        pair = store.key_probe("fct_monthly_revenue", ["account_id", "invoice_month"]).content
        assert (pair["verdict"], pair["distinct_keys"]) == ("holds_full_relation", 432)
        assert store.sql_facts("int_monthly_revenue_prep").content["group_by"][-1] == "invoice_month"
    else:
        schema = store.dbt_schema("fct_reviews").content
        assert schema["path"] == "models/schema.yml"
        assert "NOT REVIEW_TEXT IS NULL" in store.sql_facts("fct_reviews").content["filters"][0]["predicate"]
        values = ["positive", "negative", "neutral"]
        sentiment = store.claim_profile("fct_reviews", "REVIEW_SENTIMENT", accepted_values=values, mode="sample").content
        assert sentiment["truncated"] is True and sentiment["verdicts"]["accepted_values"] == "inconclusive_truncated"
        full = store.claim_profile("fct_reviews", "REVIEW_SENTIMENT", accepted_values=values).content
        assert (full["rows_scanned"], full["verdicts"]["accepted_values"]) == (409697, "holds_full_relation")
        reviews = store.key_probe("src_reviews", ["LISTING_ID"]).content
        assert (reviews["verdict"], reviews["rows_scanned"], reviews["distinct_keys"]) == ("violated", 410284, 14245)
        natural = store.key_probe("fct_reviews", ["LISTING_ID", "REVIEW_DATE", "REVIEWER_NAME"]).content
        assert (natural["verdict"], natural["distinct_keys"]) == ("violated", 409667)
        hosts = store.key_probe("dim_hosts", ["HOST_ID"]).content
        assert (hosts["verdict"], hosts["rows_scanned"]) == ("holds_full_relation", 14111)


def test_real_project_audit_reproduces_registered_issues(ade_build: tuple[str, Path]) -> None:
    from catalog_steward.ade.catalog import audit_project

    name, destination = ade_build
    result = audit_project(name, destination)
    assert [item["id"] for item in result["issues"] if item["reproduced"] is False] == []
    assert all(row.get("grain_full_relation", "unique") == "unique" for row in result["assets"])
    assert all(item["full_relation_violations"] == 0 for row in result["assets"] for item in row["claims"])
    if name == "airbnb":
        assert set(result["excluded_targets"]) == {
            "model.airbnb.dim_dates",
            "model.airbnb.fct_reviews",
            "model.airbnb.mom_agg_reviews",
            "model.airbnb.src_reviews",
            "model.airbnb.wow_agg_reviews",
        }
    else:
        assert result["excluded_targets"] == {}


def test_excluded_targets_cover_direct_neighbors() -> None:
    from catalog_steward.ade.catalog import excluded_targets

    manifest = {"nodes": {
        "model.p.a": {"resource_type": "model", "depends_on": {"nodes": []}},
        "model.p.b": {"resource_type": "model", "depends_on": {"nodes": ["model.p.a"]}},
        "model.p.c": {"resource_type": "model", "depends_on": {"nodes": ["model.p.b"]}},
        "model.p.d": {"resource_type": "model", "depends_on": {"nodes": ["model.p.c"]}},
    }}
    issues = [{"id": "x", "assets": ["model.p.b"], "exclude_from_clean_controls": True}, {"id": "y", "assets": ["model.p.d"]}]
    assert excluded_targets(manifest, issues) == {"model.p.a": ["x"], "model.p.b": ["x"], "model.p.c": ["x"]}
