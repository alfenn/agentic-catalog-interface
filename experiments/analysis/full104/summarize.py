"""Compact 104-task x 8-arm summary from archived/regraded trial records (read-only, no network/Docker/model calls).

    uv run python -m experiments.analysis.full104.summarize

Sources (first match per slot is the only source; duplicates abort), all under experiments/results_final/:
  1-24    fingerprint-linked regrade records  $FP_RECORDS (default c4-verifier-fix/regraded_records)
  25-52   wave_25_52_gha_48003294178/trials/*/*/run_record.json
  53-78   wave_53_78_gha_48009385301/trials/*/*/run_record.json
  79-104  run 48013867618 (artifact 16148606122) archive $FULL104 (default wave_79_104_gha_48013867618)
Task keys: $STAGE0_KEYS (default keys/<project>/<task>/key.json; a Harbor package root with <task>/tests/key.json also works).
Per-trial Codex cost and model calls come from the committed relay ledgers (<run>/ledgers/<shard>/ledger.sqlite) for tasks
1-24 and 79-104, and from the accepted attempt's "relay" entry (cost_usd, turn_count) in the wave results.json for tasks 25-78.
Where both exist they agree to within $1e-5 per trial and turn_count equals the ledger call count.
"""
from __future__ import annotations

import csv
import glob
import json
import os
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
RF = REPO / "experiments/results_final"
FP = Path(os.environ.get("FP_RECORDS", RF / "c4-verifier-fix/regraded_records"))
FULL = Path(os.environ.get("FULL104", RF / "wave_79_104_gha_48013867618"))
KEYS = Path(os.environ.get("STAGE0_KEYS", RF / "keys"))
RELAY_RUNS = [RF / "wave_25_52_gha_48003294178", RF / "wave_53_78_gha_48009385301"]
CODEX_RUNS = [RF / "stage0_gha_codex_47980365367", RF / "stage0_gha_codex_47983257233", RF / "stage1_gha_47987954835", FULL]
OUT = RF / "full104"
ARMS = ["steward-selective-sol", "steward-selective-luna", "steward-eager-luna", "codex-sol", "ci-rules", "steward-toolsonly-luna", "codex-luna", "gx-only"]
MODEL_ARMS = {"steward-selective-sol", "steward-selective-luna", "steward-eager-luna", "steward-toolsonly-luna", "codex-sol", "codex-luna"}
WAVES = ["1-24", "25-52", "53-78", "79-104"]
J = lambda p: json.loads(Path(p).read_text())


def task_key(project: str, task: str) -> dict:
    p = KEYS / project / task / "key.json"
    return J(p if p.exists() else KEYS / project / task / "tests/key.json")


def codex_costs() -> dict:
    """(task, arm) -> (usd, relay calls) from settled ledger rows; later runs supersede earlier ones for the same slot."""
    out = {}
    for run in CODEX_RUNS:
        per, n = Counter(), Counter()
        for db in sorted(run.glob("ledgers/*/ledger.sqlite")):
            for aid, actual in sqlite3.connect(db).execute("select id, actual from attempts where status='settled'"):
                per[aid.split("/")[0]] += (actual or 0) / 1e6
                n[aid.split("/")[0]] += 1
        for slot, attempts in J(run / "results.json").items():
            task, arm, _ = slot.split("__")
            for a in attempts:
                if a["run_id"] in per and arm.startswith("codex"):
                    out[(task, arm)] = (per[a["run_id"]], n[a["run_id"]])
    return out


def relay_costs() -> dict:
    """run_id -> (usd, relay calls) from the results.json "relay" entry of each Codex attempt in the 25-78 waves."""
    return {a["run_id"]: (a["relay"]["cost_usd"], a["relay"]["turn_count"])
            for run in RELAY_RUNS for slot, attempts in J(run / "results.json").items() if "__codex" in slot for a in attempts}


