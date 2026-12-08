import copy
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GHA = ROOT / "experiments/ade_suite/gha"
spec = importlib.util.spec_from_file_location("release_manifest", GHA / "release_manifest.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)
spec2 = importlib.util.spec_from_file_location("historical_regrade_release", GHA / "historical_regrade.py")
pytest.importorskip("harbor")
history = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(history)
TAG = "heldout-verifier-c4fix2-smoke-20261208"


def source():
    return json.loads((GHA / "release_manifests" / f"{TAG}.json").read_text())


def setup_manifest(tmp_path, data, monkeypatch, tag=TAG):
    path = tmp_path / "experiments/ade_suite/gha/release_manifests" / f"{tag}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
    monkeypatch.setattr(release.subprocess, "run", lambda *args, **kwargs: None)
    return path


def test_exact_release_smoke_manifest_is_accepted(tmp_path, monkeypatch):
    data = source()
    setup_manifest(tmp_path, data, monkeypatch)
    assert release.load_manifest(tmp_path, TAG) == data


@pytest.mark.parametrize("tag", ["unrelated", "heldout-verifier-../evil", "heldout-verifier-A", "heldout-verifier-x\nunsafe"])
def test_unrelated_or_unsafe_tags_are_rejected(tmp_path, tag):
    with pytest.raises(ValueError):
        release.load_manifest(tmp_path, tag)


def test_missing_and_mismatched_manifest_refuse(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="no tracked manifest"):
        release.load_manifest(tmp_path, TAG)
    data = source()
    data["release_tag"] = "heldout-verifier-other"
    setup_manifest(tmp_path, data, monkeypatch)
    with pytest.raises(ValueError, match="mismatch"):
        release.load_manifest(tmp_path, TAG)


@pytest.mark.parametrize("field", list(release.PINNED))
def test_mismatched_pins_and_future_evidence_refused(tmp_path, monkeypatch, field):
    data = source()
    data["bundle"][field] += "-different"
    setup_manifest(tmp_path, data, monkeypatch)
    with pytest.raises(ValueError, match="unsupported"):
        release.load_manifest(tmp_path, TAG)


def test_manifest_rejects_duplicate_slots_and_bad_ids(tmp_path, monkeypatch):
    data = source()
    data["slots"].append(copy.deepcopy(data["slots"][0]))
    setup_manifest(tmp_path, data, monkeypatch)
    with pytest.raises(ValueError, match="duplicate"):
        release.load_manifest(tmp_path, TAG)
    data["slots"].pop()
    data["slots"][0]["run_id"] = "../bad"
    setup_manifest(tmp_path, data, monkeypatch)
    with pytest.raises(ValueError, match="identity"):
        release.load_manifest(tmp_path, TAG)


def test_artifact_digest_must_match_manifest():
    expected = {"42": "sha256:" + "a" * 64}
    history.verify_source_digests(expected, [{"run_id": 42, "digest": expected["42"]}])
    with pytest.raises(history.Refusal, match="digests"):
        history.verify_source_digests(expected, [{"run_id": 42, "digest": "sha256:" + "b" * 64}])


def test_release_workflow_gating_and_manual_path():
    workflow = (ROOT / ".github/workflows/historical-regrade.yml").read_text()
    assert "types: [published]" in workflow and "startsWith(github.event.release.tag_name, 'heldout-verifier-')" in workflow
    assert "github.event.repository.default_branch" in workflow
    assert "workflow_dispatch:" in workflow and "inputs.source_runs" in workflow and "inputs.slot_manifest" in workflow
    assert "OPENROUTER_API_KEY" not in workflow and "concurrency:" not in workflow
