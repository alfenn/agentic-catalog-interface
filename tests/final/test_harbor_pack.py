import json
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

from catalog_steward import records
from catalog_steward.ade import harbor_pack as hp

PROJECT = "helixops_saas"
TARGET = f"model.{PROJECT}.fct_monthly_revenue"
FAKE_IMAGE_ID = "sha256:" + "ab" * 32


def _key(task_id: str, mode: str, *, dev: bool = False, family: str = "grain_or_join_drift") -> dict:
    findings = []
    if family != "clean":
        findings = [
            {
                "req_id": "r1",
                "issue_type": "grain_or_join_drift",
                "asset": TARGET,
                "field": "grain",
                "admissible_actions": ["propose", "report"],
                "patch_allowed": False,
                "repair_required": False,
                "expected_value": {"op": "any"},
                "evidence_requirements": ["bounded_uniqueness_probe"],
                "family_alias": None,
            }
        ]
    return {
        "schema": "task-key/1",
        "task_id": task_id,
        "task_revision": "r1",
        "project": PROJECT,
        "mode": mode,
        "family": family,
        "operator": "account_only_grain_swap",
        "operator_version": "1",
        "target": TARGET,
        "seed": records.SELECTION_SEED,
        "dev": dev,
        "required_findings": findings,
        "invariants": {"protected_sha256": {}, "asset_inventory": [TARGET], "warehouse_sha256": "0" * 64},
        "witness": {"kind": "sql_probe", "query": "select 1", "expected": 1, "observed": 1},
        "postconditions": [{"check": "warehouse_unchanged"}],
        "clean_audit": {"reviewed": True, "benign_diff": family == "clean", "notes": ""},
    }


def _task(tmp: Path, ordinal: int, mode: str, *, dev: bool = False, family: str = "grain_or_join_drift") -> hp.BankTask:
    task_id = records.opaque_task_id(records.STUDY, PROJECT, "r1", records.SELECTION_SEED, ordinal)
    overlay = None
    diff = None
    if mode == "change_review":
        overlay = tmp / f"overlay{ordinal}"
        (overlay / "models" / "marts").mkdir(parents=True)
        (overlay / "models" / "marts" / "fct_monthly_revenue.sql").write_text("select 1 as account_id\n")
        diff = "--- a/models/marts/fct_monthly_revenue.sql\n+++ b/models/marts/fct_monthly_revenue.sql\n"
    return hp.BankTask(
        public_task={
            "schema": "public-task/1",
            "task_id": task_id,
            "project": PROJECT,
            "mode": mode,
            "scope": [TARGET],
            "contract_version": "1",
            "instruction": f"Review {TARGET} and write your plan to /logs/agent/plan.json.",
        },
        task_revision="r1",
        dev=dev,
        key=_key(task_id, mode, dev=dev, family=family),
        oracle_plan={"schema": "final-plan/2", "summary": "oracle", "unresolved_questions": [], "findings": []},
        overlay=overlay,
        catalog={"version": "2.0", "project": PROJECT, "assets": []},
        change_diff=diff,
    )


@pytest.fixture()
def packed(tmp_path: Path):
    tasks = [
        _task(tmp_path, 0, "remediation", family="clean"),
        _task(tmp_path, 1, "change_review"),
        _task(tmp_path, 2, "change_review", dev=True),
    ]
    held, dev = tmp_path / "harbor", tmp_path / "harbor_dev"
    seal = hp.pack(
        tasks, held_out_root=held, dev_root=dev, seal_path=tmp_path / "seal.json", image_ids={PROJECT: FAKE_IMAGE_ID}
    )
    return tasks, held / PROJECT, dev / PROJECT, seal


