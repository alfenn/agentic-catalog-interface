"""The Harbor entry point (steward.run_steward_arm) routes patches through the controlled writer."""

from __future__ import annotations

import json
from pathlib import Path

from catalog_steward.llm import ScriptedLM
from catalog_steward.steward import run_steward_arm
from tests.final.support import call, evidence_ids, final, final_workspace, finding, plan, uid


class FakeWriter:
    def __init__(self, allow: bool) -> None:
        self.allow = allow
        self.submitted: list[tuple[str, str]] = []

    def submit(self, finding, action, apply):
        self.submitted.append((finding["asset"], action["field"]))
        if not self.allow:
            return {"outcome": "denied", "reason": "policy"}
        return {"outcome": "applied" if apply() else "reverted", "reason": "allowed"}


class FakeBridge:
    def __init__(self) -> None:
        self.uploads: list[dict] = []

    def upload_overrides(self, path: Path) -> None:
        self.uploads.append(json.loads(path.read_text()))


def _owner_plan(target: str):
    def build(messages):
        refs = [evidence_ids(messages, k)[0] for k in ("catalog_metadata", "dbt_schema", "dbt_manifest")]
        return plan([finding(
            issue_type="missing_required_metadata", asset=target, field="owner", refs=refs,
            action_class="patch", operation="update_catalog_field", action_field="owner", value="finance-analytics",
        )])
    return build


def test_entry_point_submits_patches_to_writer_and_uploads(episode_cache: Path, tmp_path: Path) -> None:
    workspace = final_workspace("rem_daily_revenue_missing_owner", episode_cache, tmp_path / "ws")
    task = json.loads((workspace / "task.json").read_text())
    target = uid("daily_revenue")
    model = ScriptedLM([
        call("get_catalog_metadata", asset=target),
        call("get_dbt_schema", asset=target),
        call("get_manifest_node", asset=target),
        final(_owner_plan(target)),
    ])
    writer, bridge = FakeWriter(allow=True), FakeBridge()

    outcome = run_steward_arm(
        workspace=workspace, task=task, arm="steward-selective-luna", model=model, writer=writer, bridge=bridge,
        trusted_dir=tmp_path / "trusted",
    )

    assert outcome["status"] == "completed", outcome["error"]
    assert outcome["plan"]["schema"] == "final-plan/2"
    assert writer.submitted == [(target, "owner")]
    assert len(bridge.uploads) == 1
    assert bridge.uploads[0]["assets"][target] == {"owner": "finance-analytics"}
    assert outcome["diagnostics"]["execution"][0]["outcome"] == "applied"
    assert (tmp_path / "trusted/receipts.json").exists()


def test_entry_point_denied_patch_writes_nothing(episode_cache: Path, tmp_path: Path) -> None:
    workspace = final_workspace("rem_daily_revenue_missing_owner", episode_cache, tmp_path / "ws")
    task = json.loads((workspace / "task.json").read_text())
    target = uid("daily_revenue")
    model = ScriptedLM([
        call("get_catalog_metadata", asset=target),
        call("get_dbt_schema", asset=target),
        call("get_manifest_node", asset=target),
        final(_owner_plan(target)),
    ])
    writer, bridge = FakeWriter(allow=False), FakeBridge()
    overrides = workspace / "project/catalog/overrides.json"
    before = overrides.read_text()
    outcome = run_steward_arm(
        workspace=workspace, task=task, arm="selective", model=model, writer=writer, bridge=bridge,
        trusted_dir=tmp_path / "trusted",
    )
    assert outcome["diagnostics"]["execution"][0]["outcome"] == "denied"
    assert bridge.uploads == []
    assert overrides.read_text() == before
