"""Full-104 token-cost table rows and actions-vs-score figure from per_trial.csv and the committed trajectories.

Steward cached input comes from trusted/lm/ledger.jsonl cached_tokens (provider prompt caching); per_trial.csv carries
cached tokens only for Codex, whose run records report them. The exploratory eager- and tools-only-Sol arms (post-hoc, added
after unblinding) come from experiments/results_final/full104_sol_ablation/per_trial.csv and their archived trial records, and
are drawn with hollow markers.
"""
import csv
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from experiments.analysis.full104 import tool_usage as tu  # noqa: E402

OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)
SOL_ABLATION = ROOT / "experiments/results_final/full104_sol_ablation"
EXPLORATORY = ["steward-eager-sol", "steward-toolsonly-sol"]
ARMS = ["steward-eager-luna", "steward-selective-luna", "steward-toolsonly-luna", "codex-luna", "steward-selective-sol", *EXPLORATORY, "codex-sol"]
LABEL = {"steward-eager-luna": "eager-Luna", "steward-selective-luna": "selective-Luna", "steward-toolsonly-luna": "tools-only-Luna",
         "codex-luna": "Codex-Luna", "steward-selective-sol": "selective-Sol", "codex-sol": "Codex-Sol",
         "steward-eager-sol": "eager-Sol\u2020", "steward-toolsonly-sol": "tools-only-Sol\u2020"}
COLOR = {"steward-eager-luna": "tab:cyan", "steward-selective-luna": "tab:blue", "steward-toolsonly-luna": "tab:purple",
         "codex-luna": "tab:orange", "steward-selective-sol": "navy", "codex-sol": "tab:red",
         "steward-eager-sol": "navy", "steward-toolsonly-sol": "navy"}
MARKER = {"steward-eager-sol": "D", "steward-toolsonly-sol": "p"}


def marker(arm):
    return MARKER.get(arm, "s" if arm.startswith("steward") else "^")


def face(arm):
    return dict(facecolors="white", edgecolors=COLOR[arm]) if arm in EXPLORATORY else dict(color=COLOR[arm])


trials = {(r["arm"], r["task"]): r for r in csv.DictReader(open(ROOT / "experiments/results_final/full104/per_trial.csv"))}
sol_rows = list(csv.DictReader(open(SOL_ABLATION / "per_trial.csv")))
if {r["arm"] for r in sol_rows} != set(EXPLORATORY) or any(r["arm"] in EXPLORATORY for r in trials.values()):
    raise ValueError("full104_sol_ablation/per_trial.csv must hold exactly the exploratory arms, which full104 must not contain")
slots = list(tu.slot_dirs())
for r in sol_rows:
    run, rel = r["source"].split("/", 1)
    trial = tu.RF / run / "trials" / rel
    if json.loads((trial / "run_record.json").read_text())["run_id"] != r["run_id"]:
        raise ValueError(f"run_id mismatch for {r['source']}")
    trials[(r["arm"], r["task"])] = r
    slots.append((r["arm"], r["task"], trial))
actions = {}
ledger_cached = {}
for arm, task, trial in slots:
    if arm in ARMS:
        calls, _ = tu.trial_calls(arm, trial)
        actions[(arm, task)] = sum(v for k, v in calls.items() if not k.startswith("shell:"))
        if arm.startswith("steward"):
            ledger_cached[(arm, task)] = sum(int(row.get("cached_tokens") or 0) for row in tu.ledger(trial))


def num(x):
    return float(x) if x not in ("", "None", None) else None


stats = {}
for arm in ARMS:
    rs = [(actions[(a, t)], int(r["reward"]), r) for (a, t), r in trials.items() if a == arm]
    keys = [(a, t) for (a, t) in trials if a == arm]
    n = len(rs)
    passes = sum(x[1] for x in rs)
    inp = sum(num(r["input_tokens"]) for *_, r in rs) / n
    if arm.startswith("steward"):
        cached = sum(ledger_cached[key] for key in keys) / n
    else:
        cached = sum(num(r["cached_tokens"]) or 0 for *_, r in rs) / n
    out = sum(num(r["output_tokens"]) for *_, r in rs) / n
    turns = [num(r["model_calls"]) for *_, r in rs if num(r["model_calls"]) is not None]
    costed = [(num(r["cost_usd"]), int(r["reward"])) for *_, r in rs if num(r["cost_usd"]) is not None]
    stats[arm] = dict(tok_mean=inp + out, n=n, passes=passes, inp=inp, cached=cached, out=out, turns=sum(turns) / len(turns), turns_n=len(turns),
                      actions=sum(x[0] for x in rs) / n, tok_per_pass=(inp + out) * n / passes,
                      usd_per_pass=sum(c for c, _ in costed) / sum(p for _, p in costed), cost_n=len(costed),
                      pts=[(x[0], x[1]) for x in rs], tok=[(num(r["input_tokens"]) + num(r["output_tokens"]), int(r["reward"])) for *_, r in rs])

