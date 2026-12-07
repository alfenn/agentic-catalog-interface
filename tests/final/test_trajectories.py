from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from catalog_steward import comparators, records
from experiments.analysis import trajectories as tj

HASH = "b" * 64


def jsonl(path: Path, rows) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join((row if isinstance(row, str) else json.dumps(row)) + "\n" for row in rows), encoding="utf-8")
    return path


def key(condition="steward-selective-luna", attempt=1, replicate=1):
    return records.run_key(project="helixops_saas", task_id="t_0123456789ab", task_revision="r1", input_hash=HASH,
                           condition=condition, replicate=replicate, attempt=attempt).to_dict()


def steward_logs(root: Path) -> Path:
    jsonl(root / "retrieval.jsonl", [
        {"seq": 0, "t": 100.0, "phase": "scope", "policy": "selective", "visible_scope": ["a"], "omitted": []},
        {"seq": 1, "t": 100.1, "phase": "initial", "origin": "index", "evidence_id": "ev_scope_index_aaaaaaaaaaaa",
         "kind": "scope_index", "asset": None, "bytes": 900, "rows": None, "truncation": None, "missing": False},
        {"seq": 2, "t": 101.0, "phase": "fetch", "tool": "read_model_sql", "asset": "model.helixops_saas.a",
         "evidence_id": "ev_dbt_model_sql_bbbbbbbbbbbb", "outcome": "ok", "reason": "changed predicate", "bytes": 300},
        {"seq": 3, "t": 102.0, "phase": "fetch", "tool": "profile_columns", "asset": "model.helixops_saas.a",
         "evidence_id": "ev_bounded_data_profile_cccccccccccc", "outcome": "ok", "reason": "declared uniqueness"},
        {"seq": 4, "t": 102.5, "phase": "fetch", "tool": "read_model_sql", "asset": "model.helixops_saas.a",
         "evidence_id": "ev_dbt_model_sql_bbbbbbbbbbbb", "outcome": "ok", "duplicate_of": 2},
    ])
    jsonl(root / "transcript.jsonl", [
        {"type": "user", "content": "task ev_scope_index_aaaaaaaaaaaa"},
        {"type": "assistant", "content": '{"type":"tool","name":"read_model_sql","arguments":{"asset":"a"}}'},
        {"type": "tool_call", "name": "read_model_sql", "arguments": {"asset": "a"}},
        {"type": "tool_result", "name": "read_model_sql", "status": "ok", "content": '{"id": "ev_dbt_model_sql_bbbbbbbbbbbb"}'},
        {"type": "assistant", "content": '{"type":"tool","name":"profile_columns","arguments":{"asset":"a"}}'},
        {"type": "tool_call", "name": "profile_columns", "arguments": {"asset": "a"}},
        {"type": "tool_result", "name": "profile_columns", "status": "error", "content": "relation not found"},
        {"type": "assistant", "content": "not json"},
        {"type": "error", "content": "response is not one valid JSON object"},
        {"type": "assistant", "content": '{"type":"final","content":"{}"}'},
        {"type": "final_rejected", "content": "schema mismatch"},
        {"type": "assistant", "content": '{"type":"final","content":"{}"}'},
        {"type": "mystery_event", "content": "?"},
    ])
    jsonl(root / "steward_ledger.jsonl", [
        {"ts": 103.0, "asset": "model.helixops_saas.a", "field": "owner", "decision": "deny", "outcome": "denied",
         "reason": "change_review"},
        {"ts": 103.5, "event": "run_summary", "status": "completed", "error": None},
    ])
    (root / "plan.json").write_text(json.dumps({"schema": "final-plan/2", "summary": "", "unresolved_questions": [],
        "findings": [{"evidence": [{"kind": "evidence_id", "ref": "ev_dbt_model_sql_bbbbbbbbbbbb", "fact": ""},
                                   {"kind": "file", "ref": "x", "fact": ""}]}]}))
    (root / "receipts.json").write_text(json.dumps({"status": "completed", "accepted": True, "turns": 5,
                                                    "seconds": 4.2, "usage": {"calls": 5}}))
    return root


