"""Select the predeclared stratified half of the held-out bank (one task list for every arm).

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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--harbor", type=Path, required=True, help="sealed held-out package harbor/ root")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--per-cell", type=int, help="keep this many per cell (a prefix of the half, so nested in it)")
    args = parser.parse_args()
    tasks = select(args.harbor, args.per_cell)
    rule = f"first {args.per_cell} of each project x family x mode cell" if args.per_cell else "half of each project x family x mode cell"
    body = {"seed": SEED, "rule": rule, "tasks": tasks,
            "counts": {project: len(ids) for project, ids in tasks.items()}}
    text = json.dumps(body, indent=2, sort_keys=True) + "\n"
    args.out.write_text(text, encoding="utf-8")
    print(json.dumps(body["counts"]), hashlib.sha256(text.encode()).hexdigest())


if __name__ == "__main__":
    main()