sol_summary = json.loads((SOL_ABLATION / "summary.json").read_text())["arms_summary"]
for arm in EXPLORATORY:
    ref = sol_summary[arm]
    if (stats[arm]["passes"], round(stats[arm]["actions"], 3), round(stats[arm]["tok_per_pass"], 1), round(stats[arm]["cached"], 1)) != \
            (ref["passes"], ref["actions_mean"], ref["tokens_per_pass"], ref["cached_tokens_mean"]):
        raise ValueError(f"{arm}: recomputed passes/actions/tokens disagree with full104_sol_ablation/summary.json")

for arm in ARMS:
    s = stats[arm]
    star = "*" if s["turns_n"] < s["n"] else ""
    print(f"\\texttt{{{arm}}} & {s['passes']} & {s['inp'] / 1000:.1f} & {s['cached'] / 1000:.1f} & {s['out'] / 1000:.2f} & "
          f"{s['turns']:.1f}{star} & {s['actions']:.1f} & {s['tok_per_pass'] / 1000:.0f} & {100 * s['usd_per_pass']:.2f}{star} \\\\")
    pa = sorted(x for x, w in s["pts"] if w); fa = sorted(x for x, w in s["pts"] if not w)
    print(f"   {LABEL[arm]}: {len(pa)}/{s['n']} passed, median actions passed {np.median(pa):g}, failed {np.median(fa):g}")

def kfmt(v):
    return f"{v / 1e6:.2g}M" if v >= 1e6 else f"{v / 1000:.0f}k" if v >= 1e4 else f"{v / 1000:.1f}k".replace(".0k", "k")


