from __future__ import annotations

import csv

import pytest

from experiments.analysis import trajectories as f1
from experiments.analysis import trajectory_figures as figs


def run(actor, condition, number, *, study="final-v1", status="completed", turn_unit=None):
    return f1.Trace(f1.Run(
        run_id=f"{number:016x}", source="fixture", actor=actor, condition=condition, study=study, project="airbnb",
        task_id="t_000000000000", replicate=1, attempt=1, status=status, accepted=True, artifact="receipt.json",
        turn_unit=turn_unit, model_turns=1 if turn_unit else None,
    ))


def shell(trace, seq, *, input_fp="same", output_fp="aaa", outcome="ok", patterns=None):
    detail = {"activity": "inspect", "patterns": patterns or ["cat", "cat", "head"]}
    if outcome == "failed":
        detail["category"] = f1.TOOL_FAILURE
    return trace.add("retrieval", "shell_call", source=("events.jsonl", seq), tool="shell", input_fp=input_fp,
                     output_fp=output_fp, outcome=outcome, detail=detail)


def load(tmp_path, *traces, cohort="heldout"):
    f1.export(traces, tmp_path)
    return figs.load_tables(tmp_path, cohort)


def test_reject_mixed_cohort_and_wrong_timeline_pair(tmp_path):
    first = run("codex", "codex-luna", 1)
    second = run("steward", "steward-selective-luna", 2, study="midway")
    f1.export([first, second], tmp_path)
    with pytest.raises(ValueError, match="exclusively"):
        figs.load_tables(tmp_path, "pilot")
    with pytest.raises(ValueError, match="exclusively"):
        figs.load_tables(tmp_path, "heldout")
    second.run.study = "final-v1"
    second.run.project = "helixops_saas"
    rows, events = load(tmp_path, first, second)
    with pytest.raises(ValueError, match="same project"):
        figs.timeline_data(rows, events, figs.outcomes_for(rows, "heldout", None), first.run.task_id)


def test_activity_uses_native_denominator_and_separates_telemetry(tmp_path):
    steward = run("steward", "steward-selective-luna", 1, turn_unit="steward_replies")
    steward.add("preload", "preload_evidence", source=("retrieval.jsonl", 1), evidence_id="e")
    steward.add("retrieval", "tool_call", source=("transcript.jsonl", 2), detail={"activity": "inspect"})
    steward.add("probe", "tool_call", source=("transcript.jsonl", 4),
                detail={"activity": "query_profile", "category": f1.TOOL_FAILURE}, outcome="error")
    steward.add("verification", "verifier", source=("result.json", None), actor="verifier")
    failed = run("steward", "steward-selective-luna", 2, status="timeout")
    ci = run("ci", "ci-rules", 3)
    ci.add("setup", "load_rules", source=("trace.jsonl", 1))
    rows, events = load(tmp_path, steward, failed, ci)
    shares, sources = figs.activity_data(rows, events)
    by_name = {(row["condition"], row["category"]): row for row in shares}
    profile = by_name["steward-selective-luna", "query_profile"]
    assert (profile["denominator"], profile["numerator"], profile["share"], profile["failed"]) == (2, 1, .5, 1)
    assert (profile["n_available"], profile["n_eligible"]) == (1, 2)
    assert by_name["ci-rules", "setup_other"]["panel"] == "deterministic steps"
    for name in ("preload_event", "external_verifier_event"):
        row = by_name["steward-selective-luna", name]
        assert row["denominator"] is None and row["numerator"] == 1
    assert len(sources) == 5
    assert next(row for row in sources if row["failed"])["source_line"] == 4


def test_popularity_dedupes_compound_shell_and_separates_native_panels(tmp_path):
    codex = run("codex", "codex-luna", 1)
    shell(codex, 1)
    shell(codex, 3, patterns=["head"])
    codex.add("write", "file_change", source=("events.jsonl", 5), tool="apply_patch")
    steward = run("steward", "steward-selective-luna", 2)
    steward.add("retrieval", "tool_call", source=("transcript.jsonl", 1), tool="read_sql")
    ci = run("ci", "ci-rules", 3)
    ci.add("decision", "evaluate_rule", source=("trace.jsonl", 2), rule="CI001")
    gx = run("gx", "gx-only", 4)
    gx.add("verification", "gx_expectation", source=("trace.jsonl", 5), rule="expect_unique")
    rows, events = load(tmp_path, codex, steward, ci, gx)
    shares, sources = figs.popularity_data(rows, events)
    assert {row["panel"] for row in shares} == set(figs.PANELS)
    patterns = {row["pattern"]: row for row in shares}
    assert patterns["cat"]["share"] == .5 and patterns["head"]["share"] == 1.0
    assert "apply_patch" not in patterns
    assert sum(row["pattern"] == "cat" for row in sources) == 1
    assert {row["source_line"] for row in sources if row["contribution"] == "denominator"} == {1, 2, 3, 5}


