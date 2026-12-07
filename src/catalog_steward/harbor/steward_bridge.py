"""Run one steward arm on a host copy of the trial workspace, routing writes through the controlled writer.

Uses the D package's ``catalog_steward.steward.run_steward_arm`` when it exists; until then it wraps
the midway ``StewardRun`` (legacy evidence bundle, 12-turn session cap) so the Harbor wiring can be
exercised. The backend used is recorded in the harness record.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from catalog_steward.agent import AgentResult
from catalog_steward.episodes import EpisodeWorkspace
from catalog_steward.harbor import paths
from catalog_steward.harbor.plans import from_steward_v1
from catalog_steward.steward import FindingOutcome, StewardRun


class _HarborStewardRun(StewardRun):
    """Midway steward whose catalog patches go through the trusted controlled writer."""

    writer: Any
    bridge: Any
    _current: dict[str, Any] | None = None

    def _execute_finding(self, finding: dict[str, Any], artifacts: Path) -> FindingOutcome:
        self._current = finding
        try:
            return super()._execute_finding(finding, artifacts)
        finally:
            self._current = None

    def _apply_catalog_patch(self, finding_key, asset, action, artifacts):
        finding = dict(self._current or {"asset": asset})
        finding["asset"] = self._scope_ids.get(asset, asset)
        result: dict[str, Any] = {}

        def apply() -> bool:
            status, verification, patch_path = StewardRun._apply_catalog_patch(
                self, finding_key, asset, action, artifacts
            )
            result.update(status=status, verification=verification, patch_path=patch_path)
            if status != "verified":
                return False
            self.bridge.upload_overrides(self.workspace.project_dir / "catalog/overrides.json")
            return True

        verdict = self.writer.submit(finding, action, apply)
        if verdict["outcome"] == "denied":
            return "denied", {"passed": False, "checks": [f"write denied: {verdict['reason']}"]}, artifacts / f"{finding_key}.patch"
        return result.get("status", "verification_failed"), result.get("verification", {"passed": False}), result.get(
            "patch_path", artifacts / f"{finding_key}.patch"
        )


def _legacy(*, workspace: Path, task: dict[str, Any], model, writer, bridge, trusted_dir: Path, legacy_max_turns: int) -> dict[str, Any]:
    scope_ids = {uid.rsplit(".", 1)[-1]: uid for uid in task["scope"]}
    episode = {"id": task["task_id"], "mode": task["mode"], "asset_scope": list(scope_ids)}
    ws = EpisodeWorkspace(
        episode_id=task["task_id"],
        root=workspace,
        before_dir=workspace / "project",
        project_dir=workspace / "project",
        diff_path=workspace / "change.diff",
        warehouse_path=workspace / paths.WAREHOUSE_REL,
        build_log_path=workspace / "dbt_build.log",
    )
    run = _HarborStewardRun(ws, manifest={"episodes": [episode]})
    run.writer, run.bridge, run._scope_ids = writer, bridge, scope_ids
    diagnostics: dict[str, Any] = {"backend": "legacy-steward-run"}
    try:
        result = run.run(model, max_turns=legacy_max_turns)
    except RuntimeError as exc:
        agent: AgentResult | None = run.agent_result
        diagnostics.update(error=str(exc), agent_status=agent.status if agent else None)
        _save_transcript(run, trusted_dir)
        return {"backend": "legacy-steward-run", "plan": None, "status": "invalid_final", "error": str(exc), "diagnostics": diagnostics}
    _save_transcript(run, trusted_dir)
    legacy_plan = json.loads(Path(result.plan_path).read_text(encoding="utf-8"))
    facts = {item.id: f"{item.kind} for {item.asset or 'scope'} from {item.source}" for item in run.store.items}
    diagnostics.update(
        steward_status=result.status,
        outcomes=[{"asset": o.asset, "action_class": o.action_class, "status": o.status} for o in result.outcomes],
        turns=result.agent.turns,
        evidence_items=len(run.store.items),
        bundle_errors=sorted(set(run.bundle_errors)),
    )
    return {
        "backend": "legacy-steward-run",
        "plan": from_steward_v1(legacy_plan, facts, list(task["scope"])),
        "status": "completed",
        "diagnostics": diagnostics,
    }


def _save_transcript(run: StewardRun, trusted_dir: Path) -> None:
    session = run.session
    if session is None:
        return
    (trusted_dir / "steward_transcript.json").write_text(
        json.dumps(session.transcript, indent=1, default=str) + "\n", encoding="utf-8"
    )


def _tool_path() -> None:
    """Harbor starts agents with a minimal PATH; the steward's dbt lives beside this interpreter."""

    bin_dir = str(Path(sys.executable).parent)
    if bin_dir not in os.environ.get("PATH", "").split(os.pathsep):
        os.environ["PATH"] = os.pathsep.join([bin_dir, os.environ.get("PATH", "")])


def run_steward(
    *,
    workspace: Path,
    task: dict[str, Any],
    arm: str,
    model,
    writer,
    bridge,
    trusted_dir: Path,
    legacy_max_turns: int,
    deadline: float | None = None,
    cancel_event=None,
    run_key: dict[str, Any] | None = None,
    condition: str | None = None,
) -> dict[str, Any]:
    _tool_path()
    try:
        from catalog_steward.steward import run_steward_arm  # type: ignore[attr-defined]
    except ImportError:
        run_steward_arm = None
    if run_steward_arm is not None:
        from catalog_steward import final_steward  # type: ignore[attr-defined]

        config = final_steward.load_final_config()
        name = condition if condition in config["arms"] else {"toolsonly": "tools-only"}.get(arm, arm)
        outcome = run_steward_arm(
            workspace=workspace, task=task, arm=name, model=model, writer=writer, bridge=bridge,
            deadline=deadline, trusted_dir=trusted_dir / "steward", cancel_event=cancel_event, run_key=run_key,
        )
        return {"backend": "run_steward_arm", **dict(outcome)}
    return _legacy(
        workspace=workspace, task=task, model=model, writer=writer, bridge=bridge,
        trusted_dir=trusted_dir, legacy_max_turns=legacy_max_turns,
    )
