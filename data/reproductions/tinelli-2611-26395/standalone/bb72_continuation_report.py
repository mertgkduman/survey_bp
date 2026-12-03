"""Read the representative BB72 threshold results and publish only complete audits."""

import argparse
import csv
from functools import lru_cache
from pathlib import Path

import numpy as np

from bb72_continuation import CASES, METRICS, SHOTS, TARGET, WIDTHS, load_if_present, phase
from bb72_continuation_audit import AUDIT_LANES, PAIRS, PAIR_METRICS
import bb72_continuation_audit as auditor
from factorial import read_json
from run import atomic, digest, interval
from select_arms import write_csv


def audited_counts(directory,manifest,complete):
    expected=set(range(complete["blocks"]))
    combined=np.array(manifest["previous_counts"],np.int64)
    paired=np.zeros((len(PAIRS),len(PAIR_METRICS),2),np.int64)
    last_logical=np.zeros(len(WIDTHS),np.int64)
    n=manifest["previous_shots"]
    covered=set()
    manifest_sha=digest(directory/"manifest.json")
    complete_sha=digest(directory/"complete.json")
    auditor_sha=digest(Path(auditor.__file__))
    for lane in range(AUDIT_LANES):
        record=read_json(directory/"audits"/f"{lane:02d}.json")
        if (record["lane"]!=lane or record["case"]!=manifest["case"]
                or record["complete_sha256"]!=complete_sha or record["manifest_sha256"]!=manifest_sha
                or record["auditor_sha256"]!=auditor_sha):
            raise ValueError("an audit lane has the wrong rate or stopping prefix")
        for block, sha in record["events"]:
            if block in covered or block%AUDIT_LANES!=lane:
                raise ValueError("misassigned or repeated event audit")
            marker=directory/"events"/f"{block//4096:05d}"/f"{block:08d}.json"
            if read_json(marker)["sha256"]!=sha:
                raise ValueError("audited event no longer binds its receipt")
            covered.add(block)
        combined+=record["counts"]
        paired+=record["paired"]
        last=record["last_logical"]
        if (last is not None)!=(bool(complete["blocks"]) and lane==(complete["blocks"]-1)%AUDIT_LANES):
            raise ValueError("an audit lane reported an invalid final shot")
        if last is not None:
            last_logical+=last
        n+=record["shots"]
    if (covered!=expected or n!=complete["shots"] or combined.tolist()!=complete["counts"]
            or min(combined[:,0])<TARGET):
        raise ValueError("independent counts did not reproduce the stopping criterion")
    if complete["blocks"] and min(combined[:,0]-last_logical)>=TARGET:
        raise ValueError("the reported stopping shot was later than the first qualifying prefix")
    return n,combined,paired


@lru_cache(maxsize=256)
def count_bounds(errors,shots,prior_errors,prior_shots,alpha=.05):
    if shots==prior_shots:
        return np.asarray(interval(errors,shots,alpha))
    fresh_shots=shots-prior_shots
    old=np.asarray(interval(prior_errors,prior_shots,alpha/2))
    fresh=np.asarray(interval(errors-prior_errors,fresh_shots,alpha/2))
    return (old*prior_shots+fresh*fresh_shots)/shots


def paired_rows(manifest,shots,counts,paired,previous):
    old_shots=manifest["previous_shots"]
    old_counts=np.array(manifest["previous_counts"])
    case,p=manifest["case"],manifest["p"]
    mass=manifest["remaining_mass"]
    exact=np.asarray(manifest["exact_rates"])
    for index,(a,b) in enumerate(PAIRS):
        for j,metric_index in enumerate(PAIR_METRICS):
            metric=METRICS[metric_index]
            old=previous[case,WIDTHS[a],WIDTHS[b],metric]
            old_gains,old_losses=map(int,(old["repairs"],old["new_failures"]))
            gains,losses=map(int,paired[index,j]+[old_gains,old_losses])
            shift=float(exact[b,metric_index]-exact[a,metric_index])
            if (float(old["p"])!=p or int(old["conditional_shots"])!=old_shots
                    or abs(float(old["exact_fault_rate_difference"])-shift)>1e-15
                    or old_losses-old_gains!=old_counts[b,metric_index]-old_counts[a,metric_index]
                    or losses-gains!=counts[b,metric_index]-counts[a,metric_index]):
                raise ValueError("paired counts do not reconcile with measured point totals")
            gains_lo,gains_hi=count_bounds(gains,shots,old_gains,old_shots,.025)
            losses_lo,losses_hi=count_bounds(losses,shots,old_losses,old_shots,.025)
            yield dict(case=case,p=p,metric=metric,reference_k=WIDTHS[a],candidate_k=WIDTHS[b],
                       conditional_shots=shots,repairs=gains,new_failures=losses,
                       exact_fault_rate_difference=shift,rate_difference=shift+mass*(losses-gains)/shots,
                       difference_lo95=shift+mass*(losses_lo-gains_hi),
                       difference_hi95=shift+mass*(losses_hi-gains_lo))


