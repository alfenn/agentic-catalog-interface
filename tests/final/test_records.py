from __future__ import annotations

import copy
import json
import re

import jsonschema
import pytest

from catalog_steward import records
from catalog_steward.records import RecordError, RunKey, RunRecord, SealedMaterialError

HASH = "a" * 64
ASSET = "model.helixops_saas.fct_monthly_revenue"


def plan(**action):
    return {
        "schema": "final-plan/2",
        "summary": "One grain finding.",
        "unresolved_questions": [],
        "findings": [
            {
                "issue_type": "grain_or_join_drift",
                "asset": ASSET,
                "field": "grain",
                "claim": "Documented grain is account_id but rows are unique on (account_id, invoice_month).",
                "impact": "high",
                "confidence": "medium",
                "evidence": [{"kind": "command", "ref": "select count(*) ...", "fact": "432 rows, 90 accounts"}],
                "action": {"class": "propose", "operation": "request_review", "rationale": "Grain needs review.", **action},
            }
        ],
    }


def key(**overrides):
    base = {
        "schema": "task-key/1",
        "task_id": "t_0123456789ab",
        "task_revision": "r1",
        "project": "helixops_saas",
        "mode": "remediation",
        "family": "missing_required_metadata",
        "operator": "blank_owner",
        "operator_version": "1",
        "target": ASSET,
        "seed": 20261203,
        "dev": False,
        "required_findings": [
            {
                "req_id": "r0",
                "issue_type": "missing_required_metadata",
                "asset": ASSET,
                "field": "owner",
                "admissible_actions": ["patch", "propose", "report"],
                "patch_allowed": True,
                "repair_required": True,
                "expected_value": {"op": "equals", "value": "finance-analytics"},
                "evidence_requirements": ["catalog_metadata", "dbt_schema", "dbt_manifest"],
                "family_alias": None,
            }
        ],
        "invariants": {"protected_sha256": {"project/models/x.sql": HASH}, "asset_inventory": [ASSET], "warehouse_sha256": HASH},
        "witness": {"kind": "file_fact", "path": "project/models/_owners.yml", "expected": "finance-analytics", "observed": "finance-analytics"},
        "postconditions": [{"check": "field_equals", "asset": ASSET, "field": "owner"}, {"check": "sql_unchanged"}],
        "clean_audit": {"reviewed": False, "benign_diff": False, "notes": ""},
    }
    base.update(overrides)
    return base


def make_key(**overrides):
    values = {
        "project": "helixops_saas",
        "task_id": "t_0123456789ab",
        "task_revision": "r1",
        "input_hash": HASH,
        "condition": "steward-selective-luna",
        "replicate": 1,
    }
    values.update(overrides)
    return records.run_key(**values)


def test_all_schemas_are_valid_draft_2020_12():
    for kind in records.SCHEMA_FILES:
        jsonschema.Draft202012Validator.check_schema(records.schema(kind))


FORBIDDEN_STRICT = {"if", "then", "else", "allOf", "oneOf", "not", "const", "dependentRequired",
                    "dependentSchemas", "patternProperties", "$ref", "$defs", "uniqueItems", "minLength"}


def _walk(node, path="#"):
    if isinstance(node, dict):
        yield path, node
        for name, child in node.items():
            yield from _walk(child, f"{path}/{name}")
    elif isinstance(node, list):
        for index, child in enumerate(node):
            yield from _walk(child, f"{path}/{index}")


def test_codex_schema_is_strict_form():
    strict = records.schema("final_plan_codex")
    for path, node in _walk(strict):
        if not path.endswith("/properties"):
            assert not FORBIDDEN_STRICT & set(node), path
        if node.get("type") == "object":
            assert node.get("additionalProperties") is False, path
            assert set(node["required"]) == set(node["properties"]), path


