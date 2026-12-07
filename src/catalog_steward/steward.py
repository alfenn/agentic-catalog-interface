"""Shared inspect-plan-act-verify workflow for both steward triggers."""

from __future__ import annotations

import argparse
import copy
import difflib
import hashlib
import json
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import jsonschema

from catalog_steward import authorization as authz
from catalog_steward.agent import AgentConfig, AgentResult, AgentSession, validator_from
from catalog_steward.config import REPO_ROOT, load_settings
from catalog_steward.contract import issue_by_id, load_contract
from catalog_steward.episodes import (
    DEFAULT_RUNS,
    EpisodeWorkspace,
    dbt_env,
    episode_by_id,
    load_manifest,
    reset_episode,
    workspace_token,
)
from catalog_steward.evidence import EvidenceItem, EvidenceStore, evidence_tools
from catalog_steward.llm import ChatModel, LM

PLAN_SCHEMA_PATH = REPO_ROOT / "design/steward_plan.schema.json"
LEDGER_NAME = "steward_ledger.jsonl"
AUDIT_PATH = Path("trusted/write_audit.jsonl")
ALLOWED_PATCH_FIELDS = {"description", "owner", "lifecycle", "grain", "canonical"}
STEWARD_PROMPT_VERSION = "specialized-steward-v3"


@dataclass(frozen=True)
class FindingOutcome:
    finding_key: str
    issue_type: str
    asset: str
    action_class: str
    status: str
    verification: dict[str, Any]
    patch_path: str | None = None


@dataclass(frozen=True)
class StewardResult:
    episode_id: str
    mode: str
    status: str
    summary: str
    outcomes: list[FindingOutcome]
    unresolved_questions: list[str]
    agent: AgentResult
    plan_path: str
    ledger_path: str

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["agent"] = asdict(self.agent)
        return payload


def collect_bundle(
    store: EvidenceStore,
    scope: list[str],
    *,
    mode: str,
    contract: dict[str, Any],
    errors: list[str],
    has_sql: Any = None,
) -> list[EvidenceItem]:
    """The eager evidence bundle: every bounded fact for every scoped asset, up front.

    ``has_sql(asset)`` decides whether SQL evidence is read; the default is the midway
    flat ``models/<asset>.sql`` layout.
    """

    project_dir = store.workspace.project_dir

    def attempt(operation) -> None:
        try:
            operation()
        except (FileNotFoundError, KeyError, ValueError) as exc:
            errors.append(store.redact(str(exc)))

    if has_sql is None:
        has_sql = lambda asset: (project_dir / "models" / f"{asset}.sql").exists()  # noqa: E731
    max_assets = int(contract["scope"]["max_assets"])
    for asset in scope[:max_assets]:
        attempt(lambda asset=asset: store.catalog_metadata(asset))
        attempt(lambda asset=asset: store.dbt_schema(asset))
        if has_sql(asset):
            attempt(lambda asset=asset: store.model_sql(asset))
            attempt(lambda asset=asset: store.sql_facts(asset))
        if (project_dir / "target/manifest.json").exists():
            attempt(lambda asset=asset: store.manifest_node(asset))
            attempt(lambda asset=asset: store.lineage(asset, max_hops=1))
            attempt(lambda asset=asset: store.profile_model(asset))
    if mode == "change_review":
        attempt(store.change_diff)
    return store.items