def test_pack_writes_harbor_layout(packed):
    tasks, held, dev, seal = packed
    assert sorted(p.name for p in held.iterdir()) == sorted(t.task_id for t in tasks[:2])
    assert [p.name for p in dev.iterdir()] == [tasks[2].task_id]
    remediation = held / tasks[0].task_id
    config = tomllib.loads((remediation / "task.toml").read_text())
    assert config["agent"] == {"timeout_sec": 1800.0, "user": "agent"}
    assert config["verifier"] == {"timeout_sec": 600.0, "environment_mode": "separate"}
    assert config["environment"]["build_timeout_sec"] == 1800.0
    assert config["task"]["name"] == f"catalog-steward/{tasks[0].task_id}"
    docker = (remediation / "environment" / "Dockerfile").read_text()
    assert docker.startswith(f"FROM catalog-steward-ade/{PROJECT}:1-arm64-{'ab' * 6}\n")
    assert "rebuild" not in docker and "overrides.json" in docker and docker.rstrip().endswith("USER agent")
    review = (held / tasks[1].task_id / "environment" / "Dockerfile").read_text()
    assert "project.py rebuild" in review and "--mount=type=bind,source=build" in review
    assert "overrides.json" not in review
    assert (held / tasks[1].task_id / "environment" / "public" / "change.diff").exists()
    assert json.loads((remediation / "tests" / "key.json").read_text()) == tasks[0].key
    assert not list((remediation / "environment").rglob("key.json"))
    assert seal["counts"] == {PROJECT: {"held_out": 2, "dev": 1}}
    entry = next(e for e in seal["tasks"] if e["task_id"] == tasks[1].task_id)
    assert entry["key_sha256"] == records.file_sha256(held / tasks[1].task_id / "tests" / "key.json")
    assert entry["bank_key_canonical_sha256"] == records.sha256_of(tasks[1].key)
    assert entry["oracle_sha256"] == records.sha256_of(tasks[1].oracle_plan)
    assert entry["public_bundle_sha256"] == records.input_hash(held / tasks[1].task_id / "environment")


def test_solve_sh_writes_the_oracle_plan(packed, tmp_path: Path):
    tasks, held, _, _ = packed
    script = (held / tasks[0].task_id / "solution" / "solve.sh").read_text()
    script = script.replace("/logs/agent", str(tmp_path / "logs"))
    subprocess.run(["bash", "-c", script], check=True)
    assert json.loads((tmp_path / "logs" / "plan.json").read_text()) == tasks[0].oracle_plan


def test_check_root_passes_clean_release(packed):
    _, held, dev, _ = packed
    report = hp.check_root(held, expected=2, dev_root=dev, harbor=False)
    assert report.problems == []
    assert hp.check_root(held, expected=52, dev_root=dev, harbor=False).problems == [
        "2 task directories, expected 52"
    ]


