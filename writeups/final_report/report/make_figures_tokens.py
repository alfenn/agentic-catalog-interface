"""Full-104 token-cost table rows and actions-vs-score figure from per_trial.csv and the committed trajectories."""
import csv
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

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
BINS = [(0, 0, "0"), (1, 4, "1-4"), (5, 9, "5-9"), (10, 14, "10-14"), (15, 999, "15+")]
MIN_BIN = 10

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
                      bins=[(lab, sum(1 for x in rs if lo <= x[0] <= hi), sum(x[1] for x in rs if lo <= x[0] <= hi)) for lo, hi, lab in BINS])

for arm in ARMS:
    s = stats[arm]
    star = "*" if s["turns_n"] < s["n"] else ""
    print(f"\\texttt{{{arm}}} & {s['passes']} & {s['inp'] / 1000:.1f} & {s['cached'] / 1000:.1f} & {s['out'] / 1000:.2f} & "
          f"{s['turns']:.1f}{star} & {s['actions']:.1f} & {s['tok_per_pass'] / 1000:.0f} & {100 * s['usd_per_pass']:.2f}{star} \\\\")
    print("   bins", s["bins"])

fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.2, 3.1))
for arm in ARMS:
    s = stats[arm]
    a1.scatter(s["actions"], 100 * s["passes"] / s["n"], s=55, color=COLOR[arm], marker="s" if arm.startswith("steward") else "^", zorder=3)
    dx, dy, ha = {"steward-eager-luna": (4, -14, "left"), "steward-selective-luna": (5, 8, "left"),
                  "steward-selective-sol": (-8, 0, "right")}.get(arm, (6, 0, "left"))
    a1.annotate(f"{LABEL[arm]}\n{s['tok_per_pass'] / 1000:.0f}k tokens/pass", (s["actions"], 100 * s["passes"] / s["n"]),
                textcoords="offset points", xytext=(dx, dy), fontsize=6.5, ha=ha, va="center")
a1.set_xlim(-1, 18); a1.set_ylim(20, 85)
a1.set_xlabel("mean actions (tool calls) per task", fontsize=8)
a1.set_ylabel("tasks passed (%, of 104)", fontsize=8)
a1.set_title("(a) Per arm: effort vs. score", fontsize=8)
for arm in ARMS:
    pts = [(i, 100 * p / c, c) for i, (_, c, p) in enumerate(stats[arm]["bins"]) if c >= MIN_BIN]
    a2.plot([p[0] for p in pts], [p[1] for p in pts], marker="s" if arm.startswith("steward") else "^", color=COLOR[arm], lw=1, ms=4, label=LABEL[arm])
a2.set_xticks(range(len(BINS))); a2.set_xticklabels([b[2] for b in BINS])
a2.set_ylim(0, 100)
a2.set_xlabel("actions (tool calls) in the trial", fontsize=8)
a2.set_ylabel("tasks passed (%)", fontsize=8)
a2.set_title("(b) Within arm: score by actions in the trial", fontsize=8)
a2.legend(fontsize=6, frameon=False, loc="lower right", ncol=2)
for ax in (a1, a2):
    ax.tick_params(labelsize=7); ax.grid(alpha=0.3, lw=0.5)
fig.tight_layout()
fig.savefig(OUT / "full104_actions_score.pdf")
