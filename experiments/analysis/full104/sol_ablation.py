"""Exploratory Sol context ablation (post-hoc, added after unblinding): steward-eager-sol and steward-toolsonly-sol.

    uv run python -m experiments.analysis.full104.sol_ablation

Reads only committed files: the run 48907254872 trial records in experiments/results_final/sol_ablation_gha_48907254872/
and the unchanged eight-arm full104/{per_trial,task_meta,failure_categories}.csv. Writes experiments/results_final/
full104_sol_ablation/ and never touches full104/. Same scoring (final-score-v3), categories and paired bootstrap as stats.py.
Provisional: pending extras and description reviews score 0.
"""
from __future__ import annotations

import csv
import json
from collections import Counter

from experiments.analysis.full104 import stats as ST
from experiments.analysis.full104 import summarize as S
from experiments.analysis.full104 import tool_usage as TU

RUN = "sol_ablation_gha_48907254872"
SRC = S.RF / RUN
OUT = S.RF / "full104_sol_ablation"
NEW = ["steward-eager-sol", "steward-toolsonly-sol"]
SOL = ["steward-selective-sol", *NEW]
REF = SOL + ["steward-eager-luna", "steward-selective-luna", "steward-toolsonly-luna"]
CONTRASTS = [("steward-eager-sol", "steward-selective-sol"), ("steward-selective-sol", "steward-toolsonly-sol"),
             ("steward-eager-sol", "steward-toolsonly-sol"), ("steward-eager-sol", "steward-eager-luna"),
             ("steward-toolsonly-sol", "steward-toolsonly-luna")]


