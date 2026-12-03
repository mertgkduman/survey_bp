"""Compress audited physical strata to all-rate BB72 width curves."""
import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import binom

from bb72_precision import CASES, CUTOFF, WIDTHS
from factorial import read_json
from run import atomic, cases, digest, interval
from select_arms import write_csv

METRICS = ("logical", "detector", "block_failures")
SITES = 3924
SINGLE_N = 15 * SITES


def bounds(errors, n, alpha, exact_weight):
    if exact_weight:
        lo = errors / exact_weight
        return lo, lo + 1. - n / exact_weight
    return interval(errors, n, alpha) if n else (0., 1.)


def collect(root):
    # Indices of numerical outcome counts follow WIDTHS.
    tally = defaultdict(lambda: np.zeros((1 + len(METRICS), len(WIDTHS)), np.int64))
    checksums = {}
    for path in sorted((root / "audited").glob("*.json")):
        audit = read_json(path)
        case, stratum, block = (audit[k] for k in ("case","stratum","block"))
        if path.stem != f"{case}-{stratum:02d}-{block:05d}":
            raise ValueError("unexpected audit shard key")
        event = root / "events" / path.name
        if digest(event) != audit["marker_sha256"] or read_json(event)["event_sha256"] != audit["event_sha256"]:
            raise ValueError("audit is detached from its sealed event")
        tally[case,stratum] += np.vstack(([audit["shots"]]*len(WIDTHS),*[audit[m] for m in METRICS]))
        checksums[path.name] = digest(path)
    return tally, checksums


def reduce(root):
    tally, receipts = collect(root)
    strata, rows = [], []
    for case in CASES:
        _, p = cases()[case]
        weights = np.r_[binom.pmf(np.arange(CUTOFF+1), SITES, p), binom.sf(CUTOFF,SITES,p)]
        alpha = .05 * np.sqrt(weights[2:]) / np.sqrt(weights[2:]).sum()
        if abs(weights.sum()-1.) > 1e-10:
            raise ValueError("physical fault weights do not normalize")
        for w, k in enumerate(WIDTHS):
            combined = {}
            covered, ready = 0., True
            metric_totals = np.zeros((len(METRICS),5))
            for f, weight in enumerate(weights):
                n, *errors = map(int,tally[case,f][:,w])
                exact_total = 1 if f == 0 else SINGLE_N if f == 1 else 0
                known = n == exact_total if exact_total else n > 0
                covered += weight * (n / exact_total if exact_total else int(known))
                ready &= known
                row = dict(case=case, p=p, k=k, fault_count=f if f<=CUTOFF else f">{CUTOFF}",
                           physical_weight=weight, conditional_shots=n, exact=bool(exact_total), complete=bool(known))
                for m, (name,e) in enumerate(zip(METRICS,errors,strict=True)):
                    if e < 0 or e > n or (exact_total and n > exact_total):
                        raise ValueError("impossible conditional count")
                    low, high = bounds(e,n,alpha[f-2] if f>=2 else 0.,exact_total)
                    estimate = e/n if n else 0.
                    variance = 0.
                    if not exact_total and n:
                        # This proxy remains positive for zero-count strata.
                        shrunk = (e + .5) / (n + 1)
                        variance = weight**2 * shrunk * (1-shrunk) / n
                    metric_totals[m] += (weight*estimate,weight*low,weight*high,
                                         0 if exact_total else e,variance)
                    row.update({f"{name}_errors":e,f"{name}_weighted_contribution":weight*estimate,
                                f"{name}_lo95":low,f"{name}_hi95":high})
                strata.append(row)
            for name,(estimate,lo,hi,errors,variance) in zip(METRICS,metric_totals,strict=True):
                combined.update({f"{name}_rate":float(estimate) if ready else "",
                                 f"{name}_lo95":max(0., float(lo)), f"{name}_hi95":min(1.,float(hi)),
                                 f"{name}_sampled_errors":int(errors),
                                 f"{name}_effective_errors":float(estimate**2 / variance) if ready and variance>0 else 0.})
            target = (ready and combined["logical_sampled_errors"] >= 10
                      and combined["logical_effective_errors"] >= 10
                      and combined["logical_rate"] > 0
                      and combined["logical_hi95"] <= 2.*combined["logical_rate"])
            rows.append(dict(case=case,p=p,k=k,max_path_sweeps=CAP_FOR_REPORT,
                             monte_carlo_shots=sum(int(tally[case,f][0,w]) for f in range(2,len(weights))),
                             covered_probability=covered, status="resolved" if target else "sampling", **combined))
    return rows, strata, receipts


