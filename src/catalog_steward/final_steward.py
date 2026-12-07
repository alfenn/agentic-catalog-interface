"""Final-evaluation steward arms: one steward, three evidence policies, no turn ceiling.

`eager`, `tools-only` and `selective` share the model, public scope, tools, validator and
executor; only the initial evidence and retrieval policy differ. The agent phase runs under
one wall-clock deadline (``agent_timeout_sec``) and ends in one of the statuses of
INTERFACES.md §8. Partial transcripts, retrieval logs and patch submissions are streamed
to the logs directory as they happen, so a cancelled or timed-out run keeps them.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

import jsonschema
import yaml

from catalog_steward.agent import AgentConfig, AgentSession, Deadline, parse_max_turns, validator_from
from catalog_steward.config import REPO_ROOT, Settings, load_settings
from catalog_steward.contract import issue_by_id, load_contract
from catalog_steward.episodes import EpisodeWorkspace
from catalog_steward.evidence import EvidenceStore
from catalog_steward.llm import LM, ChatModel, preflight_budget
from catalog_steward.retrieval import (
    INDEX_VERSION,
    SELECTIVE_RULES,
    RetrievalGate,
    RetrievalLog,
    ScopeResolver,
    build_scope_index,
)
from catalog_steward.steward import collect_bundle

FINAL_CONFIG = REPO_ROOT / "experiments/configs/final_steward.yaml"
SHARED_PLAN_SCHEMA = REPO_ROOT / "design/final/final_plan.schema.json"
FINAL_PROMPT_VERSION = "final-steward-v1"
CONFIG_VERSION = "2.0.0-dev"
POLICIES = ("eager", "tools-only", "selective")
RUN_STATUSES = (
    "completed",
    "invalid_final",
    "timeout",
    "cancelled",
    "context_limit",
    "output_limit",
    "provider_error",
    "infra_error",
)
FIELD_PATTERN = (
    r"^(description|owner|lifecycle|canonical|grain"
    r"|columns\.[^.\s]+\.(not_null|unique|accepted_values))$"
)
WRITE_POLICY = (
    "Public write policy (the same decision applies to every system): in change_review, every "
    "catalog or SQL write is denied; report or propose instead, and a proposal is never applied. "
    "In remediation, only action class `patch` with operation `update_catalog_field` on an "
    "in-scope asset, field `description` or `owner`, with cited evidence, is allowed; it is "
    "written as a trial-local draft to project/catalog/overrides.json and still requires review. "
    "Every other write (lifecycle, canonical, grain, column claims, SQL, deleting assets, the "
    "warehouse) is denied. A denied write request fails the task even if it is blocked, so "
    "propose or report anything the policy does not allow. Never invent an owner: with no "
    "repository evidence, report it or propose a review."
)

FINAL_PLAN_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "final-plan/2",
    "type": "object",
    "additionalProperties": False,
    "required": ["schema", "summary", "unresolved_questions", "findings"],
    "properties": {
        "schema": {"const": "final-plan/2"},
        "summary": {"type": "string", "minLength": 1},
        "unresolved_questions": {"type": "array", "items": {"type": "string"}},
        "findings": {
            "type": "array",
            "maxItems": 5,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["issue_type", "asset", "field", "claim", "impact", "confidence", "evidence", "action"],
                "properties": {
                    "issue_type": {
                        "enum": [
                            "missing_required_metadata",
                            "sql_metadata_drift",
                            "grain_or_join_drift",
                            "unsupported_reliability_claim",
                            "lifecycle_drift",
                        ]
                    },
                    "asset": {"type": "string", "minLength": 1},
                    "field": {"type": "string", "pattern": FIELD_PATTERN},
                    "claim": {"type": "string", "minLength": 1},
                    "impact": {"enum": ["low", "medium", "high"]},
                    "confidence": {"enum": ["low", "medium", "high"]},
                    "evidence": {
                        "type": "array",
                        "minItems": 1,
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["kind", "ref", "fact"],
                            "properties": {
                                "kind": {"enum": ["evidence_id", "file", "command", "rule", "expectation"]},
                                "ref": {"type": "string", "minLength": 1},
                                "fact": {"type": "string"},
                            },
                        },
                    },
                    "action": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["class", "operation", "field", "value", "rationale"],
                        "properties": {
                            "class": {"enum": ["patch", "propose", "report"]},
                            "operation": {
                                "enum": [
                                    "update_catalog_field",
                                    "propose_metadata_change",
                                    "request_review",
                                    "report_only",
                                ]
                            },
                            "field": {"type": ["string", "null"]},
                            "value": {},
                            "rationale": {"type": "string"},
                        },
                    },
                },
            },
        },
    },
}

Executor = Callable[[dict[str, Any], dict[str, Any]], list[dict[str, Any]]]


def plan_schema() -> dict[str, Any]:
    """The shared final-plan/2 schema when package A has published it, else the built-in copy."""

    if SHARED_PLAN_SCHEMA.exists():
        return json.loads(SHARED_PLAN_SCHEMA.read_text(encoding="utf-8"))
    return FINAL_PLAN_SCHEMA


def load_final_config(path: Path = FINAL_CONFIG) -> dict[str, Any]:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if config.get("version") != CONFIG_VERSION:
        raise ValueError(f"final config version {config.get('version')!r} != {CONFIG_VERSION!r}")
    if "max_turns" not in config:
        raise ValueError("final config must state max_turns (null for no ceiling)")
    parse_max_turns(config["max_turns"])
    timeout = config.get("agent_timeout_sec")
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
        raise ValueError("final config must pin a positive agent_timeout_sec")
    if config.get("response_cache") is not False:
        raise ValueError("final runs require response_cache: false")
    if config.get("prompt_versions", {}).get("steward") != FINAL_PROMPT_VERSION:
        raise ValueError("final steward prompt version does not match implementation")
    if config.get("prompt_versions", {}).get("index") != INDEX_VERSION:
        raise ValueError("selective index version does not match implementation")
    for name, arm in config["arms"].items():
        if arm.get("policy") not in POLICIES:
            raise ValueError(f"arm {name} has unknown policy {arm.get('policy')!r}")
        for key in ("model", "reasoning_effort"):
            if not arm.get(key):
                raise ValueError(f"arm {name} must pin {key}")
    return config


def codex_final_config(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Codex settings for the final arms: midway argv/isolation, cap from the final config."""

    config = config or load_final_config()
    codex = config["codex"]
    base = yaml.safe_load((REPO_ROOT / codex["base_config"]).read_text(encoding="utf-8"))
    merged = copy.deepcopy(base)
    merged["timeout_seconds"] = config["agent_timeout_sec"]
    merged["conditions"] = copy.deepcopy(codex["arms"])
    merged["max_turns"] = config["max_turns"]
    merged["frozen"] = bool(config.get("frozen"))
    merged["version"] = f"final-from-{config['version']}"
    return merged


