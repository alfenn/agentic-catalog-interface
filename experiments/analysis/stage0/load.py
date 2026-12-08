"""Discover stage-0 trials and load grade/key/result data (read-only over downloaded GHA artifacts)."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

WORK = Path(os.environ.get("STAGE0_WORK", Path.home() / ".capy/work/stage0"))
KEYS = Path(os.environ.get("STAGE0_KEYS", Path.home() / ".capy/work/b1-images/taskbank-5-optional-sql-facts/harbor"))
STEWARD_RUN = WORK / "run-47973629147/combined/shards"
CODEX_RUN = WORK / "run-47980365367/heldout-combined/shards"
CODEX_RERUN = WORK / "run-47983257233/combined/shards"
STAGE1_RUN = Path(os.environ.get(
    "STAGE1_SHARDS", Path.home() / ".capy/work/stage1/run-47987954835/combined/shards"
))
CODEX_RERUN_SLOT = ("t_33e43a00a706", "codex-luna")
ARMS = ["eager-luna", "selective-sol", "ci-rules", "selective-luna", "codex-sol", "codex-luna", "gx-only", "toolsonly-luna"]
ARM_DIR = {"eager-luna": "steward-eager-luna", "selective-sol": "steward-selective-sol", "selective-luna": "steward-selective-luna",
           "toolsonly-luna": "steward-toolsonly-luna", "ci-rules": "ci-rules", "gx-only": "gx-only",
           "codex-sol": "codex-sol", "codex-luna": "codex-luna"}
DIR_ARM = {v: k for k, v in ARM_DIR.items()}
STEWARD_ARMS = {"eager-luna", "selective-sol", "selective-luna", "toolsonly-luna"}
CODEX_ARMS = {"codex-sol", "codex-luna"}
JOB = re.compile(r"^(t_[0-9a-f]+)__(.+)__r(\d+)__a(\d+)$")


def trials() -> list[dict]:
    """Combine the stage-0 sources and stage-1 shards, superseding the disconnected Codex slot."""
    out = {}
    for root in (STEWARD_RUN, CODEX_RUN, CODEX_RERUN, STAGE1_RUN):
        for job in sorted(root.glob("*/*/jobs/*")):
            m = JOB.match(job.name)
            if not m:
                continue
            task, armdir = m.group(1), m.group(2)
            arm = DIR_ARM[armdir]
            if arm in CODEX_ARMS and root == STEWARD_RUN:
                continue
            if root == CODEX_RERUN and (task, arm) != CODEX_RERUN_SLOT:
                continue
            tdirs = [d for d in job.iterdir() if d.is_dir() and d.name.startswith(task + "__")]
            if not tdirs:
                continue
            if len(tdirs) != 1:
                raise ValueError(f"Expected one trial in {job}, found {len(tdirs)}")
            if (task, arm) in out and not (root == CODEX_RERUN and (task, arm) == CODEX_RERUN_SLOT):
                raise ValueError(f"Duplicate slot {(task, arm)} in {job}")
            out[(task, arm)] = {"task": task, "arm": arm, "dir": tdirs[0], "run": root.parent.parent.name,
                                 "stage": 1 if root == STAGE1_RUN else 0}
    rows = list(out.values())
    from collections import Counter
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
    return json.loads((KEYS / project_of(task) / task / "tests/key.json").read_text())


def jl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()]


def jd(path: Path):
    return json.loads(path.read_text()) if path.exists() else None


def trusted(tdir: Path) -> Path:
    return tdir / "artifacts/var/lib/catalog-steward/trusted"
