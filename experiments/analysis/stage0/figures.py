"""Render the stage-0 and stage-1 trajectory figures from data/*.csv (run build.py first).

    uv run --group report python -m experiments.analysis.stage0.figures
"""
from __future__ import annotations

import csv
import re
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

HERE = Path(__file__).parent
DATA, FIGS = HERE / "data", HERE / "figures"
ARMS = ["eager-luna", "selective-sol", "ci-rules", "selective-luna", "codex-sol", "codex-luna", "gx-only", "toolsonly-luna"]
COLOR = {"eager-luna": "#1f5fa8", "selective-sol": "#3f8fd2", "selective-luna": "#8dbbe6", "toolsonly-luna": "#c4dbf2",
         "codex-sol": "#d9531e", "codex-luna": "#f2a07a", "ci-rules": "#777777", "gx-only": "#b5b5b5"}
ACT = ["inspect_catalog", "read_sql_lineage", "query_profile", "propose_edit", "verify", "setup_other"]
ACT_LABEL = {"inspect_catalog": "inspect catalog / metadata / history", "read_sql_lineage": "read SQL / lineage / manifest",
             "query_profile": "query / profile warehouse", "propose_edit": "propose / edit (final plan)", "verify": "verify",
             "setup_other": "setup / other (incl. rejected replies)"}
ACT_COLOR = dict(zip(ACT, ["#4c78a8", "#72b7b2", "#f58518", "#54a24b", "#b279a2", "#bab0ac"]))
TRIALS = list(csv.DictReader(open(DATA / "trials.csv")))
ACTIONS = list(csv.DictReader(open(DATA / "actions.csv")))
FUNNEL = list(csv.DictReader(open(DATA / "funnel.csv")))
CITES = list(csv.DictReader(open(DATA / "citations.csv")))
f = lambda r, k: float(r[k]) if r.get(k) not in (None, "") else 0.0
N = len({r["task"] for r in TRIALS})
NS = len({r["task"] for r in TRIALS if r["clean"] == "0"})
NK = int(sum(f(r, "n_required_kinds") for r in FUNNEL if r["arm"] == "eager-luna"))
NOTE = f"stages 0+1: provisional, n={N} tasks ({NS} seeded), 1 replicate, pre-adjudication, pre-verifier-fix"


def by_arm(rows):
    d = defaultdict(list)
    for r in rows:
        d[r["arm"]].append(r)
    return d


def save(fig, name, note=True):
    FIGS.mkdir(exist_ok=True)
    if note:
        fig.text(0.995, 0.005, NOTE, ha="right", va="bottom", fontsize=6.5, color="#666")
    fig.savefig(FIGS / name, dpi=130, bbox_inches="tight")
    plt.close(fig)


OUTCOME = ["pass", "pending only (unadjudicated)", "detected, value mismatch", "detected, required evidence kinds not verified",
           "wrong asset / field / family", "no finding on the target", "invalid final"]
OUT_COLOR = ["#3a9a4a", "#b9d97a", "#e3c14a", "#e8833a", "#c0504d", "#7a7a7a", "#2b2b2b"]
CAT_TO_OUT = {"pass": 0, "pending_extras": 1, "pending_description_review": 1, "value_mismatch": 2, "evidence_kinds_incomplete": 3,
              "wrong_asset": 4, "wrong_field": 4, "wrong_family_label": 4, "right_target_wrong_value_or_evidence": 3,
              "missed_no_finding": 5, "invalid_final": 6, "extra_on_clean": 4, "forbidden_write": 4, "other": 4}


MECH_ARMS = ["eager-luna", "selective-sol", "selective-luna", "codex-sol", "codex-luna"]
MECH_LABEL = {"eager-luna": "eager-Luna", "selective-sol": "selective-Sol", "selective-luna": "selective-Luna",
              "codex-sol": "Codex-Sol", "codex-luna": "Codex-Luna"}
MECH_OUTCOME = ["pass", "pending only", "value mismatch", "required evidence\nkinds not verified",
                "wrong asset /\nfield / family", "no finding on the target", "invalid final"]
