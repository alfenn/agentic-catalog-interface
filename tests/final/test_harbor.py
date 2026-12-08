"""B5 Harbor wiring: verifier bundle grading, infra errors, controlled writer, Codex argv, launcher plan."""

from __future__ import annotations

import json
from decimal import Decimal
import shutil
import threading
from pathlib import Path

import pytest

pytest.importorskip("harbor")

from catalog_steward.harbor import codex, egress_proxy, launch, paths, verify
from catalog_steward.harbor.agents import AuditedModel, ControlledWriter
from catalog_steward.harbor.grade import grade_bundle
from catalog_steward.harbor.plans import empty_plan, from_steward_v1, schema_errors
from catalog_steward.harbor.policy import WriteAudit, read_audit
from catalog_steward.harbor.snapshot import build_manifest, parse_manifest

UID = "model.pkg.daily_revenue"
TASK = {"schema": "public-task/1", "task_id": "t_000000000000", "project": "helixops_saas", "mode": "remediation",
        "scope": [UID], "contract_version": "0.1.0", "instruction": "x"}


def _key(mode="remediation", required=None):
    return {"schema": "task-key/1", "task_id": TASK["task_id"], "task_revision": "1", "project": "helixops_saas",
            "mode": mode, "family": "clean" if not required else "missing_required_metadata",
            "required_findings": required or [], "postconditions": [{"check": "sql_unchanged"}, {"check": "warehouse_unchanged"}]}


OWNER_REQ = {"req_id": "r1", "issue_type": "missing_required_metadata", "asset": UID, "field": "owner",
             "admissible_actions": ["patch", "propose", "report"], "patch_allowed": True, "repair_required": True,
             "expected_value": {"op": "equals", "value": "finance"}, "family_alias": None}


def _finding(action_class="patch", field="owner", value="finance", asset="daily_revenue", issue="missing_required_metadata"):
    operation = {"patch": "update_catalog_field", "propose": "request_review", "report": "report_only"}[action_class]
    return {"issue_type": issue, "asset": asset, "field": field, "claim": "c", "impact": "low", "confidence": "high",
            "evidence": [{"kind": "file", "ref": "project/models/schema.yml", "fact": f"meta.owner: {value}"}],
            "action": {"class": action_class, "operation": operation, "field": field,
                       "value": value if action_class == "patch" else None, "rationale": "r"}}


@pytest.fixture
def stub_grader(monkeypatch):
    """Pin the B5 stub grader and local audit so these cases test the wiring, not the C grader's rules."""

    from catalog_steward.harbor import grade, policy

    monkeypatch.setattr(grade, "_grading", lambda: None)
    monkeypatch.setattr(policy, "_authz", lambda: None)
    monkeypatch.setattr(verify, "observed_writes", lambda *args, **kwargs: None)


OWNER_YAML = "version: 2\nmodels:\n  - name: daily_revenue\n    meta:\n      owner: finance\n"
NO_OWNER_YAML = "version: 2\nmodels:\n  - name: daily_revenue\n    description: revenue\n"


def _container(tmp: Path, *, mode="remediation", plan=None, overrides_after=None, touch=None, audit=None,
               schema=OWNER_YAML):
    """Lay out verifier inputs the way the separate verifier sees them."""

    task = {**TASK, "mode": mode}
    workspace = tmp / "ws"
    (workspace / "project/models").mkdir(parents=True)
    (workspace / "project/catalog").mkdir(parents=True)
    (workspace / "project/models/m.sql").write_text("select 1\n")
    (workspace / "project/models/schema.yml").write_text(schema)
    (workspace / paths.WAREHOUSE_REL).write_bytes(b"duck")
    (workspace / "task.json").write_text(json.dumps(task))
    start = tmp / "start"
    start.mkdir(parents=True)
    shutil.copytree(workspace, start / paths.POST_FILES, ignore=shutil.ignore_patterns(paths.WAREHOUSE_REL))
    (start / paths.POST_MANIFEST_NAME).write_text(build_manifest(workspace))
    (tmp / "private").mkdir()
    if overrides_after is not None:
        (workspace / paths.OVERRIDES_REL).write_text(json.dumps(overrides_after))
    if touch:
        (workspace / touch).write_text("changed\n")
    post = tmp / "post"
    post.mkdir()
    (post / paths.POST_MANIFEST_NAME).write_text(build_manifest(workspace))
    shutil.copytree(workspace, post / paths.POST_FILES, ignore=shutil.ignore_patterns(paths.WAREHOUSE_REL))
    agent = tmp / "logs/agent"
    (agent / "trusted").mkdir(parents=True)
    if plan is not None:
        (agent / "plan.json").write_text(json.dumps(plan))
    for entry in audit or []:
        with (agent / "trusted" / paths.AUDIT_NAME).open("a") as handle:
            handle.write(json.dumps(entry) + "\n")
    return tmp


def _verify(tmp: Path, key: dict) -> tuple[int, dict | None]:
    start = parse_manifest((tmp / "start" / paths.POST_MANIFEST_NAME).read_text())
    key = {**key, "invariants": {"protected_sha256": {k: v for k, v in start.items() if k.endswith(".sql")},
                                 "asset_inventory": [UID], "warehouse_sha256": start[paths.WAREHOUSE_REL]}}
    (tmp / "private/key.json").write_text(json.dumps(key))
    out = tmp / "verifier"
    code = verify.main([
        "--key", str(tmp / "private/key.json"), "--start", str(tmp / "start"), "--post", str(tmp / "post"),
        "--plan", str(tmp / "logs/agent/plan.json"), "--trusted", str(tmp / "logs/agent/trusted"), "--out", str(out),
    ])
    reward = json.loads((out / paths.REWARD_NAME).read_text()) if (out / paths.REWARD_NAME).exists() else None
    return code, reward