def test_field_vocabulary_matches_code():
    schema_pattern = records.schema("final_plan")["$defs"]["field"]["pattern"]
    assert schema_pattern == records.FIELD_PATTERN.pattern
    strict_patterns = {node["pattern"] for _, node in _walk(records.schema("final_plan_codex")) if "pattern" in node}
    assert strict_patterns == {schema_pattern}
    for good in ["owner", "description", "grain", "columns.REVIEW_TEXT.not_null", "columns.order_id.unique"]:
        assert records.FIELD_PATTERN.match(good)
    for bad in ["sql", "columns.order_id", "columns.a.b.unique", "owner ", "tests"]:
        assert not records.FIELD_PATTERN.match(bad)


def test_final_plan_validates_and_rejects_bad_shapes():
    records.validate("final_plan", plan())
    records.validate("final_plan", plan(field="owner", value="finance", **{"class": "patch", "operation": "update_catalog_field"}))
    bad = [
        plan(**{"class": "patch", "operation": "update_catalog_field"}),
        plan(**{"class": "patch", "operation": "request_review", "field": "owner"}),
        plan(**{"class": "report", "operation": "request_review"}),
        plan(field="sql"),
    ]
    too_many = plan()
    too_many["findings"] = too_many["findings"] * 6
    wrong_field = plan()
    wrong_field["findings"][0]["field"] = "tests"
    no_evidence = plan()
    no_evidence["findings"][0]["evidence"] = []
    for document in bad + [too_many, wrong_field, no_evidence]:
        with pytest.raises(RecordError):
            records.validate("final_plan", document)


def test_strict_codex_output_is_a_valid_final_plan():
    strict_doc = plan(field=None, value=None)
    records.validate("final_plan_codex", strict_doc)
    records.validate("final_plan", strict_doc)
    loose_doc = plan()
    with pytest.raises(RecordError):
        records.validate("final_plan_codex", loose_doc)


def test_task_key_rules():
    records.validate("task_key", key())
    clean = key(family="clean")
    with pytest.raises(RecordError):
        records.validate("task_key", clean)
    records.validate("task_key", key(family="clean", required_findings=[]))
    with pytest.raises(RecordError):
        records.validate("task_key", key(required_findings=[]))
    review = key(mode="change_review")
    with pytest.raises(RecordError):
        records.validate("task_key", review)
    unpatchable = key()
    unpatchable["required_findings"][0]["patch_allowed"] = False
    with pytest.raises(RecordError):
        records.validate("task_key", unpatchable)
    duplicate = key()
    duplicate["required_findings"].append({**duplicate["required_findings"][0], "req_id": "r1"})
    with pytest.raises(RecordError, match="share"):
        records.validate("task_key", duplicate)
    same_id = key()
    same_id["required_findings"].append({**same_id["required_findings"][0], "field": "description"})
    with pytest.raises(RecordError, match="req_id"):
        records.validate("task_key", same_id)
    probe = key(witness={"kind": "sql_probe", "expected": 1, "observed": 2})
    with pytest.raises(RecordError):
        records.validate("task_key", probe)


def test_public_task_rejects_hints_and_bad_ids():
    task = records.PublicTask(
        task_id="t_0123456789ab", project="airbnb", mode="change_review", scope=("model.airbnb.fct_reviews",),
        contract_version="0.1.0", instruction="Review the proposed change.",
    )
    assert records.PublicTask.from_dict(task.to_dict()) == task
    with pytest.raises(RecordError):
        records.validate("public_task", {**task.to_dict(), "family": "grain_or_join_drift"})
    with pytest.raises(RecordError):
        records.validate("public_task", {**task.to_dict(), "task_id": "t_grain_fct_01"})
    with pytest.raises(RecordError):
        records.validate("public_task", {**task.to_dict(), "scope": ["fct_reviews"]})


def test_canonical_json_and_sha256():
    assert records.canonical_json({"b": 1, "a": [1, "é"]}) == '{"a":[1,"é"],"b":1}'
    assert records.sha256_of({"a": 1, "b": 2}) == records.sha256_of({"b": 2, "a": 1})
    assert records.sha256_of("x") == records.sha256_of(b"x")
    with pytest.raises(ValueError):
        records.canonical_json(float("nan"))