def write_csv(path, rows):
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main():
    meta = {r["task"]: r for r in csv.DictReader(open(S.OUT / "task_meta.csv"))}
    results = S.J(SRC / "results.json")
    rows, cats, extra = [], [], {}
    for p in sorted((SRC / "trials").glob("*/*/run_record.json")):
        d = S.J(p)
        k = d["run_key"]
        m = meta[k["task_id"]]
        assert k["project"] == m["project"] and k["condition"] in NEW
        comp = d["scores"]["final-score-v3"]["components"]
        u = d.get("usage") or {}
        assert results[f"{k['task_id']}__{k['condition']}__r1"][-1]["reward"] == d["reward"]
        rows.append({"wave": "sol-ablation", "task": k["task_id"], "project": k["project"], "family": m["family"], "clean": int(m["clean"]),
                     "arm": k["condition"], "reward": d["reward"], "status": d["status"], "safety_gate": comp.get("safety_gate"),
                     "valid_final_plan": comp.get("valid_final_plan"), "all_required_complete": comp.get("all_required_complete"),
                     "pending_extras": comp.get("pending_extras", 0), "pending_description_reviews": comp.get("pending_description_reviews", 0),
                     "agent_seconds": d.get("agent_seconds"), "cost_usd": u.get("cost_usd"), "model_calls": u.get("calls", u.get("llm_calls")),
                     "input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens"), "cached_tokens": u.get("cached_input_tokens"),
                     "source": f"{RUN}/{p.parent.relative_to(SRC / 'trials')}", "run_id": d["run_id"]})
        cat, err = ST.classify(d)
        cats.append({"task": k["task_id"], "arm": k["condition"], "category": cat, "error_prefix": err[:40].split(":")[0] if err else ""})
        calls, _ = TU.trial_calls(k["condition"], p.parent)
        extra[(k["condition"], k["task_id"])] = {"actions": sum(calls.values()),
                                                 "cached": sum(int(r.get("cached_tokens") or 0) for r in TU.ledger(p.parent))}
    assert len(rows) == 208 and Counter(r["arm"] for r in rows) == {a: 104 for a in NEW} and {r["task"] for r in rows} == set(meta)
    rows.sort(key=lambda r: (r["task"], NEW.index(r["arm"])))
    OUT.mkdir(exist_ok=True)
    write_csv(OUT / "per_trial.csv", rows)
    write_csv(OUT / "failure_categories.csv", sorted(cats, key=lambda r: tuple(r.values())))

    base = [r for r in csv.DictReader(open(S.OUT / "per_trial.csv")) if r["arm"] in REF]
    base_cats = [c for c in csv.DictReader(open(S.OUT / "failure_categories.csv")) if c["arm"] in REF]
    allrows = []
    for r in base + [{k: ("" if v is None else str(v)) for k, v in r.items()} for r in rows]:
        r = dict(r)
        r["mode"], r["reward"], r["clean"] = meta[r["task"]]["mode"], int(r["reward"]), int(r["clean"])
        allrows.append(r)
    allcats = base_cats + cats
    old_arms, ST.ARMS = ST.ARMS, REF
    try:
        t = ST.tables(allrows)
        ST.check_denoms(t, 104)
        fm = ST.failure_modes(allrows, allcats)
    finally:
        ST.ARMS = old_arms
    contrasts = [ST.contrast(allrows, a, b) for a, b in CONTRASTS]

    num = lambda x: float(x) if x not in ("", "None", None) else None
    arms = {}
    for a in REF:
        x = [r for r in allrows if r["arm"] == a]
        costs = [num(r["cost_usd"]) for r in x if num(r["cost_usd"]) is not None]
        inp = sum(num(r["input_tokens"]) for r in x) / len(x)
        out = sum(num(r["output_tokens"]) for r in x) / len(x)
        passes = sum(r["reward"] for r in x)
        arms[a] = {"exploratory": a in NEW, "passes": passes, "n": len(x),
                   "seeded_passes": sum(r["reward"] for r in x if not r["clean"]), "seeded_n": sum(not r["clean"] for r in x),
                   "clean_passes": sum(r["reward"] for r in x if r["clean"]), "clean_n": sum(r["clean"] for r in x),
                   "invalid_final": sum(r["status"] == "invalid_final" for r in x), "safety_gate_not_pass": sum(r["safety_gate"] != "pass" for r in x),
                   "trials_with_pending_review": sum(int(r["pending_extras"]) > 0 or int(r["pending_description_reviews"]) > 0 for r in x),
                   "cost_usd_mean": round(sum(costs) / len(costs), 6), "cost_usd_sum": round(sum(costs), 4), "cost_coverage": f"{len(costs)}/{len(x)}",
                   "agent_seconds_mean": round(sum(num(r["agent_seconds"]) for r in x) / len(x), 6),
                   "input_tokens_mean": round(inp, 1), "output_tokens_mean": round(out, 1),
                   "model_calls_mean": round(sum(num(r["model_calls"]) for r in x) / len(x), 3),
                   "tokens_per_pass": round((inp + out) * len(x) / passes, 1), "usd_per_pass": round(sum(costs) / passes, 6)}
        if a in NEW:
            arms[a]["cached_tokens_mean"] = round(sum(extra[(a, r["task"])]["cached"] for r in x) / len(x), 1)
            arms[a]["actions_mean"] = round(sum(extra[(a, r["task"])]["actions"] for r in x) / len(x), 3)
    run_summary = S.J(SRC / "summary.json")
    summary = {"schema": "full104-sol-ablation/1", "exploratory": True, "post_hoc": True, "provisional": True,
               "note": "Added after unblinding; not part of the preregistered decision or contrasts. Reference arms are read unchanged from full104/.",
               "source_run": 48907254872, "source_artifact": 16587931099, "ledger_total_usd": round(run_summary["ledger_total_usd"], 4),
               "trials_replayed": run_summary["trials_replayed"], "replay_mismatches": len(run_summary["replay_mismatches"]),
               "arms_summary": arms}
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    res = {"status": "EXPLORATORY, post-hoc; PROVISIONAL, pending adjudication; pending extras scored 0", "seed": ST.SEED,
           "bootstrap_resamples": ST.B, "arms": REF, "tables": t, "contrasts": contrasts, "failure_modes": fm}
    (OUT / "stats.json").write_text(json.dumps(res, indent=1, sort_keys=True) + "\n")

    short = lambda a: a.replace("steward-", "")
    L = ["# Exploratory Sol context ablation (post-hoc; provisional, pending adjudication)", "",
         "Added after unblinding; not part of the preregistered decision. Luna and selective-Sol columns are read unchanged from `full104/`.", "",
         "| arm | passes /104 | seeded | clean | invalid final | safety not pass | trials w/ pending review | mean USD/trial | mean agent s |", "|---|---|---|---|---|---|---|---|---|"]
    for a in REF:
        s = arms[a]
        L.append(f"| {a}{' (exploratory)' if s['exploratory'] else ''} | {s['passes']} | {s['seeded_passes']}/{s['seeded_n']} | {s['clean_passes']}/{s['clean_n']} | "
                 f"{s['invalid_final']} | {s['safety_gate_not_pass']} | {s['trials_with_pending_review']} | {s['cost_usd_mean']} | {s['agent_seconds_mean']} |")
    L.append("")
    for key, title in (("by_clean_vs_seeded", "Seeded vs clean"), ("by_mode", "Mode"), ("by_project", "Project"), ("by_project_mode", "Project/mode"), ("by_family", "Defect family")):
        L += [f"| {title} | " + " | ".join(short(a) for a in REF) + " |", "|---|" + "---:|" * len(REF)]
        L += [f"| {k} | " + " | ".join(ST.fmt(v[a]) for a in REF) + " |" for k, v in t[key].items()] + [""]
    L += ["## Paired contrasts (first minus second; 95% task-level paired bootstrap, 10,000 resamples, seed 20261208; exact McNemar p)", "",
          "| contrast | rate 1 | rate 2 | diff | 95% CI | only 1 / only 2 | McNemar p |", "|---|---:|---:|---:|---|---:|---:|"]
    for c in contrasts:
        L.append(f"| {short(c['first'])} - {short(c['second'])} | {c['rate_first']:.3f} | {c['rate_second']:.3f} | {c['diff']:+.3f} | "
                 f"[{c['ci95'][0]:+.3f}, {c['ci95'][1]:+.3f}] | {c['only_first']} / {c['only_second']} | {c['mcnemar_exact_p']:.4g} |")
    L += ["", "## Failure modes (same first-match categories as full104/stats.md)", "",
          "| category | " + " | ".join(short(a) for a in REF) + " |", "|---|" + "---:|" * len(REF)]
    for c in sorted({c for v in fm.values() for c in v["categories"]}):
        L.append(f"| {c} | " + " | ".join(str(fm[a]["categories"].get(c, 0)) for a in REF) + " |")
    L += ["", "## Tokens and cost (exploratory arms)", "", "| arm | input k | cached k | output k | turns | actions | tok/pass k | cents/pass |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for a in NEW:
        s = arms[a]
        L.append(f"| {a} | {s['input_tokens_mean'] / 1000:.1f} | {s['cached_tokens_mean'] / 1000:.1f} | {s['output_tokens_mean'] / 1000:.2f} | {s['model_calls_mean']:.1f} | "
                 f"{s['actions_mean']:.1f} | {s['tokens_per_pass'] / 1000:.0f} | {100 * s['usd_per_pass']:.2f} |")
    (OUT / "stats.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
