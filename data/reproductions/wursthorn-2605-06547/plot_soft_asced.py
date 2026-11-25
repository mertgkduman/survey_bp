"""Render the matched soft aSCED comparison and runtime diagnostics."""

from argparse import ArgumentParser
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from soft_asced_curves import CODES, paper_points, read


NAMES = {"gb46": "GB46", "toric128": "Toric128", "gb126": "GB126"}
STYLES = {
    "soft2": ("#007F7B", "o", "Soft aSCED, Δ=2"),
    "soft4": ("#B34412", "^", "Soft aSCED, Δ=4"),
    "hard": ("#242B38", "s", "Paired exhaustive reference"),
}


def decorate(ax):
    ax.set_xlabel("Physical depolarizing rate p")
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", which="major", color="#E2E6EC", linewidth=.7)
    ax.set_axisbelow(True)


def measured(ax, rows, method, metric):
    color, marker, name = STYLES[method]
    interval_field = "ci95" if metric == "ler" else "type_i_fraction_ci95"
    x, y, lower, upper, limits = [], [], [], [], []
    for row in rows:
        value = row["arms"][method][metric]
        if value is None:
            continue
        p = row["rate"]
        lo, hi = row["arms"][method][interval_field]
        x.append(p)
        if metric == "ler" and value == 0:
            y.append(np.nan)
            lower.append(0.)
            upper.append(0.)
            limits.append((p,hi))
            continue
        y.append(value)
        lower.append(value-max(lo,1.e-10) if metric=="ler" else value-lo)
        upper.append(hi-value)
    ax.errorbar(x,y,yerr=(lower,upper), label=name,color=color, marker=marker,
                linewidth=1.8, markersize=4.5, capsize=2.3, zorder=5)
    if limits:
        size = {"soft2": 72, "soft4": 39, "hard": 14}[method]
        ax.scatter(*zip(*limits), marker="v", facecolors="none", edgecolors=color,
                   s=size, linewidths=.9, zorder=6)


def curves(results, output):
    figures = {
        "2": ("gb46", "Figure 2 · GB46 logical failure", "ler"),
        "3": ("toric128", "Figure 3 · Toric128 logical failure", "ler"),
        "4": ("toric128", "Figure 4 · Toric128 convergence", "type_i_fraction"),
        "5": ("gb126", "Figure 5 · GB126 logical failure", "ler"),
    }
    groups = defaultdict(list)
    for row in paper_points():
        groups[(row["figure"],row["arm"])].append((row["p"],row["reported"]))
    fig, axes = plt.subplots(2,2,figsize=(15.5,11))
    fig.suptitle("Soft aSCED against the published code-capacity curves",x=.067,ha="left",fontsize=20,fontweight="bold")
    for ax,(number,(code,title,metric)) in zip(axes.flat,figures.items(),strict=True):
        palette = plt.get_cmap("tab20")
        for j,((panel,arm),series) in enumerate((item for item in groups.items() if item[0][0] == number)):
            style = ":" if arm == "BP4" and panel == "2" else "--"
            label = arm + (" †" if arm == "BP4" and panel == "2" else "")
            entries = [(p,value) for p,value in sorted(series) if metric != "ler" or value > 0]
            if entries:
                ax.plot(*zip(*entries),color=palette(j*2+1), linestyle=style, marker=".",
                        linewidth=1.15, markersize=3.5, alpha=.95, label=label)
        data = [row for row in results if row["code"] == code]
        for method in STYLES:
            measured(ax,data,method,metric)
        ax.set_title(title,loc="left",fontweight="bold")
        ax.set_ylabel("Logical error rate" if metric=="ler" else "Type I / all logical failures")
        if metric == "ler":
            ax.set_yscale("log")
        else:
            ax.set_ylim(-.03,1.04)
        decorate(ax)
        ax.legend(fontsize=7.5, ncol=2, frameon=False, loc="best", handlelength=2.6)
    fig.text(.067,.024,"Dashed lines are digitized paper curves. Solid points are matched holdout data with exact 95% intervals. "
                       "Open triangles are upper bounds for zero failures.", fontsize=9)
    fig.text(.067,.012,"† The BP4 curve plotted in Figure 2 matches the released Toric128 series.",fontsize=9)
    fig.tight_layout(rect=(.025,.05,.985,.94),h_pad=2.2,w_pad=2.1)
    for fmt in ("png","pdf"):
        fig.savefig(output/f"soft-asced-paper-curves.{fmt}",dpi=200)
    plt.close(fig)


def runtime(results,output):
    fig,axes=plt.subplots(3,3,figsize=(15.5,10.5))
    fig.suptitle("Runtime and graph count",x=.06,ha="left",fontweight="bold",fontsize=20)
    for col,code in enumerate(CODES):
        rows=[row for row in results if row["code"]==code]
        x=[row["rate"] for row in rows]
        top,middle,bottom=axes[:,col]
        top.axhspan(.9,1.1,color="#E0EEE8",zorder=0)
        top.axhline(1,color="#6A7380",linewidth=1,ls="--")
        for method in ("soft2","soft4"):
            color,marker,label=STYLES[method]
            top.plot(x,[r["arms"][method]["runtime_ratio"] for r in rows],marker=marker,color=color,label=label)
            middle.plot(x,[r["arms"][method]["width"] for r in rows],marker=marker,color=color,label=label)
        middle.axhline(rows[0]["arms"]["hard"]["width"],color="#697481",ls="--",linewidth=1.2,label="Exhaustive L")
        bottom.axhline(1,color="#697481",ls="--",linewidth=1.2)
        bottom.plot(x,[r["arms"]["equalL4"]["seconds"]/r["arms"]["equalL2"]["seconds"] for r in rows],
                    marker="x", color="#5E5372")
        top.set_title(NAMES[code],loc="left",fontweight="bold")
        top.set_ylabel("Soft / exhaustive time")
        middle.set_ylabel("Graphs L")
        bottom.set_ylabel("Δ=4 / Δ=2 time at equal L")
        for ax in (top,middle,bottom):
            decorate(ax)
        for ax in (top,middle):
            ax.legend(fontsize=8,frameon=False)
    fig.text(.06,.02,"The first row compares each soft setting with the exhaustive reference on the same holdout observations.",fontsize=9)
    fig.tight_layout(rect=(.015,.05,.985,.92),h_pad=2,w_pad=2)
    for fmt in ("png","pdf"):
        fig.savefig(output/f"soft-asced-runtime.{fmt}",dpi=200)
    plt.close(fig)


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    destination=args.output or args.root
    destination.mkdir(parents=True,exist_ok=True)
    results=read(args.root/"results.json")
    curves(results,destination)
    runtime(results,destination)