CAP_FOR_REPORT = 32


def render(root, rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FixedLocator, FuncFormatter
    fig, axes = plt.subplots(1,2,figsize=(11.1,4.8),layout="constrained")
    fig.get_layout_engine().set(rect=(0.,0.,1.,.87))
    palette = plt.get_cmap("viridis")(np.linspace(.04,.9,len(WIDTHS)))
    names = (("logical","Wrong logical prediction"),("block_failures","Block failure"))
    for ax, (metric,name) in zip(axes,names,strict=True):
        for width,color in zip(WIDTHS,palette,strict=True):
            chosen = [row for row in rows if row["k"]==width and row[f"{metric}_rate"]!=""]
            x,y,hi = (np.array([row[k] for row in chosen]) for k in ("p",f"{metric}_rate",f"{metric}_hi95"))
            if not len(x):
                continue
            finite=y>0
            ax.plot(x,np.where(finite,y,np.nan),marker="o",linewidth=1.4,markersize=3.7,
                    color=color,label="Single path" if width==1 else f"K = {width}")
            ax.scatter(x[~finite],hi[~finite],marker="v",s=13,facecolors="none",edgecolors=color)
            # Show the weighted marginal uncertainty for the single-path control and maximum width.
            if width in (1,WIDTHS[-1]) and finite.any():
                low=np.array([row[f"{metric}_lo95"] for row in chosen])[finite]
                ax.vlines(x[finite],np.maximum(low,1e-8),hi[finite],color=color,alpha=.24,linewidth=1.5)
        ticks=[cases()[i][1] for i in CASES]
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.xaxis.set_major_locator(FixedLocator(ticks))
        ax.xaxis.set_major_formatter(FuncFormatter(lambda p,_:f"{100*p:g}%"))
        ax.set_xlabel("Physical noise")
        ax.set_ylabel("Probability per memory experiment")
        ax.set_title(name,loc="left",fontweight="bold")
        ax.grid(axis="y",alpha=.25)
    h,l=axes[0].get_legend_handles_labels()
    fig.legend(h,l,loc="center",bbox_to_anchor=(.5,.909),frameon=False,ncol=8,fontsize=8)
    fig.text(.5,.984,"BB72 standalone tuned aSCED",ha="center",va="top",fontsize=15,fontweight="bold")
    fig.text(.5,.942,"Exact physical fault-count weights. Open triangles mark 95% upper bounds for zero observed failures.",
             ha="center",va="top",fontsize=9)
    fig.savefig(root/"bb72-width-curves.png",dpi=170)
    plt.close(fig)


def report(root):
    rows,strata,receipts=reduce(root)
    write_csv(root/"bb72-width-results.csv",list(rows[0]),rows)
    write_csv(root/"bb72-width-strata.csv",list(strata[0]),strata)
    render(root,rows)
    n_resolved=sum(r["status"]=="resolved" for r in rows)
    info=dict(status="resolved" if n_resolved==len(rows) else "sampling",rows=len(rows),resolved=n_resolved,
              audited_shards=len(receipts),design_sha256=digest(root/"design.json"),receipts=receipts,
              qualification_sha256=digest(root/"qualification.json") if (root/"qualification.json").exists() else None)
    for name in ("bb72-width-results.csv","bb72-width-strata.csv","bb72-width-curves.png"):
        info[name]=digest(root/name)
    atomic(root/"bb72-width-receipt.json",info)
    for row in rows:
        if row["k"] in (1,64,256):
            print(row["p"],row["k"],row["monte_carlo_shots"],row["logical_sampled_errors"],
                  row["logical_rate"],row["logical_hi95"],row["logical_effective_errors"],row["status"])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    report(parser.parse_args().root)