def test_run_key_and_run_id():
    first = make_key()
    assert re.fullmatch(r"[0-9a-f]{16}", first.run_id)
    assert first.run_id == records.run_id(first.to_dict()) == make_key().run_id
    assert first.run_id == records.sha256_of(first.to_dict())[:16]
    assert first.retry().attempt == 2 and first.retry().run_id != first.run_id
    assert {make_key(replicate=r).run_id for r in (1, 2, 3)}.__len__() == 3
    assert first.to_dict()["study"] == "final-v1"
    for bad in [{"condition": "steward-luna"}, {"input_hash": "abc"}, {"attempt": 4}, {"replicate": 0},
                {"study": "midway"}, {"project": "jaffle"}]:
        with pytest.raises(RecordError):
            make_key(**bad)
    with pytest.raises(RecordError):
        make_key(attempt=3).retry()


def test_opaque_task_id():
    task_id = records.opaque_task_id("final-v1", "helixops_saas", "r1", 20261203, 7)
    assert re.fullmatch(r"t_[0-9a-f]{12}", task_id)
    assert task_id == records.opaque_task_id("final-v1", "helixops_saas", "r1", 20261203, 7)
    ids = {records.opaque_task_id("final-v1", project, "r1", 20261203, n) for project in records.PROJECTS for n in range(52)}
    assert len(ids) == 104
    assert task_id != records.opaque_task_id("final-v1", "helixops_saas", "r2", 20261203, 7)
    with pytest.raises(RecordError):
        records.opaque_task_id("final-v1", "helixops_saas", "r1", 20261203, -1)


def _public_dir(root, order):
    files = {"task.json": '{"schema": "public-task/1"}', "project/models/a.sql": "select 1", "warehouse.duckdb": b"\0duck"}
    for name in order:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        content = files[name]
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
    return root


def test_input_and_artifact_hashes(tmp_path):
    one = _public_dir(tmp_path / "one", ["task.json", "project/models/a.sql", "warehouse.duckdb"])
    two = _public_dir(tmp_path / "two", ["warehouse.duckdb", "project/models/a.sql", "task.json"])
    assert records.input_hash(one) == records.input_hash(two)
    hashes = records.artifact_hashes(one)
    assert sorted(hashes) == ["project/models/a.sql", "task.json", "warehouse.duckdb"]
    assert hashes["task.json"] == records.sha256_of('{"schema": "public-task/1"}')
    (two / "project/models/a.sql").write_text("select 2")
    assert records.input_hash(one) != records.input_hash(two)
    (one / ".DS_Store").write_text("x")
    assert "/.DS_Store" not in "/".join(records.artifact_hashes(one))


@pytest.mark.parametrize(
    "name,content",
    [
        ("task_key.json", "{}"),
        ("keys/oracle_plan.json", "{}"),
        ("reverse_map.json", "{}"),
        ("solution/solve.sh", "echo"),
        ("notes.json", '{"schema": "task-key/1"}'),
        ("project/README.md", 'see "required_findings" here'),
        ("labels.csv", "group,label"),
        ("data/episodes/manifest.yaml", "episodes: []"),
    ],
)
def test_sealed_material_is_detected(tmp_path, name, content):
    root = _public_dir(tmp_path / "pub", ["task.json", "project/models/a.sql"])
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    assert records.sealed_material(root)
    with pytest.raises(SealedMaterialError):
        records.assert_no_sealed_material(root)
    with pytest.raises(SealedMaterialError):
        records.input_hash(root)


def test_clean_public_dir_passes(tmp_path):
    root = _public_dir(tmp_path / "pub", ["task.json", "project/models/a.sql", "warehouse.duckdb"])
    records.assert_no_sealed_material(root)
    assert records.main(["check-sealed", str(root)]) == 0