def test_timeline_repeats_errors_missing_output_and_result(tmp_path):
    codex = run("codex", "codex-luna", 1)
    shell(codex, 1)
    shell(codex, 2)
    shell(codex, 3, output_fp="bbb")
    shell(codex, 4, output_fp=None)
    shell(codex, 5, outcome="failed")
    shell(codex, 6, outcome="failed")
    codex.add("decision", "final_plan", source=("plan.json", None), outcome="missing")
    steward = run("steward", "steward-selective-luna", 2)
    steward.add("decision", "final_rejected", source=("transcript.jsonl", 4))
    steward.add("decision", "final_plan", source=("plan.json", None), outcome="submitted")
    rows, events = load(tmp_path, codex, steward)
    lanes = figs.timeline_data(rows, events, figs.outcomes_for(rows, "heldout", None), codex.run.task_id)
    first = [row for row in lanes if row["run_id"] == codex.run.run_id]
    assert [row["mark"] for row in first] == [
        "new_read", "repeat_same_output", "repeat_changed_output", "repeat_unknown_output", "failure",
        "repeat_error", "missing_final",
    ]
    assert [row["ordinal"] for row in first] == [1, 2, 3, 4, 5, 6, 6]
    assert first[3]["previous_seq"] == 2 and first[3]["source_line"] == 4
    assert [row["mark"] for row in lanes if row["run_id"] == steward.run.run_id] == ["repair", "final"]


def test_distributions_require_provenance_and_keep_unavailable_values_null(tmp_path):
    codex = run("codex", "codex-luna", 1, turn_unit="codex_cli_turns")
    shell(codex, 1)
    codex.add("model", "agent_phase", actor="harness", source=("trial/result.json", None), t_start=10, t_end=14)
    gx = run("gx", "gx-only", 2)
    gx.run.steps = 1
    gx.add("verification", "gx_expectation", source=("trace.jsonl", 5), rule="expect_unique")
    gx.add("verification", "verifier", actor="verifier", source=("trial/result.json", None), t_start=10)
    missing = run("codex", "codex-sol", 3, status="timeout")
    missing.run.agent_seconds = 1800
    rows, events = load(tmp_path, codex, gx, missing)
    scores = tmp_path / "scores.csv"
    scores.write_text(
        f"run_id,outcome,score_version,source_artifact,source_line\n"
        f"{codex.run.run_id},success,final-score-v3,score.jsonl,9\n"
        f"{gx.run.run_id},failure,final-score-v3,score.jsonl,10\n"
    )
    outcomes = figs.outcomes_for(rows, "heldout", scores)
    assert {row["outcome"] for row in outcomes.values()} == {"success", "failure", "timeout"}
    values = figs.distribution_data(rows, events, outcomes, "heldout")
    stats = {(row["condition"], row["metric"]): row for row in values}
    phase = stats["codex-luna", "agent_phase_seconds"]
    assert phase["value"] == 4 and phase["source_artifact"] == "trial/result.json"
    assert phase["outcome_source_line"] == "9" and phase["normalized_run_line"] == 2
    assert stats["gx-only", "steps"]["value"] == 1 and ("gx-only", "codex_cli_turns") not in stats
    assert stats["gx-only", "verifier_seconds"]["value"] is None
    assert stats["codex-sol", "shell_calls"]["value"] is None
    assert stats["codex-sol", "agent_phase_seconds"]["value"] is None
    coverage = figs.distribution_coverage(values)
    first = next(row for row in coverage if row["metric"] == "seconds_to_first_finding" and row["outcome"] == "success")
    assert (first["n_available"], first["n_eligible"]) == (0, 1)
    assert figs.outcomes_for(rows, "heldout", None)[codex.run.run_id]["outcome"] == "unknown"


def test_render_pilot_writes_four_figures_with_csvs(tmp_path):
    pytest.importorskip("matplotlib", reason="run with uv run --locked --group report pytest")
    inputs = tmp_path / "normalized"
    f1.export(f1.midway_traces(), inputs)
    output = figs.render(inputs, tmp_path / "plots", cohort="pilot", task_id="change_rename_without_lifecycle")
    assert output.name == "pilot"
    for name in ("activity", "popularity", "timeline", "distributions"):
        assert (output / f"{name}.pdf").read_bytes().startswith(b"%PDF-")
        with (output / f"{name}.csv").open() as handle:
            assert list(csv.DictReader(handle))
    with (output / "timeline.csv").open() as handle:
        rows = list(csv.DictReader(handle))
        assert {row["outcome"] for row in rows} == {"success", "failure"}
        assert any(row["condition"] == "static" and row["required_missed"] == "1" for row in rows)
    with (output / "popularity.csv").open() as handle:
        assert {int(row["denominator"]) for row in csv.DictReader(handle) if row["panel"] == "shell_pattern"} == {58, 69}
