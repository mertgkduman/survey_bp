"""Render the audited mixed-alphabet circuit aSCED width campaign."""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[1] / "data/reproductions/tinelli-2611-26395/standalone"
WIDTHS = (1, 4, 8, 16, 32, 64, 128, 256)
CIRCUITS = {"bb72": "BB72", "surface": "Surface d=5", "color": "Color d=5"}
STYLES = (
    ("#262e38", "o", "--"),
    ("#7f6ca7", "v", ":"),
    ("#807140", "^", ":"),
    ("#537da4", "D", "-."),
    ("#488360", "P", "-."),
    ("#0d6b86", "s", "-"),
    ("#a75b15", "X", "-"),
    ("#b82d37", "o", "-"),
)
FIGURES = (
    ("logical", "Logical error probability", "Wrong logical prediction per memory shot", "logical-error"),
    ("block", "Block failure probability", "Detector or logical failure per memory shot", "block-failure"),
    ("", "Executed BP work", "Mean completed BP sweeps per memory shot", "mean-bp-sweeps"),
)


def load_measurements():
    table = (STUDY / "width50-audited.csv").read_bytes()
    receipt = json.loads((STUDY / "width50-audited.json").read_text())
    if receipt["status"] != "passed" or hashlib.sha256(table).hexdigest() != receipt["csv_sha256"]:
        raise ValueError("the width table does not match the passed audit receipt")

    rows = list(csv.DictReader(io.StringIO(table.decode("utf-8"))))
    if len(rows) != 112 or len(rows) != receipt["rows"]:
        raise ValueError("expected all 112 audited width measurements")
    measurements = {}
    for row in rows:
        key = row["code"], float(row["p"]), int(row["k"])
        if key in measurements or row["status"] != "audited" or int(row["logical_errors"]) < 50:
            raise ValueError(f"invalid or duplicate audited width measurement {key}")
        measurements[key] = row

    for code, expected in (("bb72", 4), ("surface", 5), ("color", 5)):
        rates = {p for name, p, _ in measurements if name == code}
        if len(rates) != expected or any((code, p, k) not in measurements for p in rates for k in WIDTHS):
            raise ValueError(f"incomplete width grid for {code}")
    return measurements


def plot(measurements, metric, title, ylabel, destination):
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.6), sharey=True)
    fig.subplots_adjust(left=.09, right=.99, top=.80, bottom=.28, wspace=.10)
    for axis, (code, label) in zip(axes, CIRCUITS.items(), strict=True):
        rates = sorted({p for name, p, _ in measurements if name == code})
        axis.set(xscale="log", yscale="log", title=label)
        axis.set_xticks(rates, [f"{p:g}" for p in rates], rotation=25)
        axis.minorticks_off()
        axis.grid(axis="y", color="#dde2e7", linewidth=.7)
        for spine in ("top", "right"):
            axis.spines[spine].set_visible(False)

        for width, (color, marker, linestyle) in zip(WIDTHS, STYLES, strict=True):
            rows = [measurements[code, p, width] for p in rates]
            value = f"{metric}_rate" if metric else "mean_sweeps"
            values = [float(row[value]) for row in rows]
            if any(number <= 0 for number in values):
                raise ValueError(f"nonpositive value cannot appear on the log axis for {code}, K={width}")
            endpoint = width in (1, 256)
            axis.plot(rates, values, label=f"K={width}", color=color, marker=marker,
                      linestyle=linestyle, linewidth=1.9 if endpoint else 1.1,
                      markersize=5 if endpoint else 3.8, zorder=4 if endpoint else 3)
            if metric and endpoint:
                lower = [y - float(row[f"{metric}_lo95"]) for y, row in zip(values, rows, strict=True)]
                upper = [float(row[f"{metric}_hi95"]) - y for y, row in zip(values, rows, strict=True)]
                axis.errorbar(rates, values, yerr=(lower, upper), color=color, fmt="none",
                              elinewidth=.85, capsize=2.5, zorder=3)

    axes[0].set_ylabel(ylabel)
    fig.suptitle(title, x=.09, y=.974, ha="left", fontsize=19, fontweight="medium")
    fig.text(.09, .900, "Mixed-alphabet Z-memory circuits · 32 sweeps per BP path",
             color="#495461", fontsize=10, va="top")
    fig.supxlabel("Physical circuit error probability p", y=.155, fontsize=10)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", bbox_to_anchor=(.5, .066), ncols=8,
               frameon=False, fontsize=9)
    note = ("Bars show pointwise 95% confidence sequences for K=1 and K=256."
            if metric else "Sweeps sum across visited paths and exclude likelihood certification time.")
    fig.text(.5, .034, f"K=1 is tuned BP. {note}", ha="center", color="#495461", fontsize=9)
    fig.savefig(destination.with_suffix(".png"), dpi=180, facecolor="white")
    fig.savefig(destination.with_suffix(".pdf"), facecolor="white", metadata={"CreationDate": None})
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=HERE / "figures")
    args = parser.parse_args()
    measurements = load_measurements()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for metric, title, ylabel, stem in FIGURES:
        plot(measurements, metric, title, ylabel, args.output_dir / stem)


if __name__ == "__main__":
    main()