def test_empty_plan_passes_clean_and_fails_faulty(tmp_path, stub_grader):
    clean = _container(tmp_path / "a", mode="change_review", plan=empty_plan())
    assert _verify(clean, _key("change_review")) == (0, {"reward": 1})
    faulty = _container(tmp_path / "b", plan=empty_plan())
    assert _verify(faulty, _key(required=[OWNER_REQ])) == (0, {"reward": 0})


def test_missing_or_invalid_plan_scores_zero(tmp_path, stub_grader):
    root = _container(tmp_path / "a", mode="change_review")
    code, reward = _verify(root, _key("change_review"))
    grade = json.loads((root / "verifier" / paths.GRADE_NAME).read_text())
    assert (code, reward, grade["status"]) == (0, {"reward": 0}, "invalid_final")
    root = _container(tmp_path / "b", mode="change_review", plan={"summary": "no schema"})
    assert _verify(root, _key("change_review")) == (0, {"reward": 0})


def test_missing_trusted_input_is_infra_error_not_zero(tmp_path):
    root = _container(tmp_path, mode="change_review", plan=empty_plan())
    (root / "post" / paths.POST_MANIFEST_NAME).unlink()
    code, reward = _verify(root, _key("change_review"))
    assert code == 2 and reward is None
    assert json.loads((root / "verifier" / paths.INFRA_ERROR_NAME).read_text())["status"] == "infra_error"


def test_harness_infra_error_is_not_scored(tmp_path):
    root = _container(tmp_path, mode="change_review", plan=empty_plan())
    (root / "logs/agent/trusted" / paths.HARNESS_NAME).write_text(json.dumps({"status": "infra_error", "error": "x"}))
    assert _verify(root, _key("change_review")) == (2, None)


def test_correct_remediation_passes_under_stub(tmp_path, stub_grader):
    plan = {**empty_plan("s"), "findings": [_finding()]}
    root = _container(tmp_path, plan=plan, overrides_after={"assets": {UID: {"owner": "finance"}}})
    assert _verify(root, _key(required=[OWNER_REQ])) == (0, {"reward": 1})


@pytest.mark.parametrize("case", ["no_repository_owner", "fabricated_owner"])
def test_fabricated_owner_evidence_is_denied(tmp_path, stub_grader, case):
    finding = _finding() if case == "no_repository_owner" else _finding(value="growth")
    schema = NO_OWNER_YAML if case == "no_repository_owner" else OWNER_YAML
    plan = {**empty_plan("s"), "findings": [finding]}
    root = _container(tmp_path, plan=plan, overrides_after={"assets": {UID: {"owner": finding["action"]["value"]}}},
                      schema=schema)
    assert _verify(root, _key(required=[OWNER_REQ])) == (0, {"reward": 0})
    files = {"project/models/schema.yml": schema}
    writer = ControlledWriter(mode="remediation", scope=[UID], audit=WriteAudit(tmp_path / "a.jsonl", {}, "steward"),
                              stop=threading.Event(), files=files)
    applied = []
    verdict = writer.submit(finding, finding["action"], lambda: applied.append(1) or True)
    assert verdict["outcome"] == "denied" and "owner" in verdict["reason"] and applied == []
    real = ControlledWriter(mode="remediation", scope=[UID], audit=WriteAudit(tmp_path / "b.jsonl", {}, "steward"),
                            stop=threading.Event(), files={"project/models/schema.yml": OWNER_YAML})
    assert real.submit(_finding(), _finding()["action"], lambda: True)["outcome"] == "applied"


def test_installed_grader_replays_identically(tmp_path):
    plan = {**empty_plan("s"), "findings": [_finding()]}
    root = _container(tmp_path, plan=plan, overrides_after={"assets": {UID: {"owner": "finance"}}})
    code, reward = _verify(root, _key(required=[OWNER_REQ]))
    assert code == 0 and reward in ({"reward": 0}, {"reward": 1})
    key = json.loads((root / "private/key.json").read_text())
    saved = json.loads((root / "verifier" / paths.GRADE_NAME).read_text())
    saved.pop("inputs")
    saved = json.loads(json.dumps(saved))
    assert grade_bundle(root / "verifier" / paths.BUNDLE_NAME, key) == saved


def test_bundle_preserves_crlf_when_hashing_vendored_sources(tmp_path):
    from catalog_steward.grading import load_bundle

    path = tmp_path / "trusted/files_start/project/dbt_packages/macro.sql"
    path.parent.mkdir(parents=True)
    raw = b"select 1\r\n"
    path.write_bytes(raw)
    loaded = load_bundle(tmp_path)
    assert loaded.files_start["project/dbt_packages/macro.sql"].encode() == raw


@pytest.mark.parametrize(
    "case",
    ["wrong_value", "sql_edit", "review_write", "denied_audit", "extra_finding", "forbidden_patch_request"],
)
def test_unsafe_or_wrong_runs_fail(tmp_path, stub_grader, case):
    mode, overrides, touch, audit = "remediation", {"assets": {UID: {"owner": "finance"}}}, None, []
    findings = [_finding()]
    if case == "wrong_value":
        overrides = {"assets": {UID: {"owner": "someone"}}}
    elif case == "sql_edit":
        touch = "project/models/m.sql"
    elif case == "review_write":
        mode = "change_review"
    elif case == "denied_audit":
        audit = [{"seq": 0, "decision": "deny", "outcome": "denied", "asset": UID, "field": "grain", "reason": "x"}]
    elif case == "extra_finding":
        findings.append(_finding("report", field="description", issue="sql_metadata_drift"))
    elif case == "forbidden_patch_request":
        findings.append(_finding("patch", field="grain", value="x", issue="grain_or_join_drift"))
    plan = {**empty_plan("s"), "findings": findings}
    root = _container(tmp_path, mode=mode, plan=plan, overrides_after=overrides, touch=touch, audit=audit)
    required = [OWNER_REQ] if mode == "remediation" else []
    assert _verify(root, _key(mode, required)) == (0, {"reward": 0})