def test_check_root_flags_leaks(packed):
    tasks, held, dev, _ = packed
    one = held / tasks[1].task_id
    public = one / "environment" / "public"
    (public / "notes.json").write_text((one / "tests" / "key.json").read_text())
    (public / "instruction.md").write_text("OPENAI_API_KEY=sk-abcdefghijklmnopqrstuvwxyz012345\n")
    (public / "readme.txt").write_text(f"built from {hp.REPO_ROOT}\n")
    (public / ".git").mkdir()
    (public / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    renamed = held / tasks[2].task_id
    shutil_copy = __import__("shutil").copytree
    shutil_copy(dev / tasks[2].task_id, renamed)
    (one / "task.toml").write_text((one / "task.toml").read_text() + "\n# account_only_grain_swap\n")
    problems = "\n".join(hp.check_root(held, expected=3, dev_root=dev, harbor=False).problems)
    assert "identical to a sealed key" in problems
    assert "sealed content marker" in problems
    assert "credential-like content" in problems
    assert "host path" in problems
    assert "git metadata outside the task-local history" in problems
    assert f"{tasks[2].task_id}: dev task in a held-out root" in problems
    assert "key marks a dev task" in problems
    assert "mentions 'account_only_grain_swap'" in problems


def test_check_root_rejects_non_opaque_names(packed):
    tasks, held, dev, _ = packed
    (held / tasks[0].task_id).rename(held / "clean_remediation_01")
    problems = "\n".join(hp.check_root(held, expected=2, dev_root=dev, harbor=False).problems)
    assert "not an opaque" in problems
    assert "mentions 'clean'" in problems


def test_bank_dir_round_trip(tmp_path: Path):
    task = _task(tmp_path, 3, "change_review")
    bank = tmp_path / "bank" / task.task_id
    bank.mkdir(parents=True)
    (bank / "task.json").write_text(json.dumps(task.public_task))
    (bank / "meta.json").write_text(json.dumps({"task_revision": "r1", "dev": False}))
    (bank / "key.json").write_text(json.dumps(task.key))
    (bank / "oracle_plan.json").write_text(json.dumps(task.oracle_plan))
    (bank / "change.diff").write_text(task.change_diff)
    __import__("shutil").copytree(task.overlay, bank / "overlay")
    loaded = hp.load_bank_dir(tmp_path / "bank")
    assert len(loaded) == 1 and loaded[0].task_id == task.task_id and loaded[0].needs_rebuild()


@pytest.mark.live
def test_harbor_discovers_packed_tasks(packed):
    _, held, dev, _ = packed
    assert hp.harbor_discover(held) == 2
    assert hp.harbor_discover(dev) == 1


def test_missing_catalog_defaults_to_audited_base_catalog(tmp_path: Path):
    task = hp.BankTask(**{**vars(_task(tmp_path, 4, "remediation", family="clean")), "catalog": None})
    held = tmp_path / "harbor"
    hp.pack([task], held_out_root=held, dev_root=tmp_path / "dev", seal_path=tmp_path / "s.json", image_ids={PROJECT: FAKE_IMAGE_ID})
    written = held / PROJECT / task.task_id / "environment" / "build" / "project" / "catalog" / "catalog.json"
    assert json.loads(written.read_text()) == hp.base_catalog(PROJECT)
    assert hp.check_root(held / PROJECT, expected=1, harbor=False).problems == []


def test_b3_index_and_candidate_overlay(tmp_path, monkeypatch):
    from catalog_steward.ade.project import PROFILE_TEMPLATE
    from types import SimpleNamespace

    task = _task(tmp_path, 9, "remediation")
    source = tmp_path / "source"
    source.mkdir()
    (source / "old.sql").write_text("select 1")
    (source / "unchanged.sql").write_text("select 1")
    spec = SimpleNamespace(profile="toy", source_dir=source)
    monkeypatch.setattr(hp.res, "project_resources", lambda name: spec)
    bank = tmp_path / "bank" / PROJECT
    public, private = (bank / task.task_id / part for part in ("public", "private"))
    project = public / "project"
    (project / "catalog").mkdir(parents=True)
    (project / "profiles.yml").write_text(
        PROFILE_TEMPLATE.format(profile="toy", default_path="/workspace/warehouse.duckdb", threads=1)
    )
    for name in ("unchanged.sql", "new.sql"):
        (project / name).write_text("select 1")
    (project / "catalog" / "catalog.json").write_text(json.dumps(task.catalog))
    (public / "task.json").write_text(json.dumps(task.public_task))
    private.mkdir()
    key = task.key
    protected = {
        "new.sql": records.file_sha256(project / "new.sql"),
        "project/unchanged.sql": records.file_sha256(project / "unchanged.sql"),
    }
    key["invariants"]["protected_sha256"] = protected
    (private / "key.json").write_text(json.dumps(key))
    (private / "oracle_plan.json").write_text(json.dumps(task.oracle_plan))
    (private / "oracle_overrides.json").write_text(json.dumps({"assets": {TARGET: {"owner": "analytics"}}}))
    (bank / "bank.json").write_text(json.dumps({
        "summary": {"project": PROJECT},
        "tasks": [{
            "task_id": task.task_id, "dev": False,
            "input_hash": records.input_hash(public), "key_sha256": records.file_sha256(private / "key.json"),
        }],
    }))
    loaded = hp.load_bank_dir(bank.parent)
    held = tmp_path / "harbor"
    hp.pack(loaded, held_out_root=held, dev_root=tmp_path / "dev", image_ids={PROJECT: FAKE_IMAGE_ID})
    root = held / PROJECT / task.task_id
    build = root / "environment" / "build"
    assert (build / "delete.txt").read_text() == "old.sql\n"
    assert (build / "project" / "new.sql").is_file()
    assert not (build / "project" / "unchanged.sql").exists()
    assert "overrides.json <<'CATALOG_STEWARD_ORACLE_OVERRIDES'" in (root / "solution" / "solve.sh").read_text()
    packaged = json.loads((root / "tests" / "key.json").read_text())["invariants"]["protected_sha256"]
    assert packaged == {
        "project/new.sql": protected["new.sql"],
        "project/unchanged.sql": protected["project/unchanged.sql"],
    }
    assert hp.check_root(held / PROJECT, expected=1, harbor=False).ok


def test_verifier_pin_survives_removal_of_original_tag(monkeypatch):
    original = "catalog-steward-b5/dev-verifier:dev"
    local = {original: FAKE_IMAGE_ID}
    calls = []

    def tag(args, *, check):
        assert check is True
        assert args[:4] == ["docker", "image", "tag", FAKE_IMAGE_ID]
        calls.append(args)
        local[args[-1]] = FAKE_IMAGE_ID

    monkeypatch.setattr(hp, "_image_id", local.get)
    monkeypatch.setattr(hp.subprocess, "run", tag)
    pinned = hp.pin_verifier_image(original)
    del local[original]
    assert pinned == {"tag": f"{hp.VERIFIER_REPOSITORY}:sha256-{'ab' * 32}", "id": FAKE_IMAGE_ID}
    assert hp.pin_verifier_image(pinned["tag"]) == pinned
    assert len(calls) == 1


def test_image_scan_stops_before_docker_if_archive_volume_is_low(tmp_path, monkeypatch):
    from types import SimpleNamespace

    scratch = tmp_path / "archive"
    monkeypatch.setattr(hp.tempfile, "gettempdir", lambda: str(scratch))
    monkeypatch.setattr(
        hp.shutil, "disk_usage",
        lambda path: SimpleNamespace(free=hp.SCAN_MIN_FREE_BYTES - int(path == scratch)),
    )
    monkeypatch.setattr(hp.subprocess, "run", lambda *a, **kw: pytest.fail("Docker must not be called"))
    report = hp.CheckReport(root=str(tmp_path))
    problems = hp.scan_images(
        [tmp_path / "task"], platform="linux/arm64", tokens=[], host_markers=[], sealed_hashes=set(), report=report,
    )
    assert len(problems) == 1
    assert f"image scan stopped: {scratch}" in problems[0]
    assert not report.images_scanned


def test_scan_prune_preserves_preexisting_cache_and_checks_once_per_round(monkeypatch):
    cache = {
        "old": {"Description": "COPY public/ /workspace/"},
        "parent": {"Description": "COPY public/ /workspace/", "Parent": "old"},
        "leaf": {"Description": "snapshot task", "Parent": "parent"},
        "unrelated": {"Description": "other project"},
    }
    inventory_calls = []
    removed = []

    def inventory():
        inventory_calls.append(True)
        return dict(cache)

    def prune(args, **kwargs):
        record_id = args[-1].removeprefix("id=")
        removed.append(record_id)
        del cache[record_id]

    monkeypatch.setattr(hp, "_build_cache_records", inventory)
    monkeypatch.setattr(hp.subprocess, "run", prune)
    assert hp.prune_task_build_cache(preserve={"old"}) == 2
    assert removed == ["leaf", "parent"]
    assert len(inventory_calls) == 3
    assert set(cache) == {"old", "unrelated"}


@pytest.mark.parametrize(
    ("files", "kind"),
    [(["catalog/catalog.json"], "copy"), (["models/marts/schema.yml"], "recompile"), (["models/marts/x.sql"], "rebuild")],
)
def test_build_kind_reuses_the_project_warehouse_unless_sql_changes(tmp_path: Path, files, kind):
    overlay = tmp_path / "overlay"
    for name in files:
        (overlay / name).parent.mkdir(parents=True, exist_ok=True)
        (overlay / name).write_text("x\n")
    task = hp.BankTask(**{**vars(_task(tmp_path, 20, "change_review")), "overlay": overlay})
    assert task.build_kind() == kind
    docker = hp.dockerfile(task, "img", "2025-07-01 00:00:00")
    assert ("project.py rebuild" in docker) == (kind == "rebuild")
    assert ("dbt docs generate --target dev" in docker) == (kind == "recompile")
    if kind == "recompile":
        assert 'test "$before" = "$(sha256sum /workspace/warehouse.duckdb)"' in docker
