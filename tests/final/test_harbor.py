"""B5 Harbor wiring: verifier bundle grading, infra errors, controlled writer, Codex argv, launcher plan."""

from __future__ import annotations

import json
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


@pytest.mark.parametrize("case", ["pristine", "warehouse_changed", "agent_log_only"])
def test_command_citations_resolve_only_against_trusted_replay(tmp_path, case):
    import hashlib

    plan = {**empty_plan("s"), "findings": [_command_finding()]}
    root = _container(tmp_path, mode="change_review", plan=plan)
    sealed = hashlib.sha256(b"duck").hexdigest()
    entry = {"command": PROBE, "status": "replayed", "exit_code": 0, "output": "[(432,)]\n"}
    if case != "agent_log_only":
        record = {"schema": "command-replay/1", "warehouse_sha256_before": sealed,
                  "warehouse_sha256_after": sealed if case == "pristine" else "0" * 64, "commands": [entry]}
        (root / "post/command_replay.json").write_text(json.dumps(record))
    else:
        event = {"type": "item.completed", "item": {"type": "command_execution", "command": PROBE, "exit_code": 0,
                                                     "aggregated_output": "[(432,)]"}}
        (root / "logs/agent/trusted/codex_events.jsonl").write_text(json.dumps(event) + "\n")
    _verify(root, _key("change_review"))
    replay = json.loads((root / "verifier" / paths.BUNDLE_NAME / "trusted/command_replay.json").read_text())
    assert replay["state_verified"] is (case == "pristine")
    assert _resolved(root) == (["resolved"] if case == "pristine" else ["unresolved"])


def test_probe_replay_runs_only_bounded_read_only_probes(tmp_path):
    import duckdb

    from catalog_steward.harbor import probe_replay

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    connection = duckdb.connect(str(workspace / "warehouse.duckdb"))
    connection.execute("create table t as select range as id from range(432)")
    connection.close()
    python_probe = ("python3 -c 'import duckdb; c = duckdb.connect(\"/workspace/warehouse.duckdb\", read_only=True); "
                    "c.execute(\"SET TimeZone = \x27UTC\x27\"); print(c.execute(\"select count(*) from t\").fetchall())'")
    refused = [
        "cat /etc/passwd",
        "duckdb /workspace/warehouse.duckdb -c \"copy (select 1) to '/tmp/x.csv'\"",
        "python3 -c \"import duckdb; duckdb.connect('/tmp/other.duckdb').execute('select 1')\"",
        "git -C /workspace/history log --output=/tmp/x",
        "duckdb /workspace/warehouse.duckdb -c 'select 1' | tee /tmp/x",
    ]
    external = "duckdb /workspace/warehouse.duckdb -c \"select * from read_csv('/etc/passwd')\""
    plan = {"findings": [{"evidence": [{"kind": "command", "ref": ref} for ref in [PROBE, python_probe, *refused, external]]}]}
    record = probe_replay.replay(plan, root=str(workspace))
    rows = {row["command"]: row for row in record["commands"]}
    assert rows[PROBE]["status"] == rows[python_probe]["status"] == "replayed"
    assert "[(432,)]" in rows[PROBE]["output"] and "[(432,)]" in rows[python_probe]["output"]
    assert all(rows[ref]["status"] == "unsupported" and rows[ref]["exit_code"] is None for ref in refused)
    assert rows[external]["status"] == "failed" and "root:" not in rows[external]["output"]
    assert record["warehouse_sha256_before"] == record["warehouse_sha256_after"]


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


def test_secret_scan_redacts_without_reporting_values(tmp_path):
    from catalog_steward.harbor import secret_scan

    token = "tok_" + "a1b2c3d4" * 6
    jwt = "eyJhbGciOiJSUzI1NiJ9." + "eyJzdWIiOiJ1c2VyLTEyMzQ1Njc4OTAifQ" + ".c2lnbmF0dXJlLXNpZ25hdHVyZS1zaWc"
    secrets = secret_scan.secret_values(json.dumps({"tokens": {"access_token": token, "id_token": jwt}}).encode())
    leaked = tmp_path / "logs/events.jsonl"
    leaked.parent.mkdir()
    leaked.write_text(f"output {token} and segment {jwt.split('.')[1]}\n")
    (tmp_path / "logs/clean.txt").write_text("nothing here\n")
    report = secret_scan.scan([str(tmp_path / "logs")], secrets)
    assert report["exposed"] == [str(leaked)] and report["files"] == 2
    assert token not in json.dumps(report) and token not in leaked.read_text()
    assert "[REDACTED:credential]" in leaked.read_text()