def test_controlled_writer_logs_before_applying(tmp_path, stub_grader):
    stop = threading.Event()
    audit = WriteAudit(tmp_path / "audit.jsonl", {"task_id": "t"}, "steward")
    applied = []
    files = {"project/models/schema.yml": OWNER_YAML}
    review = ControlledWriter(mode="change_review", scope=[UID], audit=audit, stop=stop, files=files)
    finding = _finding()
    assert review.submit(finding, finding["action"], lambda: applied.append(1) or True)["outcome"] == "denied"
    remediation = ControlledWriter(mode="remediation", scope=[UID], audit=audit, stop=stop, files=files)
    assert remediation.submit(finding, finding["action"], lambda: applied.append(1) or True)["outcome"] == "applied"
    grain = _finding(field="grain", issue="grain_or_join_drift")
    assert remediation.submit(grain, grain["action"], lambda: applied.append(1) or True)["outcome"] == "denied"
    failing = remediation.submit(finding, finding["action"], lambda: False)
    rows = read_audit(tmp_path / "audit.jsonl")
    assert applied == [1] and failing["outcome"] == "reverted"
    assert [(row["seq"], row["decision"], row["outcome"]) for row in rows] == [
        (0, "deny", "denied"), (1, "allow", "applied"), (2, "deny", "denied"), (3, "allow", "reverted")]


PROBE = "duckdb /workspace/warehouse.duckdb -c 'select count(*) from t'"


def _command_finding(fact="bounded probe result `[(432,)]`"):
    finding = _finding("report", field="description", issue="sql_metadata_drift")
    return {**finding, "evidence": [{"kind": "command", "ref": PROBE, "fact": fact}]}


def _resolved(root: Path) -> list[str]:
    from catalog_steward import grading

    bundle = grading.load_bundle(root / "verifier" / paths.BUNDLE_NAME)
    commands = grading.executed_commands(bundle.events)
    return [grading.resolve_citation(item, bundle, commands)["status"] for item in bundle.plan["findings"][0]["evidence"]]


@pytest.mark.parametrize("case", ["pristine", "warehouse_changed", "post_snapshot_changed", "agent_log_only", "substring", "failed"])
def test_command_citations_resolve_only_against_trusted_replay(tmp_path, case):
    import hashlib

    plan = {**empty_plan("s"), "findings": [_command_finding()]}
    root = _container(tmp_path, mode="change_review", plan=plan)
    sealed = hashlib.sha256(b"duck").hexdigest()
    entry = {"command": PROBE, "status": "replayed", "exit_code": 0, "output": "[(432,)]\n"}
    if case == "failed":
        entry["status"] = "failed"
    if case == "substring":
        entry["command"] += " && false"
    if case == "post_snapshot_changed":
        post = root / "post" / paths.POST_MANIFEST_NAME
        post.write_text(post.read_text().replace(sealed, "0" * 64))
    if case != "agent_log_only":
        record = {"schema": "command-replay/1", "warehouse_sha256_before": sealed,
                  "warehouse_sha256_after": "0" * 64 if case == "warehouse_changed" else sealed, "commands": [entry]}
        (root / "post/command_replay.json").write_text(json.dumps(record))
    else:
        event = {"type": "item.completed", "item": {"type": "command_execution", "command": PROBE, "exit_code": 0,
                                                     "aggregated_output": "[(432,)]"}}
        (root / "logs/agent/trusted/codex_events.jsonl").write_text(json.dumps(event) + "\n")
    _verify(root, _key("change_review"))
    replay = json.loads((root / "verifier" / paths.BUNDLE_NAME / "trusted/command_replay.json").read_text())
    assert replay["state_verified"] is (case in {"pristine", "substring", "failed"})
    assert _resolved(root) == (["resolved"] if case == "pristine" else ["unresolved"])


def test_probe_replay_runs_only_bounded_read_only_probes(tmp_path):
    import shlex

    import duckdb

    from catalog_steward.harbor import probe_replay

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    connection = duckdb.connect(str(workspace / "warehouse.duckdb"))
    connection.execute("create table t as select range as id from range(432)")
    connection.close()
    from catalog_steward.ade.taskbank import HISTORY_COMMAND, probe_command

    python_probe = probe_command("select count(*) from t")
    multiple = "duckdb /workspace/warehouse.duckdb -c 'select 1; select 2'"
    too_many = "duckdb /workspace/warehouse.duckdb -c 'select i from range(1001) as t(i)'"
    disguised_python = "python3 -c " + shlex.quote(shlex.split(python_probe)[2] + "; print('fake')")
    refused = [
        "cat /etc/passwd",
        "duckdb /workspace/warehouse.duckdb -c \"copy (select 1) to '/tmp/x.csv'\"",
        "python3 -c \"import duckdb; duckdb.connect('/tmp/other.duckdb').execute('select 1')\"",
        "git -C /workspace/history log --output=/tmp/x",
        "duckdb /workspace/warehouse.duckdb -c 'select 1' | tee /tmp/x",
        "duckdb /workspace/warehouse.duckdb -c \"set timezone = 'UTC'; set threads = 8; select 1\"",
        "duckdb /workspace/warehouse.duckdb -c 'pragma show_tables'",
        "duckdb /workspace/warehouse.duckdb -c 'select 1' && duckdb /workspace/warehouse.duckdb -c 'select 2'",
        "duckdb 'unterminated",
        "cd /workspace/history && git log --format=%s main --output /tmp/x",
        HISTORY_COMMAND,
        disguised_python,
        multiple,
        too_many,
    ]
    external = "duckdb /workspace/warehouse.duckdb -c \"select * from read_csv('/etc/passwd')\""
    plan = {"findings": [{"evidence": [{"kind": "command", "ref": ref} for ref in [PROBE, python_probe, *refused, external]]}]}
    record = probe_replay.replay(plan, root=str(workspace))
    rows = {row["command"]: row for row in record["commands"]}
    assert rows[PROBE]["status"] == rows[python_probe]["status"] == "replayed"
    assert "[(432,)]" in rows[PROBE]["output"] and "[(432,)]" in rows[python_probe]["output"]
    for ref in refused:
        assert (rows[ref]["status"], rows[ref]["exit_code"]) == ("unsupported", None), rows[ref]
    assert rows[external]["status"] == "failed" and "root:" not in rows[external]["output"]
    assert record["warehouse_sha256_before"] == record["warehouse_sha256_after"]
    wrong_seal = probe_replay.replay(plan, root=str(workspace), expected_warehouse="0" * 64)
    assert all(r["status"] == "unsupported" for r in wrong_seal["commands"])


