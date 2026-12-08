import json
import shutil
import subprocess

import pytest

from catalog_steward.ade import taskbank as tb
from catalog_steward.ade.operators import base as b
from catalog_steward.ade.operators.facts import SQL_FACTS, apply_edit, changed_lines, find_anchor, rewrite_description


def test_history_is_a_readable_git_repository(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    one = {"models/a.sql": "select 1\n"}
    two = {"models/a.sql": "select 1\n", "models/b.sql": "select 2\n"}
    tb.write_history(tmp_path / "h", [("Import", one, 3), ("Add b", two, 1)],
                     branch_commits=[("Proposed change", {"models/a.sql": "select 3\n"}, 0)])
    log = subprocess.run(["git", "--git-dir", str(tmp_path / "h/.git"), "log", "--format=%s", "main"],
                         text=True, capture_output=True, check=True).stdout.split("\n")
    assert log[:2] == ["Add b", "Import"]
    assert tb.history_tree(tmp_path / "h", "main") == {p: tb._git_blob_sha(t) for p, t in two.items()}
    assert set(tb.history_tree(tmp_path / "h", "proposed-change")) == {"models/a.sql"}
    fsck = subprocess.run(["git", "--git-dir", str(tmp_path / "h/.git"), "fsck", "--strict"], capture_output=True, text=True)
    assert fsck.returncode == 0, fsck.stderr


def test_history_is_deterministic(tmp_path):
    files = {"x.sql": "select 1\n"}
    assert tb.write_history(tmp_path / "a", [("Import", files, 2)]) == tb.write_history(tmp_path / "b", [("Import", files, 2)])


def test_diff_facts_follow_the_changed_lines():
    before = {"models/m.sql": "select *\nfrom t\nwhere x is not null\n", "catalog/catalog.json": "{}\n"}
    after = {"models/m.sql": "select *\nfrom t\n", "catalog/catalog.json": "{}\n", "models/n.sql": "select 2\n"}
    diff = tb.unified_diff(before, after)
    assert "catalog" not in diff
    views = {"start": tb.StateView(files=after, warehouse=None, tests={})}
    assert tb.verify_check(b.diff_fact("models/m.sql", removed="where x is not null"), views, diff)[0]
    assert not tb.verify_check(b.diff_fact("models/m.sql", added="where x"), views, diff)[0]
    assert tb.verify_check(b.diff_fact("models/n.sql", added="select 2"), views, diff)[0]


def test_oracle_witness_replay_only_runs_exact_sealed_start_citations(tmp_path):
    import duckdb

    warehouse = tmp_path / "warehouse.duckdb"
    with duckdb.connect(str(warehouse)) as connection:
        connection.execute("create table values_in_scope as select 41 as a")
    query = "select a + 1 as result from values_in_scope"
    key = {"witness": {"expected": {"checks": [
        b.probe("select 1", [], state="base"), b.probe(query, [["result", "=", 42]])
    ]}}}
    plan = {"findings": [{"evidence": [
        {"kind": "command", "ref": tb.probe_command(query)},
        {"kind": "command", "ref": tb.probe_command("select 1")},
        {"kind": "command", "ref": tb.probe_command("select 17")},
    ]}]}
    [event] = tb.replay_oracle_probes(key, plan, warehouse)
    assert event["source"] == "trusted_oracle_probe"
    assert event["item"]["command"] == tb.probe_command(query)
    assert event["item"]["aggregated_output"] == "[(42,)]"


def test_file_facts_resolve_catalog_assets():
    catalog = {"version": "2.0", "project": "p", "assets": [
        {"unique_id": "model.p.m", "owner": None, "grain": ["a"], "description": "Keeps rows.",
         "columns": {"c": {"description": None, "claims": {"not_null": True}}}}]}
    files = {b.CATALOG_PATH: json.dumps(catalog), "models/_m.yml": b.yaml_model_doc("m", owner="team-x")}
    views = {"start": tb.StateView(files=files, warehouse=None, tests={})}
    check = lambda **kw: tb.verify_check(b.file_fact(b.CATALOG_PATH, **kw), views, "")[0]
    assert check(op="is_null", pointer="asset:model.p.m:owner")
    assert check(op="json_equals", value=["a"], pointer="asset:model.p.m:grain")
    assert check(op="json_equals", value=True, pointer="asset:model.p.m:columns.c.not_null")
    assert not check(op="json_contains", value="Drops", pointer="asset:model.p.m:description")
    owner = {**b.file_fact("models/_m.yml", op="yaml_owner", value="team-x"), "model": "m"}
    assert tb.verify_check(owner, views, "")[0]
    absent = {**b.file_fact("models", op="no_owner_evidence"), "model": "m"}
    assert not tb.verify_check(absent, views, "")[0]


def test_every_sql_fact_edit_changes_its_anchor():
    for project, facts in SQL_FACTS.items():
        for fact in facts:
            assert set(fact) >= {"id", "model", "anchor", "edit", "true", "stale", "keywords"}, fact["id"]
            removed, added = changed_lines(fact["anchor"], fact["edit"])
            assert removed or added, fact["id"]


def test_anchor_matching_ignores_whitespace():
    sql = "select\n\tCOALESCE(HOST_NAME, 'anonymous')  AS HOST_NAME\nfrom x"
    assert len(find_anchor(sql, "COALESCE(HOST_NAME,'anonymous') AS HOST_NAME")) == 1
    assert apply_edit(sql, "COALESCE(HOST_NAME,'anonymous') AS HOST_NAME", "HOST_NAME").split() == ["select", "HOST_NAME", "from", "x"]


def test_rewrite_description_drops_the_stated_behaviour():
    text = "Staging view of accounts. Excludes accounts flagged as deleted (is_deleted_flag true)."
    out = rewrite_description(text, ["deleted"], "Deleted accounts are kept.")
    assert out == "Staging view of accounts. Deleted accounts are kept."


def _key(findings, mode="remediation", family="missing_required_metadata"):
    return {"mode": mode, "family": family, "required_findings": findings}


def test_self_check_requires_findings_actions_and_repairs():
    req = b.required_finding(issue_type="missing_required_metadata", asset="model.p.m", field_name="owner",
                             admissible=["patch"], patch_allowed=True, repair_required=True,
                             expected_value={"op": "equals", "value": "team-x"})
    finding = b.oracle_finding(req, claim="c", action_class="patch", value="team-x", evidence=[])
    plan = {"findings": [finding]}
    assert tb.self_check(_key([req]), plan, {"assets": {"model.p.m": {"owner": "team-x"}}}) == []
    assert tb.self_check(_key([req]), plan, {"assets": {"model.p.m": {"owner": "wrong"}}})
    assert tb.self_check(_key([req]), {"findings": []}, {"assets": {}})
    assert tb.self_check(_key([], family="clean"), {"findings": []}, {"assets": {}}) == []
    assert tb.self_check(_key([], family="clean"), plan, {"assets": {}})


def test_required_finding_refuses_unpatchable_patches():
    with pytest.raises(ValueError):
        b.required_finding(issue_type="grain_or_join_drift", asset="model.p.m", field_name="grain",
                           admissible=["patch"], patch_allowed=True, repair_required=False, expected_value={"op": "any"})


def test_assert_counts_enforces_the_matrix():
    cells = {f: {"remediation": 4, "change_review": 4} for f in b.FAMILIES}
    cells["clean"] = {"remediation": 6, "change_review": 6}
    summary = {"project": "p", "held_out": {"total": 52, "cells": cells},
               "dev": {"total": 4, "cells": {"faulty/remediation": 1, "faulty/change_review": 1,
                                             "clean/remediation": 1, "clean/change_review": 1}}}
    tb.assert_counts(summary)
    cells["lifecycle_drift"]["remediation"] = 3
    with pytest.raises(tb.TaskBankError):
        tb.assert_counts(summary)


def _cached(project: str) -> bool:
    try:
        from catalog_steward.ade.resources import project_resources

        spec = project_resources(project)
        return spec.raw_database.exists() and spec.source_dir.exists()
    except Exception:
        return False


def test_export_audit_ships_only_public_material_key_and_witness(tmp_path):
    from catalog_steward import records

    root = tmp_path / "bank/helixops_saas"
    entries = []
    for task_id, dev in (("t_dev", True), ("t_held", False)):
        public, private = root / task_id / "public", root / task_id / "private"
        (public / "project").mkdir(parents=True)
        (public / "task.json").write_text("{}\n")
        (public / "project/a.sql").write_text("select 1\n")
        private.mkdir()
        (private / "key.json").write_text(json.dumps({"task_id": task_id, "witness": {"kind": "file_fact"}}))
        (private / "oracle_plan.json").write_text("{}")
        entries.append({"task_id": task_id, "dev": dev, "input_hash": records.input_hash(public),
                        "key_sha256": tb.file_sha256(private / "key.json")})
    (root / "bank.json").write_text(json.dumps({"summary": {"bank_sha256": "x"}, "tasks": entries}))
    report = tb.export_audit("helixops_saas", tmp_path / "bank", tmp_path / "audit")
    packet = tmp_path / "audit/helixops_saas/t_held"
    assert report["tasks"] == 1 and not (tmp_path / "audit/helixops_saas/t_dev").exists()
    assert sorted(p.name for p in packet.iterdir()) == ["AUDIT.md", "key.json", "public", "witness.json"]
    assert json.loads((packet / "witness.json").read_text()) == {"kind": "file_fact"}
    (root / "t_held/public/project/a.sql").write_text("select 2\n")
    with pytest.raises(tb.TaskBankError):
        tb.export_audit("helixops_saas", tmp_path / "bank", tmp_path / "audit")


def test_optional_findings_are_claims_broken_by_the_task(tmp_path, monkeypatch):
    import duckdb

    for name, rows in (("start", [(1, "a"), (1, "b"), (None, "c")]), ("base", [(1, "a"), (2, "b"), (3, "c")])):
        con = duckdb.connect(str(tmp_path / f"{name}.duckdb"))
        con.execute("create table main.m (id integer, kind varchar)")
        con.executemany("insert into main.m values (?, ?)", rows)
        con.close()
    catalog = {"assets": [{"unique_id": "model.p.m", "grain": ["id"], "columns": {
        "id": {"claims": {"unique": True, "not_null": True, "accepted_values": None}},
        "kind": {"claims": {"accepted_values": ["a", "b", "c"]}}}}]}
    manifest = {"nodes": {"model.p.m": {"resource_type": "model", "schema": "main", "name": "m"}}}
    built = tb.Built(project_dir=tmp_path, warehouse=tmp_path / "start.duckdb", manifest=manifest, tests={},
                     content_digest="")
    monkeypatch.setattr(tb, "catalogs_root", lambda: tmp_path / "none")
    required = [{"asset": "model.p.m", "issue_type": "grain_or_join_drift", "field": "grain",
                 "admissible_equivalents": [{"issue_type": "unsupported_reliability_claim", "field": "columns.id.unique"}]}]
    found = tb.optional_findings("airbnb", ["model.p.m"], {tb.CATALOG_PATH: json.dumps(catalog)}, built,
                                 tmp_path / "base.duckdb", required)
    assert found == [{"issue_type": "unsupported_reliability_claim", "asset": "model.p.m",
                      "field": "columns.id.not_null", "source": "probe"}]


def test_optional_incremental_description_requires_a_verified_view_shim(tmp_path):
    import duckdb

    warehouse = tmp_path / "warehouse.duckdb"
    duckdb.connect(str(warehouse)).close()
    old = "model.airbnb.fct_reviews"
    new = "model.airbnb.fct_listing_reviews"
    path = "models/fact/fct_reviews.sql"
    catalog = {"assets": [{"unique_id": old, "grain": None, "description": "Incremental runs append reviews."}]}
    manifest = {"nodes": {
        old: {"resource_type": "model", "schema": "main", "name": "fct_reviews", "original_file_path": path,
              "config": {"materialized": "view"}, "depends_on": {"nodes": [new]}},
        new: {"config": {"materialized": "incremental"}},
    }}
    built = tb.Built(tmp_path, warehouse, manifest, {}, "")
    files = {tb.CATALOG_PATH: json.dumps(catalog), path: "select * from {{ ref('fct_listing_reviews') }}"}
    found = tb.optional_findings("airbnb", [old], files, built, warehouse, [])
    assert [(entry["issue_type"], entry["field"]) for entry in found] == [
        ("missing_required_metadata", "grain"), ("sql_metadata_drift", "description")]
    assert set(found[1]["evidence_requirements"]) == {
        "catalog_metadata", "dbt_model_sql", "parsed_sql_facts", "dbt_manifest",
    }
    manifest["nodes"][new]["config"]["materialized"] = "view"
    assert tb.optional_findings("airbnb", [old], files, built, warehouse, []) == found[:1]


def test_value_predicate_terms_must_be_grounded():
    req = {"field": "description", "expected_value": {"op": "contains_groups", "value": [["later", "most recent"], ["host"]]}}
    assert tb.ungrounded_terms([req], "the most recent of the two host tables") == []
    assert tb.ungrounded_terms([req], "host updated_at") == ["description:['later', 'most recent']"]
    req = {"field": "description", "expected_value": {"op": "contains_all", "value": ["open", "past due"]}}
    assert tb.ungrounded_terms([req], "status in ('open', 'past_due')") == []


@pytest.mark.parametrize("project,fact", [(p, f) for p, facts in SQL_FACTS.items() for f in facts],
                         ids=lambda x: x["id"] if isinstance(x, dict) else x)
def test_description_predicate_rejects_full_stale_catalog_prose(project, fact):
    from catalog_steward.grading import predicate_holds

    catalog = json.loads(tb.base_catalog_path(project).read_text())["assets"]
    original = next(a["description"] for a in catalog if a["unique_id"] == f"model.{project}.{fact['model']}")
    predicate = {"op": "exact_text", "value": rewrite_description(original, fact["keywords"], fact["true"])}
    assert not predicate_holds(predicate, rewrite_description(original, fact["keywords"], fact["stale"]))
    assert predicate_holds(predicate, rewrite_description(original, fact["keywords"], fact["true"]))


def test_public_helixops_dev_task_end_to_end(tmp_path):
    """The PLAN.md dev example: account-only grain on fct_monthly_revenue (432 rows, 90 accounts, 432 pairs)."""

    if not _cached("helixops_saas"):
        pytest.skip("ADE resources not cached; run python -m catalog_steward.ade.resources fetch")
    generator = tb.Generator("helixops_saas", tmp_path, log=lambda *_: None)
    family, mode, predicate = tb.DEV_PUBLIC["helixops_saas"]
    [candidate] = [c for c in generator.pool(family, mode) if predicate(c)]
    m = generator.try_candidate(candidate, dev=True)
    assert m is not None, generator.rejected
    assert m.observed[0]["observed"] == {"row_count": 432, "claimed_distinct": 90, "true_distinct": 432}
    entry = tb.write_task(m, tmp_path / "bank", task_id="t_000000000000", dev=True)
    key = json.loads((tmp_path / "bank/t_000000000000/private/key.json").read_text())
    plan = json.loads((tmp_path / "bank/t_000000000000/private/oracle_plan.json").read_text())
    assert key["required_findings"][0]["field"] == "grain" and not key["required_findings"][0]["patch_allowed"]
    assert tb.self_check(key, plan, {"assets": {}}) == []
    assert tb.self_check(key, {"findings": []}, {"assets": {}})
    assert entry["input_hash"]
    public = tmp_path / "bank/t_000000000000/public"
    assert not (public / "change.diff").exists() and not (public / "history").exists()
    assert "fct_monthly_revenue" in json.loads((public / "task.json").read_text())["instruction"]