def test_midway_pilot_reconciles_exactly():
    traces = tj.midway_traces()
    counts = tj.midway_reconciliation(traces)
    for name, expected in tj.MIDWAY_EXPECTED.items():
        assert counts[name] == expected, name
    assert counts["steward_runs"] == 10 and counts["codex_runs"] == 20
    assert counts["steward_preloaded"] == 116 and counts["steward_cited_preloaded"] == 54
    assert tj.validate_events(traces) == sum(len(trace.events) for trace in traces)
    codex = [trace for trace in traces if trace.run.source == "midway-codex"]
    assert all(event["t_start"] is None and event["t_end"] is None for trace in codex for event in trace.events)
    warnings = sum(trace.run.harness_warnings for trace in codex)
    assert warnings == 60
    assert all(event["action"] != "shell_call" for trace in codex for event in trace.events
               if (event.get("detail") or {}).get("category") == tj.HARNESS_WARNING)
    assert tj.main(["reconcile-midway"]) == 0


def test_static_runs_have_no_agent_turns_and_zero_llm_calls():
    static = [trace for trace in tj.midway_traces() if trace.run.source == "midway-static"]
    assert static
    rows = tj.run_rows(static)
    assert {row["agent_turns"] for row in rows} == {"N/A"}
    assert {row["llm_calls"] for row in rows} == {0}
    coverage = {row["metric"]: row for row in tj.coverage_rows(rows)}
    assert coverage["model_turns"]["n_eligible"] == 0


def test_final_steward_layout(tmp_path):
    run = tj.Run(run_id=records.run_id(key()), source="final-steward", actor="steward",
                 condition="steward-selective-luna", study="final-v1", run_key=key())
    trace = tj.final_steward_run(steward_logs(tmp_path / "logs"), run=run)
    tj.validate_events([trace])
    assert run.model_turns == 5 and run.tool_calls == 2 and run.failed_calls == 1
    assert run.protocol_errors == 1 and run.repairs == 1 and run.unknown_events == 1
    assert run.preloaded_items == 1 and run.fetched_items == 2 and run.cited_items == 1 and run.cited_preloaded == 0
    assert run.incomplete_events == 0 and run.harness_warnings == 0
    assert (run.t_start, run.t_end) == (100.0, 102.5)
    actions = [event["action"] for event in trace.events]
    assert actions.count("tool_call") == 2 and "unknown" in actions and "patch_submission" in actions
    failure = next(event for event in trace.events if event["action"] == "tool_call" and event["outcome"] == "error")
    assert failure["detail"]["category"] == tj.TOOL_FAILURE and failure["phase"] == "probe"
    denial = next(event for event in trace.events if event["action"] == "patch_submission")
    assert denial["phase"] == "denial"
    fetch = [event for event in trace.events if event["action"] == "evidence_fetch"]
    assert [event["detail"].get("reason") for event in fetch][:2] == ["changed predicate", "declared uniqueness"]
    assert fetch[2]["detail"]["duplicate_of"] == 2
    assert all(event["source"]["artifact"].endswith((".jsonl", ".json")) for event in trace.events)


def test_steward_call_without_result_is_incomplete(tmp_path):
    run = tj.Run(run_id="0" * 16, source="t", actor="steward", condition="steward-eager-luna", study="final-v1")
    trace = tj.Trace(run)
    tj._steward_transcript(trace, [{"type": "assistant", "content": "x"}, {"type": "tool_call", "name": "read_x",
                                                                          "arguments": {}},
                                   {"type": "timeout", "content": "deadline", "pending": "tool_call"}], "t.jsonl")
    assert run.incomplete_events == 1
    call = next(event for event in trace.events if event["action"] == "tool_call")
    assert call["outcome"] == "incomplete"
    assert trace.events[-1]["actor"] == "harness" and trace.events[-1]["outcome"] == "timeout"