MECH_OUT_COLOR = ["#4c9a5a", "#a9d18e", "#e6c35c", "#e8883a", "#c44e52", "#9a9a9a", "#3b3b3b"]
MECH_CITE = [("resolved", "resolved", "#4c9a5a"), ("exists", "file exists, quoted\nexcerpt not found", "#e6c35c"),
             ("unresolved", "command not replayable", "#c44e52")]
MECH_STAGES = [("required by the key", "n_required_kinds", "#d4d4d4"),
               ("obtained (steward) /\nseen (Codex)", "obtained_kinds", "#9ecae1"),
               ("resolved citation,\nany finding", "cited_kinds", "#4292c6"),
               ("resolved citation,\nmatched finding", "matched_cited_kinds", "#08519c")]
REPORT_FIGS = HERE.parents[2] / "writeups/final_report/report/figures"


def mechanism_data():
    arms = MECH_ARMS
    g = by_arm([r for r in TRIALS if r["clean"] == "0"])
    outcome = {name: [sum(CAT_TO_OUT[r["failure_category"]] == i for r in g[a]) for a in arms] for i, name in enumerate(MECH_OUTCOME)}
    cg = by_arm(CITES)
    cites = {st: [(sum(c["status"] == st for c in cg[a]), len(cg[a])) for a in arms] for st, _, _ in MECH_CITE}
    fg = by_arm([r for r in FUNNEL if r["clean"] == "0"])
    n = lambda s: len([x for x in s.split("|") if x])
    kinds = {key: [int(sum(f(r, key) if key == "n_required_kinds" else n(r[key]) for r in fg[a])) for a in arms] for _, key, _ in MECH_STAGES}
    return outcome, cites, kinds


