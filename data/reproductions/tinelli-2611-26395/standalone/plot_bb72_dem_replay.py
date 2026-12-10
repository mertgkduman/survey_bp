"""Plot the audited paired BB72 K=256 logical rates and their differences."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter
import numpy as np


def plot(results, output):
    receipt = json.loads((results / "results-receipt.json").read_text())
    csv_path = results / "results.csv"
    if (receipt["status"] != "passed"
            or hashlib.sha256(csv_path.read_bytes()).hexdigest() != receipt["table_sha256"]):
        raise ValueError("expected hash-bound BB72 replay results")
    with csv_path.open(newline="") as stream:
        rows = sorted(csv.DictReader(stream), key=lambda row: float(row["p"]))
    if {row["case"] for row in rows} != set(receipt["cases"]):
        raise ValueError("the plotted rates differ from the audited rates")

    def column(key):
        return np.asarray([float(row[key]) for row in rows])

    def yerr(point, low, high):
        return np.maximum(0, np.stack((point - low, high - point)))

    p = column("p")
    fig, (rates, paired) = plt.subplots(2, 1, sharex=True, figsize=(6.7, 6.0), layout="constrained")
    fig.suptitle("BB72 Z-memory aSCED at 256 paths", x=.05, ha="left", size=14, weight="bold")
    for dem, label, color, marker in (("binary", "Binary DEM", "#294C7A", "o"),
                                      ("mixed", "Mixed-alphabet DEM", "#B14C27", "s")):
        point, low, high = (column(f"{dem}_{field}") for field in ("rate", "lo95", "hi95"))
        positive = low > 0
        rates.errorbar(p[positive], point[positive], yerr=yerr(point[positive], low[positive], high[positive]),
                       label=label, color=color, marker=marker, capsize=3, linestyle="-")
        if not positive.all():
            rates.errorbar(p[~positive], high[~positive], yerr=high[~positive] * .25, uplims=True,
                           color=color, marker=marker, linestyle="none", capsize=3)
    rates.set(yscale="log", ylabel="Logical errors per memory shot")
    rates.legend(frameon=False)
    rate_ticks = LogLocator(base=10)
    rates.yaxis.set_major_locator(rate_ticks)

    difference, low, high = (column(field) for field in ("difference", "low95", "high95"))
    paired.axhline(0, color="#626870", linewidth=1, linestyle="--")
    paired.errorbar(p, difference, yerr=yerr(difference, low, high), color="#454B53",
                    marker="o", capsize=3, linestyle="none")
    paired.set(xscale="log", xlabel="Physical fault probability", ylabel="Mixed minus binary\nper memory shot")
    paired.set_xticks(p)
    paired.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:g}"))
    paired.xaxis.set_minor_formatter(NullFormatter())
    paired.margins(x=.14)
    for ax in (rates, paired):
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", alpha=.24)
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output.with_suffix(".png"), dpi=200)
    fig.savefig(output.with_suffix(".pdf"))
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    plot(args.results, args.output)