def test_codex_lifecycle_pairs_duplicates_and_incomplete(tmp_path):
    events = jsonl(tmp_path / "events.jsonl", [
        {"type": "thread.started", "thread_id": "th"},
        {"type": "item.completed", "item": {"id": "item_0", "type": "error", "message": "config fallback"}},
        {"type": "turn.started"},
        {"type": "item.started", "item": {"id": "item_1", "type": "command_execution",
                                          "command": "/bin/bash -lc \"rg --files | head\"", "status": "in_progress"}},
        {"type": "item.completed", "item": {"id": "item_1", "type": "command_execution", "command": "x",
                                            "aggregated_output": "a\n", "exit_code": 0, "status": "completed"}},
        {"type": "item.completed", "item": {"id": "item_1", "type": "command_execution", "command": "x",
                                            "aggregated_output": "a\n", "exit_code": 0, "status": "completed"}},
        {"type": "item.started", "item": {"id": "item_2", "type": "command_execution",
                                          "command": "/bin/bash -lc \"python -c 'import duckdb'\""}},
        {"type": "item.completed", "item": {"id": "item_3", "type": "command_execution", "command": "dbt parse",
                                            "aggregated_output": "boom", "exit_code": 2, "status": "failed"}},
        {"type": "item.completed", "item": {"id": "item_4", "type": "reasoning", "text": "hmm"}},
        {"type": "item.completed", "item": {"id": "item_5", "type": "todo_list"}},
        {"type": "item.completed", "item": {"id": "item_6", "type": "brand_new_item"}},
        "{not json",
        {"type": "turn.completed", "usage": {"input_tokens": 10}},
        {"type": "turn.completed", "usage": {"input_tokens": 10}},
        {"type": "turn.started"},
    ])
    run = tj.Run(run_id="1" * 16, source="t", actor="codex", condition="codex-luna", study="final-v1")
    trace = tj.Trace(run)
    tj.codex_events(trace, events)
    tj.validate_events([trace])
    shells = [event for event in trace.events if event["action"] == "shell_call"]
    assert len(shells) == 3 and run.shell_calls == 3
    assert [event["outcome"] for event in shells] == ["ok", "incomplete", "failed"]
    assert shells[2]["detail"]["category"] == tj.TOOL_FAILURE and run.failed_calls == 1
    assert shells[1]["detail"]["activity"] == "query_profile" and shells[2]["phase"] == "verification"
    assert run.duplicate_events == 2
    assert run.incomplete_events == 2
    assert run.harness_warnings == 1 and run.model_turns == 2
    assert run.unknown_events == 2
    assert all(event["t_start"] is None for event in trace.events)


def test_shell_patterns_once_per_invocation():
    command = "/bin/bash -lc \"cat a.sql | head -5 && cat b.sql; python3 - <<'PY'\nimport duckdb\nprint(1); x = 2\nPY\""
    patterns = tj.shell_patterns(command)
    assert patterns == ["cat", "duckdb query", "head", "python3 -"]
    assert tj.shell_category("/bin/bash -lc \"sed -n 1,20p x\"") == "inspect"
    assert tj.shell_category("apply_patch <<'EOF'\n*** x\nEOF") == "edit_propose"
    assert tj.shell_category("dbt parse --project-dir p") == "verify"
    assert tj.shell_category("pwd") == "setup_other"


def test_comparator_traces(tmp_path):
    for actor, condition in (("ci", "ci-rules"), ("gx", "gx-only")):
        trace = comparators.Trace(actor, "trace.jsonl")
        with trace.stage("setup", "hash_inputs"):
            pass
        if actor == "ci":
            trace.event("decision", "evaluate_rule", outcome="fail", rule="CI001", asset="model.p.a")
        else:
            trace.event("verification", "gx_expectation", outcome="pass", rule="expect_column_values_to_not_be_null",
                        tool="great_expectations", evidence_id="exp_1")
        trace.event("probe", "connect", outcome="error", error="locked", tool="duckdb")
        out = tmp_path / condition
        out.mkdir()
        trace.write(out / "trace.jsonl")
        (out / "report.json").write_text(json.dumps({"usage": {"llm_calls": 0}}))
        run = tj.Run(run_id=records.run_id(key(condition)), source="t", actor=actor, condition=condition,
                     study="final-v1", run_key=key(condition))
        normalized = tj.comparator_run(out / "trace.jsonl", run=run, report_path=out / "report.json")
        tj.validate_events([normalized])
        assert run.steps == 3 and run.llm_calls == 0 and run.model_turns is None and run.failed_calls == 1
        assert {event["run_id"] for event in normalized.events} == {run.run_id}
        assert [event["source"]["line"] for event in normalized.events] == [1, 2, 3]
        assert normalized.events[0]["t_start"] is not None and normalized.events[1]["t_start"] is None
        rows = tj.popularity_rows([normalized])
        panel = "ci_rule" if actor == "ci" else "gx_expectation"
        assert [row["panel"] for row in rows] == [panel]
        assert tj.run_rows([normalized])[0]["agent_turns"] == "N/A"


