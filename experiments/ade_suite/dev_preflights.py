"""Build the per-arm ``{"preflight": ...}`` reports that ``matrix_budget`` projects from, using the F2 dev receipts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from catalog_steward.harbor.launch import preflight_summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm-dir", action="append", required=True, metavar="ARM=DIR", help="dir holding results.json")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    for entry in args.arm_dir:
        arm, directory = entry.split("=", 1)
        results = json.loads((Path(directory) / "results.json").read_text(encoding="utf-8"))
        excluded = [row for rows in results.values() for row in rows if row.get("status") != "completed"]
        results = {slot: [row for row in rows if row.get("status") == "completed"] for slot, rows in results.items()}
        results = {slot: rows for slot, rows in results.items() if rows}
        summary = preflight_summary(results)
        excluded_costs = [(row.get("usage") or {}).get("cost_usd") for row in excluded]
        known_excluded = [cost for cost in excluded_costs if cost is not None]
        if known_excluded and summary["cost_usd"]["max"] is not None:
            summary["cost_usd"]["max"] = max(summary["cost_usd"]["max"], *known_excluded)
        target = args.out / arm
        target.mkdir(parents=True, exist_ok=True)
        (target / "preflight.json").write_text(
            json.dumps({"source": str(directory), "preflight": summary,
                        "excluded_non_completed": [{"slot": row.get("slot"), "status": row["status"],
                                                    "cost_usd": (row.get("usage") or {}).get("cost_usd")} for row in excluded]}, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")


if __name__ == "__main__":
    main()
