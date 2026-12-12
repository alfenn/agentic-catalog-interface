"""Select the predeclared stratified half of the evaluation bank (one task list for every arm).

Within each project x family x mode cell, sort task IDs, shuffle with a fixed seed and keep half.
Only task IDs are written; families stay in the sealed keys.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

SEED = "20261208-heldout-half"


def select(harbor_root: Path, per_cell: int | None = None) -> dict[str, list[str]]:
    cells: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    for key_path in sorted(harbor_root.glob("*/t_*/tests/key.json")):
        key = json.loads(key_path.read_text(encoding="utf-8"))
        if key.get("dev"):
            continue
        cells[(key["project"], key["family"], key["mode"])].append(key["task_id"])
    chosen: dict[str, list[str]] = defaultdict(list)
    for (project, family, mode), ids in sorted(cells.items()):
        ids = sorted(ids)
        if len(ids) % 2:
            raise ValueError(f"odd cell {project}/{family}/{mode}: {len(ids)}")
        random.Random(f"{SEED}:{project}:{family}:{mode}").shuffle(ids)
        chosen[project].extend(ids[: per_cell or len(ids) // 2])
    return {project: sorted(ids) for project, ids in sorted(chosen.items())}


def select_ten(harbor_root: Path, first24: dict[str, list[str]]) -> dict[str, list[str]]:
    """Five stage-1 tasks per project: clean plus four families, each project dropping a different family."""
    meta = {}
    for key_path in sorted(harbor_root.glob("*/t_*/tests/key.json")):
        key = json.loads(key_path.read_text(encoding="utf-8"))
        meta[(key["project"], key["task_id"])] = (key["family"], key["mode"])
    rng = random.Random(f"{SEED}:ten")
    families = sorted({family for family, _ in meta.values() if family != "clean"})
    dropped = rng.sample(families, 2)
    modes = ["change_review", "remediation"]
    rng.shuffle(modes)
    chosen: dict[str, list[str]] = {}
    turn = 0
    for project, drop in zip(sorted(first24), dropped):
        by_cell = {meta[(project, task_id)]: task_id for task_id in first24[project]}
        kept = ["clean"] + [family for family in families if family != drop]
        rng.shuffle(kept)
        chosen[project] = []
        for family in kept:
            chosen[project].append(by_cell[(family, modes[turn % 2])])
            turn += 1
        chosen[project].sort()
    return chosen


def select_five(harbor_root: Path, ten: dict[str, list[str]]) -> tuple[dict[str, list[str]], tuple[str, str]]:
    """Seeded draw among 5-task subsets of stage 0 with one clean, distinct families, both projects and modes.

    Also returns the first task of the seeded order as the one-task setup smoke.
    """
    from itertools import combinations

    pool = []
    for project, ids in sorted(ten.items()):
        for task_id in ids:
            key = json.loads((harbor_root / project / task_id / "tests/key.json").read_text(encoding="utf-8"))
            pool.append((project, task_id, key["family"], key["mode"]))
    valid = [combo for combo in combinations(pool, 5)
             if sum(item[2] == "clean" for item in combo) == 1
             and len({item[2] for item in combo}) == 5
             and len({item[0] for item in combo}) == 2
             and len({item[3] for item in combo}) == 2]
    rng = random.Random(f"{SEED}:five")
    combo = list(rng.choice(valid))
    rng.shuffle(combo)
    chosen: dict[str, list[str]] = defaultdict(list)
    for project, task_id, _, _ in combo:
        chosen[project].append(task_id)
    return {project: sorted(ids) for project, ids in sorted(chosen.items())}, (combo[0][0], combo[0][1])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--harbor", type=Path, required=True, help="sealed evaluation package harbor/ root")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--per-cell", type=int, help="keep this many per cell (a prefix of the half, so nested in it)")
    parser.add_argument("--ten", action="store_true", help="ten-task stage 0 nested in the per-cell=1 stage")
    parser.add_argument("--five", action="store_true", help="five-task draft stage nested in stage 0")
    parser.add_argument("--smoke-out", type=Path, help="with --five, also write the one-task setup smoke list here")
    args = parser.parse_args()
    if args.five:
        tasks, (smoke_project, smoke_id) = select_five(args.harbor, select_ten(args.harbor, select(args.harbor, 1)))
        rule = "seeded draw of 5 stage-0 tasks: one clean, five distinct families, both projects and modes"
        if args.smoke_out:
            smoke = {"seed": SEED, "rule": "first task of the five-task seeded order", "tasks": {smoke_project: [smoke_id]},
                     "counts": {smoke_project: 1}}
            args.smoke_out.write_text(json.dumps(smoke, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    elif args.ten:
        tasks = select_ten(args.harbor, select(args.harbor, 1))
        rule = "per project: clean + four families from stage 1, a different family dropped per project, modes alternating"
    else:
        tasks = select(args.harbor, args.per_cell)
        rule = f"first {args.per_cell} of each project x family x mode cell" if args.per_cell else "half of each project x family x mode cell"
    body = {"seed": SEED, "rule": rule, "tasks": tasks,
            "counts": {project: len(ids) for project, ids in tasks.items()}}
    text = json.dumps(body, indent=2, sort_keys=True) + "\n"
    args.out.write_text(text, encoding="utf-8")
    print(json.dumps(body["counts"]), hashlib.sha256(text.encode()).hexdigest())


if __name__ == "__main__":
    main()
