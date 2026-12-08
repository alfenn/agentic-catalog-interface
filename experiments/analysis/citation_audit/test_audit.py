import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location("citation_audit", Path(__file__).with_name("audit.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def test_windows_are_bounded_and_have_exact_line_numbers():
    text = "\n".join(f"line {i} " + ("target_column value" if i in (10, 20) else "") for i in range(30))
    windows = audit.source_windows(text, "target_column", {}, radius=1)
    assert windows[0]["line_start"] == 10
    assert windows[0]["line_end"] == 12
    assert windows[0]["text"] == "\n".join(text.splitlines()[9:12])
    assert len(windows) == 2


def test_command_evidence_does_not_match_similar_or_unsuccessful_commands():
    bundle = SimpleNamespace(command_replay=[{"command": "select x", "exit_code": 0, "output": "target value"}])
    citation = {"kind": "command", "ref": "select x more", "fact": "target value"}
    assert not audit.evidence_for(citation, "target", bundle)["windows"]
    citation["ref"] = "select x"
    assert audit.evidence_for(citation, "target", bundle)["windows"]


def test_generate_rejects_repository_output():
    with pytest.raises(ValueError, match="outside"):
        audit.generate(audit.ROOT / "private", 1)


def test_unknown_review_id_rejected(tmp_path):
    mapping = tmp_path / "map.json"
    reviews = tmp_path / "reviews.json"
    mapping.write_text(json.dumps({"mapping": {}, "slots": []}))
    reviews.write_text(json.dumps({"C0001": {"label": "recoverable+supports", "excerpt": "text"}}))
    with pytest.raises(ValueError, match="known case"):
        audit.replay(mapping, reviews, tmp_path / "out.json")


def test_bad_label_and_missing_excerpt_rejected(tmp_path):
    mapping = tmp_path / "map.json"
    reviews = tmp_path / "reviews.json"
    mapping.write_text(json.dumps({"mapping": {"C0001": {}}, "slots": []}))
    for review in ({"label": "maybe"}, {"label": "recoverable+supports"}):
        reviews.write_text(json.dumps({"C0001": review}))
        with pytest.raises(ValueError):
            audit.replay(mapping, reviews, tmp_path / "out.json")


def test_baseline_parity_required_before_counterfactual(tmp_path, monkeypatch):
    trial = tmp_path / "trial"
    bundle = trial / "verifier/bundle"
    bundle.mkdir(parents=True)
    (bundle / "plan.json").write_text('{"findings":[]}')
    (trial / "run_record.json").write_text("{}")
    keys = tmp_path / "keys"
    key = keys / "p/t/tests/key.json"
    key.parent.mkdir(parents=True)
    key.write_text("{}")
    (bundle / "inputs.json").write_text(json.dumps({"key_sha256": audit.digest(key), "files": {}}))
    (trial / "verifier/grade.json").write_text('{"reward":1,"status":"completed"}')
    mapping = tmp_path / "map.json"
    mapping.write_text(json.dumps({"mapping": {}, "slots": [{"trial": str(trial), "project": "p", "task": "t",
        "arm": "codex-luna", "record_sha256": audit.digest(trial / "run_record.json"),
        "plan_sha256": audit.digest(bundle / "plan.json")}]}))
    reviews = tmp_path / "reviews.json"
    reviews.write_text("{}")
    monkeypatch.setattr(audit.load, "KEYS", keys)
    monkeypatch.setattr(audit, "grade_bundle", lambda *_: {"reward": 0, "status": "completed"})
    with pytest.raises(ValueError, match="baseline grade"):
        audit.replay(mapping, reviews, tmp_path / "out.json")


def test_replay_only_accepts_verbatim_reviewed_same_source_excerpt(tmp_path, monkeypatch):
    trial = tmp_path / "trial"
    bundle = trial / "verifier/bundle"
    bundle.mkdir(parents=True)
    plan = {"findings": [{"claim": "claim", "evidence": [{"kind": "file", "ref": "x.sql", "fact": "claim"}]}]}
    (bundle / "plan.json").write_text(json.dumps(plan))
    (trial / "run_record.json").write_text("{}")
    keys = tmp_path / "keys"
    key = keys / "p/t/tests/key.json"
    key.parent.mkdir(parents=True)
    key.write_text("{}")
    (bundle / "inputs.json").write_text(json.dumps({"key_sha256": audit.digest(key), "files": {}}))
    (trial / "verifier/grade.json").write_text('{"reward":0,"status":"completed"}')
    slot = {"trial": str(trial), "project": "p", "task": "t", "arm": "codex-luna",
            "record_sha256": audit.digest(trial / "run_record.json"), "plan_sha256": audit.digest(bundle / "plan.json")}
    mapping = tmp_path / "map.json"
    mapping.write_text(json.dumps({"mapping": {"C0001": {**slot, "finding_index": 0, "citation_index": 0}},
                                   "slots": [slot]}))
    reviews = tmp_path / "reviews.json"
    monkeypatch.setattr(audit.load, "KEYS", keys)
    monkeypatch.setattr(audit.grading, "load_bundle", lambda _: SimpleNamespace(events=[], command_replay=[]))
    monkeypatch.setattr(audit.grading, "_file_text", lambda *_: ("the exact source text", "x.sql"))
    monkeypatch.setattr(audit.grading, "resolve_citation",
                        lambda citation, *_: {"status": "resolved" if audit.grading._excerpts(citation) else "exists"})
    monkeypatch.setattr(audit, "grade_bundle", lambda root, _: {
        "reward": int(bool(audit.grading._excerpts(json.loads((root / "plan.json").read_text())["findings"][0]["evidence"][0]))),
        "status": "completed"})
    reviews.write_text(json.dumps({"C0001": {"label": "recoverable+supports", "excerpt": "fabricated"}}))
    with pytest.raises(ValueError, match="not verbatim"):
        audit.replay(mapping, reviews, tmp_path / "out.json")
    reviews.write_text(json.dumps({"C0001": {"label": "recoverable+supports", "excerpt": "exact source"}}))
    report = audit.replay(mapping, reviews, tmp_path / "out.json")
    assert report["arms"]["codex-luna"]["original_pass"] == 0
    assert report["arms"]["codex-luna"]["sensitivity_pass"] == 1
    assert json.loads((bundle / "plan.json").read_text()) == plan
    monkeypatch.setattr(audit, "grade_bundle", lambda root, _: {
        "reward": 0,
        "status": "invalid_final" if audit.grading._excerpts(
            json.loads((root / "plan.json").read_text())["findings"][0]["evidence"][0]) else "completed"})
    with pytest.raises(ValueError, match="became invalid_final"):
        audit.replay(mapping, reviews, tmp_path / "out.json")


def test_fact_repair_passes_real_codex_schema_and_strict_resolver():
    import jsonschema

    citation = {"kind": "file", "ref": "project/models/model.sql", "fact": "Original factual claim."}
    finding = {"issue_type": "sql_metadata_drift", "asset": "model.x", "field": "description",
               "claim": "Claim stays unchanged", "impact": "low", "confidence": "high", "evidence": [citation],
               "action": {"class": "report", "operation": "report_only", "field": None, "value": None,
                          "rationale": "report"}}
    plan = {"schema": "final-plan/2", "summary": "summary", "unresolved_questions": [], "findings": [finding]}
    schema = json.loads((audit.ROOT / "design/final/final_plan.codex.schema.json").read_text())
    jsonschema.validate(plan, schema)
    excerpt = 'select "customer_id" from table'
    citation["fact"] = audit.append_quoted_excerpt(citation, excerpt)
    assert citation["fact"].startswith("Original factual claim.")
    assert excerpt in audit.grading._excerpts(citation)
    jsonschema.validate(plan, schema)
    bundle = audit.grading.RunBundle(task={}, plan=plan, files_start={"project/models/model.sql": excerpt})
    assert audit.grading.resolve_citation(citation, bundle, [])["status"] == "resolved"
    assert finding["claim"] == "Claim stays unchanged"


def test_quoted_fact_does_not_silently_remove_prior_bad_quotes():
    citation = {"kind": "file", "ref": "x", "fact": 'Claim with "missing quoted content".'}
    citation["fact"] = audit.append_quoted_excerpt(citation, "real source")
    bundle = audit.grading.RunBundle(task={}, plan={}, files_start={"x": "real source"})
    assert audit.grading.resolve_citation(citation, bundle, [])["status"] == "exists"