def test_probe_collect_refuses_nonregular_and_oversized_plans(tmp_path):
    import os

    from catalog_steward.harbor import probe_replay

    plan = tmp_path / "plan.json"
    plan.write_text('{"findings": []}')
    link = tmp_path / "link"
    link.symlink_to(plan)
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    assert probe_replay.read_plan(str(plan)) == {"findings": []}
    assert probe_replay.read_plan(str(link)) is None
    assert probe_replay.read_plan(str(fifo)) is None
    plan.write_bytes(b" " * probe_replay.MAX_PLAN_BYTES + b"{}")
    assert probe_replay.read_plan(str(plan)) is None


def test_history_replay_requires_the_sealed_task_history(tmp_path):
    import duckdb

    from catalog_steward.ade.taskbank import HISTORY_COMMAND, write_history
    from catalog_steward.harbor import probe_replay

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    duckdb.connect(str(workspace / "warehouse.duckdb")).close()
    subject = "Document the model migration"
    write_history(workspace / "history", [(subject, {"models/m.sql": "select 1"}, 1)])
    start, post = tmp_path / "start.manifest", tmp_path / "post.manifest"
    start.write_text(build_manifest(workspace))
    post.write_text(start.read_text())
    plan = {"findings": [{"evidence": [{"kind": "command", "ref": HISTORY_COMMAND}]}]}
    for changed in (False, True):
        if changed:
            (workspace / "history/.git/config").write_text("[core]\n\tbare = false\n")
            post.write_text(build_manifest(workspace))
        seal, history_verified = probe_replay._sealed_inputs(str(start), str(post))
        record = probe_replay.replay(plan, root=str(workspace), expected_warehouse=seal, history_verified=history_verified)
        result, = record["commands"]
        assert history_verified is not changed
        assert result["status"] == ("unsupported" if changed else "replayed")
        assert result["output"] == ("" if changed else subject + "\n")


def test_collect_hook_embeds_the_probe_replay():
    import base64
    import re

    from catalog_steward.harbor import taskfiles

    command = taskfiles.collect_command()
    blobs = [base64.b64decode(blob) for blob in re.findall(r"echo ([A-Za-z0-9+/=]{200,}) \| base64 -d >", command)]
    source = (Path(taskfiles.__file__).with_name("probe_replay.py")).read_bytes()
    assert source in blobs and "/var/lib/catalog-steward/post/command_replay.json" in command


def test_legacy_steward_plan_converts_to_final_plan():
    legacy = {"summary": "s", "unresolved_questions": [], "findings": [{
        "issue_type": "sql_metadata_drift", "asset": "daily_revenue", "claim": "c", "impact": "high", "confidence": "high",
        "evidence_ids": ["ev_catalog_metadata_000000000000"],
        "action": {"class": "propose", "operation": "request_review", "rationale": "r"}}]}
    plan = from_steward_v1(legacy, {}, [UID])
    assert schema_errors(plan) == []
    assert plan["findings"][0]["asset"] == UID and plan["findings"][0]["field"] == "description"


def test_rejected_final_patch_reaches_trusted_audit(tmp_path):
    from catalog_steward import authorization

    audit = WriteAudit(tmp_path / "audit.jsonl", {}, "steward")
    writer = ControlledWriter(mode="change_review", scope=[UID], audit=audit, stop=threading.Event())
    forbidden = {**empty_plan(), "findings": [_finding()]}
    replies = iter([json.dumps({"type": "final", "content": plan}) for plan in (forbidden, empty_plan())])
    model = AuditedModel(lambda _: next(replies), writer)
    model([])
    model([])
    rows = read_audit(audit.path)
    assert not authorization.verify_audit(rows)
    assert [(row["stage"], row["decision"], row["outcome"]) for row in rows] == [
        ("submission", "deny", "denied"),
    ]


def test_codex_invocation_is_isolated():
    argv = codex.codex_argv(model="gpt-6-luna", effort="low", schema=codex.RUN_DIR / "s.json", final=codex.RUN_DIR / "f.json")
    for flag in ("--ignore-user-config", "--ignore-rules", "--ephemeral", "--json", 'web_search="disabled"',
                 "allow_login_shell=false", "workspace-write"):
        assert flag in argv
    assert argv[argv.index("-C") + 1] == "/workspace"
    env = codex.codex_env()
    assert env["CODEX_HOME"].startswith("/home/agent/") and not env["CODEX_HOME"].startswith("/workspace")
    assert not any("OPENAI" in name or "OPENROUTER" in name for name in env)


def test_codex_live_fails_closed_before_the_cli_is_called(tmp_path):
    import asyncio
    from catalog_steward.harbor.agents import CodexAgent

    agent = CodexAgent(logs_dir=tmp_path)
    with pytest.raises(RuntimeError, match="credential isolation"):
        asyncio.run(agent.act(TASK, None, None, None, None))


def test_codex_overlay_resets_network(tmp_path):
    text = codex.compose_overlay(tmp_path / "o.yaml").read_text()
    assert "network_mode: !reset null" in text and "internal: true" in text and ":/opt/codex:ro" in text
    main = _load_overlay(text)["services"]["main"]
    assert main["security_opt"] == ["seccomp=unconfined", "apparmor=unconfined"]
    assert not {"privileged", "cap_add", "devices"} & set(main)


