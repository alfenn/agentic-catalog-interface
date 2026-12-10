"""Full-104 cost-vs-passes and Luna evidence-policy figures from experiments/results_final/full104/summary.json."""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[3]
S = json.load(open(ROOT / "experiments/results_final/full104/summary.json"))
OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)
A = S["arms_summary"]
short = {"steward-selective-sol": "selective-Sol", "steward-selective-luna": "selective-Luna", "steward-eager-luna": "eager-Luna",
         "steward-toolsonly-luna": "tools-only-Luna", "codex-sol": "Codex-Sol", "codex-luna": "Codex-Luna", "ci-rules": "ci-rules", "gx-only": "gx-only"}

fig, ax = plt.subplots(figsize=(6.0, 3.6))
style = {"steward": ("tab:blue", "s", "steward harness"), "codex": ("tab:orange", "^", "Codex harness"), "rules": ("gray", "o", "rule-based check (no model)")}
label_at = {"steward-selective-sol": (5.85, 75), "codex-sol": (7.2, 48), "steward-selective-luna": (1.4, 57),
            "steward-eager-luna": (1.4, 49.5), "ci-rules": (1.4, 42), "steward-toolsonly-luna": (1.4, 35),
            "codex-luna": (1.4, 28), "gx-only": (1.4, 21)}
seen = set()
for k, v in A.items():
    g = "steward" if k.startswith("steward") else ("codex" if k.startswith("codex") else "rules")
    color, mk, lab = style[g]
    x, y = 100 * v["cost_usd_mean"], 100 * v["passes"] / v["n"]
    ax.scatter(x, y, marker=mk, s=55, color=color, zorder=3, label=None if g in seen else lab)
    seen.add(g)
    lx, ly = label_at[k]
    arrow = dict(arrowstyle="-", color="gray", lw=0.5) if k != "steward-selective-sol" else None
    star = "*" if g == "codex" else ""
    ax.annotate(f"{short[k]}{star} ({v['passes']})", (x, y), xytext=(lx, ly), fontsize=8, va="center", arrowprops=arrow)
ax.set_xlim(-0.3, 10.5); ax.set_ylim(15, 85)
ax.set_xlabel("model cost per task (US cents)", fontsize=9)
ax.set_ylabel("tasks passed (%, of 104)", fontsize=9)
ax.tick_params(labelsize=8)
ax.grid(alpha=0.3, lw=0.5)
ax.legend(fontsize=7, loc="lower right", frameon=False)
fig.tight_layout()
fig.savefig(OUT / "full104_cost_passes.pdf")

fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.2, 2.8))
mp = S["matched_pairs"]["eager-luna_vs_selective-luna"]
vals = [mp["both"], mp["steward-eager-luna_only"], mp["steward-selective-luna_only"], mp["neither"]]
a1.bar(["both", "eager only", "selective only", "neither"], vals, color=["tab:green", "tab:blue", "tab:orange", "lightgray"])
for i, v in enumerate(vals):
    a1.text(i, v + 0.5, str(v), ha="center", fontsize=8)
a1.set_title("Paired outcomes, eager vs. selective Luna (104 tasks)", fontsize=8); a1.tick_params(labelsize=7)
waves = ["1-24", "25-52", "53-78", "79-104"]; size = [24, 28, 26, 26]
for k, c in (("steward-eager-luna", "tab:blue"), ("steward-selective-luna", "tab:orange"), ("steward-toolsonly-luna", "tab:red")):
    a2.plot(waves, [A[k]["by_wave"][w] / n for w, n in zip(waves, size)], marker="o", color=c, label=f"{short[k]} ({A[k]['passes']}, {A[k]['invalid_final']} invalid)")
a2.set_ylabel("pass share by task range", fontsize=8); a2.legend(fontsize=6); a2.tick_params(labelsize=7)
a2.set_title("Luna steward arms by task range", fontsize=8)
fig.tight_layout()
fig.savefig(OUT / "full104_luna.pdf")
