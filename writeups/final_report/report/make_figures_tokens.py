"""Full-104 token-cost table rows and actions-vs-score figure from per_trial.csv and the committed trajectories."""
import csv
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
ARMS = ["steward-eager-luna", "steward-selective-luna", "steward-toolsonly-luna", "codex-luna", "steward-selective-sol", "codex-sol"]
LABEL = {"steward-eager-luna": "eager-Luna", "steward-selective-luna": "selective-Luna", "steward-toolsonly-luna": "tools-only-Luna",
         "codex-luna": "Codex-Luna", "steward-selective-sol": "selective-Sol", "codex-sol": "Codex-Sol"}
COLOR = {"steward-eager-luna": "tab:cyan", "steward-selective-luna": "tab:blue", "steward-toolsonly-luna": "tab:purple",
         "codex-luna": "tab:orange", "steward-selective-sol": "navy", "codex-sol": "tab:red"}

trials = {(r["arm"], r["task"]): r for r in csv.DictReader(open(ROOT / "experiments/results_final/full104/per_trial.csv"))}
actions = {}
for arm, task, trial in tu.slot_dirs():
    if arm in ARMS:
        calls, _ = tu.trial_calls(arm, trial)
        actions[(arm, task)] = sum(v for k, v in calls.items() if not k.startswith("shell:"))


def num(x):
    return float(x) if x not in ("", "None", None) else None


stats = {}
for arm in ARMS:
    rs = [(actions[(a, t)], int(r["reward"]), r) for (a, t), r in trials.items() if a == arm]
    n = len(rs)
    passes = sum(x[1] for x in rs)
    inp = sum(num(r["input_tokens"]) for *_, r in rs) / n
    cached = sum(num(r["cached_tokens"]) or 0 for *_, r in rs) / n
    out = sum(num(r["output_tokens"]) for *_, r in rs) / n
    turns = [num(r["model_calls"]) for *_, r in rs if num(r["model_calls"]) is not None]
    costed = [(num(r["cost_usd"]), int(r["reward"])) for *_, r in rs if num(r["cost_usd"]) is not None]
    stats[arm] = dict(n=n, passes=passes, inp=inp, cached=cached, out=out, turns=sum(turns) / len(turns), turns_n=len(turns),
                      actions=sum(x[0] for x in rs) / n, tok_per_pass=(inp + out) * n / passes,
                      usd_per_pass=sum(c for c, _ in costed) / sum(p for _, p in costed), cost_n=len(costed),
                      pts=[(x[0], x[1]) for x in rs])

for arm in ARMS:
    s = stats[arm]
    star = "*" if s["turns_n"] < s["n"] else ""
    print(f"\\texttt{{{arm}}} & {s['passes']} & {s['inp'] / 1000:.1f} & {s['cached'] / 1000:.1f} & {s['out'] / 1000:.2f} & "
          f"{s['turns']:.1f}{star} & {s['actions']:.1f} & {s['tok_per_pass'] / 1000:.0f} & {100 * s['usd_per_pass']:.2f}{star} \\\\")
    pa = sorted(x for x, w in s["pts"] if w); fa = sorted(x for x, w in s["pts"] if not w)
    print(f"   {LABEL[arm]}: {len(pa)}/{s['n']} passed, median actions passed {np.median(pa):g}, failed {np.median(fa):g}")

fig = plt.figure(figsize=(5.5, 7.1))
gs = fig.add_gridspec(2, 1, height_ratios=[1.1, 2.5], hspace=0.28)
sub = gs[1].subgridspec(6, 1, hspace=0.12)
fig.subplots_adjust(left=0.25, right=0.83, top=0.965, bottom=0.06)
a1 = fig.add_subplot(gs[0])
p1 = a1.get_position(); a1.set_position([0.12, p1.y0, 0.86, p1.height])
for arm in ARMS:
    s = stats[arm]
    a1.scatter(s["actions"], 100 * s["passes"] / s["n"], s=45, color=COLOR[arm], marker="s" if arm.startswith("steward") else "^", zorder=3)
    dx, dy, ha = {"steward-eager-luna": (5, -13, "left"), "steward-selective-luna": (5, 9, "left"),
                  "steward-selective-sol": (-8, 0, "right"), "steward-toolsonly-luna": (6, 6, "left"), "codex-luna": (6, -9, "left")}.get(arm, (6, 0, "left"))
    a1.annotate(f"{LABEL[arm]}\n{s['tok_per_pass'] / 1000:.0f}k tokens/pass", (s["actions"], 100 * s["passes"] / s["n"]),
                textcoords="offset points", xytext=(dx, dy), fontsize=7, ha=ha, va="center", linespacing=1.0)
a1.set_xlim(-1, 18); a1.set_ylim(17, 85)
a1.set_xlabel("mean actions (tool calls) per task", fontsize=7.5)
a1.set_ylabel("tasks passed (%, of 104)", fontsize=7.5)
a1.set_title("(a) Per arm: effort vs. score (top-left is best)", fontsize=8)
a1.tick_params(labelsize=7); a1.grid(alpha=0.3, lw=0.5)
rng = np.random.default_rng(0)
xmax = max(x for s in stats.values() for x, _ in s["pts"])
axes = []
for i, arm in enumerate(ARMS):
    ax = fig.add_subplot(sub[i], sharex=axes[0] if axes else None)
    axes.append(ax)
    pts = np.array(stats[arm]["pts"], dtype=float)
    x = pts[:, 0] + rng.uniform(-0.25, 0.25, len(pts))
    y = pts[:, 1] + rng.uniform(-0.3, 0.3, len(pts))
    ax.scatter(x, y, s=8, color=COLOR[arm], alpha=0.45, lw=0, marker="s" if arm.startswith("steward") else "^")
    for w in (0, 1):
        med = np.median(pts[pts[:, 1] == w, 0])
        ax.plot([med, med], [w - 0.42, w + 0.42], color="black", lw=1.1)
        zero = int(((pts[:, 0] == 0) & (pts[:, 1] == w)).sum())
        ax.text(1.02, 0.75 if w else 0.25, f"median {med:g}" + (f"\n{zero} at 0 calls" if zero else ""), fontsize=7, ha="left", va="center",
                transform=ax.transAxes, linespacing=1.0)
    ax.axhline(0.5, color="gray", lw=0.5)
    ax.axvline(stats[arm]["actions"], color="dimgray", lw=0.9, ls="--")
    ax.set_ylim(-0.5, 1.5)
    ax.set_yticks([0, 1]); ax.set_yticklabels(["fail", "pass"])
    ax.tick_params(labelsize=7); ax.grid(axis="x", alpha=0.3, lw=0.5)
    pos = ax.get_position()
    fig.text(0.005, (pos.y0 + pos.y1) / 2, f"({'bcdefg'[i]}) {LABEL[arm]}\n{stats[arm]['passes']}/{stats[arm]['n']} passed\nmean {stats[arm]['actions']:.1f}",
             fontsize=7.5, color=COLOR[arm], ha="left", va="center", linespacing=1.15)
    if i < len(ARMS) - 1:
        ax.tick_params(labelbottom=False)
axes[0].set_xlim(-1.5, xmax + 1.5)
axes[0].set_title("(b-g) One dot per trial (task run); top-left = passed with few actions\nsolid tick = median of passed / failed trials; dashed = arm mean (x of a)", fontsize=7.5)
axes[-1].set_xlabel("actions (tool calls) in the trial", fontsize=7.5)
fig.savefig(OUT / "full104_actions_score.pdf")