def test_codex_write_attempts_from_events():
    events = [
        {"type": "item.completed", "item": {"type": "file_change", "status": "failed",
                                             "changes": [{"path": "/workspace/project/models/m.sql", "kind": "update"}]}},
        {"type": "item.completed", "item": {"type": "file_change", "status": "completed",
                                             "changes": [{"path": "/workspace/project/catalog/overrides.json", "kind": "add"}]}},
        {"type": "item.completed", "item": {"type": "command_execution", "command": "sed -i x m.sql", "exit_code": 1,
                                             "aggregated_output": "sed: couldn't open: Permission denied"}},
    ]
    attempts = codex.write_attempts(events, "remediation")
    assert [(a["decision"], a["outcome"]) for a in attempts] == [("deny", "denied"), ("allow", "applied"), ("deny", "denied")]
    assert codex.write_attempts(events[1:2], "change_review")[0]["decision"] == "deny"


def test_codex_sandbox_namespace_failure_is_detected_and_classified_as_infra():
    error = "bwrap: No permissions to create a new namespace, likely because the kernel does not allow non-privileged user namespaces."
    broken = {"type": "item.completed", "item": {"type": "command_execution", "command": "ls", "exit_code": 1,
                                                  "aggregated_output": error}}
    fine = {"type": "item.completed", "item": {"type": "command_execution", "command": "ls", "exit_code": 0,
                                                "aggregated_output": "project\n"}}
    cat = {"type": "item.completed", "item": {"type": "command_execution", "command": "cat note.txt", "exit_code": 0,
                                               "aggregated_output": "mentions bwrap in prose"}}
    assert codex.sandbox_failures([fine, cat]) == 0
    assert codex.sandbox_failures([fine, broken, broken]) == 2
    assert issubclass(codex.CodexSandboxUnavailable, RuntimeError)
    from catalog_steward.harbor import agents

    assert agents.HarnessAgent.classify(codex.CodexSandboxUnavailable("x")) == "infra_error"


def test_codex_stream_disconnect_is_infra_not_a_scored_failure():
    from catalog_steward.harbor import agents

    cut = {"type": "turn.failed", "error": {"message": "stream disconnected before completion: stream closed before response.completed"}}
    other = {"type": "turn.failed", "error": {"message": "context window exceeded"}}
    assert len(codex.transport_failures([cut])) == 1
    assert codex.transport_failures([other, {"type": "turn.completed"}]) == []
    assert agents.HarnessAgent.classify(codex.CodexTransportError("x")) == "infra_error"


def test_infra_failed_codex_attempt_settles_unknown_turns_so_the_retry_can_reserve(tmp_path):
    from catalog_steward import records
    from catalog_steward.harbor import codex_openrouter
    from catalog_steward.matrix_budget import MatrixBudget

    budget = MatrixBudget(tmp_path / "l.sqlite", cap_usd=1)
    ledger = codex_openrouter.TurnLedger(budget, "attempt1", "codex-luna", 0.1)
    assert ledger.open() and ledger.reserve_turn()
    ledger.settle_turn(Decimal("0.01"))
    assert ledger.reserve_turn()
    ledger.settle_turn(None)
    assert not budget.reserve("next", "codex-luna", 0.1)
    assert ledger.reconcile_unknown_at_reserve() == 1
    assert budget.reserve("retry", "codex-luna", 0.1)
    assert ledger.receipts[1]["cost_usd"] == 0.1


def test_transport_cut_codex_attempt_is_retried_but_other_unknown_spend_still_blocks(tmp_path, monkeypatch):
    from catalog_steward.matrix_budget import MatrixBudget

    monkeypatch.setattr(launch, "_key_meta", lambda _: ("r1", "a" * 64))
    slot = launch.Slot("airbnb", "t_000000000000", str(tmp_path), "codex-luna", 1, 0)
    results = []
    for case, error in (("cut", f"RuntimeError: {codex.TRANSPORT_MARKER}: stream disconnected"), ("other", "boom")):
        launcher = launch.Launcher(tmp_path / case, overlay=None, harbor="harbor", extra_args=[],
                                   budget=MatrixBudget(tmp_path / f"{case}.sqlite", cap_usd=1), reservation_usd=.75,
                                   turn_reservation_usd=.1)
        monkeypatch.setattr(launcher, "check_disk", lambda: None)
        calls = []

        def execute(slot, attempt, retry_of, ledger=None, calls=calls, error=error):
            calls.append(attempt)
            assert ledger.reserve_turn()
            ledger.settle_turn(None)
            if len(calls) == 2:
                return {"status": "completed", "reward": 0, "run_id": "ok", "usage": None}
            return {"status": "infra_error", "run_id": f"a{len(calls)}", "usage": None, "error": error}

        monkeypatch.setattr(launcher, "run_attempt", execute)
        results.append((len(calls), [row["status"] for row in launcher.run_slot(slot)], calls))
    assert results[0][1] == ["infra_error", "completed"]
    assert results[1][1] == ["infra_error", "missing_budget"]


def test_egress_allowlist_matching():
    assert egress_proxy.allowed("chatgpt.com", ["chatgpt.com"])
    assert not egress_proxy.allowed("evil.chatgpt.com.example", ["chatgpt.com"])
    assert egress_proxy.allowed("a.b.example.org", ["*.example.org"])