def fig_mechanism():
    outcome, cites, kinds = mechanism_data()
    arms = [MECH_LABEL[a] for a in MECH_ARMS]
    y = np.arange(len(arms))
    rc = {"font.size": 8, "axes.edgecolor": "#444", "axes.linewidth": 0.6, "xtick.color": "#333", "ytick.color": "#333",
          "xtick.major.width": 0.6, "ytick.major.width": 0.6, "xtick.major.size": 2.5, "ytick.major.size": 0, "legend.frameon": False}
    with plt.rc_context(rc):
        fig = plt.figure(figsize=(7.0, 6.9))
        gs = fig.add_gridspec(3, 1, height_ratios=[1, 1, 1.25], hspace=0.55, left=0.13, right=0.765, top=0.965, bottom=0.07)
        ax = [fig.add_subplot(gs[i]) for i in range(3)]

        def stacked(a, series, labels, colors, total, text):
            left = np.zeros(len(arms))
            for vals, lab, col, txt in zip(series, labels, colors, text):
                vals = np.asarray(vals, dtype=float)
                a.barh(y, vals, left=left, height=0.68, color=col, label=lab, edgecolor="white", linewidth=0.6, zorder=2)
                dark = sum(int(col[i:i + 2], 16) * w for i, w in ((1, 0.299), (3, 0.587), (5, 0.114))) < 150
                for yi, (v, l, t) in enumerate(zip(vals, left, txt)):
                    if v:
                        a.text(l + v / 2, yi, t, ha="center", va="center", fontsize=7, color="white" if dark else "#222", zorder=3)
                left += vals
            a.set_yticks(y, arms)
            a.invert_yaxis()
            a.set_xlim(0, total)
            a.grid(axis="x", color="#e3e3e3", lw=0.5, zorder=0)
            a.legend(loc="center left", bbox_to_anchor=(1.02, 0.5), fontsize=7, handlelength=1.1, handleheight=0.9,
                     labelspacing=0.45, borderaxespad=0)

        series = list(outcome.values())
        stacked(ax[0], series, MECH_OUTCOME, MECH_OUT_COLOR, NS, [[str(v) for v in s] for s in series])
        ax[0].set_xticks(range(0, NS + 1, 2))
        ax[0].set_xlabel(f"seeded tasks (of {NS})")
        cs = list(cites.values())
        stacked(ax[1], [[100 * v / t for v, t in s] for s in cs], [lab for _, lab, _ in MECH_CITE], [c for _, _, c in MECH_CITE], 100,
                [[f"{v}/{t}" for v, t in s] for s in cs])
        ax[1].set_xticks(range(0, 101, 20))
        ax[1].set_xlabel(f"% of the arm's cited items (all {N} tasks)")
        w = 0.2
        for k, (lab, key, col) in enumerate(MECH_STAGES):
            xs = y + (k - 1.5) * w
            ax[2].bar(xs, kinds[key], w * 0.92, color=col, label=lab, zorder=2)
            for xi, v in zip(xs, kinds[key]):
                ax[2].text(xi, v + 1, str(v), ha="center", va="bottom", fontsize=6.5, color="#333")
        ax[2].set_xticks(y, arms, fontsize=7.5)
        ax[2].tick_params(axis="x", length=0)
        ax[2].set_ylim(0, 80)
        ax[2].set_yticks(range(0, 81, 20))
        ax[2].tick_params(axis="y", length=2.5)
        ax[2].set_ylabel(f"(task, kind) pairs\n({NK} over {NS} seeded tasks)")
        ax[2].grid(axis="y", color="#e3e3e3", lw=0.5, zorder=0)
        ax[2].legend(loc="center left", bbox_to_anchor=(1.02, 0.5), fontsize=7, handlelength=1.1, handleheight=0.9,
                     labelspacing=0.6, borderaxespad=0)
        for a_, letter in zip(ax, "abc"):
            a_.spines[["top", "right"]].set_visible(False)
            a_.set_axisbelow(True)
            a_.text(-0.17, 1.04, f"({letter})", transform=a_.transAxes, fontsize=9, fontweight="bold", va="bottom")
        FIGS.mkdir(exist_ok=True)
        REPORT_FIGS.mkdir(exist_ok=True)
        fig.savefig(FIGS / "fig0_mechanism.png", dpi=300)
        fig.savefig(REPORT_FIGS / "fig0_mechanism.png", dpi=300)
        fig.savefig(REPORT_FIGS / "fig0_mechanism.pdf")
        plt.close(fig)


def fig_effort():
    g = by_arm(ACTIONS)
    fig, ax = plt.subplots(figsize=(10, 4.3))
    left = np.zeros(len(ARMS))
    tr = by_arm(TRIALS)
    for a_ in ACT:
        vals = []
        for a in ARMS:
            c = Counter(r["activity"] for r in g[a])
            vals.append(100 * c[a_] / max(1, sum(c.values())))
        ax.barh(ARMS, vals, left=left, color=ACT_COLOR[a_], label=ACT_LABEL[a_])
        left += np.array(vals)
    for y, a in enumerate(ARMS):
        n = len(g[a]) / N
        extra = f" | {np.mean([f(r, 'preloaded_items') for r in tr[a]]):.0f} items preloaded" if a == "eager-luna" else ""
        ax.text(101, y, f"{n:.1f} actions/trial{extra}", va="center", fontsize=7.5)
    ax.invert_yaxis(); ax.set_xlim(0, 100); ax.set_xlabel(f"% of agent actions ({N} trials per arm; final plan counts as 'propose')")
    ax.legend(fontsize=7, loc="upper center", bbox_to_anchor=(0.45, -0.18), ncol=3)
    ax.set_title("Effort distribution by activity (first-match classifier over raw actions)", fontsize=10)
    save(fig, "fig1_effort.png")


