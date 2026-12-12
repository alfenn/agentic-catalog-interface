"""Run launcher for the final matrix: seeded blocked order, per-slot attempts, infra-only retries, accounting.

``python -m catalog_steward.harbor.launch run --dataset .artifacts/harbor/helixops_saas --condition
steward-selective-luna --replicates 1 --concurrency 4 --out .runs/final/<name>`` plans one slot per
(task, replicate), shuffles tasks within each replicate block with the recorded seed, and runs each
slot attempt as its own fresh Harbor trial (one ``harbor run -p <task>`` job, cache off, environment
deleted afterwards). Only ``infra_error`` attempts are retried, at most twice, each attempt keeping
its own run record. ``accounting.csv`` reports planned/completed/failed/missing per project and arm.

``preflight`` runs the same path on dev tasks and reports tokens, cost, wall time and disk per trial.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import defaultdict, deque
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

from catalog_steward.config import REPO_ROOT
from catalog_steward import fingerprints, records
from catalog_steward.harbor.replay import build_run_record, public_task_path, replay_trial

AGENTS = "catalog_steward.harbor.agents"
CODEX_CONDITIONS = frozenset({"codex-luna", "codex-sol"})
SEED = 20261203
MAX_RETRIES = 2
GIB = 1024**3
DEFAULT_MIN_FREE_GIB = 12


def condition_args(condition: str, overlay: Path | None) -> list[str]:
    """Harbor agent arguments for one INTERFACES.md section 7 condition."""

    steward = {
        "steward-eager-luna": ("eager", "openai/gpt-6-luna", "low"),
        "steward-toolsonly-luna": ("toolsonly", "openai/gpt-6-luna", "low"),
        "steward-selective-luna": ("selective", "openai/gpt-6-luna", "low"),
        "steward-selective-sol": ("selective", "openai/gpt-6.1-sol", "medium"),
        "steward-eager-sol": ("eager", "openai/gpt-6.1-sol", "medium"),
        "steward-toolsonly-sol": ("toolsonly", "openai/gpt-6.1-sol", "medium"),
    }
    if condition in steward:
        arm, model, effort = steward[condition]
        return ["--agent", f"{AGENTS}:StewardAgent", "--ak", f"arm={arm}", "--ak", f"model={model}",
                "--ak", f"effort={effort}", "--ak", f"condition={condition}"]
    if condition in {"codex-luna", "codex-sol"}:
        if overlay is None:
            raise ValueError("Codex conditions need the Codex compose overlay")
        return ["--agent", f"{AGENTS}:CodexAgent", "--ak", f"condition={condition}",
                "--extra-docker-compose", str(overlay)]
    if condition in {"ci-rules", "gx-only"}:
        return ["--agent", f"{AGENTS}:ComparatorAgent", "--ak", f"arm={condition}"]
    if condition == "empty-plan":
        return ["--agent", f"{AGENTS}:EmptyPlanAgent"]
    if condition in {"oracle", "nop"}:
        return ["--agent", condition]
    raise ValueError(f"unknown condition {condition!r}")


@dataclass(frozen=True)
class Slot:
    project: str
    task_id: str
    task_dir: str
    condition: str
    replicate: int
    order: int
    mode: str = ""

    @property
    def name(self) -> str:
        return f"{self.task_id}__{self.condition}__r{self.replicate}"


class AttemptBudget(Protocol):
    """Optional shared, concurrency-safe reservation service for all launcher instances."""

    def reserve(self, attempt_id: str, condition: str, amount_usd: float) -> bool:
        """Return False if this attempt must not start."""

    def settle(self, attempt_id: str, actual_usd: float | None) -> None:
        """Settle the reservation; None means spend is unknown, not zero."""


def discover_tasks(dataset: Path) -> list[Path]:
    return sorted(path for path in dataset.iterdir() if (path / "task.toml").is_file())


def load_task_list(path: Path) -> set[tuple[str, str]]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {(project, task_id) for project, ids in data["tasks"].items() for task_id in ids}


def plan_slots(dataset: Path | Sequence[Path], condition: str, replicates: int, seed: int = SEED,
               only: set[tuple[str, str]] | None = None) -> list[Slot]:
    """Shuffle within project × mode, then interleave one task per stratum each cycle."""

    roots = [dataset] if isinstance(dataset, Path) else dataset
    groups: dict[tuple[str, str], list[tuple[Path, str]]] = defaultdict(list)
    seen = set()
    for root in sorted(roots):
        for task_dir in discover_tasks(root):
            public = json.loads(public_task_path(task_dir).read_text(encoding="utf-8"))
            project, mode, task_id = public["project"], public["mode"], public["task_id"]
            if only is not None and (project, task_id) not in only:
                continue
            if (project, task_id) in seen:
                raise ValueError(f"duplicate selected task {project}/{task_id}")
            seen.add((project, task_id))
            groups[(project, mode)].append((task_dir, task_id))
    if only is not None and seen != only:
        raise ValueError(f"task list names {len(only - seen)} task(s) missing from the datasets")
    slots = []
    for replicate in range(1, replicates + 1):
        rng = random.Random(f"{seed}:{condition}:{replicate}")
        strata = []
        for (project, mode), entries in sorted(groups.items()):
            block = sorted(entries, key=lambda entry: entry[1])
            rng.shuffle(block)
            strata.append((project, mode, deque(block)))
        while strata:
            rng.shuffle(strata)
            for project, mode, block in strata:
                task_dir, task_id = block.popleft()
                slots.append(Slot(project, task_id, str(task_dir), condition, replicate, len(slots), mode))
            strata = [stratum for stratum in strata if stratum[2]]
    return slots


def selected_tasks(task_list: Path | None, exclude: Path | None) -> set[tuple[str, str]] | None:
    only = load_task_list(task_list) if task_list else None
    if exclude:
        if only is None:
            raise ValueError("--exclude-task-list needs --task-list")
        only = only - load_task_list(exclude)
    return only


def parse_shard(spec: str) -> tuple[int, int]:
    try:
        index, count = (int(part) for part in spec.split("/"))
    except ValueError:
        raise ValueError(f"--shard must look like i/N, got {spec!r}") from None
    if count < 1 or not 0 <= index < count:
        raise ValueError(f"--shard {spec!r} needs 0 <= i < N")
    return index, count


def shard_slots(slots: list[Slot], shard: str, offset: int = 0) -> list[Slot]:
    """Slot k belongs to shard (k + offset) % N; the offset lets a caller deal several arms round-robin as one list."""

    index, count = parse_shard(shard)
    return [slot for position, slot in enumerate(slots) if (position + offset) % count == index]


def _key_meta(task_dir: Path) -> tuple[str, str]:
    from catalog_steward import records

    key = json.loads((task_dir / "tests/key.json").read_text(encoding="utf-8"))
    return str(key.get("task_revision", "1")), records.input_hash(task_dir / "environment")


def remove_trial_docker(trial_names: list[str], docker: str = "docker") -> dict[str, int]:
    """Remove any per-trial containers and env/verifier images Harbor left behind (shared images stay)."""

    prefixes = tuple(name.lower() + "__" for name in trial_names)
    removed = {"containers": 0, "images": 0}
    if not prefixes:
        return removed

    def run(*args: str) -> subprocess.CompletedProcess[str]:
        try:
            return subprocess.run([docker, *args], capture_output=True, text=True, check=False, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            return subprocess.CompletedProcess(args, 1, "")

    def listing(*args: str) -> list[str]:
        result = run(*args)
        return result.stdout.split() if result.returncode == 0 else []

    containers = [name for name in listing("ps", "-a", "--format", "{{.Names}}") if name.lower().startswith(prefixes)]
    images = [ref for ref in listing("images", "--format", "{{.Repository}}:{{.Tag}}") if ref.lower().startswith(prefixes)]
    if containers and run("rm", "-f", *containers).returncode == 0:
        removed["containers"] = len(containers)
    if images and run("image", "rm", "-f", *images).returncode == 0:
        removed["images"] = len(images)
    return removed


class Launcher:
    def __init__(self, out: Path, *, overlay: Path | None, harbor: str, extra_args: list[str],
                 budget: AttemptBudget | None = None, reservation_usd: float | None = None,
                 matrix_cap_usd: float | None = None, min_free_bytes: int = DEFAULT_MIN_FREE_GIB * GIB,
                 disk_paths: Sequence[Path] = (), codex_relay: bool = False, relay_bind: str = "127.0.0.1",
                 turn_reservation_usd: float | None = None, max_turns: int | None = None,
                 reuse_from: Sequence[Path] = ()):
        self.out = out
        self.overlay = overlay
        self.harbor = harbor
        self.extra_args = extra_args
        self.budget = budget
        self.reservation_usd = reservation_usd
        self.matrix_cap_usd = matrix_cap_usd
        self.codex_relay = codex_relay
        self.relay_bind = relay_bind
        self.turn_reservation_usd = turn_reservation_usd
        self.max_turns = max_turns
        self.reuse = fingerprints.ReuseIndex(reuse_from) if reuse_from else None
        self.min_free_bytes = min_free_bytes
        self.disk_paths = tuple(dict.fromkeys(
            path.resolve() for path in (out, Path.home(), Path(tempfile.gettempdir()), *disk_paths)
        ))
        self.disk_lock = threading.Lock()
        self.disk_stop: dict[str, Any] | None = None
        self.lock = threading.Lock()
        (out / "jobs").mkdir(parents=True, exist_ok=True)
        (out / "records").mkdir(exist_ok=True)

    def log(self, row: dict[str, Any]) -> None:
        with self.lock, (self.out / "attempts.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"ts": time.time(), **row}, sort_keys=True) + "\n")

    def check_disk(self) -> dict[str, Any] | None:
        """Latch the first low/unknown disk reading so queued slots cannot restart during cleanup."""

        with self.disk_lock:
            if self.disk_stop is None:
                for path in self.disk_paths:
                    try:
                        free = shutil.disk_usage(path).free
                    except OSError as exc:
                        reading = {"path": str(path), "error": str(exc)}
                    else:
                        if free >= self.min_free_bytes:
                            continue
                        reading = {"path": str(path), "free_bytes": free}
                    self.disk_stop = {**reading, "min_free_bytes": self.min_free_bytes,
                                      "reason": "check storage and start a fresh launch for missing slots"}
                    self.log({"event": "disk_stop", **self.disk_stop})
                    break
            return self.disk_stop

    def run_attempt(self, slot: Slot, attempt: int, retry_of: str | None, ledger: Any = None) -> dict[str, Any]:
        if slot.condition not in CODEX_CONDITIONS:
            return self._run_harbor(slot, attempt, retry_of)
        from catalog_steward.harbor import codex, codex_openrouter
        from catalog_steward.matrix_budget import MAX_TURNS

        if not self.codex_relay or ledger is None:
            raise ValueError(codex.RELAY_REQUIRED_REASON)
        overlay = self.out / "jobs" / f"{slot.name}__a{attempt}.compose.yaml"
        payload_log = self.out / "jobs" / f"{slot.name}__a{attempt}.model_inputs.jsonl"
        with codex_openrouter.attempt_relay(slot.condition, ledger, max_requests=self.max_turns or MAX_TURNS,
                                            host=self.relay_bind, payload_log=payload_log) as (port, token):
            codex.compose_overlay(overlay, relay_port=port)
            env = {name: value for name, value in os.environ.items() if name != codex_openrouter.KEY_ENV}
            env[codex.RELAY_TOKEN_ENV] = token
            row = self._run_harbor(slot, attempt, retry_of, overlay=overlay, env=env)
        relay = ledger.summary()
        row["usage"] = {**(row.get("usage") or {}), "cost_usd": relay["cost_usd"]}
        row["relay"] = relay
        if payload_log.exists():
            row["relay"]["model_inputs"] = payload_log.name
        return row

    def _run_harbor(self, slot: Slot, attempt: int, retry_of: str | None, *, overlay: Path | None = None,
                    env: dict[str, str] | None = None) -> dict[str, Any]:
        task_dir = Path(slot.task_dir)
        revision, input_hash = _key_meta(task_dir)
        job = f"{slot.name}__a{attempt}"
        job_dir = self.out / "jobs" / job
        if job_dir.exists():
            raise FileExistsError(f"{job_dir} already exists; use a new --out to preserve existing attempts")
        command = [
            self.harbor, "run", "-p", str(task_dir), "-o", str(self.out / "jobs"), "--job-name", job,
            "-n", "1", "-k", "1", "--max-retries", "0", "-y", "-q", "--delete",
            *condition_args(slot.condition, overlay or self.overlay),
            *self.extra_args,
        ]
        if not command[command.index("--agent") + 1] in {"oracle", "nop"}:
            command += ["--ak", f"replicate={slot.replicate}", "--ak", f"attempt={attempt}",
                        "--ak", f"task_revision={revision}", "--ak", f"input_hash={input_hash}",
                        "--verifier-env", "CATALOG_STEWARD_EXPECT_HARNESS=1"]
        started = time.time()
        self.log({"event": "start", "slot": slot.name, "attempt": attempt, "argv": command})
        env = dict(os.environ if env is None else env)
        if slot.condition.startswith("steward-") and self.matrix_cap_usd is not None:
            env["CATALOG_STEWARD_BUDGET_USD"] = str(self.matrix_cap_usd)
        process = subprocess.run(command, capture_output=True, text=True, cwd=self.out, env=env, check=False)
        (self.out / "jobs" / f"{job}.log").write_text(process.stdout[-50_000:] + process.stderr[-50_000:], encoding="utf-8")
        trials = [path for path in job_dir.glob("*__*") if path.is_dir()] if job_dir.is_dir() else []
        removed = remove_trial_docker([path.name for path in trials])
        record: dict[str, Any]
        if len(trials) != 1:
            run_key = records.run_key(
                project=slot.project, task_id=slot.task_id, task_revision=revision,
                input_hash=input_hash, condition=slot.condition, replicate=slot.replicate, attempt=attempt,
            )
            record = records.RunRecord(
                run_key=run_key, status="infra_error", accepted=False, retry_of=retry_of,
                error=f"harbor produced {len(trials)} trials (exit {process.returncode})",
                versions={"git_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True).strip(),
                          **fingerprints.compute(task_dir, slot.condition)},
            ).to_dict()
            replay = None
        else:
            trial = trials[0]
            record = build_run_record(trial, condition=slot.condition, replicate=slot.replicate, attempt=attempt,
                                      retry_of=retry_of, extra_versions=fingerprints.compute(task_dir, slot.condition))
            try:
                replay = replay_trial(trial)
                replay.pop("grade", None)
            except Exception as exc:
                replay = {"match": False, "error": f"{type(exc).__name__}: {exc}"}
            if record["status"] != "infra_error" and replay and not replay.get("match"):
                record["diagnostics"]["replay_mismatch"] = replay
            (trial / "run_record.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        if record.get("run_id"):
            (self.out / "records" / f"{record['run_id']}.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        disk = sum(path.stat().st_size for path in job_dir.rglob("*") if path.is_file()) if job_dir.is_dir() else 0
        row = {"event": "end", "slot": slot.name, "attempt": attempt, "status": record["status"], "reward": record.get("reward"),
               "run_id": record.get("run_id"), "retry_of": retry_of, "wall_sec": round(time.time() - started, 1),
               "disk_bytes": disk, "docker_removed": removed, "harbor_exit": process.returncode, "replay_match": (replay or {}).get("match"),
               "usage": record.get("usage"), "error": record.get("error")}
        self.log(row)
        return row

    def reusable(self, slot: Slot) -> dict[str, Any] | None:
        """An earlier accepted record for the slot, only if its fingerprints match the current tree.

        A stale result (changed task or agent) is run again; one that only the verifier outdates must be
        regraded offline first, so the launcher refuses rather than skipping or rerunning it.
        """
        if self.reuse is None:
            return None
        task_dir = Path(slot.task_dir)
        current = {"task_fp": fingerprints.task_fp(task_dir), "grade_fp": fingerprints.grade_fp(task_dir),
                   "agent_fp": fingerprints.agent_fp(slot.condition)}
        action, reasons, record = self.reuse.lookup(slot, current)
        if action == "none":
            return None
        self.log({"event": f"fingerprint_{action}", "slot": slot.name, "reasons": reasons})
        if action == "regrade":
            raise fingerprints.StaleResultError(
                f"{slot.name}: stored result was graded under a different verifier; regrade it offline "
                "from its artifacts before skipping or rerunning it")
        return record

    def run_slot(self, slot: Slot) -> list[dict[str, Any]]:
        previous = self.reusable(slot)
        if previous is not None:
            return [{"status": previous["status"], "reward": previous["reward"], "run_id": previous["run_id"],
                     "attempt_started": False, "reused": True, "usage": previous.get("usage")}]
        rows, retry_of = [], None
        for attempt in range(1, MAX_RETRIES + 2):
            if self.check_disk() is not None:
                self.log({"event": "missing_disk", "slot": slot.name, "attempt": attempt})
                rows.append({"status": "missing_disk", "attempt_started": False})
                break
            budget = self.budget if slot.condition in records.PAID_CONDITIONS else None
            attempt_id = None
            if slot.condition in CODEX_CONDITIONS:
                from catalog_steward.harbor import codex
                from catalog_steward.harbor.codex_openrouter import TurnLedger

                revision, digest = _key_meta(Path(slot.task_dir))
                attempt_id = records.run_id(records.run_key(
                    project=slot.project, task_id=slot.task_id, task_revision=revision, input_hash=digest,
                    condition=slot.condition, replicate=slot.replicate, attempt=attempt,
                ))
                ledger = TurnLedger(budget, attempt_id, slot.condition, self.turn_reservation_usd)
                if not ledger.open():
                    self.log({"event": "missing_budget", "slot": slot.name, "attempt": attempt, "run_id": attempt_id})
                    rows.append({"status": "missing_budget", "attempt_started": False})
                    break
                try:
                    row = self.run_attempt(slot, attempt, retry_of, ledger)
                finally:
                    ledger.close()
                if row["status"] == "infra_error" and codex.TRANSPORT_MARKER in str(row.get("error") or ""):
                    settled = ledger.reconcile_unknown_at_reserve()
                    if settled:
                        self.log({"event": "unknown_turns_settled_at_reserve", "slot": slot.name, "attempt": attempt,
                                  "turns": settled})
                rows.append(row)
                if row["status"] != "infra_error":
                    break
                retry_of = row["run_id"]
                continue
            if budget is not None:
                if self.reservation_usd is None:
                    raise ValueError("the paid condition requires its measured reservation amount")
                revision, digest = _key_meta(Path(slot.task_dir))
                attempt_id = records.run_id(records.run_key(
                    project=slot.project, task_id=slot.task_id, task_revision=revision, input_hash=digest,
                    condition=slot.condition, replicate=slot.replicate, attempt=attempt,
                ))
                if not budget.reserve(attempt_id, slot.condition, self.reservation_usd):
                    self.log({"event": "missing_budget", "slot": slot.name, "attempt": attempt, "run_id": attempt_id})
                    rows.append({"status": "missing_budget", "attempt_started": False})
                    break
            row = None
            try:
                row = self.run_attempt(slot, attempt, retry_of)
            finally:
                if budget is not None and attempt_id is not None:
                    budget.settle(attempt_id, ((row or {}).get("usage") or {}).get("cost_usd"))
            rows.append(row)
            if row["status"] != "infra_error":
                break
            retry_of = row["run_id"]
        return rows


def accounting(slots: list[Slot], results: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    table: dict[tuple[str, str], dict[str, Any]] = {}
    for slot in slots:
        cell = table.setdefault((slot.project, slot.condition), {
            "project": slot.project, "condition": slot.condition, "planned": 0, "completed": 0, "failed": 0,
            "infra_exhausted": 0, "missing": 0, "reward_1": 0, "attempts": 0, "retries": 0, "statuses": {}})
        cell["planned"] += 1
        rows = results.get(slot.name, [])
        attempts = sum(row.get("attempt_started", True) for row in rows)
        cell["attempts"] += attempts
        cell["retries"] += max(attempts - 1, 0)
        if not rows:
            cell["missing"] += 1
            continue
        final = rows[-1]
        cell["statuses"][final["status"]] = cell["statuses"].get(final["status"], 0) + 1
        if final["status"] in {"missing_budget", "missing_disk"}:
            cell["missing"] += 1
        elif final["status"] == "infra_error":
            cell["infra_exhausted"] += 1
        elif final["status"] == "completed":
            cell["completed"] += 1
        else:
            cell["failed"] += 1
        cell["reward_1"] += int(final.get("reward") == 1)
    rows = list(table.values())
    for row in rows:
        row["statuses"] = json.dumps(row["statuses"], sort_keys=True)
    return rows


def write_accounting(out: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    with (out / "accounting.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def execute(args: argparse.Namespace, *, budget: AttemptBudget | None = None) -> dict[str, Any]:
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    if (out / "plan.json").exists():
        raise FileExistsError(f"{out} already has a run plan; choose a fresh --out")
    overlay = None
    codex_relay = bool(getattr(args, "codex_relay", False))
    if args.condition in CODEX_CONDITIONS:
        from catalog_steward.harbor import codex
        from catalog_steward.harbor.codex_openrouter import KEY_ENV

        if not codex_relay:
            raise ValueError(codex.LIVE_DISABLED_REASON + "; " + codex.RELAY_REQUIRED_REASON)
        if not os.environ.get(KEY_ENV):
            raise ValueError(f"the Codex relay reads {KEY_ENV} from the launcher's own environment")
    slots = plan_slots([Path(root).resolve() for root in args.dataset], args.condition, args.replicates, args.seed,
                       selected_tasks(args.task_list, getattr(args, "exclude_task_list", None)))
    if args.limit:
        slots = slots[: args.limit]
    shard = getattr(args, "shard", None)
    if shard:
        slots = shard_slots(slots, shard, getattr(args, "shard_offset", 0))
    if not slots:
        raise ValueError("no Harbor tasks were selected")
    if args.command == "preflight" or (args.condition in records.PAID_CONDITIONS and not args.allow_held_out):
        for slot in slots:
            key = json.loads((Path(slot.task_dir) / "tests/key.json").read_text(encoding="utf-8"))
            if key.get("dev") is not True:
                raise ValueError("non-dev task selected; held-out model jobs require --allow-held-out after all gates pass")
    reservation_usd = cap = turn_reservation_usd = max_turns = None
    if args.condition in records.PAID_CONDITIONS and args.command == "run":
        from catalog_steward.final_steward import load_final_config
        from catalog_steward.matrix_budget import MatrixBudget, key_headroom_usd

        if args.budget_projection is None or (args.budget_path is None and budget is None):
            raise ValueError("scored model runs require --budget-path and --budget-projection from dev preflight")
        projection = json.loads(args.budget_projection.read_text(encoding="utf-8"))
        config = load_final_config()
        cap = config["budget"]["matrix_cap_usd"]
        headroom = key_headroom_usd(cap, projection["prior_key_spend_usd"])
        reserves = projection["reserve_usd_by_arm"]
        planned = projection["planned_slots_by_arm"]
        if (projection.get("allowed") is not True or projection.get("cap_usd") != cap
                or projection.get("headroom_usd") != headroom
                or set(reserves) != set(planned) or args.condition not in planned
                or not set(reserves) <= set(records.PAID_CONDITIONS)
                or (args.condition in records.MODEL_CONDITIONS and set(reserves) != set(records.MODEL_CONDITIONS))
                or any(type(amount) not in (int, float) or not math.isfinite(amount) or amount <= 0
                       for amount in reserves.values())
                or any(type(count) is not int or count < 1 for count in planned.values())
                or not 0 < sum(reserves[arm] * count for arm, count in planned.items()) <= headroom + 1e-9
                or not 0 < len(slots) <= planned[args.condition]):
            raise ValueError("matrix projection is denied or does not cover the selected slots and all paid arms")
        reservation_usd = reserves[args.condition]
        if args.condition in CODEX_CONDITIONS:
            turn_reservation_usd = (projection.get("turn_reserve_usd_by_arm") or {}).get(args.condition)
            max_turns = (projection.get("max_turns_by_arm") or {}).get(args.condition)
            if (type(turn_reservation_usd) not in (int, float) or not 0 < turn_reservation_usd
                    or type(max_turns) is not int or not 0 < max_turns
                    or turn_reservation_usd * max_turns > reservation_usd + 1e-9):
                raise ValueError("the matrix projection has no per-turn reserve for this Codex arm")
        if budget is None:
            budget = MatrixBudget(args.budget_path, cap_usd=headroom / (getattr(args, "cap_divisor", None) or parse_shard(shard)[1]) if shard else headroom)
    (out / "plan.json").write_text(json.dumps({"seed": args.seed, "condition": args.condition, "replicates": args.replicates,
                                               "slots": [asdict(slot) for slot in slots]}, indent=2) + "\n", encoding="utf-8")
    launcher = Launcher(out, overlay=overlay, harbor=args.harbor, extra_args=args.harbor_arg or [], budget=budget,
                        reservation_usd=reservation_usd, matrix_cap_usd=cap,
                        min_free_bytes=getattr(args, "min_free_gib", DEFAULT_MIN_FREE_GIB) * GIB,
                        disk_paths=getattr(args, "disk_check_path", None) or (), codex_relay=codex_relay,
                        relay_bind=getattr(args, "relay_bind", "127.0.0.1"),
                        turn_reservation_usd=turn_reservation_usd, max_turns=max_turns,
                        reuse_from=getattr(args, "reuse_from", None) or ())
    results: dict[str, list[dict[str, Any]]] = {}
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        for slot, rows in zip(slots, pool.map(launcher.run_slot, slots)):
            results[slot.name] = rows
            write_accounting(out, accounting(slots, results))
    table = accounting(slots, results)
    write_accounting(out, table)
    (out / "results.json").write_text(json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"out": str(out), "slots": len(slots), "accounting": table, "results": results, "disk_stop": launcher.disk_stop}


def preflight_summary(results: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    rows = [row for attempts in results.values() for row in attempts if row.get("attempt_started", True)]
    def stats(values: list[float]) -> dict[str, float | None]:
        values = [value for value in values if value is not None]
        return {"n": len(values), "mean": sum(values) / len(values) if values else None, "max": max(values) if values else None}
    usage = [row.get("usage") or {} for row in rows]
    relayed = [row["relay"] for row in rows if row.get("relay")]
    turns = [turn for relay in relayed for turn in relay["turns"]]
    per_turn = ({
        "turns_per_trial": stats([relay["turn_count"] for relay in relayed]),
        "turn_cost_usd": stats([turn["cost_usd"] for turn in turns]),
        "turn_total": len(turns),
        "unknown_turn_costs": sum(turn["cost_usd"] is None for turn in turns),
    } if relayed else {})
    return {
        **per_turn,
        "trials": len(rows),
        "wall_sec": stats([row["wall_sec"] for row in rows]),
        "disk_bytes": stats([row["disk_bytes"] for row in rows]),
        "cost_usd": stats([u.get("cost_usd") for u in usage]),
        "input_tokens": stats([u.get("input_tokens") for u in usage]),
        "output_tokens": stats([u.get("output_tokens") for u in usage]),
        "statuses": sorted({row["status"] for row in rows}),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Launch Harbor runs for one condition with accounting")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "preflight", "plan"):
        command = sub.add_parser(name)
        command.add_argument("--dataset", action="append", required=True, help="flat Harbor dataset root (repeatable)")
        command.add_argument("--condition", required=True, choices=records.CONDITIONS)
        command.add_argument("--replicates", type=int, default=1)
        command.add_argument("--concurrency", type=int, default=2)
        command.add_argument("--seed", type=int, default=SEED)
        command.add_argument("--limit", type=int, default=0)
        command.add_argument("--task-list", type=Path, help="JSON {tasks: {project: [task_id, ...]}} restricting the planned tasks")
        command.add_argument("--shard", help="i/N: run only slots k with (k + --shard-offset) %% N == i; a shard's ledger cap is headroom/N")
        command.add_argument("--shard-offset", type=int, default=0)
        command.add_argument("--cap-divisor", type=int, help="divide the ledger headroom by this instead of N (several shard sets sharing one ceiling)")
        command.add_argument("--exclude-task-list", type=Path, help="task list JSON whose tasks are removed from --task-list (e.g. canary tasks)")
        command.add_argument("--out", type=Path, default=REPO_ROOT / ".runs/harbor" / time.strftime("%Y%m%dT%H%M%S"))
        command.add_argument("--harbor", default=shutil.which("harbor") or str(Path(sys.executable).with_name("harbor")))
        command.add_argument("--harbor-arg", action="append", help="extra argument passed to harbor run")
        command.add_argument("--allow-held-out", action="store_true", help="authorize held-out model jobs after all gates pass")
        command.add_argument("--budget-path", type=Path, help="shared matrix reservation database")
        command.add_argument("--budget-projection", type=Path, help="approved output of python -m catalog_steward.matrix_budget")
        command.add_argument("--min-free-gib", type=int, default=DEFAULT_MIN_FREE_GIB,
                             help="stop starting attempts below this disk floor (default: %(default)s GiB)")
        command.add_argument("--reuse-from", type=Path, action="append", default=[],
                             help="earlier launcher output to skip slots from; reused only when fingerprints match")
        command.add_argument("--codex-relay", action="store_true",
                             help="run Codex arms through a per-attempt host OpenRouter relay (key from this process env)")
        command.add_argument("--relay-bind", default="127.0.0.1",
                             help="host address for the relay listener (default loopback; see CODEX_RELAY.md)")
        command.add_argument("--disk-check-path", type=Path, action="append",
                             help="also check the filesystem for this existing local path, e.g. a separate Docker data volume")
    args = parser.parse_args(argv)
    if args.replicates < 1 or args.concurrency < 1 or args.limit < 0:
        parser.error("replicates and concurrency must be positive, and limit nonnegative")
    if args.min_free_gib < 1:
        parser.error("min-free-gib must be positive")
    if args.shard:
        try:
            parse_shard(args.shard)
        except ValueError as exc:
            parser.error(str(exc))
    if args.cap_divisor is not None and (args.cap_divisor < 1 or (args.shard and args.cap_divisor < parse_shard(args.shard)[1])):
        parser.error("cap-divisor must be at least the shard count")
    if args.shard_offset < 0:
        parser.error("shard-offset must be nonnegative")
    if args.command == "plan":
        slots = plan_slots([Path(root).resolve() for root in args.dataset], args.condition, args.replicates, args.seed,
                       selected_tasks(args.task_list, args.exclude_task_list))
        if args.limit:
            slots = slots[:args.limit]
        if args.shard:
            slots = shard_slots(slots, args.shard, args.shard_offset)
        print(json.dumps([asdict(slot) for slot in slots], indent=2))
        return 0
    summary = execute(args)
    report = {"out": summary["out"], "slots": summary["slots"], "accounting": summary["accounting"]}
    if summary["disk_stop"] is not None:
        report["disk_stop"] = summary["disk_stop"]
    if args.command == "preflight":
        report["preflight"] = preflight_summary(summary["results"])
        (Path(summary["out"]) / "preflight.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    if summary["disk_stop"] is not None:
        return 2
    return int(any(
        row.get("replay_match") is False
        for attempts in summary["results"].values()
        for row in attempts
        if row["status"] != "infra_error"
    ))


if __name__ == "__main__":
    raise SystemExit(main())
