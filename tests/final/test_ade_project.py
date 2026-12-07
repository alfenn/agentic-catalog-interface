import json
import stat
from pathlib import Path

import duckdb
import pytest

from catalog_steward.ade import project as proj
from catalog_steward.ade import resources as res


def _toy_project(root: Path) -> tuple[Path, Path]:
    source = root / "source"
    (source / "models").mkdir(parents=True)
    (source / "dbt_project.yml").write_text(
        "name: toy\nversion: '1.0.0'\nconfig-version: 2\nprofile: toy-duckdb\n"
        "models:\n  toy:\n    +materialized: table\n    v_age:\n      +materialized: view\n"
    )
    (source / "models" / "sources.yml").write_text(
        "version: 2\nsources:\n  - name: raw\n    schema: main\n    tables:\n      - name: raw_events\n"
    )
    (source / "models" / "events.sql").write_text("select * from {{ source('raw', 'raw_events') }}\n")
    (source / "models" / "v_age.sql").write_text(
        "select id, date_diff('day', event_date, cast(now() as date)) as age_days from {{ ref('events') }}\n"
    )
    (source / "models" / "schema.yml").write_text(
        "version: 2\nmodels:\n  - name: events\n    columns:\n      - name: id\n"
        "        data_tests: [not_null, unique]\n"
    )
    (source / "toy.duckdb").write_text("stray file that must not be copied")
    raw = root / "raw.duckdb"
    with duckdb.connect(str(raw)) as con:
        con.execute("create table raw_events as select * from (values (1, date '2025-06-30'), (1, date '2025-06-01')) t(id, event_date)")
    raw.chmod(0o444)
    return source, raw


def test_build_dir_pins_clock_records_failing_test_and_locks_warehouse(tmp_path: Path):
    source, raw = _toy_project(tmp_path)
    raw_sha = proj.sha256_file(raw)
    out = tmp_path / "out"
    out.mkdir()
    project_dir = out / "project"
    warehouse = out / "warehouse.duckdb"
    proj.prepare_project(source, project_dir, profile="toy-duckdb", default_warehouse=str(warehouse))
    assert not (project_dir / "toy.duckdb").exists()
    assert "access_mode: READ_ONLY" in (project_dir / "profiles.yml").read_text()

    record = proj.build_dir(
        project="toy",
        project_dir=project_dir,
        raw_database=raw,
        warehouse=warehouse,
        frozen_now="2025-07-01 00:00:00",
        expected_model_nodes=2,
    )

    assert proj.sha256_file(raw) == raw_sha
    assert record.model_nodes == ["model.toy.events", "model.toy.v_age"]
    assert record.relations["model.toy.v_age"] == "warehouse.main.v_age"
    statuses = {uid.split(".")[2]: status for uid, status in record.tests.items()}
    assert statuses == {"not_null_events_id": "pass", "unique_events_id": "fail"}
    assert record.test_summary == {"fail": 1, "pass": 1}
    assert stat.S_IMODE(warehouse.stat().st_mode) == 0o444
    assert not Path(f"{warehouse}.wal").exists()
    assert (project_dir / "target" / "manifest.json").exists()
    assert list((project_dir / "target" / "compiled").rglob("v_age.sql"))
    assert not (project_dir / "target" / "run_results.json").exists()
    with duckdb.connect(str(warehouse), read_only=True) as con:
        assert sorted(con.execute("select age_days from v_age").fetchall()) == [(1,), (30,)]
        assert con.execute("select current_date").fetchone()[0].isoformat() == "2025-07-01"
        with pytest.raises(duckdb.Error):
            con.execute("create table x as select 1")
    saved = json.loads((out / proj.BUILD_RECORD).read_text())
    assert saved["warehouse_content_digest"] == proj.warehouse_content_digest(warehouse)

    with pytest.raises(FileExistsError):
        proj.seed_warehouse(raw, warehouse, "2025-07-01 00:00:00")


def test_build_dir_fails_on_model_count_mismatch(tmp_path: Path):
    source, raw = _toy_project(tmp_path)
    project_dir = tmp_path / "out" / "project"
    project_dir.parent.mkdir()
    proj.prepare_project(source, project_dir, profile="toy-duckdb")
    with pytest.raises(proj.BuildError, match="2 model nodes, expected 3"):
        proj.build_dir(
            project="toy",
            project_dir=project_dir,
            raw_database=raw,
            warehouse=tmp_path / "out" / "warehouse.duckdb",
            frozen_now="2025-07-01 00:00:00",
            expected_model_nodes=3,
        )


def _cached(project: str) -> bool:
    try:
        res.project_resources(project)
    except res.ResourceError:
        return False
    return True


@pytest.mark.parametrize(("project", "models"), [("helixops_saas", 28), ("airbnb", 12)])
def test_real_project_builds_from_cache(tmp_path: Path, project: str, models: int):
    if not _cached(project):
        pytest.skip("ADE resources not cached; run python -m catalog_steward.ade.resources fetch")
    record = proj.build_project(project, tmp_path / project)
    assert len(record.model_nodes) == models
    assert all(rel.startswith("warehouse.main.") for rel in record.relations.values())
    assert stat.S_IMODE((tmp_path / project / "warehouse.duckdb").stat().st_mode) == 0o444
    if project == "airbnb":
        assert (tmp_path / project / "project" / "dbt_packages" / "dbt_utils" / "dbt_project.yml").exists()
        assert record.test_summary == {"pass": 15}
        assert record.compiled_mode == "full_refresh"
        compiled = next((tmp_path / project / "project" / "target" / "compiled").rglob("fct_reviews.sql")).read_text()
        manifest = json.loads((tmp_path / project / "project" / "target" / "manifest.json").read_text())
        for sql in (compiled, manifest["nodes"]["model.airbnb.fct_reviews"]["compiled_code"]):
            assert "REVIEW_TEXT IS NOT NULL" in sql
            assert "MAX(" not in sql.upper()
    else:
        assert record.tests == {}