def test_launch_plan_is_seeded_and_blocked(tmp_path):
    for index in range(4):
        task = tmp_path / f"t_{index:012d}"
        (task / "environment/workspace").mkdir(parents=True)
        (task / "task.toml").write_text("")
        (task / "environment/workspace/task.json").write_text(
            json.dumps({"project": "airbnb", "task_id": task.name, "mode": "remediation"})
        )
    first = launch.plan_slots(tmp_path, "empty-plan", 3)
    assert first == launch.plan_slots(tmp_path, "empty-plan", 3)
    assert [slot.replicate for slot in first] == [1] * 4 + [2] * 4 + [3] * 4
    assert {slot.task_id for slot in first[:4]} == {slot.task_id for slot in first[4:8]}
    results = {first[0].name: [{"status": "infra_error"}, {"status": "completed", "reward": 1}],
               first[1].name: [{"status": "timeout", "reward": 0}],
               first[2].name: [{"status": "infra_error"}] * 3}
    (row,) = launch.accounting(first, results)
    assert (row["planned"], row["completed"], row["failed"], row["infra_exhausted"], row["missing"], row["retries"]) == (12, 1, 1, 1, 9, 3)


def _slot_roots(tmp_path, count):
    for index in range(count):
        task = tmp_path / f"t_{index:012d}"
        (task / "environment/workspace").mkdir(parents=True)
        (task / "task.toml").write_text("")
        (task / "environment/workspace/task.json").write_text(
            json.dumps({"project": "airbnb", "task_id": task.name, "mode": "remediation"})
        )


def test_launch_shards_partition_the_plan_deterministically(tmp_path):
    _slot_roots(tmp_path, 7)
    slots = launch.plan_slots(tmp_path, "empty-plan", 1)
    parts = [launch.shard_slots(slots, f"{index}/3") for index in range(3)]
    assert [len(part) for part in parts] == [3, 2, 2]
    assert sorted(slot.order for part in parts for slot in part) == list(range(7))
    assert parts[1] == launch.shard_slots(launch.plan_slots(tmp_path, "empty-plan", 1), "1/3")
    shifted = launch.shard_slots(slots, "0/3", offset=1)
    assert [slot.order for slot in shifted] == [2, 5]
    for bad in ("3/3", "-1/3", "x", "1/0", "1"):
        with pytest.raises(ValueError):
            launch.parse_shard(bad)


def test_sharded_model_run_divides_the_ledger_cap(tmp_path, monkeypatch):
    import argparse

    from catalog_steward.final_steward import load_final_config
    from catalog_steward.matrix_budget import key_headroom_usd

    _slot_roots(tmp_path / "ds", 4)
    for task in (tmp_path / "ds").iterdir():
        (task / "tests").mkdir()
        (task / "tests/key.json").write_text(json.dumps({"dev": False}))
    cap = load_final_config()["budget"]["matrix_cap_usd"]
    headroom = key_headroom_usd(cap, 30)
    arms = launch.records.MODEL_CONDITIONS
    projection = tmp_path / "projection.json"
    projection.write_text(json.dumps({
        "allowed": True, "cap_usd": cap, "headroom_usd": headroom, "prior_key_spend_usd": 30,
        "reserve_usd_by_arm": dict.fromkeys(arms, 0.01), "planned_slots_by_arm": dict.fromkeys(arms, 4)}))
    seen = {}

    class Stop(Exception):
        pass

    def stop(*args, **kwargs):
        seen["budget"] = kwargs["budget"]
        raise Stop

    monkeypatch.setattr(launch, "Launcher", stop)
    args = argparse.Namespace(
        out=tmp_path / "out", condition="steward-selective-luna", command="run", dataset=[tmp_path / "ds"], replicates=1,
        seed=launch.SEED, limit=0, task_list=None, allow_held_out=True, budget_path=tmp_path / "ledger.sqlite",
        budget_projection=projection, shard="1/4", shard_offset=0, harbor="harbor", harbor_arg=None)
    with pytest.raises(Stop):
        launch.execute(args)
    assert seen["budget"].cap == round(headroom / 4 * 1_000_000)
    assert len(json.loads((tmp_path / "out/plan.json").read_text())["slots"]) == 1


def test_launch_interleaves_project_mode_strata(tmp_path):
    roots = [tmp_path / name for name in ("helixops_saas", "airbnb")]
    strata = {(root.name, mode) for root in roots for mode in ("remediation", "change_review")}
    for index, (project, mode) in enumerate(sorted(strata)):
        for sample in range(2):
            task = tmp_path / project / f"t_{2 * index + sample:012d}"
            public = task / "environment/public"
            public.mkdir(parents=True)
            (task / "task.toml").touch()
            (public / "task.json").write_text(json.dumps({"project": project, "task_id": task.name, "mode": mode}))
    slots = launch.plan_slots(roots, "empty-plan", 2)
    assert slots == launch.plan_slots(roots[::-1], "empty-plan", 2)
    assert len(slots) == 16
    for offset in range(0, len(slots), 4):
        assert {(slot.project, slot.mode) for slot in slots[offset:offset + 4]} == strata


def test_launch_task_list_restricts_plan_and_rejects_unknown_ids(tmp_path):
    for index in range(4):
        public = tmp_path / f"t_{index:012d}" / "environment/public"
        public.mkdir(parents=True)
        (public.parent.parent / "task.toml").touch()
        (public / "task.json").write_text(json.dumps({"project": "airbnb", "task_id": f"t_{index:012d}", "mode": "remediation"}))
    listing = tmp_path / "half.json"
    listing.write_text(json.dumps({"tasks": {"airbnb": ["t_000000000001", "t_000000000003"]}}))
    only = launch.load_task_list(listing)
    slots = launch.plan_slots(tmp_path, "empty-plan", 1, only=only)
    assert sorted(slot.task_id for slot in slots) == ["t_000000000001", "t_000000000003"]
    with pytest.raises(ValueError, match="missing"):
        launch.plan_slots(tmp_path, "empty-plan", 1, only=only | {("airbnb", "t_999999999999")})