def harbor_dir(root: Path, *, condition: str, attempt: int, status: str, timings: bool, exception: str | None = None,
               retry_of: str | None = None) -> Path:
    root.mkdir(parents=True)
    run_key = key(condition, attempt=attempt)
    record = {"run_key": run_key, "run_id": records.run_id(run_key), "status": status,
              "accepted": status != "infra_error", **({"retry_of": retry_of} if retry_of else {})}
    (root / "run_record.json").write_text(json.dumps(record))
    result = {"task_name": "t_0123456789ab",
              "agent_execution": {"started_at": "2026-12-08T10:00:00Z", "finished_at": "2026-12-08T10:05:30Z"} if timings
              else {"started_at": None, "finished_at": None},
              "verifier": {"started_at": "2026-12-08T10:05:31Z", "finished_at": "2026-12-08T10:05:40Z"} if timings else None,
              "exception_info": {"exception_type": exception, "exception_message": "boom"} if exception else None,
              "verifier_result": {"rewards": {"reward": 1}} if status == "completed" else None}
    (root / "result.json").write_text(json.dumps(result))
    trusted = root / "agent" / "trusted"
    trusted.mkdir(parents=True)
    (trusted / "harness.json").write_text(json.dumps({"run_key": run_key, "usage": {"calls": 3}}))
    if condition.startswith("steward"):
        steward_logs(trusted)
    return root


def test_harbor_trials_retries_and_unavailable_timings(tmp_path):
    first = harbor_dir(tmp_path / "trial-a1", condition="steward-selective-luna", attempt=1, status="infra_error",
                       timings=False, exception="DockerError")
    first_id = records.run_id(key(attempt=1))
    second = harbor_dir(tmp_path / "trial-a2", condition="steward-selective-luna", attempt=2, status="completed",
                        timings=True, retry_of=first_id)
    traces = [tj.harbor_trial(first), tj.harbor_trial(second)]
    tj.validate_events(traces)
    a1, a2 = (trace.run for trace in traces)
    assert a1.run_id == first_id and a2.run_id == records.run_id(key(attempt=2)) and a1.run_id != a2.run_id
    slots = tj.slot_attempts([a1, a2])
    assert len(slots) == 1 and [run.attempt for run in next(iter(slots.values()))] == [1, 2]
    assert [run.accepted for run in next(iter(slots.values()))] == [False, True]
    assert a2.agent_seconds == 330.0 and a2.wall_seconds == 330.0
    agent_phase = next(event for event in traces[0].events if event["action"] == "agent_phase")
    assert agent_phase["t_start"] is None and agent_phase["outcome"] == "incomplete"
    assert a1.harness_warnings == 1
    exception = next(event for event in traces[0].events if event["action"] == "trial_exception")
    assert exception["detail"]["category"] == tj.HARNESS_WARNING and exception["outcome"] == "DockerError"
    events_by_run = {trace.run.run_id: {event["run_id"] for event in trace.events} for trace in traces}
    assert events_by_run == {a1.run_id: {a1.run_id}, a2.run_id: {a2.run_id}}


def test_harbor_codex_trial_and_missing_events(tmp_path):
    trial = harbor_dir(tmp_path / "codex", condition="codex-luna", attempt=1, status="completed", timings=True)
    jsonl(trial / "agent/trusted/codex_events.jsonl", [{"type": "turn.started"}, {"type": "turn.completed"}])
    trace = tj.harbor_trial(trial)
    assert trace.run.actor == "codex" and trace.run.model_turns == 1
    empty = harbor_dir(tmp_path / "codex2", condition="codex-luna", attempt=1, status="timeout", timings=True,
                       exception="AgentTimeoutError")
    missing = tj.harbor_trial(empty)
    assert any(event["action"] == "events_missing" for event in missing.events)
    assert missing.run.status == "timeout"


