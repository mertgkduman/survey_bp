"""Plot held-out standalone logical error rates from the independently audited table."""

import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np


def plot(source, output):
    with source.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 112 or any(r["phase"] != "confirm" or r["status"] != "audited" for r in rows):
        raise ValueError("expected all 112 confirmed method/view rows")
    fig, axes = plt.subplots(2, 3, figsize=(11.4, 7), sharey=True)
    colors = {"bp": "#12605c", "obp": "#b54c26"}
    titles = {"surface": "Surface d5", "color": "Color d5", "bb72": "BB72"}
    styles = [(family, control) for family in colors for control in (True, False)]
    # Offset coincident rates very slightly to keep intervals and upper limits visible.
    offsets = np.exp(np.linspace(-.065, .065, len(styles)))
    for column, (code, title) in enumerate(titles.items()):
        for index, (view, budget) in enumerate([("aggregate128", "128 total sweeps"), ("depth32", "32 sweeps per path")]):
            ax = axes[index, column]
            for offset, (family, control) in zip(offsets, styles, strict=True):
                selected = [r for r in rows if r["code"] == code and r["view"] == view
                            and r["family"] == family and (r["control"] == "True") == control]
                selected.sort(key=lambda r: float(r["p"]))
                p = np.array([float(r["p"]) for r in selected])
                y = np.array([float(r["logical_errors_rate"]) for r in selected])
                low = np.array([float(r["logical_errors_low95"]) for r in selected])
                high = np.array([float(r["logical_errors_high95"]) for r in selected])
                x = p * offset
                valid = y > 0
                color = colors[family]
                ax.plot(x, np.where(valid, y, np.nan), color=color,
                        linestyle="--" if control else "-", linewidth=1.25)
                ax.errorbar(x[valid], y[valid], yerr=[y[valid] - low[valid], high[valid] - y[valid]],
                            color=color, fmt="o" if control else "s", markersize=4,
                            markerfacecolor="white" if control else color, linewidth=.8, capsize=2)
                ax.scatter(x[~valid], high[~valid], marker="v", facecolors="white",
                           edgecolors=color, s=22)
            ax.set_xscale("log")
            ax.set_yscale("log")
            ax.set_xticks(p, [f"{n:g}" for n in p], rotation=25)
            ax.minorticks_off()
            ax.set_title(f"{title} · {budget}", fontsize=10)
            ax.grid(axis="y", alpha=.2)
    for ax in axes[1]:
        ax.set_xlabel("Circuit noise probability")
    for ax in axes[:, 0]:
        ax.set_ylabel("Wrong logical prediction per shot")
    handles = [Line2D([], [], color=colors[f], ls="--" if ctrl else "-", marker="o" if ctrl else "s",
                      markerfacecolor="white" if ctrl else colors[f],
                      label=f.upper() if ctrl else f"{f.upper()} + aSCED") for f, ctrl in styles]
    handles.append(Line2D([], [], color="#555", marker="v", ls="", markerfacecolor="white",
                          label="Zero errors, 95% upper limit"))
    fig.legend(handles=handles, loc="lower center", ncol=5, frameon=False, fontsize=9)
    fig.subplots_adjust(bottom=.17, top=.94, hspace=.4, wspace=.12, left=.08, right=.985)
    fig.savefig(output, dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    plot(args.table, args.output)