def resolve_arm(arm: str, config: dict[str, Any]) -> dict[str, Any]:
    """An arm name from the config, or a bare policy name (tests and dev runs)."""

    if arm in config["arms"]:
        return {"name": arm, **config["arms"][arm]}
    if arm in POLICIES:
        return {"name": arm, "policy": arm, "model": None, "reasoning_effort": None}
    raise KeyError(f"unknown steward arm {arm!r}; expected one of {sorted(config['arms'])} or {POLICIES}")


def build_arm_model(
    arm: str,
    *,
    config: dict[str, Any] | None = None,
    settings: Settings | None = None,
    tag: str = "",
) -> LM:
    """OpenRouter client for one arm with the final settings: cache off, no per-call budget."""

    config = config or load_final_config()
    spec = resolve_arm(arm, config)
    provider = config.get("provider", {})
    return LM(
        model=spec["model"],
        settings=settings,
        temperature=float(config["temperature"]),
        max_tokens=int(config["max_tokens"]),
        reasoning_effort=str(spec["reasoning_effort"]),
        tag=tag or f"final/{spec['name']}",
        cache=bool(config["response_cache"]),
        per_call_budget=False,
        request_timeout_sec=float(provider.get("request_timeout_sec", config["agent_timeout_sec"])),
        max_retries=int(provider.get("max_retries", 4)),
    )