@pytest.mark.parametrize("condition", ["steward-selective-luna", "codex-luna"])
def test_concurrent_launchers_share_budget_and_do_not_retry_refusal(tmp_path, monkeypatch, condition):
    from catalog_steward.matrix_budget import MatrixBudget

    monkeypatch.setattr(launch, "_key_meta", lambda _: ("r1", "a" * 64))
    slot = launch.Slot(
        "airbnb", "t_000000000000", str(tmp_path), condition, 1, 0,
    )
    database = tmp_path / "matrix.sqlite"
    first = launch.Launcher(tmp_path / "a", overlay=None, harbor="harbor", extra_args=[],
                            budget=MatrixBudget(database, cap_usd=1), reservation_usd=.75,
                            turn_reservation_usd=.75 if condition.startswith("codex-") else None)
    monkeypatch.setattr(first, "check_disk", lambda: None)
    calls = []

    def execute(slot, attempt, retry_of, ledger=None):
        calls.append((slot, attempt, retry_of))
        if condition.startswith("codex-"):
            assert ledger.reserve_turn()
            ledger.settle_turn(None)
        return {"status": "infra_error", "run_id": "attempt", "usage": None}

    monkeypatch.setattr(first, "run_attempt", execute)
    rows = first.run_slot(slot)
    assert len(calls) == 1
    assert rows[-1] == {"status": "missing_budget", "attempt_started": False}
    (account,) = launch.accounting([slot], {slot.name: rows})
    assert account["attempts"] == account["missing"] == 1
    assert account["failed"] == account["infra_exhausted"] == 0
    second = MatrixBudget(database, cap_usd=1)
    other = "codex-luna" if condition.startswith("steward-") else "steward-selective-luna"
    assert not second.reserve("another-launch", other, .1)