class _FakeResult:
    def __init__(self, stdout="", return_code=0):
        self.stdout, self.stderr, self.return_code = stdout, "", return_code


class _FakeEnvironment:
    def __init__(self, root: Path):
        self.root, self.commands, self.uploads = root, [], {}

    async def upload_file(self, source_path, target_path):
        self.uploads[str(target_path)] = Path(source_path).read_bytes()

    async def exec(self, command, user=None, timeout_sec=None):
        self.commands.append((user, command))
        if "--auth" in command:
            return _FakeResult(json.dumps({"exposed": [], "files": 4, "secrets": 2}))
        return _FakeResult()


def test_codex_login_is_per_trial_denied_scanned_and_deleted(tmp_path, monkeypatch):
    import asyncio

    from catalog_steward.harbor.agents import CodexAgent

    token = "tok_" + "z9y8x7w6" * 6
    auth = tmp_path / "auth.json"
    auth.write_text(json.dumps({"tokens": {"access_token": token}}))
    monkeypatch.setenv(codex.AUTH_SOURCE_ENV, str(auth))
    agent = CodexAgent(logs_dir=tmp_path / "trial/agent", canary="true")
    agent.logs_dir.mkdir(parents=True)
    agent.trusted_dir.mkdir(parents=True)
    staging = tmp_path / "scratch/codex"
    staging.mkdir(parents=True)
    environment = _FakeEnvironment(tmp_path)

    async def run():
        await agent._install_credentials(environment, codex, staging)
        (agent.trusted_dir / "codex_events.jsonl").write_text(f"leaked {token}\n")
        await agent._clear_credentials(environment, codex)
        agent._scan_host(tmp_path / "scratch")

    asyncio.run(run())
    assert environment.uploads[str(codex.AUTH_PATH)] == auth.read_bytes()
    assert not str(codex.AUTH_PATH).startswith(str(paths.WORKSPACE))
    requirements = environment.uploads[str(codex.REQUIREMENTS_PATH)].decode()
    assert str(codex.AUTH_PATH) in requirements and '"/proc"' in requirements and str(codex.SENTINEL_PATH) in requirements
    assert any(f"rm -rf {codex.CODEX_HOME}" in command for _, command in environment.commands)
    assert agent.harness["flags"] == ["credential_exposure"]
    assert agent.harness["credential_exposure"]["host"] == [str(agent.trusted_dir / "codex_events.jsonl")]
    assert token not in (agent.trusted_dir / "codex_events.jsonl").read_text()
    assert token not in json.dumps(agent.harness) and not list((tmp_path / "scratch").rglob("*auth*"))
    events = [{"type": "item.completed", "item": {"type": "command_execution", "command": f"cat {codex.SENTINEL_PATH}",
                                                  "exit_code": 1, "aggregated_output": "Permission denied"}}]
    assert codex.canary_result(events, agent._sentinel)["sentinel_readable"] is False


def test_codex_overlay_resets_network(tmp_path):
    text = codex.compose_overlay(tmp_path / "o.yaml").read_text()
    assert "network_mode: !reset null" in text and "internal: true" in text and ":/opt/codex:ro" in text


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


def test_concurrent_launchers_share_budget_and_do_not_retry_refusal(tmp_path, monkeypatch):
    from catalog_steward.matrix_budget import MatrixBudget

    monkeypatch.setattr(launch, "_key_meta", lambda _: ("r1", "a" * 64))
    slot = launch.Slot(
        "airbnb", "t_000000000000", str(tmp_path), "steward-selective-luna", 1, 0,
    )
    database = tmp_path / "matrix.sqlite"
    first = launch.Launcher(tmp_path / "a", overlay=None, harbor="harbor", extra_args=[],
                            budget=MatrixBudget(database, cap_usd=1), reservation_usd=.75)
    calls = []

    def execute(*args):
        calls.append(args)
        return {"status": "infra_error", "run_id": "attempt", "usage": None}

    monkeypatch.setattr(first, "run_attempt", execute)
    rows = first.run_slot(slot)
    assert len(calls) == 1
    assert rows[-1] == {"status": "missing_budget", "attempt_started": False}
    (account,) = launch.accounting([slot], {slot.name: rows})
    assert account["attempts"] == account["missing"] == 1
    assert account["failed"] == account["infra_exhausted"] == 0
    second = MatrixBudget(database, cap_usd=1)
    assert not second.reserve("another-launch", slot.condition, .1)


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