def fig_tools():
    sg = by_arm([r for r in ACTIONS if r["kind"] == "tool"])
    cg = by_arm([r for r in ACTIONS if r["kind"] == "shell"])
    stew = ["eager-luna", "selective-sol", "selective-luna", "toolsonly-luna"]
    tools = sorted({r["name"] for a in stew for r in sg[a]}, key=lambda t: -sum(r["name"] == t for a in stew for r in sg[a]))
    M1 = np.array([[sum(r["name"] == t for r in sg[a]) / N for a in stew] for t in tools])
    pats = Counter()
    for a in ("codex-sol", "codex-luna"):
        for r in cg[a]:
            for p in set(r["name"].split(",")):
                pats[p] += 1
    progs = [p for p, _ in pats.most_common(12) if p not in ("?",)]
    cx = ["codex-sol", "codex-luna"]
    M2 = np.array([[sum(p in set(r["name"].split(",")) for r in cg[a]) / N for a in cx] for p in progs])
    det = by_arm([r for r in ACTIONS if r["kind"] == "stage"])
    dn = ["ci-rules", "gx-only"]
    stages = [s for s, _ in Counter(r["name"] for a in dn for r in det[a]).most_common(10)]
    M3 = np.array([[sum(r["name"] == s for r in det[a]) / N for a in dn] for s in stages])
    fig, ax = plt.subplots(1, 3, figsize=(15, 5.4), gridspec_kw={"width_ratios": [4, 2, 2], "wspace": 1.1})
    for a, M, rows, cols, ttl in ((ax[0], M1, tools, stew, "steward tool calls / trial"), (ax[1], M2, progs, cx, "Codex shell programs / trial\n(a call counts once per program)"),
                                  (ax[2], M3, stages, dn, "deterministic stages / trial")):
        im = a.imshow(M, cmap="Blues", aspect="auto", vmin=0, vmax=max(M.max(), 1))
        a.set_xticks(range(len(cols))); a.set_xticklabels(cols, rotation=30, ha="right", fontsize=8)
        a.set_yticks(range(len(rows))); a.set_yticklabels(rows, fontsize=8); a.set_title(ttl, fontsize=9)
        for i in range(M.shape[0]):
            for j in range(M.shape[1]):
                a.text(j, i, f"{M[i, j]:.1f}" if M[i, j] else "·", ha="center", va="center", fontsize=7.5,
                       color="white" if M[i, j] > M.max() * 0.55 else "black")
    fig.suptitle("Tool / command usage (mean calls per trial)", fontsize=11)
    save(fig, "fig2_tool_usage.png")


def fig_funnel():
    tr = by_arm([r for r in TRIALS if r["clean"] == "0"])
    fg = by_arm([r for r in FUNNEL if r["clean"] == "0"])
    n = lambda s: len([x for x in s.split("|") if x])
    fig, ax = plt.subplots(1, 2, figsize=(14, 4.6))
    x = np.arange(len(ARMS)); w = 0.2
    stages = [("preloaded by harness", "preloaded_kinds", "#fdd49e"), ("obtained / seen", "obtained_kinds", "#9ecae1"),
              ("cited & verified", "cited_kinds", "#4292c6"), ("cited & verified in matched finding", "matched_cited_kinds", "#08519c")]
    for k, (lab, key, col) in enumerate(stages):
        vals = [100 * sum(n(r[key]) for r in fg[a]) / sum(f(r, "n_required_kinds") for r in fg[a]) for a in ARMS]
        ax[0].bar(x + (k - 1.5) * w, vals, w, label=lab, color=col)
    ax[0].set_xticks(x); ax[0].set_xticklabels(ARMS, rotation=25, fontsize=8); ax[0].set_ylabel(f"% of required evidence kinds ({NK} over {NS} tasks)")
    ax[0].legend(fontsize=7); ax[0].set_title("Evidence funnel", fontsize=10)
    comps = [("required finding complete (trial may still fail)", "#3a9a4a"), ("detected, not complete", "#e8833a"), ("optional-supported extras", "#9ecae1"),
             ("pending extras", "#e3c14a"), ("other unmatched findings", "#c0504d")]
    left = np.zeros(len(ARMS))
    rowsv = []
    for a in ARMS:
        T = tr[a]
        comp = sum(f(r, "complete") for r in T); det = sum(f(r, "detected") for r in T) - comp
        opt = sum(f(r, "extras_optional") for r in T); pen = sum(f(r, "extras_pending") for r in T)
        tot = sum(f(r, "n_findings") for r in T)
        rowsv.append([comp, det, opt, pen, max(0, tot - comp - det - opt - pen)])
    rowsv = np.array(rowsv)
    for i, (lab, col) in enumerate(comps):
        ax[1].barh(ARMS, rowsv[:, i], left=left, color=col, label=lab)
        for y, (v, l) in enumerate(zip(rowsv[:, i], left)):
            if v:
                ax[1].text(l + v / 2, y, int(v), ha="center", va="center", fontsize=7.5)
        left += rowsv[:, i]
    ax[1].invert_yaxis(); ax[1].legend(fontsize=7); ax[1].set_title(f"Findings emitted on the {NS} seeded tasks, by grader outcome", fontsize=10)
    ax[1].set_xlabel(f"findings ({NS} tasks)")
    save(fig, "fig3_funnel.png")