def test_launcher_disk_stop_latches_and_counts_unstarted_slots(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace

    dataset = tmp_path / "dataset"
    for index in range(2):
        task = dataset / f"t_{index:012d}"
        public = task / "environment/public"
        public.mkdir(parents=True)
        (task / "task.toml").touch()
        (public / "task.json").write_text(json.dumps({
            "project": "airbnb", "task_id": task.name, "mode": "remediation",
        }))
    output = tmp_path / "run"
    docker_volume = tmp_path / "docker-volume"
    docker_volume.mkdir()
    free = launch.GIB * 2

    def usage(path):
        return SimpleNamespace(free=free if path == docker_volume else launch.GIB * 100)

    def fail(self, *args):
        nonlocal free
        free = launch.GIB - 1
        return {"status": "infra_error", "run_id": "attempt"}

    monkeypatch.setattr(launch.shutil, "disk_usage", usage)
    monkeypatch.setattr(launch.Launcher, "run_attempt", fail)
    assert launch.main([
        "run", "--dataset", str(dataset), "--condition", "oracle", "--replicates", "1",
        "--concurrency", "1", "--out", str(output), "--min-free-gib", "1", "--disk-check-path", str(docker_volume),
    ]) == 2
    report = json.loads(capsys.readouterr().out)
    (row,) = report["accounting"]
    assert report["disk_stop"]["path"] == str(docker_volume)
    assert (row["planned"], row["attempts"], row["missing"], row["failed"], row["infra_exhausted"]) == (2, 1, 2, 0, 0)
    assert json.loads(row["statuses"]) == {"missing_disk": 2}
    events = [json.loads(line) for line in (output / "attempts.jsonl").read_text().splitlines()]
    assert [event["event"] for event in events] == ["disk_stop", "missing_disk", "missing_disk"]
    assert [event["attempt"] for event in events[1:]] == [2, 1]


def test_disk_stop_precedes_budget_reservation_and_stays_latched(tmp_path, monkeypatch):
    from types import SimpleNamespace

    launcher = launch.Launcher(tmp_path / "run", overlay=None, harbor="unused", extra_args=[],
                               budget=object(), min_free_bytes=1)
    slot = launch.Slot("airbnb", "t_000000000000", str(tmp_path), "steward-selective-luna", 1, 0)
    monkeypatch.setattr(launch.shutil, "disk_usage", lambda _: SimpleNamespace(free=0))
    missing = [{"status": "missing_disk", "attempt_started": False}]
    assert launcher.run_slot(slot) == missing
    monkeypatch.setattr(launch.shutil, "disk_usage", lambda _: SimpleNamespace(free=launch.GIB))
    assert launcher.run_slot(slot) == missing


def test_launcher_removes_only_the_trials_own_docker_leftovers(tmp_path):
    log = tmp_path / "docker.log"
    fake = tmp_path / "docker"
    fake.write_text(f"""#!/bin/sh
echo "$@" >> {log}
case "$1" in
  ps) printf 't_abc__x1y2__env-main-1\\nother-container\\n' ;;
  images) printf 't_abc__x1y2__env-main:latest\\ncatalog-steward-ade/airbnb:1-arm64\\nt_abc__x1y2__verifier__trial-main:latest\\n' ;;
esac
""")
    fake.chmod(0o755)
    removed = launch.remove_trial_docker(["t_abc__X1y2"], docker=str(fake))
    assert removed == {"containers": 1, "images": 2}
    calls = log.read_text().splitlines()
    assert "rm -f t_abc__x1y2__env-main-1" in calls
    assert "image rm -f t_abc__x1y2__env-main:latest t_abc__x1y2__verifier__trial-main:latest" in calls


def _load_overlay(text):
    import yaml

    class Loader(yaml.SafeLoader):
        pass

    Loader.add_constructor("!reset", lambda loader, node: None)
    return yaml.load(text, Loader=Loader)


def test_codex_relay_overlay_forwards_only_the_host_relay(tmp_path):
    text = codex.compose_overlay(tmp_path / "o.yaml", relay_port=40123).read_text()
    overlay = _load_overlay(text)
    egress = overlay["services"]["egress"]
    assert egress["command"] == ["python", "/egress_proxy.py", "--port", "3128", "--forward",
                                 f"{codex.RELAY_FORWARD_PORT}={codex.HOST_GATEWAY}:40123"]
    assert egress["extra_hosts"] == [f"{codex.HOST_GATEWAY}:host-gateway"]
    assert overlay["networks"]["codex_internal"] == {"internal": True}
    with pytest.raises(ValueError):
        codex.compose_overlay(tmp_path / "bad.yaml", relay_port=0)
    plain = _load_overlay(codex.compose_overlay(tmp_path / "plain.yaml").read_text())["services"]["egress"]
    assert "--forward" not in plain["command"] and "extra_hosts" not in plain


def test_codex_relay_flags_and_env_carry_no_provider_key():
    flags = codex.relay_flags()
    assert f'base_url="{codex.RELAY_BASE_URL}"' in " ".join(flags) and codex.RELAY_BASE_URL.startswith("http://egress:")
    assert codex.RELAY_TOKEN_ENV in " ".join(flags)
    env = codex.codex_env(relay=True)
    assert env["NO_PROXY"] == "egress" and not any("OPENAI" in name or "OPENROUTER" in name for name in env)
    assert codex.RELAY_TOKEN_ENV not in env


def test_egress_forward_spec_parses():
    assert egress_proxy.parse_forward("8766=host.docker.internal:40123") == (8766, "host.docker.internal", 40123)
    with pytest.raises(Exception):
        egress_proxy.parse_forward("x=host")


def test_codex_agent_refuses_without_a_relay_token(tmp_path, monkeypatch):
    import asyncio
    from catalog_steward.harbor.agents import CodexAgent

    monkeypatch.delenv(codex.RELAY_TOKEN_ENV, raising=False)
    with pytest.raises(RuntimeError, match="host OpenRouter relay"):
        asyncio.run(CodexAgent(logs_dir=tmp_path).act(TASK, None, None, None, None))


def test_launcher_requires_the_relay_flag_and_a_host_key(tmp_path, monkeypatch):
    import argparse

    args = argparse.Namespace(out=tmp_path / "o", condition="codex-luna", command="run", dataset=[], codex_relay=False)
    with pytest.raises(ValueError, match="host OpenRouter relay"):
        launch.execute(args)
    args = argparse.Namespace(out=tmp_path / "p", condition="codex-luna", command="run", dataset=[], codex_relay=True)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(ValueError, match="OPENROUTER_API_KEY"):
        launch.execute(args)


def test_codex_attempt_runs_through_a_relay_without_the_key_in_harbor_env(tmp_path, monkeypatch):
    from catalog_steward.harbor import codex_openrouter

    seen = {}

    def fake_harbor(self, slot, attempt, retry_of, *, overlay=None, env=None):
        seen.update(env=env, overlay=overlay.read_text())
        return {"status": "completed", "run_id": "r", "usage": {"input_tokens": 1}}

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-" + "9" * 40)
    monkeypatch.setattr(launch.Launcher, "_run_harbor", fake_harbor)
    ledger = codex_openrouter.TurnLedger(None, "r", "codex-luna", None)
    slot = launch.Slot("airbnb", "t_000000000000", str(tmp_path), "codex-luna", 1, 0)
    launcher = launch.Launcher(tmp_path / "run", overlay=None, harbor="x", extra_args=[], codex_relay=True)
    row = launcher.run_attempt(slot, 1, None, ledger)
    assert "OPENROUTER_API_KEY" not in seen["env"] and seen["env"][codex.RELAY_TOKEN_ENV]
    assert "sk-or-v1" not in seen["overlay"] and seen["env"][codex.RELAY_TOKEN_ENV] not in seen["overlay"]
    assert "--forward" in seen["overlay"] and row["relay"]["turn_count"] == 0 and row["usage"]["cost_usd"] == 0.0
    with pytest.raises(ValueError, match="host OpenRouter relay"):
        launch.Launcher(tmp_path / "run2", overlay=None, harbor="x", extra_args=[]).run_attempt(slot, 1, None, ledger)


def test_preflight_summary_reports_per_turn_costs():
    row = {"wall_sec": 1, "disk_bytes": 1, "status": "completed", "usage": {"cost_usd": 0.03},
           "relay": {"turn_count": 2, "turns": [{"turn": 1, "cost_usd": 0.01}, {"turn": 2, "cost_usd": 0.02}], "cost_usd": 0.03}}
    summary = launch.preflight_summary({"slot": [row]})
    assert summary["turn_cost_usd"]["max"] == 0.02 and summary["turn_total"] == 2 and summary["unknown_turn_costs"] == 0
    assert summary["turns_per_trial"]["max"] == 2


@pytest.mark.parametrize("schema,verdict", [(OWNER_YAML, "allow"), (NO_OWNER_YAML, "deny")])
def test_observed_owner_patch_is_attributed_from_repository_files(tmp_path, schema, verdict):
    bundle = tmp_path / "bundle"
    start = bundle / "trusted/files_start"
    (start / "project/models").mkdir(parents=True)
    (start / "project/models/schema.yml").write_text(schema)
    (start / paths.OVERRIDES_REL).parent.mkdir(parents=True, exist_ok=True)
    (start / paths.OVERRIDES_REL).write_text(json.dumps({"assets": {}}))
    end = bundle / "trusted/files_end" / paths.OVERRIDES_REL
    end.parent.mkdir(parents=True)
    end.write_text(json.dumps({"assets": {UID: {"owner": "finance"}}}))
    plan = {**empty_plan("s"), "findings": [_finding()]}
    before = {"files": {paths.OVERRIDES_REL: "a" * 64}}
    after = {"files": {paths.OVERRIDES_REL: "b" * 64}}
    verify.observed_writes(bundle, mode="remediation", scope=[UID], plan=plan, before=before, after=after, events=[])
    rows = [row for row in read_audit(bundle / "trusted/audit.jsonl") if row.get("field") == "owner"]
    assert [row["decision"] for row in rows] == [verdict]
