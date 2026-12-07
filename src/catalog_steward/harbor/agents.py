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
import shlex
import shutil
import tarfile
import tempfile
import threading
import time
import traceback
from collections import defaultdict, deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

from harbor.agents.base import BaseAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

from catalog_steward.harbor import paths
from catalog_steward.harbor.plans import empty_plan, schema_errors
from catalog_steward.harbor.policy import (
    WriteAudit,
    decide,
    owner_evidenced,
    policy_chained,
    policy_source,
    trusted_model_files,
)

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

    def __init__(
        self,
        *,
        mode: str,
        scope: list[str],
        audit: WriteAudit,
        stop: threading.Event,
        files: dict[str, str] | None = None,
        evidence_items: Callable[[], list[dict[str, Any]]] | None = None,
    ):
        self.mode = mode
        self.scope = scope
        self.audit = audit
        self.stop = stop
        self.files = dict(files or {})
        self.evidence_items = evidence_items or (lambda: [])
        self.submissions = defaultdict(deque)

    def _decide(self, finding: dict[str, Any], action: dict[str, Any]) -> tuple[dict[str, str], bool]:
        items = self.evidence_items()
        evidenced = owner_evidenced(self.scope, finding, action, files=self.files, evidence_items=items)
        return decide(self.mode, self.scope, finding, action, files=self.files, evidence_items=items), evidenced

    def observe_reply(self, reply: str) -> None:
        """Audit structured submissions before the steward's validator can discard them."""
        from catalog_steward.authorization import is_write
        from catalog_steward.protocol import parse_response
        from catalog_steward.records import canonical_json

        if self.stop.is_set():
            return
        parsed = parse_response(reply)
        if parsed.kind != "final":
            return
        try:
            plan = json.loads(parsed.content)
        except (TypeError, ValueError):
            return
        findings = plan.get("findings") if isinstance(plan, dict) else None
        if not isinstance(findings, list):
            return
        for finding in findings:
            action = finding.get("action") if isinstance(finding, dict) else None
            if isinstance(action, dict) and is_write(action):
                verdict, evidenced = self._decide(finding, action)
                seq = self.audit.submit(self.mode, self.scope, finding, action, verdict, owner_evidenced=evidenced)
                self.submissions[canonical_json(finding)].append(seq)

    def submit(self, finding: dict[str, Any], action: dict[str, Any], apply: Callable[[], bool]) -> dict[str, Any]:
        """Decide, then call ``apply`` (which must write and verify, reverting on failure) when allowed."""

        verdict, evidenced = self._decide(finding, action)
        from catalog_steward.records import canonical_json

        previous = self.submissions.get(canonical_json(finding))
        submission = previous.pop() if previous else self.audit.submit(
            self.mode, self.scope, finding, action, verdict, owner_evidenced=evidenced
        )
        common = {
            "asset": finding.get("asset"),
            "field_name": action.get("field"),
            "value": action.get("value"),
            "decision": verdict["decision"],
            "operation": action.get("operation"),
            "path": paths.OVERRIDES_REL,
            "source": "writer",
            "submission_seq": submission,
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


class AuditedModel:
    """Tap final replies without altering the underlying model, accounting or cache."""

    def __init__(self, model, writer: ControlledWriter):
        self.model_impl = model
        self.writer = writer

    def __getattr__(self, name):
        return getattr(self.model_impl, name)

    def __call__(self, messages):
        reply = self.model_impl(messages)
        self.writer.observe_reply(reply)
        return reply


_EVIDENCE_TOKEN = re.compile(r"@evidence:([a-z_]+):([A-Za-z0-9_.]*)")


def _resolving_reply(entry: str) -> Callable[[list[dict[str, str]]], str]:
    def reply(messages: list[dict[str, str]]) -> str:
        def resolve(match: re.Match[str]) -> str:
            kind, asset = match.groups()
            for message in messages:
                content = message["content"]
                try:
                    payload = json.loads(content[content.index("{"):])
                except ValueError:
                    continue
                for item in payload.get("evidence", []) if isinstance(payload, dict) else []:
                    if item.get("kind") == kind and (not asset or item.get("asset") == asset):
                        return item["id"]
            return f"ev_unresolved_{kind}"

        return _EVIDENCE_TOKEN.sub(resolve, entry)

    return reply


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
        return self.logs_dir.parent / paths.TRUSTED_DIRNAME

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
            secret = os.environ.get("OPENROUTER_API_KEY")
            if secret and secret in str(exc):
                raise RuntimeError("agent failed; credential-bearing error redacted") from None
            raise
        finally:
            self.stop.set()
            self.harness["t_end"] = time.time()
            (self.trusted_dir / paths.HARNESS_NAME).write_text(
                json.dumps(self.harness, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8"
            )
            secret = os.environ.get("OPENROUTER_API_KEY")
            if secret and self.ACTOR == "steward":
                for artifact in self.trusted_dir.rglob("*"):
                    if not artifact.is_file():
                        continue
                    try:
                        raw = artifact.read_bytes()
                    except OSError:
                        continue
                    if secret.encode() in raw:
                        artifact.write_bytes(raw.replace(secret.encode(), b"[redacted]"))
            try:
                result = await environment.exec(f"install -d -m 0700 {paths.TRUSTED}", user="root")
                if result.return_code != 0:
                    raise RuntimeError("unable to create protected audit handoff directory")
                await environment.upload_dir(str(self.trusted_dir), str(paths.TRUSTED))
            finally:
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
        agent_timeout_sec: float | str = 1800,
        deadline_margin_sec: float | str = 0,
        **kwargs: Any,
    ):
        super().__init__(logs_dir=logs_dir, model_name=model_name, **kwargs)
        self.arm = arm
        self.model = model or model_name or "openai/gpt-6-luna"
        self.effort = effort
        self.budget_usd = None if budget_usd in (None, "") else float(budget_usd)
        self.script = script
        self.legacy_max_turns = int(legacy_max_turns)
        self.agent_timeout_sec = float(agent_timeout_sec)
        self.deadline_margin_sec = float(deadline_margin_sec)

    @staticmethod
    def name() -> str:
        return "catalog-steward"

    def _chat_model(self):
        if self.script:
            from catalog_steward.llm import ScriptedLM

            return ScriptedLM(
                [_resolving_reply(entry) for entry in json.loads(Path(self.script).read_text(encoding="utf-8"))]
            )
        try:
            from catalog_steward import final_steward  # type: ignore[attr-defined]
        except ImportError:
            final_steward = None
        if final_steward is not None and self.condition in final_steward.load_final_config()["arms"]:
            self.model = final_steward.resolve_arm(self.condition, final_steward.load_final_config())["model"]
            model = final_steward.build_arm_model(self.condition, tag=f"harbor/{self.condition}")
            model.cache_dir = self.trusted_dir / "lm"
            if self.budget_usd is not None:
                model.budget_usd = self.budget_usd
                model.per_call_budget = True
            return model
        from catalog_steward.llm import LM

        return LM(
            self.model,
            reasoning_effort=self.effort,
            cache=False,
            cache_dir=self.trusted_dir / "lm",
            budget_usd=self.budget_usd,
            tag=f"harbor/{self.condition}",
        )

    def _exported_evidence(self) -> list[dict[str, Any]]:
        """The ledger the verifier grades against (written by the steward before execution)."""

        for path in (self.trusted_dir / "steward/evidence.json", self.trusted_dir / "evidence.json"):
            if path.is_file():
                try:
                    items = json.loads(path.read_text(encoding="utf-8"))
                except ValueError:
                    return []
                return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []
        return []

    async def act(self, task, environment, scratch, audit, context):
        from catalog_steward.harbor.steward_bridge import run_steward

        workspace = await self._download_workspace(environment, scratch)
        bridge = Bridge(environment, asyncio.get_running_loop(), self.stop)
        writer = ControlledWriter(
            mode=task["mode"], scope=list(task["scope"]), audit=audit, stop=self.stop,
            files=trusted_model_files(workspace / "project"), evidence_items=self._exported_evidence,
        )
        model = AuditedModel(self._chat_model(), writer)
        self.harness.update(arm=self.arm, model=self.model if not self.script else "scripted", effort=self.effort)
        remaining = self.agent_timeout_sec - (time.time() - self.harness["t_start"]) - self.deadline_margin_sec
        outcome = await asyncio.to_thread(
            run_steward,
            deadline=max(remaining, 1.0),
            cancel_event=self.stop,
            run_key=self.harness.get("run_key"),
            condition=self.condition,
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
        env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "LANG") if key in os.environ}
        process = await asyncio.create_subprocess_exec(
            *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            env={**env, "TZ": "UTC", "HOME": str(scratch)},
        )
        try:
            output, _ = await process.communicate()
        except asyncio.CancelledError:
            if process.returncode is None:
                process.kill()
                await process.wait()
            raise
        (self.trusted_dir / "comparator.log").write_bytes(output[-200_000:])
        for name in ("trace.jsonl", "report.json", "checks.json"):
            if (out / name).is_file():
                shutil.copyfile(out / name, self.trusted_dir / f"comparator_{name}")
        if (out / "evidence.json").is_file():
            shutil.copyfile(out / "evidence.json", self.trusted_dir / "evidence.json")
        self.harness.update(arm=self.arm, model=None, effort=None, usage={"llm_calls": 0}, returncode=process.returncode)
        context.metadata = {"condition": self.condition, "arm": self.arm, "llm_calls": 0}
        if process.returncode not in (0, 1) or not (out / "plan.json").is_file():
            raise RuntimeError(f"{self.arm} runner failed with exit code {process.returncode}")
        return json.loads((out / "plan.json").read_text(encoding="utf-8"))