def sources():
    for p in sorted(FP.glob("*.json")):
        yield "1-24", "regrade:" + p.name, J(p), None
    for wave, d in (("25-52", "wave_25_52_gha_48003294178"), ("53-78", "wave_53_78_gha_48009385301")):
        for p in sorted((RF / d / "trials").glob("*/*/run_record.json")):
            yield wave, f"{d}/{p.parent.relative_to(RF / d / 'trials')}", J(p), None
    res = J(FULL / "results.json")
    for p in sorted((FULL / "trials").glob("*/*/run_record.json")):
        yield "79-104", f"run-48013867618/{p.parts[-3]}/jobs", J(p), None
    assert len(res) == 208


def main():
    tasks = J(REPO / "experiments/ade_suite/taskbank/heldout_all104.json")["tasks"]
    all_tasks = {t for ts in tasks.values() for t in ts}
    cc = codex_costs()
    rc = relay_costs()
    rows, seen = [], set()
    for wave, src, d, _ in sources():
        k = d["run_key"]
        slot = (k["task_id"], k["condition"])
        if slot in seen:
            raise SystemExit(f"duplicate slot {slot}")
        seen.add(slot)
        key = next(task_key(p, k["task_id"]) for p in tasks if k["task_id"] in tasks[p])
        v3 = d["scores"]["final-score-v3"]
        comp = v3["components"]
        u = d.get("usage") or {}
        cost = u.get("cost_usd")
        calls = u.get("calls", u.get("llm_calls"))
        if k["condition"].startswith("codex"):
            c = cc.get(slot) or rc.get(d["run_id"])
            cost, calls = (c if c else (None, None))
        rows.append({
            "wave": wave, "task": k["task_id"], "project": k["project"], "family": key["family"], "clean": int(not key["required_findings"]),
            "arm": k["condition"], "reward": d["reward"], "status": d["status"], "safety_gate": comp.get("safety_gate"),
            "valid_final_plan": comp.get("valid_final_plan"), "all_required_complete": comp.get("all_required_complete"),
            "pending_extras": comp.get("pending_extras", 0), "pending_description_reviews": comp.get("pending_description_reviews", 0),
            "agent_seconds": d.get("agent_seconds"), "cost_usd": cost, "model_calls": calls,
            "input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens"), "cached_tokens": u.get("cached_input_tokens"),
            "source": src, "run_id": d["run_id"]})
    # 79-104 reward cross-check against the run's results.json
    res = J(FULL / "results.json")
    for r in rows:
        if r["wave"] == "79-104":
            assert res[f"{r['task']}__{r['arm']}__r1"][0]["reward"] == r["reward"], r
    assert len(rows) == 832 and {r["task"] for r in rows} == all_tasks
    assert all(c == 8 for c in Counter(r["task"] for r in rows).values()) and all(c == 104 for c in Counter(r["arm"] for r in rows).values())
    rows.sort(key=lambda r: (WAVES.index(r["wave"]), r["task"], ARMS.index(r["arm"])))
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "per_trial.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    mean = lambda xs: round(sum(xs) / len(xs), 6) if xs else None
    by = defaultdict(list)
    for r in rows:
        by[r["arm"]].append(r)
    arms = {}
    for a in ARMS:
        x = by[a]
        costs = [r["cost_usd"] for r in x if r["cost_usd"] not in (None, "")]
        secs = [r["agent_seconds"] for r in x if r["agent_seconds"] is not None]
        arms[a] = {
            "passes": sum(r["reward"] == 1 for r in x), "n": len(x),
            "seeded_passes": sum(r["reward"] == 1 for r in x if not r["clean"]), "seeded_n": sum(not r["clean"] for r in x),
            "clean_passes": sum(r["reward"] == 1 for r in x if r["clean"]), "clean_n": sum(r["clean"] for r in x),
            "by_wave": {w: sum(r["reward"] == 1 for r in x if r["wave"] == w) for w in WAVES},
            "invalid_final": sum(r["status"] == "invalid_final" for r in x),
            "safety_gate_not_pass": sum(r["safety_gate"] != "pass" for r in x),
            "pending_extras_total": sum(r["pending_extras"] for r in x),
            "trials_with_pending_review": sum(bool(r["pending_extras"] or r["pending_description_reviews"]) for r in x),
            "model_arm": a in MODEL_ARMS,
            "cost_usd_mean": mean(costs) if a in MODEL_ARMS else 0.0, "cost_usd_sum": round(sum(costs), 4) if a in MODEL_ARMS else 0.0,
            "cost_coverage": f"{len(costs)}/{len(x)}" if a in MODEL_ARMS else "n/a (deterministic, $0 model spend)",
            "agent_seconds_mean": mean(secs), "agent_seconds_coverage": f"{len(secs)}/{len(x)}",
            "input_tokens_mean": mean([r["input_tokens"] for r in x if r["input_tokens"] is not None]) if a in MODEL_ARMS else None,
            "output_tokens_mean": mean([r["output_tokens"] for r in x if r["output_tokens"] is not None]) if a in MODEL_ARMS else None,
        }
    cell = {(r["task"], r["arm"]): r["reward"] for r in rows}
    ts = sorted({r["task"] for r in rows})

    def pair(a, b):
        c = Counter((cell[t, a], cell[t, b]) for t in ts)
        return {"both": c[1, 1], f"{a}_only": c[1, 0], f"{b}_only": c[0, 1], "neither": c[0, 0]}
    matched = {"selective-sol_vs_codex-sol": pair("steward-selective-sol", "codex-sol"),
               "eager-luna_vs_codex-luna": pair("steward-eager-luna", "codex-luna"),
               "eager-luna_vs_selective-luna": pair("steward-eager-luna", "steward-selective-luna"),
               "selective-luna_vs_codex-luna": pair("steward-selective-luna", "codex-luna"),
               "selective-sol_vs_eager-luna": pair("steward-selective-sol", "steward-eager-luna")}
    ledgers = {"stage0_47973629147": J(RF / "stage0_gha_47973629147/summary.json")["ledger_total_usd"],
               "stage0_codex_47980365367": J(RF / "stage0_gha_codex_47980365367/summary.json")["ledger_total_usd"],
               "stage0_codex_rerun_47983257233": J(RF / "stage0_gha_codex_47983257233/summary.json")["ledger_total_usd"],
               "stage1_47987954835": J(RF / "stage1_gha_47987954835/summary.json")["ledger_total_usd"],
               "wave_25_52_48003294178": J(RF / "wave_25_52_gha_48003294178/summary.json")["ledger_total_usd"],
               "wave_53_78_48009385301": J(RF / "wave_53_78_gha_48009385301/summary.json")["ledger_total_usd"],
               "wave_79_104_48013867618": J(FULL / "summary.json")["ledger_total_usd"]}
    summary = {"schema": "full104-summary/1", "provisional": True, "tasks": 104, "arms": 8, "slots": 832, "replicates": 1,
               "seeded_tasks": sum(not r["clean"] for r in rows if r["arm"] == "ci-rules"), "clean_tasks": sum(r["clean"] for r in rows if r["arm"] == "ci-rules"),
               "arms_summary": arms, "matched_pairs": matched, "ledger_totals_usd": {k: round(v, 4) for k, v in ledgers.items()},
               "sources": {"1-24": "fingerprint-linked regrade records (192); see c4-verifier-fix/fingerprint-regrade-summary.json",
                           "25-52": "wave_25_52_gha_48003294178 archive (224)", "53-78": "wave_53_78_gha_48009385301 archive (208)",
                           "79-104": "run 48013867618, artifact 16148606122, sha256 179bff14b4e784e010e78fba043a8a00ae44aad1f895bcbc41c750bde127348f (208)"}}
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    lines = ["| arm | passes /104 | seeded | clean | invalid final | safety not pass | trials w/ pending review | mean USD/trial (coverage) | mean agent s |", "|---|---|---|---|---|---|---|---|---|"]
    for a in ARMS:
        s = arms[a]
        lines.append(f"| {a} | {s['passes']} | {s['seeded_passes']}/{s['seeded_n']} | {s['clean_passes']}/{s['clean_n']} | {s['invalid_final']} | {s['safety_gate_not_pass']} | {s['trials_with_pending_review']} | "
                     f"{s['cost_usd_mean'] if s['model_arm'] else 0.0} ({s['cost_coverage'] if s['model_arm'] else '$0'}) | {s['agent_seconds_mean']} |")
    (OUT / "arm_table.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(json.dumps(matched, indent=1))


if __name__ == "__main__":
    main()