def fig_errors():
    tr = by_arm(TRIALS)
    metrics = [("failed_actions", "failed commands / tool results", "#c0504d"), ("protocol_rejections", "rejected replies (protocol)", "#e8833a"),
               ("final_rejections", "final plan rejected by validator", "#4c78a8"), ("repeated_actions", "repeated identical calls", "#999999")]
    fig, ax = plt.subplots(figsize=(11, 4))
    x = np.arange(len(ARMS)); w = 0.2
    for k, (key, lab, col) in enumerate(metrics):
        vals = [sum(f(r, key) for r in tr[a]) for a in ARMS]
        ax.bar(x + (k - 1.5) * w, vals, w, color=col, label=lab)
        for xi, v in zip(x, vals):
            if v:
                ax.text(xi + (k - 1.5) * w, v + 0.5, int(v), ha="center", fontsize=7)
    for xi, a in zip(x, ARMS):
        inv = sum(r["status"] == "invalid_final" for r in tr[a])
        if inv:
            ax.text(xi, -6, f"{inv} invalid final", ha="center", fontsize=7.5, color="#2b2b2b")
    ax.set_xticks(x); ax.set_xticklabels(ARMS, rotation=20, fontsize=8); ax.set_ylabel(f"count over {N} trials"); ax.legend(fontsize=7)
    ax.set_title("Errors, rejections and repeats", fontsize=10)
    save(fig, "fig4_errors.png")


def fig_matrix():
    stage_of = {r["task"]: r["stage"] for r in TRIALS}
    tasks = sorted({r["task"] for r in TRIALS}, key=lambda t: (stage_of[t], next(r for r in TRIALS if r["task"] == t)["clean"] == "0", t))
    cell = {(r["task"], r["arm"]): r for r in TRIALS}
    short = {"pass": "pass", "pending_extras": "pend\nextra", "pending_description_review": "pend\ndesc", "value_mismatch": "value\nmism.",
             "evidence_kinds_incomplete": "evid\nkinds", "wrong_asset": "wrong\nasset", "wrong_field": "wrong\nfield", "wrong_family_label": "wrong\nfamily",
             "right_target_wrong_value_or_evidence": "target,\nvalue/evid", "missed_no_finding": "missed", "invalid_final": "invalid\nfinal",
             "extra_on_clean": "extra on\nclean", "forbidden_write": "forbidden\nwrite", "other": "other"}
    fig, ax = plt.subplots(figsize=(11, 0.42 * len(tasks) + 2.2))
    M = np.zeros((len(tasks), len(ARMS)))
    for i, t in enumerate(tasks):
        for j, a in enumerate(ARMS):
            M[i, j] = CAT_TO_OUT[cell[(t, a)]["failure_category"]]
    from matplotlib.colors import ListedColormap
    ax.imshow(M, cmap=ListedColormap(OUT_COLOR), vmin=0, vmax=len(OUT_COLOR) - 1, aspect="auto")
    for i, t in enumerate(tasks):
        for j, a in enumerate(ARMS):
            c = cell[(t, a)]
            ax.text(j, i, short[c["failure_category"]], ha="center", va="center", fontsize=5.5, color="white" if M[i, j] in (0, 3, 4, 5, 6) else "black")
    labels = [f"S{stage_of[t]} {t[:10]}  {next(r for r in TRIALS if r['task'] == t)['family'][:22]}{' (clean)' if next(r for r in TRIALS if r['task'] == t)['clean'] == '1' else ''}" for t in tasks]
    ax.set_yticks(range(len(tasks))); ax.set_yticklabels(labels, fontsize=8)
    ax.set_xticks(range(len(ARMS))); ax.set_xticklabels([f"{a}\n{sum(cell[(t, a)]['reward'] == '1' for t in tasks)}/{N}" for a in ARMS], fontsize=8)
    ax.xaxis.tick_top()
    import matplotlib.patches as mp
    ax.legend(handles=[mp.Patch(color=c, label=l) for c, l in zip(OUT_COLOR, OUTCOME)], fontsize=7, loc="upper center", bbox_to_anchor=(0.5, -0.02), ncol=3)
    ax.set_title("Per-task outcome matrix with failure category (first-match classifier over grade.json)", fontsize=10, pad=34)
    save(fig, "fig5_outcome_matrix.png")


