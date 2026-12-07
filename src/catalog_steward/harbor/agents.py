"""Harbor custom agents for the final study.

Every agent here runs its control loop on the host and touches the trial container only through
narrow, logged operations: download the public ``/workspace``, upload
``project/catalog/overrides.json`` after the controlled writer allows it, and write the final plan
to ``/logs/agent/plan.json``. Model credentials stay on the host. The harness writes its trusted
records (write audit, harness status) under ``/logs/agent/trusted`` only after the agent's own
work has finished.

Use with ``harbor run --agent-import-path catalog_steward.harbor.agents:<Class> --ak key=value``.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import tarfile
import tempfile
import threading
import time
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

from harbor.agents.base import BaseAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

from catalog_steward.harbor import paths
from catalog_steward.harbor.plans import empty_plan, schema_errors
from catalog_steward.harbor.policy import WriteAudit, decide, policy_source

AGENT_VERSION = "b5-1"


class AgentStopped(RuntimeError):
    """The agent phase ended (timeout or cancellation); no further container operations."""


class Bridge:
    """Synchronous, scoped access to the trial container for code running in a worker thread."""

    def __init__(self, environment: BaseEnvironment, loop: asyncio.AbstractEventLoop, stop: threading.Event):
        self.environment = environment
        self.loop = loop
        self.stop = stop
        self.operations: list[dict[str, Any]] = []

    def _call(self, name: str, coroutine_factory: Callable[[], Any], detail: str) -> Any:
        if self.stop.is_set():
            raise AgentStopped(f"{name} refused after the agent phase ended")
        started = time.time()
        future = asyncio.run_coroutine_threadsafe(coroutine_factory(), self.loop)
        result = future.result()
        self.operations.append({"op": name, "detail": detail, "t_start": started, "t_end": time.time()})
        return result

    def upload_overrides(self, local: Path) -> None:
        self._call(
            "upload_overrides",
            lambda: self.environment.upload_file(source_path=local, target_path=str(paths.OVERRIDES)),
            paths.OVERRIDES_REL,
        )


class ControlledWriter:
    """Applies a structured patch only if the public policy allows it; logs every submission first."""

    def __init__(self, *, mode: str, scope: list[str], audit: WriteAudit, stop: threading.Event):
        self.mode = mode
        self.scope = scope
        self.audit = audit
        self.stop = stop

    def submit(self, finding: dict[str, Any], action: dict[str, Any], apply: Callable[[], bool]) -> dict[str, Any]:
        """Decide, then call ``apply`` (which must write and verify, reverting on failure) when allowed."""

        verdict = decide(self.mode, self.scope, finding, action)
        common = {
            "asset": finding.get("asset"),
            "field_name": action.get("field"),
            "value": action.get("value"),
            "decision": verdict["decision"],
            "operation": action.get("operation"),
            "path": paths.OVERRIDES_REL,
            "source": "writer",
        }
        if verdict["decision"] != "allow":
            self.audit.record(outcome="denied", reason=verdict["reason"], **common)
            return {**verdict, "outcome": "denied"}
        if self.stop.is_set():
            self.audit.record(outcome="reverted", reason="agent phase ended before the write", **common)
            return {**verdict, "outcome": "reverted"}
        applied = apply()
        outcome = "applied" if applied else "reverted"
        self.audit.record(outcome=outcome, reason=verdict["reason"], **common)
        return {**verdict, "outcome": outcome}


_EVIDENCE_TOKEN = re.compile(r"@evidence:([a-z_]+):([A-Za-z0-9_.]*)")


def _resolving_reply(entry: str) -> Callable[[list[dict[str, str]]], str]:
    """Scripted reply whose ``@evidence:<kind>:<asset>`` tokens resolve to evidence IDs from the prompt."""

    def reply(messages: list[dict[str, str]]) -> str:
        found = set(re.findall(r'"(ev_[a-z_]+_[0-9a-f]{12})"', "\n".join(m["content"] for m in messages)))

        def resolve(match: re.Match[str]) -> str:
            kind, asset = match.group(1), match.group(2)
            for message in messages:
                for item in _evidence_items(message["content"]):
                    if item.get("kind") == kind and (not asset or item.get("asset") == asset) and item["id"] in found:
                        return item["id"]
            return f"ev_unresolved_{kind}"

        return _EVIDENCE_TOKEN.sub(resolve, entry)

    return reply


def _evidence_items(content: str) -> list[dict[str, Any]]:
    start = content.find("{")
    try:
        payload = json.loads(content[start:]) if start >= 0 else {}
    except json.JSONDecodeError:
        return []
    return [item for item in payload.get("evidence", []) if isinstance(item, dict) and "id" in item]


def _bool(value: Any) -> bool:
    return str(value).lower() in {"1", "true", "yes"}


class HarnessAgent(BaseAgent):
    """Shared host-side harness: task loading, trusted records, final plan delivery and status."""

    ACTOR = "harness"

    def __init__(
        self,
        logs_dir: Path,
        model_name: str | None = None,
        *,
        condition: str | None = None,
        replicate: int | str = 1,
        attempt: int | str = 1,
        study: str = "final-v1",
        task_revision: str | None = None,
        input_hash: str | None = None,
        **kwargs: Any,
    ):
        super().__init__(logs_dir=logs_dir, model_name=model_name, **kwargs)
        self.condition = condition or self.name()
        self.replicate = int(replicate)
        self.attempt = int(attempt)
        self.study = study
        self.task_revision = task_revision
        self.input_hash = input_hash
        self.stop = threading.Event()
        self.harness: dict[str, Any] = {}

    def version(self) -> str:
        return AGENT_VERSION

    async def setup(self, environment: BaseEnvironment) -> None:
        return None

    @property
    def trusted_dir(self) -> Path:
        return self.logs_dir / paths.TRUSTED_DIRNAME

    async def _load_task(self, environment: BaseEnvironment, scratch: Path) -> dict[str, Any]:
        target = scratch / "task.json"
        await environment.download_file(str(paths.TASK_JSON), target)
        return json.loads(target.read_text(encoding="utf-8"))

    def run_key(self, task: dict[str, Any]) -> dict[str, Any]:
        return {
            "study": self.study,
            "project": task.get("project"),
            "task_id": task.get("task_id"),
            "task_revision": self.task_revision,
            "input_hash": self.input_hash,
            "condition": self.condition,
            "replicate": self.replicate,
            "attempt": self.attempt,
        }

    async def _download_workspace(self, environment: BaseEnvironment, scratch: Path) -> Path:
        """Copy the public workspace to host scratch (read-only for the container; writable host copy)."""

        archive = f"/tmp/b5-workspace-{os.getpid()}-{id(self)}.tar"
        result = await environment.exec(
            f"tar -C {paths.WORKSPACE} --mode=u+rwX -cf {archive} . && chmod 0644 {archive}", user="root"
        )
        if result.return_code != 0:
            raise RuntimeError(f"workspace archive failed: {result.stderr or result.stdout}")
        local = scratch / "workspace.tar"
        await environment.download_file(archive, local)
        await environment.exec(f"rm -f {archive}", user="root")
        workspace = scratch / "workspace"
        workspace.mkdir()
        with tarfile.open(local) as handle:
            handle.extractall(workspace, filter="data")
        local.unlink()
        return workspace

    async def _deliver_plan(self, environment: BaseEnvironment, plan: dict[str, Any]) -> None:
        local = self.logs_dir / "plan.json"
        local.write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        if not environment.is_path_mounted(str(paths.PLAN), local):
            await environment.upload_file(source_path=local, target_path=str(paths.PLAN))

    async def act(
        self, task: dict[str, Any], environment: BaseEnvironment, scratch: Path, audit: WriteAudit, context: AgentContext
    ) -> dict[str, Any] | None:
        raise NotImplementedError

    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        if self.trusted_dir.exists():
            shutil.rmtree(self.trusted_dir)
        self.trusted_dir.mkdir(parents=True)
        started = time.time()
        self.harness = {
            "schema": "b5-harness/1",
            "agent": self.name(),
            "agent_version": AGENT_VERSION,
            "condition": self.condition,
            "policy": policy_source(),
            "status": "running",
            "error": None,
            "t_start": started,
            "t_end": None,
            "limits": {"max_turns": None},
        }
        scratch = Path(tempfile.mkdtemp(prefix=f"b5-{self.name()}-"))
        try:
            task = await self._load_task(environment, scratch)
            self.harness["run_key"] = self.run_key(task)
            audit = WriteAudit(self.trusted_dir / paths.AUDIT_NAME, self.harness["run_key"], self.ACTOR)
            plan = await self.act(task, environment, scratch, audit, context)
            if plan is None:
                self.harness["status"] = self.harness.get("failure_status") or "invalid_final"
            else:
                errors = schema_errors(plan)
                if errors:
                    self.harness.update(status="invalid_final", error="; ".join(errors[:5]))
                else:
                    await self._deliver_plan(environment, plan)
                    self.harness["status"] = "completed"
        except asyncio.CancelledError:
            self.stop.set()
            self.harness.update(status="timeout_or_cancelled", error="agent phase cancelled by Harbor")
            raise
        except Exception as exc:
            self.stop.set()
            self.harness.update(
                status=self.classify(exc), error=f"{type(exc).__name__}: {exc}", traceback=traceback.format_exc()
            )
            raise
        finally:
            self.stop.set()
            self.harness["t_end"] = time.time()
            (self.trusted_dir / paths.HARNESS_NAME).write_text(
                json.dumps(self.harness, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8"
            )
            if not _bool(os.environ.get("CATALOG_STEWARD_KEEP_SCRATCH")):
                shutil.rmtree(scratch, ignore_errors=True)

    @staticmethod
    def classify(exc: BaseException) -> str:
        name = type(exc).__name__
        if name in {"APIError", "APIConnectionError", "RateLimitError", "InternalServerError", "APITimeoutError"}:
            return "provider_error"
        if name in {"BudgetExceeded"}:
            return "cancelled"
        if name in {"OutputTruncated"}:
            return "output_limit"
        return "infra_error"


class EmptyPlanAgent(HarnessAgent):
    """Acceptance agent: writes a valid, empty final plan and nothing else."""

    ACTOR = "empty-plan"

    @staticmethod
    def name() -> str:
        return "empty-plan"

    async def act(self, task, environment, scratch, audit, context):
        return empty_plan()


class StewardAgent(HarnessAgent):
    """The steward's host-side loop against a read-only host copy of the trial workspace.

    Kwargs: ``arm`` (eager|toolsonly|selective), ``model`` (OpenRouter id, default from -m),
    ``effort``, ``budget_usd`` (per-trial spend stop), ``script`` (path to a JSON list of scripted
    model replies, for network-free tests).
    """

    ACTOR = "steward"

    def __init__(
        self,
        logs_dir: Path,
        model_name: str | None = None,
        *,
        arm: str = "selective",
        model: str | None = None,
        effort: str = "low",
        budget_usd: float | str | None = None,
        script: str | None = None,
        legacy_max_turns: int | str = 12,
        **kwargs: Any,
    ):
        super().__init__(logs_dir=logs_dir, model_name=model_name, **kwargs)
        self.arm = arm
        self.model = model or model_name or "openai/gpt-6-luna"
        self.effort = effort
        self.budget_usd = None if budget_usd in (None, "") else float(budget_usd)
        self.script = script
        self.legacy_max_turns = int(legacy_max_turns)

    @staticmethod
    def name() -> str:
        return "catalog-steward"

    def _chat_model(self):
        if self.script:
            from catalog_steward.llm import ScriptedLM

            return ScriptedLM(
                [_resolving_reply(entry) for entry in json.loads(Path(self.script).read_text(encoding="utf-8"))]
            )
        from catalog_steward.llm import LM

        return LM(
            self.model,
            reasoning_effort=self.effort,
            cache=False,
            cache_dir=self.trusted_dir / "lm",
            budget_usd=self.budget_usd,
            tag=f"harbor/{self.condition}",
        )

    async def act(self, task, environment, scratch, audit, context):
        from catalog_steward.harbor.steward_bridge import run_steward

        workspace = await self._download_workspace(environment, scratch)
        bridge = Bridge(environment, asyncio.get_running_loop(), self.stop)
        writer = ControlledWriter(mode=task["mode"], scope=list(task["scope"]), audit=audit, stop=self.stop)
        model = self._chat_model()
        self.harness.update(arm=self.arm, model=self.model if not self.script else "scripted", effort=self.effort)
        outcome = await asyncio.to_thread(
            run_steward,
            workspace=workspace,
            task=task,
            arm=self.arm,
            model=model,
            writer=writer,
            bridge=bridge,
            trusted_dir=self.trusted_dir,
            legacy_max_turns=self.legacy_max_turns,
        )
        usage = model.usage() if hasattr(model, "usage") else {}
        self.harness.update(
            steward=outcome.get("diagnostics", {}), usage=usage, operations=bridge.operations, backend=outcome["backend"]
        )
        if self.harness.get("backend") == "legacy-steward-run":
            self.harness["limits"] = {"max_turns": self.legacy_max_turns, "note": "legacy StewardRun until D lands"}
        context.n_input_tokens = usage.get("input_tokens")
        context.n_output_tokens = usage.get("output_tokens")
        context.cost_usd = usage.get("cost_usd")
        context.metadata = {"condition": self.condition, "arm": self.arm, "status": outcome.get("status")}
        if outcome.get("plan") is None:
            self.harness["failure_status"] = outcome.get("status", "invalid_final")
            self.harness["error"] = outcome.get("error")
        return outcome.get("plan")


class ComparatorAgent(HarnessAgent):
    """Deterministic arm (``arm=ci-rules|gx-only``): the E package's CLI on a host copy of the workspace.

    Read-only: it never uploads anything except the final plan. Zero model calls.
    """

    def __init__(self, logs_dir: Path, model_name: str | None = None, *, arm: str = "ci-rules", **kwargs: Any):
        if arm not in {"ci-rules", "gx-only"}:
            raise ValueError(f"unknown deterministic arm {arm!r}")
        kwargs.setdefault("condition", arm)
        super().__init__(logs_dir=logs_dir, model_name=model_name, **kwargs)
        self.arm = arm
        self.ACTOR = "ci" if arm == "ci-rules" else "gx"

    @staticmethod
    def name() -> str:
        return "catalog-comparator"

    async def act(self, task, environment, scratch, audit, context):
        import sys

        workspace = await self._download_workspace(environment, scratch)
        out = scratch / "comparator"
        command = [sys.executable, "-m", "catalog_steward.comparators", self.arm, "--workspace", str(workspace), "--out", str(out)]
        process = await asyncio.create_subprocess_exec(
            *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env={**os.environ, "TZ": "UTC"}
        )
        output, _ = await process.communicate()
        (self.trusted_dir / "comparator.log").write_bytes(output[-200_000:])
        for name in ("trace.jsonl", "report.json", "checks.json"):
            if (out / name).is_file():
                shutil.copyfile(out / name, self.trusted_dir / f"comparator_{name}")
        self.harness.update(arm=self.arm, model=None, effort=None, usage={"llm_calls": 0}, returncode=process.returncode)
        context.metadata = {"condition": self.condition, "arm": self.arm, "llm_calls": 0}
        if process.returncode not in (0, 1) or not (out / "plan.json").is_file():
            raise RuntimeError(f"{self.arm} runner failed with exit code {process.returncode}")
        return json.loads((out / "plan.json").read_text(encoding="utf-8"))