def report(root,final=False):
    rows=[]
    by_rate=[]
    comparisons=[]
    if final:
        with Path(__file__).with_name("bb72-width-paired.csv").open(newline="") as stream:
            prior_pairs={(int(row["case"]),int(row["reference_k"]),int(row["candidate_k"]),row["metric"]):row
                         for row in csv.DictReader(stream)}
    for case in CASES:
        directory=phase(root,case)
        manifest=read_json(directory/"manifest.json")
        complete=load_if_present(directory/"complete.json",None)
        if final:
            if complete is None:
                raise ValueError("the final table requires ten logical errors in every arm")
            shots,counts,paired=audited_counts(directory,manifest,complete)
            comparisons.extend(paired_rows(manifest,shots,counts,paired,prior_pairs))
        else:
            checkpoint=complete or load_if_present(directory/"progress.json",None)
            if checkpoint is None:
                checkpoint={"shots":manifest["previous_shots"],"counts":manifest["previous_counts"]}
            shots=checkpoint["shots"]
            counts=np.asarray(checkpoint["counts"],np.int64)
        p=manifest["p"]
        counts=np.asarray(counts,np.int64)
        exact=np.asarray(manifest["exact_rates"])
        mass=manifest["remaining_mass"]
        by_rate.append((p,shots,counts[:,0].tolist(),bool(complete)))
        for index,k in enumerate(WIDTHS):
            row=dict(case=case,p=p,k=k,conditional_shots=shots,
                     new_representative_shots=shots-manifest["previous_shots"],target=TARGET,
                     meets_logical_error_target=bool(counts[index,0]>=TARGET),
                     status="audited" if final else "target_reached" if complete else "sampling")
            for i,metric in enumerate(METRICS):
                e=int(counts[index,i])
                previous=manifest["previous_shots"]
                previous_errors=manifest["previous_counts"][index][i]
                lo,hi=count_bounds(e,shots,previous_errors,previous)
                row.update({f"{metric}_errors":e,f"new_{metric}_errors":e-previous_errors,
                            f"{metric}_rate":exact[index,i]+mass*e/shots,
                            f"{metric}_lo95":exact[index,i]+mass*lo,
                            f"{metric}_hi95":exact[index,i]+mass*hi})
            rows.append(row)
    prefix="bb72-ten-errors" if final else "bb72-ten-progress"
    write_csv(root/f"{prefix}.csv",list(rows[0]),rows)
    lines=["# Tuned BB72 aSCED at the ten-logical-error target","",
           "The rates use the same tuned settings, affine bank and 32-sweep cap as the earlier width sweep. Each rate uses a common paired prefix across all eight widths. The event counts refer to representative multiple-fault draws. The rate estimates add the exact zero- and one-fault contribution.",
           "","| Noise | Representative draws | New draws | Logical errors at K = 1, 4, 8, 16, 32, 64, 128, 256 | Status |",
           "|---:|---:|---:|---|---|"]
    for case,(p,n,counts,done) in enumerate(by_rate):
        old=int(rows[case*len(WIDTHS)]["conditional_shots"])-int(rows[case*len(WIDTHS)]["new_representative_shots"])
        label="audited" if final else "target reached" if done else "sampling"
        lines.append(f"| {p:g} | {n:,} | {n-old:,} | "+", ".join(map(str,counts))+f" | {label} |")
    lines += ["","Pointwise bounds in the CSV combine separate confidence sequences for the original and fresh samples.",
              "",f"[Rates, bounds and counts]({prefix}.csv)",""]
    if final:
        write_csv(root/"bb72-ten-paired.csv",list(comparisons[0]),comparisons)
        lines += ["## Logical error probability", "",
                  "| Noise | Tuned BP (K = 1) | K = 4 | K = 8 | K = 16 | K = 32 | K = 64 | K = 128 | K = 256 |",
                  "|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for case in CASES:
            selected=[row for row in rows if row["case"]==case]
            cells=[f"{selected[0]['p']:g}",*(f"{row['logical_rate']:.3g}" for row in selected)]
            lines.append("| "+" | ".join(cells)+" |")
        lines += ["", "[Repairs, new failures and paired difference bounds](bb72-ten-paired.csv)", ""]
        lines.extend(["![Logical and block errors by width](bb72-ten-errors.png)",""])
    report_name="BB72-TEN-ERRORS.md" if final else "BB72-TEN-PROGRESS.md"
    target=root/report_name
    temp=target.with_suffix(".tmp")
    temp.write_text("\n".join(lines))
    temp.replace(target)
    if final:
        plot(root,rows)
        native=root/"native"/"variant.json"
        deeper=native.parent/"deeper"/"variant.json"
        atomic(root/"bb72-ten-receipt.json",dict(status="passed",points=len(rows),
            csv_sha256=digest(root/f"{prefix}.csv"),figure_sha256=digest(root/"bb72-ten-errors.png"),
            paired_sha256=digest(root/"bb72-ten-paired.csv"),
            prior_paired_sha256=digest(Path(__file__).with_name("bb72-width-paired.csv")),
            report_sha256=digest(target),sources_sha256=digest(Path(__file__)),
            inputs_sha256=digest(root/"inputs.sha256"),
            certificate_variant_sha256=digest(native) if native.is_file() else None,
            extended_certificate_variant_sha256=digest(deeper) if deeper.is_file() else None,
            manifests={str(case):digest(phase(root,case)/"manifest.json") for case in CASES},
            stopping_receipts={str(case):digest(phase(root,case)/"complete.json") for case in CASES},
            audit_receipts={str(case):[digest(phase(root,case)/"audits"/f"{lane:02d}.json")
                                       for lane in range(AUDIT_LANES)] for case in CASES}))
    for p,n,counts,done in by_rate:
        print(p,n,counts,"audited" if final else "target reached" if done else "sampling",flush=True)
    return all(done for _,_,_,done in by_rate)


def plot(root,rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig,axes=plt.subplots(2,4,figsize=(14,6.5),layout="constrained")
    fig.get_layout_engine().set(rect=(0.,0.,1.,.92))
    x=np.log2(WIDTHS)
    for case in CASES:
        chosen=[row for row in rows if row["case"]==case]
        for j,metric in enumerate(("logical","block")):
            ax=axes[j,case]
            y=np.array([r[f"{metric}_rate"] for r in chosen])
            lower=np.array([r[f"{metric}_lo95"] for r in chosen])
            upper=np.array([r[f"{metric}_hi95"] for r in chosen])
            good=y>0
            ax.plot(x,np.where(good,y,np.nan),marker="o",color="#176d73",markersize=4)
            ax.vlines(x[good],np.maximum(lower[good],1e-12),upper[good],color="#176d73",alpha=.32)
            ax.scatter(x[~good],upper[~good],marker="v",s=24,facecolors="none",edgecolors="#176d73")
            ax.set_xticks(x,[str(k) for k in WIDTHS])
            ax.set_yscale("log")
            ax.set_xlabel("Paths K")
            ax.set_ylabel(("Logical error" if j==0 else "Block failure")+" probability")
            ax.set_title(f"p = {chosen[0]['p']:g}",loc="left",fontweight="bold",fontsize=11)
            ax.grid(axis="y",alpha=.27)
    fig.text(.5,.98,"Tuned standalone BB72 aSCED at the ten-error target",ha="center",va="top",
             fontsize=15,fontweight="bold")
    fig.savefig(root/"bb72-ten-errors.png",dpi=170)
    plt.close(fig)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--final",action="store_true")
    args=parser.parse_args()
    report(args.root,final=args.final)