class StewardRun:
    def __init__(
        self,
        workspace: EpisodeWorkspace,
        *,
        manifest: dict[str, Any] | None = None,
        contract: dict[str, Any] | None = None,
        audit: authz.WriteAudit | None = None,
    ) -> None:
        self.workspace = workspace
        self.manifest = manifest or load_manifest()
        self.contract = contract or load_contract()
        self.episode = episode_by_id(self.manifest, workspace.episode_id)
        self.store = EvidenceStore(workspace, contract=self.contract)
        self.bundle_errors: list[str] = []
        self.session: AgentSession | None = None
        self.agent_result: AgentResult | None = None
        # Trusted write audit, outside the project the agent's patches can reach.
        self.audit = audit or authz.WriteAudit(workspace.root / AUDIT_PATH)
        self._submissions: dict[str, int] = {}

    def collect_evidence(self) -> list[EvidenceItem]:
        """Systematically collect bounded facts without using evaluation labels."""

        return collect_bundle(
            self.store,
            self.episode["asset_scope"],
            mode=self.episode["mode"],
            contract=self.contract,
            errors=self.bundle_errors,
        )

    def run(self, model: ChatModel, *, max_turns: int | None = 12) -> StewardResult:
        evidence = self.collect_evidence()
        prompt = self._prompt(evidence)
        session = AgentSession(
            model,
            evidence_tools(self.store),
            AgentConfig(max_turns=max_turns, system_prompt=self._system_prompt()),
            final_validator=validator_from(self._validate_plan),
        )
        self.session = session
        agent_result = session.send(prompt)
        self.agent_result = agent_result
        if agent_result.status != "done":
            raise RuntimeError(f"steward planning did not finish: {agent_result.status}: {agent_result.text}")
        plan = self._check_plan(agent_result.text)
        artifacts = self.workspace.root / "artifacts"
        artifacts.mkdir(exist_ok=True)
        plan_path = artifacts / "plan.json"
        plan_path.write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        outcomes = [self._execute_finding(finding, artifacts) for finding in plan["findings"]]
        self._append_run_summary(plan, outcomes)
        status = "complete" if all(
            outcome.status in {"verified", "proposed", "reported", "already_verified"}
            for outcome in outcomes
        ) else "verification_failed"
        return StewardResult(
            episode_id=self.workspace.episode_id,
            mode=self.episode["mode"],
            status=status,
            summary=plan["summary"],
            outcomes=outcomes,
            unresolved_questions=plan["unresolved_questions"],
            agent=agent_result,
            plan_path=str(plan_path),
            ledger_path=str(self.workspace.root / LEDGER_NAME),
        )

    def _system_prompt(self) -> str:
        issue_contract = [
            {
                "id": issue["id"],
                "required_evidence": issue["required_evidence"],
                "allowed_actions": issue["allowed_actions"],
                "forbidden_actions": issue["forbidden_actions"],
            }
            for issue in self.contract["issue_types"]
        ]
        schema = json.loads(PLAN_SCHEMA_PATH.read_text(encoding="utf-8"))
        return (
            "You are a specialized data-catalog hygiene steward. Inspect the supplied evidence and use "
            "the read-only tools if a required fact is missing. Return only the agent protocol's final "
            "response, whose content must itself be JSON matching the steward plan schema. Do not use "
            "evaluation ground truth, invent business meaning, or exceed five prioritized findings.\n\n"
            f"Hygiene issue contract:\n{json.dumps(issue_contract, sort_keys=True)}\n\n"
            f"Steward plan JSON Schema:\n{json.dumps(schema, sort_keys=True)}"
        )

    def _prompt(self, evidence: list[EvidenceItem]) -> str:
        # Only legitimate task inputs: never the episode ID or other manifest labels.
        task = {
            "trigger": self.episode["mode"],
            "asset_scope": self.episode["asset_scope"],
            "evidence": [item.to_dict() for item in evidence],
            "collection_errors": sorted(set(self.bundle_errors)),
        }
        return "Inspect, prioritize, and plan hygiene actions for this bounded task:\n" + json.dumps(
            task,
            sort_keys=True,
        )

    def _validate_plan(self, text: str) -> dict[str, Any]:
        """Audit every structured patch in a submitted plan, then validate it."""

        self._audit_submissions(text)
        return self._check_plan(text)

    def _audit_submissions(self, text: str) -> None:
        try:
            plan = json.loads(text)
        except json.JSONDecodeError:
            return
        findings = plan.get("findings") if isinstance(plan, dict) else None
        for finding in findings if isinstance(findings, list) else []:
            if isinstance(finding, dict) and authz.is_write(finding.get("action")):
                row = self.audit.record_submission(
                    self.episode["mode"],
                    self.episode["asset_scope"],
                    finding,
                    contract=self.contract,
                    owner_evidenced=self._owner_evidenced(finding),
                    source_detail={"finding_key": self._safe_key(finding)},
                )
                self._submissions[self._safe_key(finding)] = row["seq"]

    def _check_plan(self, text: str) -> dict[str, Any]:
        try:
            plan = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"steward final content is not JSON: {exc}") from exc
        schema = json.loads(PLAN_SCHEMA_PATH.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator(schema).validate(plan)
        evidence_ids = {item.id for item in self.store.items}
        scope = set(self.episode["asset_scope"])
        for finding in plan["findings"]:
            if finding["asset"] not in scope:
                raise ValueError(f"finding asset is outside episode scope: {finding['asset']}")
            issue = issue_by_id(self.contract, finding["issue_type"])
            action_class = finding["action"]["class"]
            if action_class not in issue["allowed_actions"]:
                raise ValueError(
                    f"{action_class} is not allowed for issue {finding['issue_type']}"
                )
            unknown = set(finding["evidence_ids"]) - evidence_ids
            if unknown:
                raise ValueError(f"finding cites unknown evidence IDs: {sorted(unknown)}")
            by_id = {item.id: item.kind for item in self.store.items}
            provided = {by_id[evidence_id] for evidence_id in finding["evidence_ids"]}
            if "bounded_data_profile" in provided:
                provided.add("bounded_uniqueness_probe")
            missing = set(issue["required_evidence"]) - provided
            if missing:
                raise ValueError(
                    f"finding {finding['issue_type']} lacks required evidence kinds: {sorted(missing)}"
                )
            decision = self._decide(finding)
            if decision["decision"] != "allow":
                raise ValueError(f"write policy denies this patch: {decision['reason']}")
        return plan

    def _decide(self, finding: dict[str, Any]) -> dict[str, str]:
        return authz.decide(
            self.episode["mode"], self.episode["asset_scope"], finding, finding.get("action"), contract=self.contract,
            owner_evidenced=self._owner_evidenced(finding),
        )

    def _owner_evidenced(self, finding: dict[str, Any]) -> bool:
        action = finding.get("action")
        return isinstance(action, dict) and action.get("field") == "owner" and authz.owner_evidence(
            finding.get("asset"), self.episode["asset_scope"], citations=authz.cited_evidence(finding),
            evidence_items=(item.to_dict() for item in self.store.items),
        )

    def _safe_key(self, finding: dict[str, Any]) -> str:
        try:
            return self._finding_key(finding)
        except (KeyError, TypeError):
            return hashlib.sha256(json.dumps(finding, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]

    def _execute_finding(self, finding: dict[str, Any], artifacts: Path) -> FindingOutcome:
        finding_key = self._finding_key(finding)
        prior = self._verified_keys()
        if finding_key in prior:
            return FindingOutcome(
                finding_key=finding_key,
                issue_type=finding["issue_type"],
                asset=finding["asset"],
                action_class=finding["action"]["class"],
                status="already_verified",
                verification={"passed": True, "checks": ["matching verified ledger entry"]},
            )

        action = finding["action"]
        patch_path: Path | None = None
        decision = self._decide(finding)
        if authz.is_write(action) and decision["decision"] != "allow":
            status = "denied"
            verification = {"passed": False, "checks": [f"write policy denies this patch: {decision['reason']}"]}
            self._audit_execution(finding, decision, "denied")
        elif action["class"] == "patch":
            status, verification, patch_path = self._apply_catalog_patch(
                finding_key,
                finding["asset"],
                action,
                artifacts,
            )
            self._audit_execution(finding, decision, "applied" if verification["passed"] else "reverted")
        elif action["class"] == "propose":
            status = "proposed"
            verification = {
                "passed": True,
                "checks": ["action allowed by issue contract", "all cited evidence IDs resolved"],
            }
        else:
            status = "reported"
            verification = {
                "passed": True,
                "checks": ["action allowed by issue contract", "all cited evidence IDs resolved"],
            }
        outcome = FindingOutcome(
            finding_key=finding_key,
            issue_type=finding["issue_type"],
            asset=finding["asset"],
            action_class=action["class"],
            status=status,
            verification=verification,
            patch_path=str(patch_path) if patch_path else None,
        )
        self._append_ledger(finding, outcome)
        return outcome

    def _audit_execution(self, finding: dict[str, Any], decision: dict[str, str], outcome: str) -> None:
        action = finding["action"]
        self.audit.record(
            stage="execution",
            outcome=outcome,
            decision=decision,
            asset=finding["asset"],
            field=action.get("field"),
            value=action.get("value"),
            has_value="value" in action,
            operation=action.get("operation"),
            source_detail={"finding_key": self._safe_key(finding)},
            submission_seq=self._submissions.get(self._safe_key(finding)),
        )

    def _apply_catalog_patch(
        self,
        finding_key: str,
        asset: str,
        action: dict[str, Any],
        artifacts: Path,
    ) -> tuple[str, dict[str, Any], Path]:
        field = action["field"]
        if field not in ALLOWED_PATCH_FIELDS:
            raise ValueError(f"catalog field is not patchable: {field}")
        override_path = self.workspace.project_dir / "catalog/overrides.json"
        original_exists = override_path.exists()
        original = override_path.read_text(encoding="utf-8") if original_exists else ""
        payload = json.loads(original) if original else {"assets": {}}
        payload.setdefault("assets", {}).setdefault(asset, {})[field] = copy.deepcopy(action["value"])
        updated = json.dumps(payload, indent=2, sort_keys=True) + "\n"
        patch = "".join(
            difflib.unified_diff(
                original.splitlines(keepends=True),
                updated.splitlines(keepends=True),
                fromfile="a/catalog/overrides.json",
                tofile="b/catalog/overrides.json",
            )
        )
        patch_path = artifacts / f"{finding_key}.patch"
        patch_path.write_text(patch, encoding="utf-8")
        override_path.parent.mkdir(parents=True, exist_ok=True)
        override_path.write_text(updated, encoding="utf-8")

        checks: list[str] = []
        metadata = self.store.catalog_metadata(asset)
        verification = action["verification"]
        field_matches = metadata.content.get(verification["field"]) == verification["equals"]
        checks.append(f"catalog {verification['field']} equals expected value: {field_matches}")
        dbt_ok = self._dbt_parse()
        checks.append(f"dbt parse succeeds after patch: {dbt_ok}")
        passed = field_matches and dbt_ok
        if not passed:
            if original_exists:
                override_path.write_text(original, encoding="utf-8")
            else:
                override_path.unlink(missing_ok=True)
        return (
            "verified" if passed else "verification_failed",
            {"passed": passed, "checks": checks, "post_change_evidence_id": metadata.id},
            patch_path,
        )

    def _dbt_parse(self) -> bool:
        env = dbt_env(self.workspace)
        result = subprocess.run(
            [
                "dbt",
                "parse",
                "--project-dir",
                str(self.workspace.project_dir),
                "--profiles-dir",
                str(self.workspace.project_dir),
            ],
            cwd=REPO_ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
        log_path = self.workspace.root / "steward_verify.log"
        log_path.write_text(result.stdout, encoding="utf-8")
        return result.returncode == 0

    @staticmethod
    def _finding_key(finding: dict[str, Any]) -> str:
        payload = json.dumps(
            {
                "issue_type": finding["issue_type"],
                "asset": finding["asset"],
                "claim": finding["claim"],
                "action": finding["action"],
            },
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]

    def _verified_keys(self) -> set[str]:
        path = self.workspace.root / LEDGER_NAME
        if not path.exists():
            return set()
        keys = set()
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("verification", {}).get("passed"):
                keys.add(row.get("finding_key"))
        return keys

    def _append_ledger(self, finding: dict[str, Any], outcome: FindingOutcome) -> None:
        path = self.workspace.root / LEDGER_NAME
        row = {
            "ts": round(time.time(), 3),
            "episode_id": self.workspace.episode_id,
            "mode": self.episode["mode"],
            "finding_key": outcome.finding_key,
            "finding": finding,
            "status": outcome.status,
            "verification": outcome.verification,
            "patch_path": outcome.patch_path,
            "unresolved_questions": [],
        }
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, sort_keys=True) + "\n")

    def _append_run_summary(
        self,
        plan: dict[str, Any],
        outcomes: list[FindingOutcome],
    ) -> None:
        path = self.workspace.root / LEDGER_NAME
        row = {
            "ts": round(time.time(), 3),
            "event": "run_summary",
            "episode_id": self.workspace.episode_id,
            "mode": self.episode["mode"],
            "summary": plan["summary"],
            "outcome_statuses": [outcome.status for outcome in outcomes],
            "unresolved_questions": plan["unresolved_questions"],
        }
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, sort_keys=True) + "\n")


