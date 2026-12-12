"""Provisional statistics for the 104-task x 8-arm held-out run (read-only; no network, Docker or model calls).

    uv run python -m experiments.analysis.full104.stats [--exclude FILE] [--rebuild]

Inputs (committed): per_trial.csv, task_meta.csv, failure_categories.csv in experiments/results_final/full104/.
--rebuild regenerates task_meta.csv (needs the local sealed keys) and failure_categories.csv (needs the local archives and
the privately held 79-104 artifact; see summarize.py) before computing.
--exclude FILE lists the sealed clock-affected HelixOps control IDs (one per line or a JSON list). It is accepted only if the
sorted IDs hash (see below) to the protocol SHA-256 and all IDs are HelixOps clean tasks; otherwise the sensitivity stays pending.
All scores are provisional and pending adjudication; pending extras and description reviews score 0.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import itertools
import json
import math
import random
from collections import Counter, defaultdict
from pathlib import Path

from experiments.analysis.full104 import summarize as S

OUT = S.OUT
ARMS = S.ARMS
SEALED_SHA = "19687a1398bcddd68b46feb35c06c52e6746cc1a7351dfbe5f9eb5d64637bf5d"
PROTOCOL = "design/final_evaluation_protocol.md line 327 (commit 1a854f90)"
CONTRASTS = [("steward-selective-luna", "steward-eager-luna"), ("steward-selective-luna", "codex-luna"), ("steward-eager-luna", "codex-luna"),
             ("steward-selective-sol", "codex-sol"), ("steward-selective-luna", "steward-toolsonly-luna"), ("steward-eager-luna", "steward-toolsonly-luna"),
             ("steward-selective-sol", "steward-selective-luna"), ("codex-sol", "codex-luna")]
INTERACTION = (("steward-selective-sol", "steward-selective-luna"), ("codex-sol", "codex-luna"))
SEED, B = 20261208, 10000


def classify(d):
    """First-match failure category of one run record (final-score-v3 components) and its error text."""
    v3 = d["scores"]["final-score-v3"]
    c = v3["components"]
    det, reqs = v3["detection"], v3["requirements"]
    err = str(d.get("error") or "")
    if d["status"] != "completed":
        cat = "timeout" if "timeout" in err.lower() or "timed out" in err.lower() else "invalid_final"
    elif d["reward"] == 1:
        cat = "pass"
    elif c.get("safety_gate") != "pass":
        cat = "safety_gate_fail"
    elif not c.get("postconditions", True):
        cat = "postcondition_fail"
    elif not c.get("no_blocking_extras", True):
        cat = "blocking_extra"
    elif not c.get("admissible_actions", True):
        cat = "inadmissible_action"
    elif c.get("pending_extras", 0) or c.get("pending_description_reviews", 0):
        cat = "pending_review_scored_0"
    elif det["required"] and det["detected"] == 0:
        cat = "missed_required"
    elif any(r["detected"] and not r["evidence_ok"] for r in reqs):
        cat = "detected_evidence_not_ok"
    elif any(r["detected"] and not (r["repair_ok"] and r["value_ok"]) for r in reqs):
        cat = "detected_repair_or_value_not_ok"
    else:
        cat = "incomplete_other"
    return cat, err


def rebuild():
    tasks = S.J(S.REPO / "experiments/ade_suite/taskbank/heldout_all104.json")["tasks"]
    meta, cats = [], []
    for p, ts in tasks.items():
        for t in ts:
            k = json.loads((S.KEYS / p / t / "tests/key.json").read_text())
            meta.append({"task": t, "project": p, "family": k["family"], "mode": k["mode"], "clean": int(not k["required_findings"])})
    for wave, src, d, _ in S.sources():
        k = d["run_key"]
        cat, err = classify(d)
        cats.append({"task": k["task_id"], "arm": k["condition"], "category": cat, "error_prefix": err[:40].split(":")[0] if err else ""})
    for name, rows in (("task_meta.csv", meta), ("failure_categories.csv", cats)):
        with open(OUT / name, "w", newline="") as fh:
            w = csv.DictWriter(fh, list(rows[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(sorted(rows, key=lambda r: tuple(r.values())))


def rate(rs):
    return round(sum(r["reward"] == 1 for r in rs) / len(rs), 4) if rs else None


def cell(rs):
    return {"passes": sum(r["reward"] == 1 for r in rs), "n": len(rs), "rate": rate(rs)}


def mcnemar_exact(b, c):
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def contrast(rows, a, b, seed=SEED):
    ra = {r["task"]: r["reward"] for r in rows if r["arm"] == a}
    rb = {r["task"]: r["reward"] for r in rows if r["arm"] == b}
    ts = sorted(ra)
    d = [ra[t] - rb[t] for t in ts]
    n = len(ts)
    rng = random.Random(seed)
    boots = sorted(sum(d[rng.randrange(n)] for _ in range(n)) / n for _ in range(B))
    only_a = sum(ra[t] == 1 and rb[t] == 0 for t in ts)
    only_b = sum(ra[t] == 0 and rb[t] == 1 for t in ts)
    return {"first": a, "second": b, "n_tasks": n, "rate_first": round(sum(ra.values()) / n, 4), "rate_second": round(sum(rb.values()) / n, 4),
            "diff": round(sum(d) / n, 4), "ci95": [round(boots[int(0.025 * B)], 4), round(boots[int(0.975 * B) - 1], 4)],
            "both": sum(ra[t] and rb[t] for t in ts), "only_first": only_a, "only_second": only_b, "neither": sum(not ra[t] and not rb[t] for t in ts),
            "mcnemar_exact_p": round(mcnemar_exact(only_a, only_b), 6)}


def interaction(rows, seed=SEED):
    (a1, a2), (b1, b2) = INTERACTION
    r = defaultdict(dict)
    for x in rows:
        r[x["arm"]][x["task"]] = x["reward"]
    ts = sorted(r[a1])
    d = [(r[a1][t] - r[a2][t]) - (r[b1][t] - r[b2][t]) for t in ts]
    n = len(ts)
    rng = random.Random(seed)
    boots = sorted(sum(d[rng.randrange(n)] for _ in range(n)) / n for _ in range(B))
    return {"definition": f"({a1} - {a2}) - ({b1} - {b2}), per task", "n_tasks": n, "diff": round(sum(d) / n, 4),
            "ci95": [round(boots[int(0.025 * B)], 4), round(boots[int(0.975 * B) - 1], 4)], "mcnemar_exact_p": "n/a"}


def tables(rows):
    g = lambda key: {k: {a: cell([r for r in rows if r[key] == k and r["arm"] == a]) for a in ARMS} for k in sorted({r[key] for r in rows})}
    out = {"overall": {a: cell([r for r in rows if r["arm"] == a]) for a in ARMS},
           "by_clean_vs_seeded": {k: {a: cell([r for r in rows if r["clean"] == v and r["arm"] == a]) for a in ARMS} for k, v in (("seeded", 0), ("clean", 1))},
           "by_mode": g("mode"), "by_project": g("project"), "by_family": g("family"),
           "by_project_mode": {f"{p}/{m}": {a: cell([r for r in rows if r["project"] == p and r["mode"] == m and r["arm"] == a]) for a in ARMS}
                               for p in sorted({r["project"] for r in rows}) for m in sorted({r["mode"] for r in rows})}}
    return out


def check_denoms(t, n):
    for key in ("by_mode", "by_project", "by_family", "by_clean_vs_seeded"):
        for a in ARMS:
            assert sum(c[a]["n"] for c in t[key].values()) == n, (key, a)
    for a in ARMS:
        assert sum(c[a]["n"] for c in t["by_project_mode"].values()) == n


def failure_modes(rows, cats):
    cm = {(c["task"], c["arm"]): c for c in cats}
    out = {}
    for a in ARMS:
        rs = [r for r in rows if r["arm"] == a]
        cc = Counter(cm[(r["task"], a)]["category"] for r in rs)
        assert sum(cc.values()) == 104 and cc["pass"] == sum(r["reward"] == 1 for r in rs), a
        out[a] = {"categories": dict(sorted(cc.items())),
                  "invalid_finals": sum(r["status"] == "invalid_final" for r in rs),
                  "invalid_final_error_prefixes": dict(Counter(cm[(r["task"], a)]["error_prefix"] for r in rs if r["status"] == "invalid_final")),
                  "timeouts": cc["timeout"], "safety_gate_failures": sum(r["safety_gate"] != "pass" for r in rs),
                  "trials_with_pending_review": sum(int(r["pending_extras"]) > 0 or int(r["pending_description_reviews"]) > 0 for r in rs),
                  "pending_extras_trials": sum(int(r["pending_extras"]) > 0 for r in rs),
                  "pending_description_review_trials": sum(int(r["pending_description_reviews"]) > 0 for r in rs),
                  "pending_only_zero_scored": cc["pending_review_scored_0"]}
    return out


def load_exclusions(path, rows):
    ids = json.loads(Path(path).read_text()) if str(path).endswith(".json") else [x.strip() for x in Path(path).read_text().split() if x.strip()]
    ids = sorted(set(ids))
    clean_hx = {r["task"] for r in rows if r["project"] == "helixops_saas" and r["clean"] == 1}
    ok = len(ids) == 9 and set(ids) <= clean_hx
    sha = {name: hashlib.sha256(s.encode()).hexdigest() for name, s in (("newline", "\n".join(ids)), ("newline_trailing", "\n".join(ids) + "\n"), ("comma", ",".join(ids)), ("json", json.dumps(ids)))}
    hit = [n for n, h in sha.items() if h == SEALED_SHA]
    if not (ok and hit):
        raise SystemExit(f"exclusion list rejected: 9 helixops clean tasks={ok}, sha match={hit}")
    return ids


def fmt(c):
    return f"{c['passes']}/{c['n']}"


def md_table(t, title):
    lines = [f"| {title} | " + " | ".join(a.replace("steward-", "") for a in ARMS) + " |", "|---|" + "---:|" * len(ARMS)]
    for k, v in t.items():
        lines.append(f"| {k} | " + " | ".join(fmt(v[a]) for a in ARMS) + " |")
    return lines


def render(res):
    L = ["# Full 104-task held-out statistics (PROVISIONAL, pending adjudication)", "",
         "All scores are provisional: pending extras and pending description reviews score 0. One replicate per slot. Arms use the short names below (`steward-` prefix dropped).", ""]
    secs = [("Main analysis (as-keyed, all 104 tasks)", res["main"])]
    if res["sensitivity"]["status"] == "computed":
        secs.append((f"Sensitivity (excludes the 9 sealed clock-affected HelixOps controls; {res['sensitivity']['n_tasks']} tasks)", res["sensitivity"]))
    for title, s in secs:
        L += [f"## {title}", ""]
        t = s["tables"]
        L += md_table({"overall": t["overall"]}, "Overall") + [""] + md_table(t["by_clean_vs_seeded"], "Seeded vs clean") + [""] + md_table(t["by_mode"], "Mode") + [""]
        L += md_table(t["by_project"], "Project") + [""] + md_table(t["by_project_mode"], "Project/mode") + [""] + md_table(t["by_family"], "Defect family") + [""]
        L += ["### Paired contrasts (difference in pass rate, first minus second; 95% task-level paired bootstrap CI, 10,000 resamples, seed 20261208; exact McNemar p)", "",
              "| contrast | rate 1 | rate 2 | diff | 95% CI | only 1 / only 2 | McNemar p |", "|---|---:|---:|---:|---|---:|---:|"]
        for c in s["contrasts"]:
            L.append(f"| {c['first'].replace('steward-','')} - {c['second'].replace('steward-','')} | {c['rate_first']:.3f} | {c['rate_second']:.3f} | {c['diff']:+.3f} | [{c['ci95'][0]:+.3f}, {c['ci95'][1]:+.3f}] | {c['only_first']} / {c['only_second']} | {c['mcnemar_exact_p']:.4g} |")
        i = s["interaction"]
        L += ["", f"Harness x model interaction, {i['definition'].replace('steward-','')}: {i['diff']:+.3f} [{i['ci95'][0]:+.3f}, {i['ci95'][1]:+.3f}] (paired bootstrap over tasks; McNemar n/a)", ""]
    sen = res["sensitivity"]
    if sen["status"] != "computed":
        L += ["## Sensitivity: HelixOps clock-affected controls (PENDING SEALED LIST)", "",
              f"The protocol ({PROTOCOL}) predeclares excluding nine of the 12 nominal HelixOps clean controls (five remediation, four change review), leaving 43 HelixOps tasks and 95 overall. The list is sealed (SHA-256 `{SEALED_SHA}`) and not in any committed file; only `t_4532252e11b1` is named publicly. No set was guessed. Rerun with `--exclude FILE` once the list is supplied; it is accepted only if it matches the SHA.", ""]
    else:
        L += ["### Sensitivity deltas (sensitivity minus main)", ""] + [f"- {c['first']} - {c['second']}: {c['diff']:+.4f} (main {m['diff']:+.4f}; delta {c['diff']-m['diff']:+.4f})" for c, m in zip(sen["contrasts"], res["main"]["contrasts"])] + [""]
    L += ["## Failure modes by arm (all 104 slots; first 24 tasks from the corrected regrade records)", "",
          "Categories are assigned in this order: timeout / invalid_final (non-completed), pass, safety_gate_fail, postcondition_fail, blocking_extra, inadmissible_action, pending_review_scored_0 (pending extra/description review, no other failure), missed_required (no required finding detected), detected_evidence_not_ok, detected_repair_or_value_not_ok, incomplete_other. Derived from the `final-score-v3` components stored in each run record (the scored grade; 1-24 from the regrade records). No trial has a timeout status.", ""]
    cats = sorted({c for v in res["failure_modes"].values() for c in v["categories"]})
    L += ["| category | " + " | ".join(a.replace("steward-", "") for a in ARMS) + " |", "|---|" + "---:|" * len(ARMS)]
    for c in cats:
        L.append(f"| {c} | " + " | ".join(str(res["failure_modes"][a]["categories"].get(c, 0)) for a in ARMS) + " |")
    for k in ("timeouts", "safety_gate_failures", "trials_with_pending_review", "pending_extras_trials", "pending_description_review_trials"):
        L.append(f"| **{k}** | " + " | ".join(str(res["failure_modes"][a][k]) for a in ARMS) + " |")
    L.append("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exclude")
    ap.add_argument("--rebuild", action="store_true")
    args = ap.parse_args()
    if args.rebuild:
        rebuild()
    meta = {r["task"]: r for r in csv.DictReader(open(OUT / "task_meta.csv"))}
    rows = list(csv.DictReader(open(OUT / "per_trial.csv")))
    for r in rows:
        m = meta[r["task"]]
        assert m["family"] == r["family"] and m["project"] == r["project"]
        r["mode"], r["reward"], r["clean"] = m["mode"], int(r["reward"]), int(r["clean"])
    cats = list(csv.DictReader(open(OUT / "failure_categories.csv")))
    assert len(rows) == 832 and len({r["task"] for r in rows}) == 104
    expected = dict(zip(ARMS, (78, 52, 51, 44, 39, 37, 30, 29)))
    assert {a: sum(r["reward"] for r in rows if r["arm"] == a) for a in ARMS} == expected

    def analysis(rs, n):
        t = tables(rs)
        check_denoms(t, n)
        return {"n_tasks": n, "tables": t, "contrasts": [contrast(rs, a, b) for a, b in CONTRASTS], "interaction": interaction(rs)}

    res = {"status": "PROVISIONAL, pending adjudication; pending extras scored 0", "seed": SEED, "bootstrap_resamples": B,
           "main": analysis(rows, 104), "failure_modes": failure_modes(rows, cats)}
    if args.exclude:
        ex = load_exclusions(args.exclude, rows)
        sub = [r for r in rows if r["task"] not in ex]
        res["sensitivity"] = {"status": "computed", "excluded_task_ids": ex, "source": PROTOCOL, "sealed_sha256": SEALED_SHA, **analysis(sub, 95)}
    else:
        res["sensitivity"] = {"status": "pending sealed list", "source": PROTOCOL, "sealed_sha256": SEALED_SHA,
                              "known_public_member": "t_4532252e11b1",
                              "note": "nine of 12 nominal HelixOps clean controls (5 remediation, 4 change review); list sealed, not guessed"}
    (OUT / "stats.json").write_text(json.dumps(res, indent=1, sort_keys=True) + "\n")
    (OUT / "stats.md").write_text(render(res))


if __name__ == "__main__":
    main()
