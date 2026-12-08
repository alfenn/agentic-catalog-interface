import hashlib
import importlib.util
import json
import zipfile
from pathlib import Path

import pytest

pytest.importorskip("harbor")
ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("historical_regrade", ROOT / "experiments/ade_suite/gha/historical_regrade.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def record(run_id="run1"):
    return {"schema": "run-record/1", "accepted": True, "run_id": run_id, "status": "completed", "reward": 1,
            "run_key": {"condition": "codex-luna", "replicate": 1, "project": "airbnb", "task_id": "t_1"}}


def manifest():
    return {"schema": "historical-regrade-slots/1",
            "slots": [{"condition": "codex-luna", "replicate": 1, "project": "airbnb", "task_id": "t_1",
                       "source_run_id": 10, "run_id": "run1"}]}


def write_records(root, *rows):
    path = root / "records"
    path.mkdir(parents=True)
    for row in rows:
        (path / f"{row['run_id']}.json").write_text(json.dumps(row))


def test_manifest_selection_rejects_conflicting_accepted_duplicates(tmp_path):
    write_records(tmp_path, record(), record("run2"))
    with pytest.raises(mod.Refusal, match="exactly one accepted"):
        mod.selected_records({10: tmp_path}, manifest())


def test_manifest_selects_exact_run_id_and_rejects_duplicate_slots(tmp_path):
    write_records(tmp_path, record())
    assert mod.selected_records({10: tmp_path}, manifest())[0]["run_id"] == "run1"
    data = manifest()
    data["slots"].append(dict(data["slots"][0]))
    with pytest.raises(mod.Refusal, match="duplicate requested"):
        mod.selected_records({10: tmp_path}, data)
    data = manifest()
    data["slots"][0]["run_id"] = "different"
    with pytest.raises(mod.Refusal, match="does not match"):
        mod.selected_records({10: tmp_path}, data)


def build_bundle(tmp_path):
    bundle = tmp_path / "bundle"
    trusted = bundle / "trusted"
    trusted.mkdir(parents=True)
    (trusted / "audit.jsonl").write_text("")
    for label in ("start", "end"):
        (trusted / f"snapshot_{label}.json").write_text(json.dumps({"schema": "protected-snapshot/1", "files": {}}))
    return bundle


def seal(bundle, extra=None):
    files = {str(p.relative_to(bundle)): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in bundle.rglob("*") if p.is_file() and p.name != "inputs.json"}
    (bundle / "inputs.json").write_text(json.dumps(
        {"files": files, "grader": "grader-v1", "policy": "catalog_steward.authorization", **(extra or {})}))


def test_no_applied_owner_snapshot_guard_and_future_derivation(tmp_path):
    bundle = build_bundle(tmp_path)
    seal(bundle)
    mod.audit_guard(bundle)
    seal(bundle, {"evidence_derivation_version": "future-v2"})
    with pytest.raises(mod.Refusal, match="unsupported"):
        mod.audit_guard(bundle)


def test_applied_owner_refused_even_if_snapshot_unchanged(tmp_path):
    bundle = build_bundle(tmp_path)
    (bundle / "trusted/audit.jsonl").write_text(json.dumps(
        {"policy_version": "write-policy-v2", "field": "owner", "outcome": "applied"}) + "\n")
    seal(bundle)
    with pytest.raises(mod.Refusal, match="applied owner"):
        mod.audit_guard(bundle)


def test_unattested_or_altered_snapshot_fails_closed(tmp_path):
    bundle = build_bundle(tmp_path)
    seal(bundle)
    (bundle / "trusted/snapshot_start.json").write_text("{}")
    with pytest.raises(mod.Refusal, match="altered"):
        mod.audit_guard(bundle)


@pytest.mark.parametrize("action", ["reuse", "regrade", "rerun"])
def test_fingerprint_decision_controls_processing(tmp_path, monkeypatch, action):
    task = tmp_path / "task"
    task.mkdir()
    monkeypatch.setattr(mod.fingerprints, "task_index", lambda _: {("airbnb", "t_1"): task})
    monkeypatch.setattr(mod.fingerprints, "verifier_digest", lambda _: mod.VERIFIER.removeprefix("sha256:"))
    monkeypatch.setattr(mod.fingerprints, "compute", lambda *_: {"grade_fp": "new"})
    monkeypatch.setattr(mod.fingerprints, "decide", lambda *_: (action, []))
    monkeypatch.setattr(mod.fingerprints, "resolve_trial", lambda *_a, **_k: tmp_path)
    monkeypatch.setattr(mod, "audit_guard", lambda _: None)
    monkeypatch.setattr(mod.fingerprints, "regrade_record", lambda *_a: {"run_id": "new", "reward": 0,
                                                                         "status": "completed"})
    result = mod.process([record()], [tmp_path], [tmp_path], tmp_path / "out")
    assert result["counts"] == {action: 1}
    assert (tmp_path / "out/records/new.json").exists() == (action == "regrade")


def test_zip_digest_and_traversal_fail_closed(tmp_path):
    path = tmp_path / "artifact.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("../escape", "bad")
    digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(mod.Refusal, match="unsafe"):
        mod.extract_verified(path, digest, tmp_path / "dest")
    with pytest.raises(mod.Refusal, match="digest mismatch"):
        mod.extract_verified(path, "sha256:" + "0" * 64, tmp_path / "dest")


def test_workflow_is_manual_model_free_and_independent():
    text = (ROOT / ".github/workflows/historical-regrade.yml").read_text()
    assert "workflow_dispatch:" in text and "actions: read" in text and "contents: read" in text
    assert "OPENROUTER_API_KEY" not in text and "concurrency:" not in text
    assert "heldout-bundle-taskbank5-c4fix2-8a63d19f" in text
    assert "harbor.launch" not in text and "workflow_dispatch" in text