def record(key_value=None, **overrides):
    values = {"run_key": key_value or make_key(), "accepted": True, "status": "completed",
              "versions": {"git_sha": "269e8b1", "codex": None}, "model": "openai/gpt-6-luna", "effort": "low",
              "reward": 1, "artifacts": {"logs/agent/plan.json": HASH}}
    values.update(overrides)
    return RunRecord(**values)


def test_run_record_round_trip_and_limits():
    rec = record()
    payload = rec.to_dict()
    assert payload["limits"] == {"agent_timeout_sec": 1800, "max_turns": None, "setup_timeout_sec": 1800,
                                 "verifier_timeout_sec": 600}
    assert RunRecord.from_dict(payload) == rec
    with pytest.raises(RecordError):
        record(limits={"agent_timeout_sec": 1800, "max_turns": 12})
    with pytest.raises(RecordError):
        record(status="infra_error", reward=0, accepted=False)
    with pytest.raises(RecordError):
        record(status="timeout", reward=1)
    record(status="timeout", reward=0)
    tampered = copy.deepcopy(payload)
    tampered["run_id"] = "0" * 16
    with pytest.raises(RecordError, match="does not match"):
        RunRecord.from_dict(tampered)
    with pytest.raises(RecordError):
        record(extra={"unknown_top_level": 1})


def test_retry_policy():
    first = record(status="infra_error", reward=None, accepted=False, error="container exited 137")
    second_key = first.run_key.retry()
    second = record(second_key, retry_of=first.run_id, status="timeout", reward=0)
    assert records.check_slot_attempts([second, first]) == second
    exhausted = [first]
    k = first
    for _ in range(2):
        k = record(k.run_key.retry(), retry_of=k.run_id, status="infra_error", reward=None, accepted=False)
        exhausted.append(k)
    assert records.check_slot_attempts(exhausted) is None
    scored_then_retried = [record(status="timeout", reward=0, accepted=False),
                           record(make_key(attempt=2), retry_of=make_key().run_id)]
    with pytest.raises(RecordError, match="scored outcome"):
        records.check_slot_attempts(scored_then_retried)
    with pytest.raises(RecordError, match="retry"):
        record(make_key(attempt=1), retry_of="0" * 16)
    with pytest.raises(RecordError, match="accepted"):
        records.check_slot_attempts([record(accepted=False)])
    with pytest.raises(RecordError, match="slots"):
        records.check_slot_attempts([first, record(make_key(replicate=2, attempt=2), retry_of=first.run_id)])


def test_write_audit_and_trace_event():
    entry = records.WriteAuditEntry(seq=0, ts="2026-12-07T10:00:00Z", run_key=make_key().to_dict(), actor="codex",
                                    asset=ASSET, field="owner", value_sha256=HASH, decision="deny", outcome="denied")
    assert entry.to_dict()["outcome"] == "denied"
    with pytest.raises(RecordError):
        records.WriteAuditEntry(**{**entry.to_dict(), "outcome": "submitted"})
    event = records.TraceEvent(run_id=make_key().run_id, seq=0, actor="steward", phase="preload", action="preload_evidence",
                               source={"artifact": "steward_ledger.jsonl", "line": 1})
    assert set(event.to_dict()) == set(records.schema("trace_event")["required"])
    with pytest.raises(RecordError):
        records.TraceEvent(**{**event.to_dict(), "phase": "thinking"})
    with pytest.raises(RecordError):
        records.validate("trace_event", {k: v for k, v in event.to_dict().items() if k != "t_start"})


def test_cli_validate(tmp_path, capsys):
    good = tmp_path / "plan.json"
    good.write_text(json.dumps(plan()))
    assert records.main(["validate", "final_plan", str(good)]) == 0
    lines = tmp_path / "audit.jsonl"
    lines.write_text(json.dumps({"seq": 0}) + "\n")
    assert records.main(["validate", "write_audit", str(lines)]) == 1
    assert "FAILED" in capsys.readouterr().out