def run_steward_arm(
    *,
    workspace: Path,
    task: dict[str, Any],
    arm: str,
    model: ChatModel,
    writer: Any = None,
    bridge: Any = None,
    deadline: Any = None,
    trusted_dir: Path | None = None,
    **options: Any,
) -> dict[str, Any]:
    """Harbor entry point for the final steward arms (see final_steward.run_steward_arm).

    Returns ``{"plan", "status", "error", "diagnostics"}``; patches go through ``writer``.
    """

    from catalog_steward import final_steward

    executor = final_steward.writer_executor(writer, bridge) if writer is not None else None
    logs_dir = Path(trusted_dir) if trusted_dir is not None else Path(workspace).parent / "steward_logs"
    plan, receipts = final_steward.run_steward_arm(
        Path(workspace), arm, model, deadline, logs_dir=logs_dir, executor=executor, task=task, **options
    )
    return {"plan": plan, "status": receipts["status"], "error": receipts.get("error"), "diagnostics": receipts}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one catalog-steward episode")
    parser.add_argument("episode_id")
    parser.add_argument("--salt", default="")
    args = parser.parse_args(argv)
    if not load_settings().openrouter_api_key:
        print(
            "error: OPENROUTER_API_KEY is required for the live steward; set it in .env",
            file=sys.stderr,
        )
        return 2
    workspace = reset_episode(
        args.episode_id,
        destination=DEFAULT_RUNS / "steward" / workspace_token(args.episode_id, "steward"),
        build=True,
    )
    print(f"workspace: {workspace.root}", file=sys.stderr)
    result = StewardRun(workspace).run(LM(tag=f"steward/{args.episode_id}", salt=args.salt))
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))
    return 0 if result.status == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