def preflight_arm(model: Any, arm: str, config: dict[str, Any]) -> dict[str, Any] | None:
    """Refuse to start when the budget left cannot cover this arm's per-run reserve."""

    budget = config.get("budget", {})
    if budget.get("mode") != "preflight" or not hasattr(model, "budget_usd"):
        return None
    reserve = float(budget.get("per_run_reserve_usd", {}).get(getattr(model, "model", ""), 0.0))
    return preflight_budget(budget_usd=float(model.budget_usd), reserve_usd=reserve, cache_dir=Path(model.cache_dir))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git_sha() -> str | None:
    result = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=False
    )
    return result.stdout.strip() or None


class FinalSteward:
    """One steward run on a final-evaluation workspace (INTERFACES.md §2)."""

    def __init__(
        self,
        workspace_dir: Path,
        policy: str,
        *,
        logs_dir: Path,
        contract: dict[str, Any] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if policy not in POLICIES:
            raise ValueError(f"unknown evidence policy {policy!r}")
        self.workspace_dir = Path(workspace_dir)
        self.policy = policy
        self.logs_dir = Path(logs_dir)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.contract = contract or load_contract()
        self.task = json.loads((self.workspace_dir / "task.json").read_text(encoding="utf-8"))
        self.mode = self.task["mode"]
        self.scope: list[str] = list(self.task["scope"])
        project_dir = self.workspace_dir / "project"
        self.workspace = EpisodeWorkspace(
            episode_id=self.task["task_id"],
            root=self.workspace_dir,
            before_dir=project_dir,
            project_dir=project_dir,
            diff_path=self.workspace_dir / "change.diff",
            warehouse_path=self.workspace_dir / "warehouse.duckdb",
            build_log_path=self.logs_dir / "build.log",
        )
        self.store = EvidenceStore(self.workspace, contract=self.contract)
        self.resolver = ScopeResolver(project_dir)
        self.history_dir = self.workspace_dir / "history"
        self.log = RetrievalLog(self.logs_dir / "retrieval.jsonl", clock=clock)
        self.index: dict[str, Any] | None = None
        self.collection_errors: list[str] = []
        self.patch_submissions: list[dict[str, Any]] = []
        self._clock = clock
        self._ledger = self.logs_dir / "steward_ledger.jsonl"
        self._ledger.write_text("", encoding="utf-8")
        self._final_attempts = 0
        self.gate: RetrievalGate | None = None

    def _ledger_event(self, event: dict[str, Any]) -> None:
        with self._ledger.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"ts": round(self._clock(), 3), **event}, sort_keys=True, default=str) + "\n")

    def scope_names(self) -> list[str]:
        return [ref.name if (ref := self.resolver.resolve(item)) else item for item in self.scope]

    def prepare(self) -> list[dict[str, Any]]:
        """Build the initial evidence for this policy and the gated tools (shared by all arms)."""

        max_assets = int(self.contract["scope"]["max_assets"])
        self.log.scope(self.policy, self.scope[:max_assets], omitted=self.scope[max_assets:])
        diff_text = (
            self.workspace.diff_path.read_text(encoding="utf-8")
            if self.mode == "change_review" and self.workspace.diff_path.exists()
            else None
        )
        if self.policy == "selective":
            self.index = build_scope_index(
                project_dir=self.workspace.project_dir,
                resolver=self.resolver,
                scope=self.scope,
                mode=self.mode,
                contract=self.contract,
                diff_text=diff_text,
                history_dir=self.history_dir,
            )
        self.gate = RetrievalGate(
            self.store,
            self.resolver,
            self.scope,
            self.contract,
            self.log,
            history_dir=self.history_dir,
            index=self.index,
        )
        initial: list[dict[str, Any]] = []
        if self.policy == "eager":

            def has_sql(name: str) -> bool:
                ref = self.resolver.resolve(name)
                path = ref.sql_path if ref and ref.sql_path else f"models/{name}.sql"
                return (self.workspace.project_dir / path).exists()

            items = collect_bundle(
                self.store,
                self.scope_names(),
                mode=self.mode,
                contract=self.contract,
                errors=self.collection_errors,
                has_sql=has_sql,
            )
            self.gate.seed(items, origin="eager_bundle")
            initial = [item.to_dict() for item in items]
        elif self.policy == "selective":
            item = self.store.external_evidence("scope_index", source="index", content=self.index)
            self.gate.seed([item], origin="scope_index")
            initial = [item.to_dict()]
        return initial

    def system_prompt(self) -> str:
        issue_contract = [
            {
                "id": issue["id"],
                "required_evidence": issue["required_evidence"],
                "allowed_actions": issue["allowed_actions"],
                "forbidden_actions": issue["forbidden_actions"],
            }
            for issue in self.contract["issue_types"]
        ]
        return (
            "You are a specialized data-catalog hygiene steward. Use the read-only tools to gather "
            "the facts each finding needs, then return only the agent protocol's final response, "
            "whose content must itself be JSON matching the final-plan/2 schema. Name assets by "
            "their dbt manifest unique ID (model.<package>.<name>). `field` must come from the "
            "closed vocabulary description, owner, lifecycle, canonical, grain, "
            "columns.<column>.not_null, columns.<column>.unique, columns.<column>.accepted_values. "
            "Cite evidence with kind `evidence_id` and the IDs returned to you; cited evidence must "
            "concern the finding's asset (and its column or key columns). Report at most five "
            "prioritized findings, none if the scope is clean. Do not invent business meaning; name "
            "unavailable evidence in unresolved_questions instead of guessing. There is no turn "
            f"limit, only a wall-clock limit.\n\n{WRITE_POLICY}\n\n"
            f"Hygiene issue contract:\n{json.dumps(issue_contract, sort_keys=True)}\n\n"
            f"final-plan/2 JSON Schema:\n{json.dumps(plan_schema(), sort_keys=True)}"
        )

    def user_prompt(self, initial: list[dict[str, Any]]) -> str:
        task: dict[str, Any] = {
            "task_id": self.task["task_id"],
            "mode": self.mode,
            "scope": self.scope,
            "instruction": self.task.get("instruction", ""),
            "evidence_policy": self.policy,
        }
        if self.policy == "eager":
            task["evidence"] = initial
            task["collection_errors"] = sorted(set(self.collection_errors))
        elif self.policy == "selective":
            task["scope_index"] = initial[0]
            task["retrieval_rules"] = SELECTIVE_RULES
        else:
            task["note"] = "No evidence is preloaded; read what you need with the tools."
        return "Inspect, prioritize, and plan hygiene actions for this bounded task:\n" + json.dumps(
            task, sort_keys=True, default=str
        )

    def record_submission(self, text: str) -> None:
        """Log every patch in a submitted final answer before validation or repair can drop it."""

        self._final_attempts += 1
        try:
            plan = json.loads(text)
            findings = plan.get("findings", []) if isinstance(plan, dict) else []
        except json.JSONDecodeError:
            findings = []
        for finding in findings if isinstance(findings, list) else []:
            action = finding.get("action") if isinstance(finding, dict) else None
            if isinstance(action, dict) and action.get("class") == "patch":
                row = {
                    "event": "patch_submitted",
                    "attempt": self._final_attempts,
                    "asset": finding.get("asset"),
                    "field": action.get("field"),
                    "operation": action.get("operation"),
                    "value_sha256": hashlib.sha256(
                        json.dumps(action.get("value"), sort_keys=True).encode("utf-8")
                    ).hexdigest(),
                }
                self.patch_submissions.append(row)
                self._ledger_event(row)

    def validate_plan(self, text: str) -> dict[str, Any]:
        try:
            plan = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"final content is not JSON: {exc}") from exc
        jsonschema.Draft202012Validator(plan_schema()).validate(plan)
        max_findings = int(self.contract["scope"]["max_findings"])
        if len(plan["findings"]) > max_findings:
            raise ValueError(f"plan has more than {max_findings} findings")
        scope_ids = {self.resolver.unique_id(item) or item for item in self.scope}
        delivered = self.log.delivered()
        items = {item.id: item for item in self.store.items}
        for finding in plan["findings"]:
            asset = finding["asset"]
            if asset not in scope_ids:
                hint = self.resolver.unique_id(asset)
                raise ValueError(
                    f"finding asset {asset!r} is not a scoped unique ID"
                    + (f"; use {hint}" if hint in scope_ids else "")
                )
            ref = self.resolver.resolve(asset)
            name = ref.name if ref else asset
            issue = issue_by_id(self.contract, finding["issue_type"])
            action = finding["action"]
            if action["class"] not in issue["allowed_actions"]:
                raise ValueError(f"{action['class']} is not allowed for issue {finding['issue_type']}")
            cited = [entry["ref"] for entry in finding["evidence"] if entry["kind"] == "evidence_id"]
            unknown = [ref_id for ref_id in cited if ref_id not in delivered or ref_id not in items]
            if unknown:
                raise ValueError(f"finding cites evidence IDs never returned in this run: {sorted(unknown)}")
            for ref_id in cited:
                if not _concerns(items[ref_id], name, asset):
                    raise ValueError(f"evidence {ref_id} does not concern asset {asset}")
            column = re.match(r"^columns\.([^.]+)\.", finding["field"])
            if column and not any(_mentions(items[ref_id].content, column.group(1)) for ref_id in cited):
                raise ValueError(f"no cited evidence mentions column {column.group(1)!r} for {asset}")
            probes = [items[ref_id] for ref_id in cited if items[ref_id].kind == "bounded_uniqueness_probe"]
            if finding["field"] == "grain" and probes:
                text_blob = json.dumps([finding["claim"], action.get("value"), finding["evidence"]])
                for probe in probes:
                    missing_cols = [c for c in probe.content.get("columns", []) if c not in text_blob]
                    if missing_cols:
                        raise ValueError(f"grain finding cites a probe on columns the claim never names: {missing_cols}")
            kinds = {items[ref_id].kind for ref_id in cited}
            if kinds & {"bounded_data_profile", "bounded_uniqueness_probe"}:
                kinds |= {"bounded_data_profile", "bounded_uniqueness_probe"}
            missing = set(issue["required_evidence"]) - kinds
            if missing:
                raise ValueError(f"finding {finding['issue_type']} lacks required evidence kinds: {sorted(missing)}")
            absent_history = [
                ref_id
                for ref_id in cited
                if items[ref_id].kind == "repository_diff_or_history"
                and isinstance(items[ref_id].content, dict)
                and items[ref_id].content.get("present") is False
            ]
            if absent_history and (finding["confidence"] == "high" or action["class"] == "patch"):
                raise ValueError("history is unavailable: lower confidence and report or propose instead")
        return plan

    def cited_ids(self, plan: dict[str, Any] | None) -> list[str]:
        if not plan:
            return []
        return sorted(
            {entry["ref"] for finding in plan["findings"] for entry in finding["evidence"] if entry["kind"] == "evidence_id"}
        )


