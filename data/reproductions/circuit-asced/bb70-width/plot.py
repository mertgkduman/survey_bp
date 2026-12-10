"""Plot audited BB70 basis and combined-cycle results from the frozen campaign."""

import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


SELECTED = (1, 16, 64, 128, 256)
PALETTE = ("#36434c", "#80669d", "#188195", "#aa640b", "#bb3545")


def read_rows(path):
    with path.open(newline="") as source:
        return list(csv.DictReader(source))


def plot(root):
    rows = read_rows(root / "results.csv")
    plots = root / "figures"
    plots.mkdir(exist_ok=True)
    for metric, title in (("logical_rate", "Wrong logical prediction per memory shot"),
                          ("block_rate", "Block failure probability per memory shot"),
                          ("mean_sweeps", "Mean completed BP sweeps per memory shot")):
        fig, axes = plt.subplots(1, 2, figsize=(9.4, 4.4), sharey=True)
        fig.subplots_adjust(left=.11, right=.98, top=.82, bottom=.23, wspace=.15)
        for basis, axis in zip(("X", "Z"), axes, strict=True):
            axis.set(xscale="log", yscale="log", title=f"Nine-round {basis} memory")
            for k, color in zip(SELECTED, PALETTE, strict=True):
                for model, linestyle, marker in (("binary", "--", "o"), ("mixed", "-", "s")):
                    points = sorted((r for r in rows if r["basis"] == basis and r["dem"] == model
                                     and int(r["k"]) == k), key=lambda r: float(r["p"]))
                    if not points:
                        continue
                    p = [float(r["p"]) for r in points]
                    y = [float(r[metric]) for r in points]
                    name = f"{model} K={k}"
                    if metric == "mean_sweeps":
                        axis.plot(p, y, label=name, color=color, marker=marker, ls=linestyle, ms=4)
                    else:
                        confidence = metric.removesuffix("_rate")
                        axis.plot(p, [point if point > 0 else float("nan") for point in y], label=name,
                                  color=color, marker=marker, ls=linestyle, ms=4)
                        if k in (1, 256):
                            px, lo, hi = [], [], []
                            for x, value, row in zip(p, y, points, strict=True):
                                low, high = float(row[f"{confidence}_lo95"]), float(row[f"{confidence}_hi95"])
                                if value > 0 and low > 0:
                                    px.append(x)
                                    lo.append(value - low)
                                    hi.append(high - value)
                                elif value == 0:
                                    axis.scatter([x], [high], color=color, marker="v", s=19)
                            axis.errorbar(px, [point for point, r in zip(y, points, strict=True)
                                               if point > 0 and float(r[f"{confidence}_lo95"]) > 0],
                                          yerr=(lo, hi), fmt="none", ecolor=color, capsize=2)
            axis.set_xticks([.0005, .0008, .001, .002], ["0.0005", "0.0008", "0.001", "0.002"])
            axis.grid(axis="y", alpha=.2)
        fig.suptitle(title)
        fig.supxlabel("Physical circuit rate", y=.115)
        handles, labels = next((ax.get_legend_handles_labels() for ax in axes if ax.lines), ([], []))
        fig.legend(handles, labels, loc="lower center", ncols=5, fontsize=8, frameon=False)
        save(fig, plots / metric.replace("_", "-"))
        plt.close(fig)

    combined = read_rows(root / "comparison.csv")
    if combined:
        cycle_plot(combined, plots)


def save(fig, path):
    fig.savefig(path.with_suffix(".png"), dpi=180)
    fig.savefig(path.with_suffix(".pdf"))


def cycle_plot(rows, destination):
    fig, axis = plt.subplots(figsize=(7.6, 4.8), layout="constrained")
    for model, linestyle, marker in (("binary", "--", "o"), ("mixed", "-", "s")):
        for k, color in ((1, PALETTE[0]), (64, PALETTE[2]), (256, PALETTE[4])):
            run = sorted((r for r in rows if r["dem"] == model and int(r["k"]) == k),
                         key=lambda r: float(r["p"]))
            for row in run:
                p, value, low, high = [float(row[c]) for c in
                    ("p", "ler_per_cycle_rate", "ler_per_cycle_lo975", "ler_per_cycle_hi975")]
                if value == 0:
                    axis.scatter([p], [high], marker="v", color=color, s=18)
            x = [float(r["p"]) for r in run]
            y = [float(r["ler_per_cycle_rate"]) or float("nan") for r in run]
            axis.plot(x, y, label=f"{model} K={k}", color=color, marker=marker, ls=linestyle)
    reference = sorted({float(r["p"]): r for r in rows}.items())
    for name, label, marker in (("priortilt", "PriorTilt", "*"), ("relay", "Relay-BP", "P"),
                                 ("beam", "Beam Search", "X")):
        axis.plot([p for p, _ in reference],
                  [float(row[f"{name}_paper_ler_per_cycle"]) for _, row in reference],
                  color="#68737e", ls=":", marker=marker, label=label)
    axis.set(xscale="log", yscale="log", xlabel="Physical circuit rate",
             ylabel="Logical errors per syndrome cycle",
             title="BB70 X/Z memory on the released PriorTilt circuits")
    axis.set_xticks([.0005, .0008, .001, .002], ["0.0005", "0.0008", "0.001", "0.002"])
    axis.legend(ncols=3, fontsize=8)
    axis.grid(axis="y", alpha=.2)
    save(fig, destination / "ler-per-cycle")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    plot(parser.parse_args().root)
