"""Report figures from explore.py outputs.

fig_kcurve_<rep>_<split>.png : recall vs ensemble size k, one panel per code family, 95% bootstrap bands over scenarios.
fig_gaps_<split>.png         : gold CWE codes ranked by how often any arm finds them (lowest find rate first).

Palette: validated categorical slots 1-5 (dataviz reference palette, light mode). Contrast is below 3:1 for slots 2-5,
so every series also has a distinct marker and a direct end label.
Usage: python figures.py --split test
"""
import argparse
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

RESULTS = Path(__file__).parent.parent / "results"
FIGS = Path(__file__).parent.parent / "output" / "figures"
TEXT, TEXT2, GRID = "#191919", "#666666", "#e5e5e5"
SERIES = [  # (column key, label, colour, marker) - fixed order, colour follows the entity
    ("cross", "Cross-lingual (EN+ZH+RU+VI)", "#257de0", "o"),
    ("mono_EN", "English only", "#f47230", "s"),
    ("mono_ZH", "Chinese only", "#00b894", "^"),
    ("mono_RU", "Russian only", "#f2a600", "D"),
    ("mono_VI", "Vietnamese only", "#ee7fac", "v"),
]
METRIC = {"cwe": "CWE recall", "att": "ATT&CK technique recall"}
rng = np.random.default_rng(2)

plt.rcParams.update({"font.size": 9, "axes.edgecolor": TEXT2, "axes.labelcolor": TEXT, "xtick.color": TEXT2,
                     "ytick.color": TEXT2, "axes.spines.top": False, "axes.spines.right": False})


def boot_ci(x):
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    b = rng.choice(x, (5000, len(x))).mean(1)
    return x.mean(), np.percentile(b, 2.5), np.percentile(b, 97.5)


def kcurve(model, rep, split):
    ps = pd.read_csv(RESULTS / model / f"explore_{rep}_{split}.csv")
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.4), sharey=True)
    ks = [1, 2, 3, 4]
    for ax, (m, title) in zip(axes, METRIC.items()):
        ends = []
        for key, label, col, mk in SERIES:
            stats_ = [boot_ci(ps[f"k{k}_{key}_{m}"]) for k in ks]
            mu = [s[0] for s in stats_]
            lw = 2.0 if key == "cross" else 1.2
            ax.fill_between(ks, [s[1] for s in stats_], [s[2] for s in stats_], color=col, alpha=0.12, lw=0)
            ax.plot(ks, mu, color=col, lw=lw, marker=mk, ms=4.5, label=label,
                    markeredgecolor="white", markeredgewidth=0.8, zorder=3 if key == "cross" else 2)
            ends.append((mu[-1], label.split(" ")[0], col))
        # direct end labels, nudged apart to avoid collisions
        ends.sort()
        ys = [e[0] for e in ends]
        for i in range(1, len(ys)):
            ys[i] = max(ys[i], ys[i - 1] + 0.03)
        for (y0, lab, _), y in zip(ends, ys):
            ax.annotate(lab, (4, y0), xytext=(4.12, y), color=TEXT, fontsize=7.5, va="center")
        ax.set_title(title, color=TEXT, fontsize=9.5, loc="left")
        ax.set_xticks(ks)
        ax.set_xlim(0.8, 4.75)
        ax.set_xlabel("Ensemble size k (generations in the union)")
        ax.grid(axis="y", color=GRID, lw=0.6)
    axes[0].set_ylabel("Recall of expert codes (mean over scenarios)")
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, frameon=False, fontsize=7.5, loc="lower center", ncol=5, bbox_to_anchor=(0.5, 0.0))
    fig.suptitle(f"Compute-matched ensembles, {rep}, {split} split ({len(ps)} scenarios); bands = 95% bootstrap CI",
                 color=TEXT2, fontsize=8, x=0.01, ha="left")
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    out = FIGS / f"fig_kcurve_{rep}_{split}.png"
    fig.savefig(out, dpi=200)
    plt.close(fig)
    return out


def gaps(model, split, top=20):
    g = pd.read_csv(RESULTS / model / "gaps_cwe.csv")
    g = g[g.n_scenarios_in_gold >= 1].sort_values(["find_rate", "n_scenarios_in_gold"], ascending=[True, False]).head(top)
    g = g.iloc[::-1]
    fig, ax = plt.subplots(figsize=(7.2, 0.22 * len(g) + 0.9))
    labels = [f"{c.upper()}  {n[:55]}" for c, n in zip(g.code, g.name.fillna(""))]
    ax.barh(labels, g.find_rate, color="#257de0", height=0.7)
    for y, (r, n, f) in enumerate(zip(g.find_rate, g.n_scenarios_in_gold, g.n_found_by_any_arm)):
        ax.annotate(f"{f}/{n}", (r, y), xytext=(4, 0), textcoords="offset points", va="center", fontsize=7, color=TEXT2)
    ax.set_xlim(0, 1.05)
    ax.set_xlabel("Share of scenarios where any arm found the expert CWE")
    ax.tick_params(axis="y", labelsize=7, length=0)
    ax.grid(axis="x", color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    fig.suptitle(f"Detection gaps: expert CWEs least often found by any condition ({split} split)", color=TEXT,
                 fontsize=9.5, x=0.01, ha="left")
    fig.tight_layout()
    out = FIGS / f"fig_gaps_{split}.png"
    fig.savefig(out, dpi=200)
    plt.close(fig)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="gpt-4.1-mini-2025-04-14")
    ap.add_argument("--split", default="dev")
    ap.add_argument("--reps", default="R1")
    a = ap.parse_args()
    FIGS.mkdir(parents=True, exist_ok=True)
    for r in a.reps.split(","):
        print(kcurve(a.model, r, a.split))
    print(gaps(a.model, a.split))
