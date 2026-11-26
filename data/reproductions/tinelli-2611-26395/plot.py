"""Draw canonical Figure 3 overlays with explicit upper bounds for zero counts."""
import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import NullFormatter

NAMES = {"surface": "Rotated surface, d = 5", "color": "6.6.6 color, d = 5", "bb72": "BB72, 6 rounds"}
METHODS = {
    "binary_bp": ("Binary DEM, BP", "#475e9f", "o"),
    "mixed_bp": ("Non-binary DEM, BP", "#117277", "o"),
    "binary_osd": ("Binary DEM, BP + OSD-CS7", "#96582d", "s"),
    "mixed_osd": ("Non-binary DEM, BP + OSD-CS7", "#a3274d", "s"),
}


def load(path):
    with path.open(newline="") as file:
        return list(csv.DictReader(file))


def draw(reference, measured, output):
    fig, panels = plt.subplots(1, 3, figsize=(11.4, 4.0), sharey=True)
    for ax, (code, title) in zip(panels, NAMES.items(), strict=True):
        ax.set_title(title)
        ax.set(xscale="log", yscale="log", xlabel=r"Physical error rate ($\times 10^{-3}$)")
        rates = sorted({float(r["p"]) for r in reference if r["code"] == code})
        ax.set_xticks(rates, [f"{1000 * p:g}" for p in rates])
        ax.xaxis.set_minor_formatter(NullFormatter())
        ax.grid(True, which="major", alpha=0.23)
        for method, (label, color, marker) in METHODS.items():
            source = sorted((r for r in reference if r["code"] == code and r["method"] == method),
                            key=lambda r: float(r["p"]))
            xs = [float(x["p"]) for x in source]
            ax.plot(xs, [float(r["paper_ler"]) for r in source], linestyle="--",
                    color=color, alpha=.58, linewidth=1.1)
            points = sorted((r for r in measured if r["code"] == code and r["method"] == method),
                            key=lambda r: float(r["p"]))
            for p in points:
                x, y, upper = float(p["p"]), float(p["ler"]), float(p["ci95_high"])
                lower = float(p["ci95_low"])
                ax.errorbar(x, y if y else upper, color=color, marker=marker if y else "v",
                            linestyle="none", capsize=2, markersize=4,
                            yerr=[[y - lower], [upper - y]] if y else None)
    panels[0].set_ylabel("Logical block error rate")
    handles = [Line2D([], [], label=label, color=color, marker=marker, linestyle="none")
               for label, color, marker in METHODS.values()]
    fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(.5, .075),
               ncols=2, frameon=False, fontsize=8)
    fig.text(.5, .027, "Dashed curves show the paper. Downward triangles show 95% upper bounds for zero failures.",
             ha="center", fontsize=8)
    fig.tight_layout(rect=(0, .21, 1, 1))
    fig.savefig(output, dpi=175)
    plt.close(fig)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("results", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    draw(load(Path(__file__).with_name("paper-figure-3.csv")), load(args.results), args.output)
