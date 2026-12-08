"""Write data/summary.md: per-arm tables behind ANALYSIS.md (run build.py first)."""
from __future__ import annotations

import csv
from collections import Counter, defaultdict
from pathlib import Path

DATA = Path(__file__).parent / "data"
ARMS = ["eager-luna", "selective-sol", "ci-rules", "selective-luna", "codex-sol", "codex-luna", "gx-only", "toolsonly-luna"]
T = list(csv.DictReader(open(DATA / "trials.csv")))
A = list(csv.DictReader(open(DATA / "actions.csv")))
C = list(csv.DictReader(open(DATA / "citations.csv")))
F = list(csv.DictReader(open(DATA / "funnel.csv")))
fl = lambda r, k: float(r[k]) if r.get(k) not in (None, "") else 0.0
n = lambda s: len([x for x in s.split("|") if x])


def table(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


def main():
    out = []
    N = len({r["task"] for r in T}); NS = len({r["task"] for r in T if r["clean"] == "0"}); NCL = N - NS
    NK = int(sum(fl(r, "n_required_kinds") for r in F if r["arm"] == "eager-luna"))
    g = defaultdict(list)
    for r in T:
        g[r["arm"]].append(r)
    rows = []
    for a in ARMS:
        x = g[a]; nc = [r for r in x if r["clean"] == "0"]; cl = [r for r in x if r["clean"] == "1"]
        rows.append([a, sum(r["reward"] == "1" for r in x), f"{sum(r['reward'] == '1' for r in nc)}/{NS}", f"{sum(r['reward'] == '1' for r in cl)}/{NCL}",
                     f"{int(sum(fl(r, 'detected') for r in nc))}/{NS}", f"{int(sum(fl(r, 'evidence_ok') for r in nc))}/{NS}", f"{int(sum(fl(r, 'complete') for r in nc))}/{NS}",
                     int(sum(fl(r, 'extras_pending') for r in x)), int(sum(fl(r, 'n_findings') for r in x))])
    out += ["## Outcomes", table(["arm", f"pass /{N}", "seeded tasks", "clean tasks", "required detected", "evidence kinds OK", "required complete", "pending extras", "findings"], rows)]
    rows = []
    for a in ARMS:
        row = [a]
        for st in ("0", "1"):
            x = [r for r in g[a] if r["stage"] == st]; nc = [r for r in x if r["clean"] == "0"]
            row += [f"{sum(r['reward'] == '1' for r in x)}/{len(x)}", f"{sum(r['reward'] == '1' for r in nc)}/{len(nc)}", f"{int(sum(fl(r, 'detected') for r in nc))}", f"{int(sum(fl(r, 'evidence_ok') for r in nc))}"]
        rows.append(row)
    out += ["\n## By stage (pass, seeded pass, seeded detected, seeded evidence-kinds OK)", table(["arm", "S0 pass", "S0 seeded", "S0 det", "S0 evid", "S1 pass", "S1 seeded", "S1 det", "S1 evid"], rows)]
    cg = defaultdict(Counter)
    for c in C:
        cg[c["arm"]][(c["cite_kind"], c["status"])] += 1
    rows = [[a, sum(v for (k, s), v in cg[a].items() if s == "resolved"), sum(cg[a].values()), dict(cg[a]) if a.startswith("codex") else ""] for a in ARMS]
    out += ["\n## Citation resolution", table(["arm", "resolved", "total", "detail (kind,status)"], rows)]
    rows = []
    for a in ARMS:
        x = g[a]
        rows.append([a, f"{sum(fl(r, 'actions') for r in x) / N:.1f}", f"{sum(fl(r, 'failed_actions') for r in x):.0f}", f"{sum(fl(r, 'protocol_rejections') for r in x):.0f}",
                     f"{sum(fl(r, 'final_rejections') for r in x):.0f}", f"{sum(fl(r, 'repeated_actions') for r in x):.0f}", sum(r['status'] == 'invalid_final' for r in x),
                     f"{sum(fl(r, 'cost_usd') for r in x) / N:.4f}", f"{sum(fl(r, 'lm_calls') for r in x) / N:.1f}", f"{sum(fl(r, 'agent_seconds') for r in x) / N:.1f}"])
    out += [f"\n## Effort, errors, cost (per-trial means; counts are totals over {N} trials)",
            table(["arm", "tool/shell calls", "failed calls", "rejected replies", "validator-rejected finals", "repeated calls", "invalid final", "USD", "model calls", "agent s"], rows)]
    ag = defaultdict(Counter)
    for r in A:
        ag[r["arm"]][r["activity"]] += 1
    acts = ["inspect_catalog", "read_sql_lineage", "query_profile", "propose_edit", "verify", "setup_other"]
    rows = [[a] + [f"{100 * ag[a][k] / sum(ag[a].values()):.0f}%" for k in acts] + [sum(ag[a].values())] for a in ARMS]
    out += ["\n## Effort distribution (% of actions)", table(["arm"] + acts + ["n actions"], rows)]
    fg = defaultdict(list)
    for r in F:
        if r["clean"] == "0":
            fg[r["arm"]].append(r)
    rows = [[a, sum(fl(r, "n_required_kinds") for r in fg[a]).__int__()] + [sum(n(r[k]) for r in fg[a]) for k in ("preloaded_kinds", "obtained_kinds", "cited_kinds", "matched_cited_kinds")] for a in ARMS]
    out += [f"\n## Required-evidence-kind funnel ({NK} required kinds over {NS} seeded tasks)", table(["arm", "required", "preloaded", "obtained/seen", "cited+verified", "in matched finding"], rows)]
    cat = Counter((r["arm"], r["failure_category"]) for r in T if r["reward"] == "0")
    cats = sorted({c for _, c in cat})
    out += ["\n## Failure categories (count of failed trials)", table(["arm"] + cats, [[a] + [cat[(a, c)] or "" for c in cats] for a in ARMS])]
    (DATA / "summary.md").write_text("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