def fig_stages():
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.2), sharey=True)
    for a_, (key, ttl) in zip(ax, (("detected", "required finding detected"), ("evidence_ok", "required evidence kinds verified"), ("complete", "required finding complete"))):
        for k, st in enumerate(("0", "1")):
            vals = []
            for a in ARMS:
                T = [r for r in TRIALS if r["arm"] == a and r["clean"] == "0" and r["stage"] == st]
                vals.append(100 * sum(f(r, key) for r in T) / len(T))
            a_.bar(np.arange(len(ARMS)) + (k - 0.5) * 0.4, vals, 0.4, color=["#9ecae1", "#08519c"][k], label=f"stage {st} ({len(T)} seeded)")
        a_.set_xticks(range(len(ARMS))); a_.set_xticklabels(ARMS, rotation=35, ha="right", fontsize=8); a_.set_title(ttl, fontsize=10)
    ax[0].set_ylabel("% of seeded tasks"); ax[0].legend(fontsize=8)
    fig.suptitle("Does 'detect equal, verify differs' replicate in stage 1?", fontsize=11)
    save(fig, "fig7_stage_replication.png")


def fig_cost():
    tr = by_arm(TRIALS)
    fig, ax = plt.subplots(1, 3, figsize=(14, 4.2))
    for a_, key, lab in ((ax[0], "cost_usd", "mean cost per trial (USD, log)"), (ax[1], "agent_seconds", "mean agent seconds per trial"),
                         (ax[2], "lm_calls", "mean model calls per trial")):
        for a in ARMS:
            T = tr[a]
            xv = np.mean([f(r, key) for r in T]); yv = sum(r["reward"] == "1" for r in T)
            xv = max(xv, 3e-4) if key == "cost_usd" else xv
            a_.scatter(xv, yv, s=90, color=COLOR[a], edgecolor="k", zorder=3)
            a_.annotate(a, (xv, yv), textcoords="offset points", xytext=(5, 4), fontsize=7.5)
        a_.set_xlabel(lab); a_.set_ylabel(f"passes / {N}"); a_.grid(alpha=0.3)
    ax[0].set_xscale("log")
    ax[0].text(0.02, 0.04, "deterministic arms plotted at $0 → floor 3e-4", transform=ax[0].transAxes, fontsize=6.5, color="#555")
    fig.suptitle("Cost, time and calls vs success (one point per arm; 1 replicate)", fontsize=11)
    save(fig, "fig6_cost_time.png")


if __name__ == "__main__":
    for fn in (fig_mechanism, fig_effort, fig_tools, fig_funnel, fig_errors, fig_matrix, fig_cost, fig_stages):
        fn()
    print("figures ->", FIGS)