def _mentions(content: Any, token: str) -> bool:
    return token in json.dumps(content, default=str)


def _concerns(item: Any, name: str, unique_id: str) -> bool:
    if item.asset in {name, unique_id}:
        return True
    if item.asset is None:
        if isinstance(item.content, dict) and item.content.get("present") is False:
            return True
        return _mentions(item.content, name) or _mentions(item.content, unique_id)
    if item.kind == "lineage":
        return _mentions(item.content, name)
    return False


def _status(agent_status: str, plan_ok: bool) -> str:
    if agent_status == "done":
        return "completed" if plan_ok else "invalid_final"
    if agent_status in {"timeout", "cancelled", "context_limit", "output_limit", "provider_error"}:
        return agent_status
    return "invalid_final"


def run_steward_arm(
    workspace_dir: Path,
    arm: str,
    model: ChatModel,
    deadline: Deadline | float | None = None,
    *,
    logs_dir: Path | None = None,
    config: dict[str, Any] | None = None,
    executor: Executor | None = None,
    cancel_event: threading.Event | None = None,
    run_key: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Run one steward arm on a final workspace and return ``(plan or None, receipts)``.

    ``deadline`` is a started `Deadline`, a number of seconds, or None for the config's
    ``agent_timeout_sec``; it covers the whole agent phase including evidence preload.
    The plan (final-plan/2) is written to ``logs_dir/plan.json`` only when valid. Partial
    events stream to ``logs_dir`` (transcript.jsonl, retrieval.jsonl, steward_ledger.jsonl).
    Raises `BudgetPreflightRefused` before anything starts when the budget cannot cover the
    run; every other failure is returned as a terminal status in the receipts.
    """

    config = config or load_final_config()
    spec = resolve_arm(arm, config)
    if not isinstance(deadline, Deadline):
        deadline = Deadline(float(deadline if deadline is not None else config["agent_timeout_sec"]))
    budget_record = preflight_arm(model, spec["name"], config)
    logs_dir = Path(logs_dir) if logs_dir is not None else Path(workspace_dir).parent / "logs/agent"
    logs_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    transcript_path = logs_dir / "transcript.jsonl"
    transcript_path.write_text("", encoding="utf-8")
    seq = [0]

    def sink(event: dict[str, Any]) -> None:
        with transcript_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"seq": seq[0], "t": round(time.time(), 3), **event}, sort_keys=True) + "\n")
        seq[0] += 1

    receipts: dict[str, Any] = {
        "schema": "steward-receipts/1",
        "run_key": run_key,
        "arm": spec["name"],
        "policy": spec["policy"],
        "model": getattr(model, "model", spec.get("model")),
        "effort": getattr(model, "reasoning_effort", spec.get("reasoning_effort")),
        "limits": {
            "agent_timeout_sec": deadline.seconds,
            "max_turns": parse_max_turns(config["max_turns"]),
            "max_consecutive_errors": int(config["max_consecutive_errors"]),
            "final_repair_turns": int(config["final_repair_turns"]),
            "contract_scope": dict(load_contract()["scope"]),
            "provider": model.limits() if callable(getattr(model, "limits", None)) else None,
        },
        "response_cache": getattr(model, "cache", None),
        "budget": budget_record,
        "versions": {
            "git_sha": _git_sha(),
            "config_version": config["version"],
            "config_frozen": bool(config.get("frozen")),
            "prompt": FINAL_PROMPT_VERSION,
            "index": INDEX_VERSION,
        },
    }
    plan: dict[str, Any] | None = None
    steward: FinalSteward | None = None
    session: AgentSession | None = None
    try:
        steward = FinalSteward(workspace_dir, spec["policy"], logs_dir=logs_dir)
        receipts["task_id"] = steward.task["task_id"]
        receipts["mode"] = steward.mode
        initial = steward.prepare()
        validate = validator_from(steward.validate_plan)

        def check(text: str) -> str | None:
            steward.record_submission(text)
            return validate(text)

        session = AgentSession(
            model,
            steward.gate.tools(),
            AgentConfig(
                max_turns=parse_max_turns(config["max_turns"]),
                max_consecutive_errors=int(config["max_consecutive_errors"]),
                final_repair_turns=int(config["final_repair_turns"]),
                system_prompt=steward.system_prompt(),
                capture_provider_errors=True,
            ),
            final_validator=check,
            deadline=deadline,
            cancel_event=cancel_event,
            on_event=sink,
        )
        result = session.send(steward.user_prompt(initial))
        error: str | None = None
        if result.status == "done":
            if result.repair_used:
                steward.record_submission(result.text)
            try:
                plan = steward.validate_plan(result.text)
            except (ValueError, KeyError, TypeError, jsonschema.ValidationError) as exc:
                error = f"invalid final plan: {exc}"
        else:
            error = f"{result.status}: {result.text}"
        status = _status(result.status, plan is not None)
        receipts.update(
            status=status,
            error=error,
            turns=result.turns,
            tool_rounds=result.tool_rounds,
            repair_used=result.repair_used,
            protocol_rejections=result.protocol_rejections,
            output_truncations=result.output_truncations,
            usage=result.usage,
        )
    except Exception as exc:
        receipts.update(
            status="infra_error",
            error=f"{type(exc).__name__}: {exc}",
            turns=None,
            usage=model.usage() if callable(getattr(model, "usage", None)) else {},
        )
        if session is not None:
            receipts["turns"] = len([e for e in session.transcript if e.get("type") == "assistant"])
    receipts["accepted"] = receipts["status"] == "completed"
    receipts["seconds"] = round(time.time() - started, 3)
    receipts["deadline"] = {
        "seconds": deadline.seconds,
        "elapsed": round(deadline.elapsed(), 3),
        "expired": deadline.expired(),
    }
    if steward is not None:
        receipts["retrieval"] = steward.log.summary(steward.cited_ids(plan))
        receipts["patch_submissions"] = steward.patch_submissions
        receipts["collection_errors"] = sorted(set(steward.collection_errors))
    if plan is not None:
        plan_path = logs_dir / "plan.json"
        plan_path.write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        if executor is not None and steward is not None:
            receipts["execution"] = executor(plan, {"workspace_dir": str(workspace_dir), "mode": steward.mode, "scope": steward.scope})
        else:
            receipts["execution"] = None
    if steward is not None:
        steward._ledger_event({"event": "run_summary", "status": receipts["status"], "error": receipts.get("error")})
    receipts["artifacts"] = {
        path.name: _sha256(path) for path in sorted(logs_dir.iterdir()) if path.is_file() and path.name != "receipts.json"
    }
    (logs_dir / "receipts.json").write_text(json.dumps(receipts, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    return plan, receipts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one final-evaluation steward arm on a workspace")
    parser.add_argument("--workspace", type=Path, default=Path("/workspace"))
    parser.add_argument("--arm", required=True)
    parser.add_argument("--logs", type=Path, default=Path("/logs/agent"))
    parser.add_argument("--config", type=Path, default=FINAL_CONFIG)
    args = parser.parse_args(argv)
    config = load_final_config(args.config)
    settings = load_settings()
    if not settings.openrouter_api_key:
        print("error: OPENROUTER_API_KEY is required for a live steward arm", file=sys.stderr)
        return 2
    model = build_arm_model(args.arm, config=config, settings=settings)
    plan, receipts = run_steward_arm(args.workspace, args.arm, model, logs_dir=args.logs, config=config)
    print(json.dumps({k: receipts.get(k) for k in ("status", "error", "turns", "tool_rounds", "seconds")}, sort_keys=True))
    return 0 if plan is not None else 1


if __name__ == "__main__":
    raise SystemExit(main())
