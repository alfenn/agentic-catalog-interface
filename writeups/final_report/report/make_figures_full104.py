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

fig, (ax, az) = plt.subplots(1, 2, figsize=(7.2, 3.2), gridspec_kw={"width_ratios": [4, 1]}, sharey=True)
for k, v in A.items():
    c = v["cost_usd_mean"]
    mk = "s" if k.startswith("steward") else ("^" if k.startswith("codex") else "o")
    if v.get("model_arm", True) and c > 0:
        ax.scatter(c, v["passes"], marker=mk, s=40, color="tab:blue" if k.startswith("steward") else "tab:orange")
        ax.annotate(short[k] + ("*" if k.startswith("codex") else ""), (c, v["passes"]), textcoords="offset points", xytext=(4, 4), fontsize=7)
    else:
        az.scatter(0, v["passes"], marker=mk, s=40, color="gray")
        az.annotate(short[k], (0, v["passes"]), textcoords="offset points", xytext=(-4, 4), fontsize=7, ha="right")
ax.set_xscale("log")
ax.set_xlabel("mean model/relay USD per trial (log; * covers 50/104 trials)", fontsize=8)
ax.set_ylabel("reward-1 trials of 104", fontsize=8)
az.set_xlim(-0.5, 0.5); az.set_xticks([0]); az.set_xticklabels(["$0"], fontsize=8)
ax.tick_params(labelsize=8)
fig.suptitle("Full 104 tasks, one replicate, provisional (pre-adjudication)", fontsize=8)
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
