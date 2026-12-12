"""Discover stage-0 trials and load grade/key/result data (read-only).

Inputs default to the committed run folders under experiments/results_final/ (trials/<arm>/<task>/, ledgers/<shard>/)
and the committed task keys in experiments/results_final/keys/. STAGE0_WORK, STAGE1_SHARDS and STAGE0_KEYS may instead
point at the downloaded GHA artifact trees and a Harbor task package root.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from collections import Counter
from pathlib import Path

RF = Path(__file__).resolve().parents[2] / "results_final"
KEYS = Path(os.environ.get("STAGE0_KEYS", RF / "keys"))
if "STAGE0_WORK" in os.environ:
    WORK = Path(os.environ["STAGE0_WORK"])
    STEWARD_RUN = WORK / "run-47973629147/combined/shards"
    CODEX_RUN = WORK / "run-47980365367/heldout-combined/shards"
    CODEX_RERUN = WORK / "run-47983257233/combined/shards"
else:
    STEWARD_RUN = RF / "stage0_gha_47973629147"
    CODEX_RUN = RF / "stage0_gha_codex_47980365367"
    CODEX_RERUN = RF / "stage0_gha_codex_47983257233"
STAGE1_RUN = Path(os.environ["STAGE1_SHARDS"]) if "STAGE1_SHARDS" in os.environ else RF / "stage1_gha_47987954835"
CODEX_RERUN_SLOT = ("t_33e43a00a706", "codex-luna")
CODEX_SUPERSEDED_JOB = "shard-4/codex-luna/jobs/t_33e43a00a706__codex-luna__r1__a1"
ARMS = ["eager-luna", "selective-sol", "ci-rules", "selective-luna", "codex-sol", "codex-luna", "gx-only", "toolsonly-luna"]
ARM_DIR = {"eager-luna": "steward-eager-luna", "selective-sol": "steward-selective-sol", "selective-luna": "steward-selective-luna",
           "toolsonly-luna": "steward-toolsonly-luna", "ci-rules": "ci-rules", "gx-only": "gx-only",
           "codex-sol": "codex-sol", "codex-luna": "codex-luna"}
DIR_ARM = {v: k for k, v in ARM_DIR.items()}
STEWARD_ARMS = {"eager-luna", "selective-sol", "selective-luna", "toolsonly-luna"}
CODEX_ARMS = {"codex-sol", "codex-luna"}
JOB = re.compile(r"^(t_[0-9a-f]+)__(.+)__r(\d+)__a(\d+)$")


def archived(root: Path) -> bool:
    return (root / "trials").is_dir()


def run_name(root: Path) -> str:
    return "run-" + root.name.rsplit("_", 1)[1] if archived(root) else root.parent.parent.name


def slots(root: Path):
    """(task, arm dir, trial dirs, shard job path) from a committed run folder or a downloaded shards tree."""
    if archived(root):
        jobs = {t["directory"]: t["source_trial"].removeprefix("shards/").rsplit("/", 1)[0]
                for t in jd(root / "artifact-manifest.json")["trials"]}
        for d, job in jobs.items():
            yield Path(d).name, Path(d).parent.name, [root / d], job
        return
    for job in sorted(root.glob("*/*/jobs/*")):
        m = JOB.match(job.name)
        if m:
            yield m.group(1), m.group(2), [d for d in job.iterdir() if d.is_dir() and d.name.startswith(m.group(1) + "__")], job


def ledgers(root: Path) -> list[Path]:
    return sorted(root.glob("ledgers/*/ledger.sqlite" if archived(root) else "*/ledger.sqlite"))


def codex_costs(root: Path) -> dict:
    """(task, condition) -> (usd, relay calls) from the run's settled ledger rows."""
    per, calls = Counter(), Counter()
    for db in ledgers(root):
        for aid, actual in sqlite3.connect(db).execute("select id, actual from attempts where status='settled'"):
            per[aid.split("/")[0]] += (actual or 0) / 1e6
            calls[aid.split("/")[0]] += 1
    if archived(root):
        recs = [(a["run_id"], *slot.split("__")[:2]) for slot, atts in jd(root / "results.json").items() for a in atts]
    else:
        recs = [(d["run_id"], d["run_key"]["task_id"], d["run_key"]["condition"])
                for d in (jd(p) for p in root.glob("*/*/records/*.json"))]
    return {(task, cond): (per[rid], calls[rid]) for rid, task, cond in recs if rid in per}


def trials() -> list[dict]:
    """Combine the stage-0 sources and stage-1 shards, superseding the disconnected Codex slot."""
    out, order = {}, {}
    if archived(CODEX_RUN):
        order[CODEX_RERUN_SLOT] = (1, tuple(CODEX_SUPERSEDED_JOB.split("/")))
    for i, root in enumerate((STEWARD_RUN, CODEX_RUN, CODEX_RERUN, STAGE1_RUN)):
        for task, armdir, tdirs, job in slots(root):
            arm = DIR_ARM[armdir]
            if arm in CODEX_ARMS and root == STEWARD_RUN:
                continue
            if root == CODEX_RERUN and (task, arm) != CODEX_RERUN_SLOT:
                continue
            if not tdirs:
                continue
            if len(tdirs) != 1:
                raise ValueError(f"Expected one trial in {job}, found {len(tdirs)}")
            if (task, arm) in out and not (root == CODEX_RERUN and (task, arm) == CODEX_RERUN_SLOT):
                raise ValueError(f"Duplicate slot {(task, arm)} in {job}")
            out[(task, arm)] = {"task": task, "arm": arm, "dir": tdirs[0], "run": run_name(root), "root": root,
                                 "stage": 1 if root == STAGE1_RUN else 0}
            order.setdefault((task, arm), (i, job.relative_to(root).parts if isinstance(job, Path) else tuple(job.split("/"))))
    rows = [out[slot] for slot in sorted(out, key=order.__getitem__)]
    counts = Counter((r["stage"], r["arm"]) for r in rows)
    expected = {(stage, arm): n for stage, n in ((0, 10), (1, 14)) for arm in ARMS}
    if counts != expected:
        raise ValueError(f"Incomplete or unexpected stage/arm coverage: {dict(counts)}; expected {expected}")
    for r in rows:
        r["project"] = project_of(r["task"])
    return rows


def project_of(task: str) -> str | None:
    for p in ("helixops_saas", "airbnb"):
        if (KEYS / p / task).exists():
            return p
    return None


def key(task: str) -> dict:
    p = KEYS / project_of(task) / task / "key.json"
    return json.loads((p if p.exists() else KEYS / project_of(task) / task / "tests/key.json").read_text())


def jl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()]


def jd(path: Path):
    return json.loads(path.read_text()) if path.exists() else None


def trusted(tdir: Path) -> Path:
    return tdir / "trusted" if (tdir / "trusted").is_dir() else tdir / "artifacts/var/lib/catalog-steward/trusted"


def trace(tdir: Path, name: str) -> Path:
    """The trusted steward transcript or Codex event log; committed trial folders keep it as trajectory.jsonl."""
    p = trusted(tdir) / name
    return p if p.exists() or not (tdir / "trajectory.jsonl").exists() else tdir / "trajectory.jsonl"
