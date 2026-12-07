import hashlib
import subprocess
from pathlib import Path

import pytest

from catalog_steward.ade import resources as res


def test_manifest_pins_match_plan_and_lock():
    data = res.load_resources()
    assert data["ade_bench"]["commit"] == "c305600ebf17e7e7c4550bd401b6ddb530beb7c8"
    assert data["harbor"]["commit"] == "88861296dea0a2271f063ccf2fb219b94c2fe284"
    dbs = {name: spec["database"] for name, spec in data["projects"].items()}
    assert dbs["helixops_saas"]["bytes"] == 3420160
    assert dbs["helixops_saas"]["sha256"] == "911dc733f778bd3bf832a069369852b91eb5a4bcf2c2df17335714e73adfc24c"
    assert dbs["airbnb"]["bytes"] == 110374912
    assert dbs["airbnb"]["sha256"] == "29b83129330bedb5d81a0de76868615f96b90e6373ebc68bfba6d3202ed174ab"
    assert data["projects"]["helixops_saas"]["expected_model_nodes"] == 28
    assert data["projects"]["airbnb"]["expected_model_nodes"] == 12
    assert data["packages"]["dbt_utils"]["version"] == "1.3.2"
    assert res.verify_tool_pins(data) == {"dbt-core": "1.12.6", "dbt-duckdb": "1.11.1", "duckdb": "1.5.6"}


def test_git_tree_of_dir_matches_git(tmp_path: Path):
    (tmp_path / "models" / "nested").mkdir(parents=True)
    (tmp_path / "dbt_project.yml").write_text("name: x\n")
    (tmp_path / "models" / "a.sql").write_text("select 1\n")
    (tmp_path / "models" / "nested" / "b.sql").write_text("select 2\n")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    expected = subprocess.run(
        ["git", "write-tree"], cwd=tmp_path, check=True, capture_output=True, text=True
    ).stdout.strip()
    git_dir = tmp_path / ".git"
    subprocess.run(["mv", str(git_dir), str(tmp_path.parent / f"{tmp_path.name}.git")], check=True)
    assert res._git_tree_of_dir(tmp_path) == expected


def test_download_is_verified_and_atomic(tmp_path: Path):
    payload = b"raw duckdb bytes"
    source = tmp_path / "src.bin"
    source.write_bytes(payload)
    target = tmp_path / "cache" / "db" / "x.duckdb"
    digest = hashlib.sha256(payload).hexdigest()

    with pytest.raises(res.ResourceError):
        res._download(source.as_uri(), target, size=len(payload), sha256="0" * 64)
    assert not target.exists()
    assert list(target.parent.iterdir()) == []

    res._download(source.as_uri(), target, size=len(payload), sha256=digest)
    assert target.read_bytes() == payload
    assert not target.stat().st_mode & 0o222

    target.chmod(0o644)
    target.write_bytes(b"tampered")
    with pytest.raises(res.ResourceError):
        res._download(source.as_uri(), target, size=len(payload), sha256=digest)


def test_project_resources_rejects_unknown_project():
    with pytest.raises(res.ResourceError):
        res.project_resources("jaffle_shop")