def test_exports_and_coverage(tmp_path):
    traces = tj.midway_traces()
    counts = tj.export(traces, tmp_path / "out")
    assert counts["events.jsonl"] == counts["events.csv"] == sum(len(trace.events) for trace in traces)
    with (tmp_path / "out/activity_share.csv").open() as handle:
        activity = list(csv.DictReader(handle))
    for condition in {row["condition"] for row in activity}:
        rows = [row for row in activity if row["condition"] == condition]
        assert {row["category"] for row in rows} == set(tj.CATEGORIES)
        assert sum(int(row["count"]) for row in rows) == int(rows[0]["total"])
    steward = [row for row in activity if row["condition"] == "steward-midway"]
    assert sum(int(row["count"]) for row in steward) == 1
    codex_shells = sum(int(row["count"]) for row in activity if row["actor"] == "codex")
    file_changes = sum(1 for trace in traces for event in trace.events if event["action"] == "file_change")
    assert codex_shells == 127 + file_changes
    with (tmp_path / "out/run_summary_coverage.csv").open() as handle:
        coverage = {(row["condition"], row["metric"]): row for row in csv.DictReader(handle)}
    assert coverage[("codex-matched", "model_turns")]["n_available"] == "10"
    assert coverage[("codex-matched", "calls_to_first_finding")]["n_available"] == "0"
    assert coverage[("codex-matched", "calls_to_first_finding")]["n_eligible"] == "10"
    with (tmp_path / "out/popularity.csv").open() as handle:
        popularity = list(csv.DictReader(handle))
    for row in popularity:
        assert int(row["invocations_with_pattern"]) <= int(row["invocations"])
    assert tj.main(["export", "--midway", "--out", str(tmp_path / "cli")]) == 0


def _ci_workspace(root: Path) -> Path:
    pkg, sql = "shop", "select order_date, count(*) as n from main.orders group by order_date\n"
    project = root / "project"
    for sub in ("models", "catalog", "target"):
        (project / sub).mkdir(parents=True)
    (project / "models/daily.sql").write_text(sql)
    node = {"resource_type": "model", "name": "daily", "package_name": pkg, "schema": "main", "alias": "daily",
            "original_file_path": "models/daily.sql", "raw_code": sql, "compiled_code": sql, "config": {"meta": {}},
            "patch_path": None, "columns": {}}
    (project / "target/manifest.json").write_text(json.dumps({"metadata": {"project_name": pkg},
                                                              "nodes": {f"model.{pkg}.daily": node}}))
    asset = {"unique_id": f"model.{pkg}.daily", "name": "daily", "type": "model", "description": "Daily.",
             "lifecycle": "active", "canonical": True, "replaced_by": None, "replaces": None, "grain": None,
             "columns": {}}
    (project / "catalog/catalog.json").write_text(json.dumps({"version": "2.0", "project": pkg, "assets": [asset]}))
    (project / "catalog/overrides.json").write_text('{"version": "2.0", "assets": {}}\n')
    (root / "task.json").write_text(json.dumps({"schema": "public-task/1", "task_id": "t_000000000000", "project": pkg,
                                                "mode": "remediation", "scope": [f"model.{pkg}.daily"],
                                                "contract_version": "0.1.0", "instruction": "Review."}))
    return root


def test_real_ci_rules_trace_normalizes(tmp_path):
    root = _ci_workspace(tmp_path / "ws")
    comparators.run_ci_rules(root, tmp_path / "out")
    run = tj.Run(run_id=records.run_id(key("ci-rules")), source="t", actor="ci", condition="ci-rules",
                 study="final-v1", run_key=key("ci-rules"))
    trace = tj.comparator_run(tmp_path / "out/trace.jsonl", run=run, report_path=tmp_path / "out/report.json")
    tj.validate_events([trace])
    assert run.llm_calls == 0 and run.steps == len(trace.events) and run.wall_seconds is not None
    rules = [row for row in tj.popularity_rows([trace]) if row["panel"] == "ci_rule"]
    assert rules and all(row["invocations_with_pattern"] >= 1 for row in rules)
    assert {row["panel"] for row in tj.activity_rows([trace])} == {"deterministic"}