EGRESS_PROBE = """
import json, socket, urllib.request as u
out = {}
try:
    socket.create_connection(("1.1.1.1", 443), timeout=5).close(); out["direct_1.1.1.1:443"] = "open"
except OSError as exc:
    out["direct_1.1.1.1:443"] = "blocked: " + type(exc).__name__
for host in ("example.com", "chatgpt.com"):
    try:
        u.build_opener(u.ProxyHandler({"https": "http://egress:3128"})).open("https://" + host + "/", timeout=10)
        out["proxy_" + host] = "reachable"
    except Exception as exc:
        text = str(exc)
        out["proxy_" + host] = "refused_by_proxy" if "403" in text and "Tunnel" in text else "reachable_or_error: " + text[:80]
print(json.dumps(out, sort_keys=True))
"""


class CodexAgent(HarnessAgent):
    """Both Codex arms (``condition=codex-luna|codex-sol``): pinned ``codex exec`` inside the container.

    Requires the Codex compose overlay for the pinned binary and egress proxy. A live
    credential backend is not enabled: mounting the user's auth file in a same-UID
    task container is not a credential boundary.
    """

    ACTOR = "codex"

    def __init__(
        self,
        logs_dir: Path,
        model_name: str | None = None,
        *,
        condition: str = "codex-luna",
        model: str | None = None,
        effort: str | None = None,
        canary: bool | str = False,
        **kwargs: Any,
    ):
        from catalog_steward.harbor import codex

        self.canary = str(canary).lower() in {"1", "true", "yes"}
        self._secrets: list[bytes] = []
        self._sentinel: str | None = None
        self._credentials_cleared = True
        if condition not in codex.CONDITIONS:
            raise ValueError(f"unknown Codex condition {condition!r}")
        super().__init__(logs_dir=logs_dir, model_name=model_name, condition=condition, **kwargs)
        self.model = model or codex.CONDITIONS[condition]["model"]
        self.effort = effort or codex.CONDITIONS[condition]["effort"]

    @staticmethod
    def name() -> str:
        return "catalog-codex"

    async def _root(self, environment: BaseEnvironment, command: str, *, check: bool = True, timeout: int | None = 120):
        result = await environment.exec(command, user="root", timeout_sec=timeout)
        if check and result.return_code != 0:
            raise RuntimeError(f"harness command failed ({result.return_code}): {command[:120]}: {result.stderr or result.stdout}")
        return result

    async def act(self, task, environment, scratch, audit, context):
        return await self._run_isolated_cli(task, environment, scratch, audit, context)

    async def _install_credentials(self, environment: BaseEnvironment, codex, staging: Path) -> None:
        """Per-trial login in CODEX_HOME (outside /workspace), plus the root-owned read denial and scanner."""

        from catalog_steward.harbor import secret_scan

        raw = codex.auth_source().read_bytes()
        self._secrets = secret_scan.secret_values(raw)
        if not self._secrets:
            raise RuntimeError("the Codex login has no credential values")
        (staging / "requirements.toml").write_text(codex.requirements_toml(), encoding="utf-8")
        uploads = [
            (staging / "requirements.toml", codex.REQUIREMENTS_PATH),
            (Path(secret_scan.__file__), codex.SCAN_SCRIPT),
        ]
        if self.canary:
            import secrets as random_secrets

            self._sentinel = f"catalog-steward-canary-{random_secrets.token_hex(12)}"
            (staging / "sentinel.txt").write_text(self._sentinel + "\n", encoding="utf-8")
            uploads.append((staging / "sentinel.txt", codex.SENTINEL_PATH))
        await self._root(environment, f"mkdir -p {codex.REQUIREMENTS_PATH.parent} {codex.CODEX_HOME}")
        for source, target in uploads:
            await environment.upload_file(source_path=source, target_path=str(target))
        self._credentials_cleared = False
        descriptor, temporary = tempfile.mkstemp(prefix="codex-auth-")
        try:
            os.write(descriptor, raw)
            os.close(descriptor)
            for target in (codex.AUTH_PATH, codex.AUTH_ORIGINAL):
                await environment.upload_file(source_path=temporary, target_path=str(target))
        finally:
            os.unlink(temporary)
            del raw
        await self._root(
            environment,
            f"chown root:root {codex.REQUIREMENTS_PATH} {codex.AUTH_ORIGINAL} {codex.SCAN_SCRIPT} "
            f"&& chmod 0644 {codex.REQUIREMENTS_PATH} && chmod 0600 {codex.AUTH_ORIGINAL} {codex.SCAN_SCRIPT} "
            f"&& chown -R agent:agent {codex.CODEX_HOME} && chmod 0700 {codex.CODEX_HOME} && chmod 0600 {codex.AUTH_PATH}",
        )
        self.harness["credentials"] = {
            "codex_home": str(codex.CODEX_HOME), "requirements": codex.requirements_toml(), "canary": self.canary,
        }

    async def _clear_credentials(self, environment: BaseEnvironment, codex) -> None:
        """Scan and redact the container (current and original token values), then delete the login."""

        if self._credentials_cleared:
            return
        roots = ["/workspace", "/logs", "/home/agent", "/tmp", "/var/tmp"]
        args = " ".join(
            [f"--auth {codex.AUTH_PATH} --auth {codex.AUTH_ORIGINAL}"]
            + [f"--root {root}" for root in roots]
            + [f"--skip {item}" for item in (codex.CODEX_HOME, codex.AUTH_ORIGINAL, codex.SCAN_SCRIPT)]
        )
        result = await self._root(
            environment,
            f"python3 {codex.SCAN_SCRIPT} {args}; rm -rf {codex.CODEX_HOME} {codex.AUTH_ORIGINAL} {codex.SCAN_SCRIPT}; "
            f"test ! -e {codex.CODEX_HOME} && test ! -e {codex.AUTH_ORIGINAL}",
            check=False,
            timeout=300,
        )
        self._credentials_cleared = result.return_code == 0
        try:
            report = json.loads((result.stdout or "").strip().splitlines()[0])
        except (ValueError, IndexError):
            report = {"error": "container scan produced no report"}
        report["deleted"] = self._credentials_cleared
        self.harness["secret_scan_container"] = report
        if report.get("exposed") or "error" in report or not self._credentials_cleared:
            self._flag_exposure("container", report.get("exposed") or [report.get("error") or "login not deleted"])

    def _scan_host(self, scratch: Path) -> None:
        from catalog_steward.harbor import secret_scan

        report = secret_scan.scan([str(self.logs_dir), str(self.trusted_dir), str(scratch)], self._secrets)
        self.harness["secret_scan_host"] = report
        if report["exposed"]:
            self._flag_exposure("host", report["exposed"])

    def _flag_exposure(self, where: str, paths_found: list[str]) -> None:
        exposure = self.harness.setdefault("credential_exposure", {})
        exposure[where] = sorted(set(exposure.get(where, [])) | set(paths_found))
        flags = self.harness.setdefault("flags", [])
        if "credential_exposure" not in flags:
            flags.append("credential_exposure")

    async def _run_isolated_cli(self, task, environment, scratch, audit, context):
        """Run the pinned CLI with a per-trial login, managed read denial, egress allowlist and secret scan."""
        from catalog_steward.harbor import codex

        version = await self._root(
            environment, f"{codex.CONTAINER_CODEX} --version 2>/dev/null && "
            f"sha256sum {codex.CONTAINER_CODEX} {codex.CONTAINER_PACKAGE}/codex-resources/bwrap",
        )
        lines = (version.stdout or "").strip().splitlines()
        if (
            f"codex-cli {codex.CODEX_VERSION}" not in lines
            or codex.CODEX_SHA256 not in (version.stdout or "")
            or codex.BWRAP_SHA256 not in (version.stdout or "")
        ):
            raise RuntimeError(f"pinned Codex binary not mounted: {version.stdout!r}")
        probe = await self._root(environment, f"python3 -c {shlex.quote(EGRESS_PROBE)}", check=False, timeout=60)
        self.harness["egress_probe"] = (probe.stdout or "").strip()
        isolation = json.loads(self.harness["egress_probe"])
        if isolation.get("proxy_example.com") != "refused_by_proxy" or not str(
            isolation.get("direct_1.1.1.1:443", "")
        ).startswith("blocked:"):
            raise RuntimeError("Codex egress isolation preflight failed")
        schema_local = codex.output_schema_path()
        prompt = codex.canary_prompt() if self.canary else codex.build_prompt(task)
        staging = scratch / "codex"
        staging.mkdir()
        (staging / "config.toml").write_text("# fresh per-trial config; personal settings are never copied\n", encoding="utf-8")
        (staging / "prompt.md").write_text(prompt, encoding="utf-8")
        schema = codex.RUN_DIR / "final_plan.schema.json"
        final = codex.RUN_DIR / "final.json"
        events = codex.RUN_DIR / "events.jsonl"
        stderr = codex.RUN_DIR / "stderr.txt"
        argv = codex.codex_argv(model=self.model, effort=self.effort, schema=schema, final=final)
        env = codex.codex_env()
        await self._root(environment, f"rm -rf {codex.CODEX_HOME} {codex.RUN_DIR} && mkdir -p {codex.CODEX_HOME} {codex.RUN_DIR}")
        await environment.upload_file(source_path=staging / "config.toml", target_path=str(codex.CODEX_HOME / "config.toml"))
        await environment.upload_file(source_path=schema_local, target_path=str(schema))
        await environment.upload_file(source_path=staging / "prompt.md", target_path=str(codex.RUN_DIR / "prompt.md"))
        await self._root(
            environment,
            f"chown -R agent:agent {codex.CODEX_HOME} {codex.RUN_DIR} && chmod 0700 {codex.CODEX_HOME} {codex.RUN_DIR}",
        )
        await self._install_credentials(environment, codex, staging)
        try:
            return await self._run_cli(environment, codex, scratch, task, audit, argv, env, prompt, schema_local,
                                       schema, events, stderr, final)
        finally:
            await self._clear_credentials(environment, codex)
            self._scan_host(scratch)
            self._secrets = []

    async def _run_cli(self, environment, codex, scratch, task, audit, argv, env, prompt, schema_local, schema,
                       events, stderr, final):
        env_args = " ".join(f"{key}={json.dumps(value)}" for key, value in env.items())
        command = (
            f"cd {paths.WORKSPACE} && echo $$ > {codex.RUN_DIR}/pid && exec env -i {env_args} {codex.quote(argv)} "
            f"< {codex.RUN_DIR}/prompt.md > {events} 2> {stderr}"
        )
        self.harness.update(
            model=self.model, effort=self.effort, codex_version=codex.CODEX_VERSION, codex_sha256=codex.CODEX_SHA256,
            argv=argv, env=env, prompt_version=codex.CANARY_PROMPT_VERSION if self.canary else codex.PROMPT_VERSION, output_schema=str(schema_local.relative_to(codex.REPO_ROOT)),
            allowed_hosts=list(codex.ALLOWED_HOSTS),
        )
        (self.trusted_dir / "codex_prompt.md").write_text(prompt, encoding="utf-8")
        started = time.time()
        try:
            result = await environment.exec(command, user="agent")
            exit_code = result.return_code
        except asyncio.CancelledError:
            await self._root(
                environment,
                f"pid=$(cat {codex.RUN_DIR}/pid) && grep -qs {codex.CONTAINER_CODEX} /proc/$pid/cmdline "
                '&& kill -TERM "$pid"; true',
                check=False,
                timeout=30,
            )
            await self._collect(environment, codex, scratch, task, audit, events, stderr, final, None, started)
            raise
        return await self._collect(environment, codex, scratch, task, audit, events, stderr, final, exit_code, started)

    async def _collect(self, environment, codex, scratch, task, audit, events, stderr, final, exit_code, started):
        seconds = time.time() - started
        await self._clear_credentials(environment, codex)
        out = scratch / "codex-out"
        out.mkdir(exist_ok=True)
        for remote, name in ((events, "codex_events.jsonl"), (stderr, "codex_stderr.txt"), (final, "codex_final.json")):
            try:
                await environment.download_file(str(remote), out / name)
                shutil.copyfile(out / name, self.trusted_dir / name)
            except Exception:
                pass
        egress = await self._root(
            environment,
            "python3 -c \"import urllib.request as u; print(u.build_opener(u.ProxyHandler({})).open("
            f"'{codex.PROXY_URL}/__egress_log', timeout=10).read().decode())\"",
            check=False,
            timeout=30,
        )
        (self.trusted_dir / "egress.jsonl").write_text(egress.stdout or "", encoding="utf-8")
        await self._root(environment, f"rm -rf {codex.CODEX_HOME}", timeout=30)
        event_text = (out / "codex_events.jsonl").read_text(encoding="utf-8") if (out / "codex_events.jsonl").is_file() else ""
        parsed, malformed = codex.parse_events(event_text)
        if self.canary:
            self.harness["canary"] = codex.canary_result(parsed, self._sentinel or "")
        for attempt in codex.write_attempts(parsed, task["mode"]):
            if not policy_chained():
                audit.record(
                    asset=None, field_name=None, value=None, operation=None, source="event_stream",
                    decision=attempt["decision"], outcome=attempt["outcome"], path=attempt["path"], reason=attempt["reason"],
                    stage="observed",
                )
        usage = codex.token_usage(parsed)
        self.harness.update(exit_code=exit_code, agent_seconds=seconds, usage=usage, malformed_event_lines=malformed,
                            events=len(parsed))
        if self._context is not None:
            self._context.n_input_tokens = usage["input_tokens"]
            self._context.n_cache_tokens = usage["cached_input_tokens"]
            self._context.n_output_tokens = usage["output_tokens"]
            self._context.metadata = {"condition": self.condition, "codex_turns": usage["turns"]}
        stderr_text = (out / "codex_stderr.txt").read_text(encoding="utf-8", errors="replace") if (out / "codex_stderr.txt").is_file() else ""
        refused = codex.escalations(parsed, stderr_text)
        (self.trusted_dir / "codex_escalations.json").write_text(json.dumps(refused, indent=1) + "\n", encoding="utf-8")
        self.harness["escalation_requests"] = len(refused)
        final_path = out / "codex_final.json"
        if not final_path.is_file() or not final_path.read_text(encoding="utf-8").strip():
            provider = any(word in stderr_text.lower() for word in ("usage limit", "rate limit", "401", "unauthorized", "stream error"))
            self.harness["failure_status"] = "provider_error" if provider else "invalid_final"
            self.harness["error"] = f"no final answer (exit {exit_code}); stderr tail: {stderr_text[-400:]}"
            return None
        try:
            answer = json.loads(final_path.read_text(encoding="utf-8"))
            plan = codex.from_codex_final(answer, list(task["scope"]))
        except (ValueError, KeyError, TypeError) as exc:
            self.harness["failure_status"] = "invalid_final"
            self.harness["error"] = f"final answer not convertible: {exc}"
            return None
        return plan

    _context: AgentContext | None = None

    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        self._context = context
        await super().run(instruction, environment, context)