def score_figure(tokens):
    key, mean = ("tok", "tok_mean") if tokens else ("pts", "actions")
    fig = plt.figure(figsize=(5.5, 6.8))
    gs = fig.add_gridspec(2, 1, height_ratios=[1.15, 2.9], hspace=0.27)
    sub = gs[1].subgridspec(len(ARMS), 1, hspace=0.14)
    fig.subplots_adjust(left=0.25, right=0.74 if tokens else 0.775, top=0.97, bottom=0.055)
    a1 = fig.add_subplot(gs[0])
    p1 = a1.get_position(); a1.set_position([0.12, p1.y0, 0.86, p1.height])
    for arm in ARMS:
        s = stats[arm]
        a1.scatter(s[mean], 100 * s["passes"] / s["n"], s=50 if arm in EXPLORATORY else 45, marker=marker(arm), zorder=3,
                   linewidths=1.2 if arm in EXPLORATORY else None, **face(arm))
        dx, dy, ha = {"steward-eager-luna": (2, 13, "left"), "steward-selective-luna": (7, -2, "left"), "steward-selective-sol": (-8, 0, "right"),
                      "steward-toolsonly-luna": (6, -3, "left"), "codex-luna": (6, -11, "left"), "steward-eager-sol": (-8, 0, "right"),
                      "steward-toolsonly-sol": (0, 13, "center")}.get(arm, (6, 0, "left"))
        if tokens:
            dx, dy, ha = {"steward-eager-luna": (0, -15, "center"), "steward-selective-luna": (2, 14, "center"), "steward-toolsonly-luna": (6, 0, "left"),
                          "codex-luna": (6, 0, "left"), "steward-selective-sol": (0, 13, "center"), "codex-sol": (7, 0, "left"),
                          "steward-eager-sol": (-8, -4, "right"), "steward-toolsonly-sol": (7, 0, "left")}[arm]
        a1.annotate(f"{LABEL[arm]}\n{s['tok_per_pass'] / 1000:.0f}k tokens/pass", (s[mean], 100 * s["passes"] / s["n"]),
                    textcoords="offset points", xytext=(dx, dy), fontsize=7, ha=ha, va="center", linespacing=1.0)
    if tokens:
        a1.set_xscale("log"); a1.set_xlim(2.5e4, 6e5); a1.set_ylim(17, 93); a1.set_xticks([3e4, 5e4, 1e5, 2e5, 5e5])
        a1.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: kfmt(v)))
        a1.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
        a1.set_xlabel("mean tokens (input + output) per task, log scale", fontsize=7.5)
    else:
        a1.set_xlim(-1, 27); a1.set_ylim(17, 93)
        a1.set_xlabel("mean actions (tool calls) per task", fontsize=7.5)
    a1.set_ylabel("tasks passed (%, of 104)", fontsize=7.5)
    a1.set_title("(a) Per arm: effort vs. score (top-left is best)", fontsize=8)
    a1.tick_params(labelsize=7); a1.grid(alpha=0.3, lw=0.5)
    rng = np.random.default_rng(0)
    xmax = max(x for s in stats.values() for x, _ in s[key])
    xmin = min(x for s in stats.values() for x, _ in s[key])
    axes = []
    iqr = {}
    for i, arm in enumerate(ARMS):
        ax = fig.add_subplot(sub[i], sharex=axes[0] if axes else None)
        axes.append(ax)
        pts = np.array(stats[arm][key], dtype=float)
        x = pts[:, 0] if tokens else pts[:, 0] + rng.uniform(-0.25, 0.25, len(pts))
        y = pts[:, 1] + rng.uniform(-0.3, 0.3, len(pts))
        if arm in EXPLORATORY:
            ax.scatter(x, y, s=9, facecolors="none", edgecolors=COLOR[arm], alpha=0.6, lw=0.6, marker=marker(arm))
        else:
            ax.scatter(x, y, s=8, color=COLOR[arm], alpha=0.45, lw=0, marker=marker(arm))
        for w in (0, 1):
            band = pts[pts[:, 1] == w, 0]
            p10, q1, med, q3, p90 = np.percentile(band, [10, 25, 50, 75, 90])
            ax.plot([p10, q1], [w, w], color="black", lw=0.7, alpha=0.8)
            ax.plot([q3, p90], [w, w], color="black", lw=0.7, alpha=0.8)
            ax.plot([p10, p10], [w - 0.08, w + 0.08], color="black", lw=0.7, alpha=0.8)
            ax.plot([p90, p90], [w - 0.08, w + 0.08], color="black", lw=0.7, alpha=0.8)
            ax.add_patch(plt.Rectangle((q1, w - 0.15), max(q3 - q1, 0.02 * q1 if tokens else 0.15), 0.3, fc="dimgray", ec="black", lw=0.6, alpha=0.35, zorder=3))
            ax.plot([med, med], [w - 0.42, w + 0.42], color="black", lw=1.1, zorder=4)
            zero = int((band == 0).sum())
            iqr[(arm, w)] = (q1, med, q3, p10, p90)
            note = f"med {kfmt(med)}, IQR {kfmt(q1)}\u2013{kfmt(q3)}" if tokens else f"med {med:g}, IQR {q1:.3g}\u2013{q3:.3g}" + (f"\n{zero} at 0 calls" if zero else "")
            ax.text(1.02, 0.75 if w else 0.25, note, fontsize=7, ha="left", va="center",
                    transform=ax.transAxes, linespacing=1.0)
        ax.axhline(0.5, color="gray", lw=0.5)
        ax.axvline(stats[arm][mean], color="dimgray", lw=0.9, ls="--")
        ax.set_ylim(-0.5, 1.5)
        ax.set_yticks([0, 1]); ax.set_yticklabels(["fail", "pass"])
        ax.tick_params(labelsize=7); ax.grid(axis="x", alpha=0.3, lw=0.5)
        pos = ax.get_position()
        fig.text(0.005, (pos.y0 + pos.y1) / 2, f"({'bcdefghi'[i]}) {LABEL[arm]}\n{stats[arm]['passes']}/{stats[arm]['n']} passed\n"
                 + (f"mean {kfmt(stats[arm][mean])}, n={len(pts)}" if tokens else f"mean {stats[arm]['actions']:.1f}"),
                 fontsize=7.5, color=COLOR[arm], ha="left", va="center", linespacing=1.15)
        if i < len(ARMS) - 1:
            ax.tick_params(labelbottom=False)
    if tokens:
        axes[0].set_xscale("log"); axes[0].set_xlim(xmin / 1.4, xmax * 1.4); axes[0].set_xticks([5e3, 1e4, 2e4, 5e4, 1e5, 2e5, 5e5])
        axes[0].xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: kfmt(v)))
        axes[0].xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
        axes[0].set_title("(b-i) One dot per trial (task run); top-left = passed with few tokens\ntick = median, bar = IQR, whiskers = 10th-90th pct.; dashed = arm mean (x of a)", fontsize=7.5)
        axes[-1].set_xlabel("tokens (input + output) in the trial, log scale; \u2020 exploratory (post-hoc), hollow markers", fontsize=7.5)
    else:
        axes[0].set_xlim(-1.5, xmax + 1.5)
        axes[0].set_title("(b-i) One dot per trial (task run); top-left = passed with few actions\ntick = median, bar = IQR, whiskers = 10th-90th pct.; dashed = arm mean (x of a)", fontsize=7.5)
        axes[-1].set_xlabel("actions (tool calls) in the trial; \u2020 exploratory (post-hoc), hollow markers", fontsize=7.5)
    fig.savefig(OUT / ("full104_tokens_score.pdf" if tokens else "full104_actions_score.pdf"))
    for (arm, w), (q1, med, q3, p10, p90) in iqr.items():
        print(f"   {'tokens' if tokens else 'actions'} {LABEL[arm]} {'pass' if w else 'fail'}: median {med:g}, IQR {q1:g}-{q3:g}, P10-P90 {p10:g}-{p90:g}")


score_figure(False)
score_figure(True)
for arm in ARMS:
    s = stats[arm]
    print(f"   {LABEL[arm]}: tokens n={len(s['tok'])}, mean {s['tok_mean']:.0f}, median {np.median([t for t, _ in s['tok']]):.0f}, "
          f"sum/passes {sum(t for t, _ in s['tok']) / s['passes']:.0f} vs tok_per_pass {s['tok_per_pass']:.0f}")
