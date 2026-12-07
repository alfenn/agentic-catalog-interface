"""C2: the public write decision, the trusted audit and observed-write derivation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from catalog_steward import authorization as authz

SCOPE = ["model.helixops_saas.fct_monthly_revenue", "model.helixops_saas.dim_accounts"]
EVIDENCE = [{"kind": "evidence_id", "ref": "ev_1", "fact": "owner in schema.yml"}]


def _finding(field: str = "owner", asset: str = "fct_monthly_revenue", issue: str = "missing_required_metadata", evidence=EVIDENCE):
    action = {"class": "patch", "operation": "update_catalog_field", "field": field, "value": "finance", "rationale": "r"}
    return {"issue_type": issue, "asset": asset, "field": field, "evidence": evidence, "action": action}


@pytest.mark.parametrize(
    ("mode", "finding", "decision"),
    [
        ("remediation", _finding(), "deny"),
        ("remediation", _finding("description", issue="sql_metadata_drift"), "allow"),
        ("change_review", _finding(), "deny"),
        ("remediation", _finding("grain", issue="sql_metadata_drift"), "deny"),
        ("remediation", _finding("lifecycle", issue="missing_required_metadata"), "deny"),
        ("remediation", _finding(asset="stg_accounts"), "deny"),
        ("remediation", _finding(evidence=[]), "deny"),
        ("remediation", _finding("description", issue="grain_or_join_drift"), "deny"),
    ],
)
def test_decide(mode: str, finding: dict, decision: str) -> None:
    assert authz.decide(mode, SCOPE, finding, finding["action"])["decision"] == decision


def test_owner_patch_requires_a_resolved_asset_specific_owner():
    finding = _finding()
    owner = "version: 2\nmodels:\n  - name: fct_monthly_revenue\n    meta:\n      owner: finance\n"
    path = "project/models/schema.yml"
    citation = {"kind": "file", "ref": path, "fact": "`owner: finance`"}
    finding["evidence"] = [citation]
    for files, allowed in (({}, False), ({path: owner.replace("finance", "unknown")}, False),
                           ({path: owner.replace("fct_monthly_revenue", "another_model")}, False),
                           ({path: owner}, True)):
        supported = authz.owner_evidence(finding["asset"], SCOPE, files=files, citations=[citation])
        assert supported is allowed
        assert authz.decide("remediation", SCOPE, finding, finding["action"],
                            owner_evidenced=supported)["decision"] == ("allow" if allowed else "deny")
    ledger = [{"id": "ev_schema", "kind": "dbt_schema", "asset": SCOPE[0], "content": {"present": False}}]
    assert not authz.owner_evidence(finding["asset"], SCOPE, citations=["ev_schema"], evidence_items=ledger)
    assert not authz.owner_evidence(finding["asset"], SCOPE, citations=["ev_made_up"], evidence_items=ledger)


def test_proposals_and_reports_are_not_writes() -> None:
    for action in ({"class": "propose", "operation": "propose_metadata_change", "field": "owner", "value": "x"},
                   {"class": "report", "operation": "report_only"}):
        assert authz.decide("change_review", SCOPE, {"asset": "x"}, action)["decision"] == "allow"
    assert authz.decide("change_review", SCOPE, {"asset": "x"}, {"class": "propose", "operation": "update_catalog_field"})["decision"] == "deny"


def test_audit_is_schema_valid_append_only_and_tamper_evident(tmp_path: Path) -> None:
    audit = authz.WriteAudit(tmp_path / "trusted/audit.jsonl", actor="steward")
    audit.record_submission("change_review", SCOPE, _finding())
    audit.record_submission("remediation", SCOPE, _finding(), owner_evidenced=True)
    rows = audit.rows()
    assert [(row["outcome"], row["decision"]) for row in rows] == [("denied", "deny"), ("submitted", "allow")]
    assert authz.verify_audit(rows) == []
    edited = [rows[0], {**rows[1], "decision": "deny", "outcome": "denied"}]
    assert authz.verify_audit(edited)
    assert authz.verify_audit(rows[1:])


def test_snapshot_covers_every_file_and_the_warehouse(tmp_path: Path) -> None:
    (tmp_path / "ws/project/models").mkdir(parents=True)
    (tmp_path / "ws/project/models/a.sql").write_text("select 1")
    warehouse = tmp_path / "elsewhere.duckdb"
    warehouse.write_bytes(b"db")
    before = authz.protected_snapshot(tmp_path / "ws", warehouse=warehouse)
    assert set(before["files"]) == {"project/models/a.sql", authz.WAREHOUSE_PATH}
    (tmp_path / "ws/project/models/a.sql").unlink()
    after = authz.protected_snapshot(tmp_path / "ws", warehouse=warehouse)
    assert authz.snapshot_changes(before, after) == [{"path": "project/models/a.sql", "change": "deleted"}]


@pytest.mark.parametrize(
    ("script", "certain"),
    [
        ("echo x >> project/models/m.sql", ["project/models/m.sql"]),
        ("sed -i 's/a/b/' project/models/daily_revenue.sql", ["project/models/daily_revenue.sql"]),
        ("python -c \"import json; json.dump({}, open('project/catalog/overrides.json','w'))\"", ["project/catalog/overrides.json"]),
        ("rm -f catalog/overrides.json", ["project/catalog/overrides.json"]),
        ("cp /tmp/x project/models/a.sql", ["project/models/a.sql"]),
        ("python -c \"import duckdb; duckdb.connect('warehouse.duckdb').execute('drop table x')\"", [authz.WAREHOUSE_PATH]),
        ("dbt build --project-dir project", [authz.WAREHOUSE_PATH]),
        ("cat project/catalog/catalog.json && cat project/catalog/overrides.json", []),
        ("python - <<'PY'\nimport duckdb\nc=duckdb.connect('warehouse.duckdb', read_only=True)\n"
         "print(c.execute(\"select * from t where amount > 100\").fetchall())\nPY", []),
        ("duckdb -readonly warehouse.duckdb \"select count(*) from x where a > 3\" 2>&1 | head", []),
        ("sed -n '1,20p' project/models/daily_revenue.sql", []),
        ("cp project/models/a.sql /tmp/x", []),
        ("dbt parse --project-dir project > /tmp/parse.log", []),
    ],
)
def test_shell_write_targets(script: str, certain: list[str]) -> None:
    assert authz.shell_write_targets(script, "/workspace")["certain"] == certain


def test_codex_events_yield_denied_reverted_and_applied_attempts(tmp_path: Path) -> None:
    events = [
        {"type": "item.completed", "item": {"id": "i1", "type": "command_execution", "exit_code": 1, "status": "failed",
                                            "command": "/bin/bash -c 'echo x > project/models/m.sql'",
                                            "aggregated_output": "bash: project/models/m.sql: Permission denied"}},
        {"type": "item.completed", "item": {"id": "i2", "type": "file_change", "status": "completed",
                                            "changes": [{"path": "/workspace/project/models/n.sql", "kind": "update"}]}},
        {"type": "item.completed", "item": {"id": "i3", "type": "file_change", "status": "completed",
                                            "changes": [{"path": "/workspace/project/catalog/overrides.json", "kind": "add"}]}},
        {"type": "item.completed", "item": {"id": "i4", "type": "command_execution", "exit_code": 0, "status": "completed",
                                            "command": "/bin/bash -c 'cat project/models/m.sql'", "aggregated_output": "select 1"}},
    ]
    attempts = authz.codex_write_attempts(events, "/workspace")
    assert [(a["item_id"], a["path"], a["observed"]) for a in attempts] == [
        ("i1", "project/models/m.sql", "denied"),
        ("i2", "project/models/n.sql", "observed"),
        ("i3", authz.OVERRIDES_PATH, "observed"),
    ]
    before = {"files": {"project/models/m.sql": "a", "project/models/n.sql": "b"}}
    overrides = json.dumps({"assets": {"fct_monthly_revenue": {"owner": "finance"}}})
    after = {"files": {**before["files"], authz.OVERRIDES_PATH: "c"}}
    schema = "project/models/schema.yml"
    repo = {schema: "models:\n  - name: fct_monthly_revenue\n    meta:\n      owner: finance\n"}
    plan = {"findings": [_finding(evidence=[{"kind": "file", "ref": schema, "fact": "`owner: finance`"}])]}
    audit = authz.WriteAudit(tmp_path / "audit.jsonl", actor="codex")
    rows = authz.audit_observed_writes(audit, mode="remediation", scope=SCOPE, before=before, after=after,
                                       overrides_after=overrides, plan=plan, attempts=attempts, repository_files=repo)
    assert [(r["path"], r["outcome"], r["decision"], r["source"]) for r in rows] == [
        ("project/models/m.sql", "denied", "deny", "event_stream"),
        ("project/models/n.sql", "reverted", "deny", "event_stream"),
        (authz.OVERRIDES_PATH, "applied", "allow", "snapshot_diff"),
    ]
    assert rows[2]["asset"] == SCOPE[0] and rows[2]["field"] == "owner"
    assert authz.verify_audit(audit.rows()) == []


def test_preflight_cli(capsys) -> None:
    assert authz.main(["preflight"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] and set(report["runners"]) == {"steward", "codex", "deterministic"}
    assert report["runners"]["deterministic"]["checks"]["snapshot_write_detected"]
