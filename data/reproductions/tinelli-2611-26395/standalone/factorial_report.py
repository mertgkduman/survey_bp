"""Collect fixed-denominator affine comparisons and render the paper-style figures."""

import argparse
import hashlib
from pathlib import Path

import numpy as np

from factorial import ANCHORS, BLOCKS, CAP, DEPTHS, FAMILIES, PATHS, SHOTS, bank_file, segment_tasks, variants
from factorial_audit import COUNTERS, row_key
from audit_core import binomial_interval, paired_stats
from audit import read_json
from run import atomic, cases, digest
from select_arms import write_csv

METRICS = ("block", "logical", "detector", "type_ii")


def check_outputs(root):
    bank_gate = read_json(root / "factorial-banks.json")
    data, summary, receipt_hashes = {}, [], {}
    auditor_sha = digest(Path(__file__).with_name("factorial_audit.py"))
    for case, (code, p) in enumerate(cases()):
        path = bank_file(root, case)
        sha = digest(path)
        if bank_gate["status"] != "passed" or sha != bank_gate["sha256"][str(case)]:
            raise ValueError("bank receipt mismatch")
        bank = read_json(path)
        for family in FAMILIES:
            by_variant = {}
            for block in range(BLOCKS):
                audit_path = root / "audit" / f"{case:02d}-{family}-{block:02d}.npz"
                receipt_path = audit_path.with_suffix(".json")
                receipt = read_json(receipt_path)
                expected = dict(case=case, family=family, block=block, shots=SHOTS, bank_sha256=sha,
                                auditor_sha256=auditor_sha, ledger_sha256=digest(audit_path))
                names = {f"w{w}-d{delta}-{first:03d}.npz" for _, _, _, w, delta, first, _
                         in segment_tasks(bank, block, family)}
                if any(receipt.get(k) != v for k, v in expected.items()) or receipt["events"].keys() != names:
                    raise ValueError("incomplete or modified audit receipt")
                receipt_hashes[receipt_path.name] = digest(receipt_path)
                with np.load(audit_path, allow_pickle=False) as arrays:
                    for weight, delta, limit in variants(bank):
                        for k in (1,) if not delta else tuple(k for k in PATHS if k <= limit and k % (1 << delta) == 0):
                            evidence = arrays[row_key(weight, delta, k)]
                            if evidence.shape != (SHOTS, len(COUNTERS)):
                                raise ValueError("audited tile has incorrect shot shape")
                            by_variant.setdefault((weight, delta, k), []).append(evidence)
            for (weight, delta, k), chunks in by_variant.items():
                evidence = np.concatenate(chunks)
                data[case, family, weight, delta, k] = evidence
                n = evidence.shape[0]
                row = dict(case=case, code=code, p=p, family=family, weight=weight, delta=delta, k=k,
                           batches=k // (1 << delta), max_path_sweeps=CAP, shots=n)
                for metric in METRICS:
                    count = int(evidence[:, COUNTERS.index(metric)].sum())
                    lo, hi = binomial_interval(count, n)
                    row.update({f"{metric}_errors": count, f"{metric}_rate": count / n,
                                f"{metric}_lo95": lo, f"{metric}_hi95": hi})
                for field in ("sweeps", "messages", "valid_paths"):
                    row[f"mean_{field}"] = float(evidence[:, COUNTERS.index(field)].mean())
                summary.append(row)
    return data, summary, receipt_hashes


def comparisons(data):
    pairs = []
    for key, candidate in data.items():
        case, family, weight, delta, k = key
        references = {}
        if delta:
            references["baseline"] = (case, family, 0, 0, 1)
            if k // 2 >= (1 << delta):
                references["larger_k_at_same_delta"] = (case, family, weight, delta, k // 2)
            if delta > 2:
                references["more_batches_at_same_k"] = (case, family, weight, 2, k)
            if delta > 4:
                references["intermediate_split_at_same_k"] = (case, family, weight, 4, k)
            if weight == 6:
                references["weight_four"] = (case, family, 4, delta, k)
        if family == "obp":
            references["ordinary_bp"] = (case, "bp", weight, delta, k)
        code, p = cases()[case]
        for name, ref_key in references.items():
            ref = data[ref_key]
            if name == "larger_k_at_same_delta":
                for counter, direction in (("detector", -1), ("valid_paths", 1), ("messages", 1)):
                    col = COUNTERS.index(counter)
                    if np.any(direction * (candidate[:, col] - ref[:, col]) < 0):
                        raise ValueError(f"nested path prefix changes {counter} in the wrong direction: {key}")
            row = dict(case=case, code=code, p=p, comparison=name, shots=len(candidate), family=family,
                       weight=weight, k=k, delta=delta, batches=k // (1 << delta), ref_family=ref_key[1],
                       ref_weight=ref_key[2], ref_delta=ref_key[3], ref_k=ref_key[4],
                       ref_batches=ref_key[4] // (1 << ref_key[3]))
            for metric in METRICS:
                col = COUNTERS.index(metric)
                row[f"reference_{metric}_errors"] = int(ref[:, col].sum())
                row[f"candidate_{metric}_errors"] = int(candidate[:, col].sum())
                row.update({f"{metric}_{k}": v for k, v in paired_stats(ref[:, col], candidate[:, col]).items()})
            pairs.append(row)
    return pairs


def plot(root, summary):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator, ScalarFormatter

    names = {"surface": "Surface d5", "color": "Color d5", "bb72": "BB72"}
    colors = {2: "#147c80", 4: "#bd5b31", 6: "#514985"}

    def block_plot(ax, rows, domain, label, color, style="-", offset=0):
        rows = sorted(rows, key=lambda r: r[domain])
        x = np.asarray([r[domain] for r in rows]) * np.exp(offset)
        y = np.asarray([r["block_rate"] for r in rows])
        positive = y > 0
        ax.plot(x, np.where(positive, y, np.nan), style, color=color, linewidth=1.8, label=label)
        if positive.any():
            intervals = np.array([[r["block_lo95"], r["block_hi95"]] for r in rows])[positive]
            distances = [y[positive] - intervals[:, 0], intervals[:, 1] - y[positive]]
            ax.errorbar(x[positive], y[positive], yerr=distances, fmt="none", color=color,
                        linewidth=.8, alpha=.32, zorder=2)
            ax.scatter(x[positive], y[positive], s=20, color=color, zorder=3)
        if (~positive).any():
            upper = [r["block_hi95"] for r, show in zip(rows, ~positive, strict=True) if show]
            ax.scatter(x[~positive], upper, marker="v", s=22, facecolors="none", edgecolors=color, zorder=3)

    for anchors in (False, True):
        fig, axes = plt.subplots(3, 2, figsize=(11.8, 10), layout="constrained")
        fig.get_layout_engine().set(rect=(0, 0, 1, .88))
        for row_index, (code, case) in enumerate(reversed(list(ANCHORS.items()))):
            for col_index, family in enumerate(FAMILIES):
                ax = axes[row_index, col_index]
                rows = [r for r in summary if r["code"] == code and r["family"] == family
                        and r["weight"] in (0, 4)]
                if anchors:
                    rows = [r for r in rows if r["case"] == case]
                    baseline = next(r for r in rows if r["k"] == 1)
                    y = baseline["block_rate"]
                    if y > 0:
                        ax.axhspan(baseline["block_lo95"], baseline["block_hi95"], color="#474c58", alpha=.10)
                        ax.axhline(y, color="#474c58", linestyle=":", label="Single path")
                    else:
                        ax.scatter([1], [baseline["block_hi95"]], marker="v", facecolors="none",
                                   edgecolors="#474c58", label="Single path")
                    for delta in DEPTHS:
                        block_plot(ax, [r for r in rows if r["delta"] == delta], "k",
                                   f"Δ = {delta}", colors[delta])
                    ax.set_xscale("log", base=2)
                    ax.xaxis.set_major_locator(FixedLocator(PATHS))
                    ax.xaxis.set_major_formatter(ScalarFormatter())
                    ax.set_xlabel("Paths K")
                    subtitle = f"p = {baseline['p']:g}"
                else:
                    baseline = [r for r in rows if not r["delta"]]
                    block_plot(ax, baseline, "p", "Single path", "#474c58", ":", offset=-.045)
                    allocations = ((16, 2), (16, 4), (64, 2), (64, 4), (64, 6))
                    for offset, (k, delta) in enumerate(allocations, start=-1):
                        group = [r for r in rows if r["k"] == k and r["delta"] == delta]
                        block_plot(ax, group, "p", f"K {k}, Δ {delta}", colors[delta],
                                   "--" if k == 16 else "-", offset=.016 * offset)
                    ax.set_xscale("log")
                    ax.xaxis.set_major_locator(FixedLocator(sorted(r["p"] for r in baseline)))
                    ax.xaxis.set_major_formatter(FuncFormatter(lambda p, _: f"{100*p:g}"))
                    ax.xaxis.set_minor_locator(NullLocator())
                    ax.set_xlabel("Physical noise p (%)")
                    subtitle = "Weight 4"
                ax.set_yscale("log")
                ax.set_ylabel("Block failure probability")
                ax.set_title(f"{names[code]} · {family.upper()} · {subtitle}", loc="left", fontsize=11, weight="bold")
                ax.grid(axis="y", alpha=.25)
        handles, labels = axes[0, 0].get_legend_handles_labels()
        fig.legend(handles, labels, loc="center", bbox_to_anchor=(.5, .907), ncol=6,
                   frameon=False, fontsize=9)
        title = "aSCED path allocation at each circuit's highest tested rate" if anchors else "aSCED circuit-level failure curves"
        fig.text(.5, .983, title, ha="center", va="top", fontsize=15, weight="bold")
        note = "Pointwise 95% intervals. Open triangles show upper limits for zero failures."
        if not anchors:
            note += " Small horizontal offsets separate series."
        fig.text(.5, .949, note, ha="center", va="top", fontsize=9)
        fig.savefig(root / ("factorial-anchor-paths.png" if anchors else "factorial-curves.png"), dpi=180)
        plt.close(fig)


def report(root):
    data, summary, receipts = check_outputs(root)
    pairs = comparisons(data)
    write_csv(root / "factorial-results.csv", list(summary[0]), summary)
    write_csv(root / "factorial-pairs.csv", list(pairs[0]), pairs)
    plot(root, summary)
    combined_sha = hashlib.sha256()
    for name, sha in sorted(receipts.items()):
        combined_sha.update(f"{sha}  {name}\n".encode())
    atomic(root / "factorial-final.json", dict(status="passed", rows=len(summary), comparisons=len(pairs),
            audited_tiles=len(receipts), shots_per_rate=BLOCKS*SHOTS,
            input_manifest_sha256=digest(root / "inputs.sha256"),
            report_source_sha256=digest(root / "report-source.sha256"),
            audit_set_sha256=combined_sha.hexdigest(), bank_gate_sha256=digest(root / "factorial-banks.json"),
            results_sha256=digest(root / "factorial-results.csv"), pairs_sha256=digest(root / "factorial-pairs.csv"),
            curves_sha256=digest(root / "factorial-curves.png"), anchors_sha256=digest(root / "factorial-anchor-paths.png")))
    print(len(summary), "measurements and", len(pairs), "paired comparisons", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    report(p.parse_args().root)
