"""Tune finite GB126 affine priors and compare the paired paper grid."""

from argparse import ArgumentParser
from collections import Counter
import csv
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.stats import binom

from all_zero_grid import (
    CAPACITY, Ensemble, WIDTH, audit_material, audit_point,
    digest, point_records, run, write_block,
)
from run import atomic_json
from soft_asced_curves import point_id, points, read


BIAS = (0., 1., 2., 2.75, 3.5, 4.25, 5., 6.5, 8., 10., 14., 20., None)
MIN_STRONG = 2.75
TUNE_WEIGHTS = tuple(range(28))


def strength_counts(n):
    """Uniform conditional depolarizing draws before any decoder is evaluated."""
    blocks, strata = [], []
    for weight in TUNE_WEIGHTS:
        count = 1 if weight == 0 else 512 if weight <= 16 else 192
        rng = np.random.default_rng(np.random.SeedSequence([261126634, weight]))
        sample = np.zeros((count, n), np.uint8)
        if weight:
            support = np.argpartition(rng.random((count, n)), weight - 1, axis=1)[:, :weight]
            sample[np.arange(count)[:, None], support] = rng.integers(1, 4, (count, weight), np.uint8)
        blocks.append(sample)
        strata.append(np.full(count, weight, np.uint8))
    return np.concatenate(blocks), np.concatenate(strata)


def tallies(records, strata):
    outcome = records["outcome"]
    return [np.bincount(outcome[strata == w], minlength=3).tolist() for w in TUNE_WEIGHTS]


def tune(root, index):
    bias = BIAS[index]
    mode = "zero" if bias is None else "bias"
    engine = Ensemble(root, "gb126", "cuda", mode, bias)
    sample, strata = strength_counts(engine.n)
    parts, actual = [], 0
    engine.decode(sample[:8])
    begin = perf_counter()
    for offset in range(0, len(sample), CAPACITY):
        part, paths = engine.decode(sample[offset:offset + CAPACITY])
        parts.append(part)
        actual += paths
    elapsed = perf_counter() - begin
    arrays = {key: np.concatenate([part[key] for part in parts]) for key in parts[0]}
    dest = root / "tune" / f"bias-{index:02d}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    evidence = write_block(dest.with_suffix(".npz"), {"strata": strata, **arrays})
    event = dict(index=index, mode=mode, log_odds=bias, bank_sha256=engine.meta["sha256"],
                 evidence_sha256=evidence, tallies=tallies(arrays, strata), seconds=elapsed, actual_paths=actual)
    atomic_json(dest.with_suffix(".json"), event)
    print("zero" if bias is None else bias, len(sample), sum(v[1]+v[2] for v in event["tallies"]), elapsed, flush=True)


def audit_tuning(root):
    n, detectors, observables, affine, bound, bank_sha = audit_material(root, "gb126")
    truth, strata = strength_counts(n)
    syndrome = detectors(truth)
    lower = np.array([bound.get(s.tobytes()) for s in np.packbits(syndrome, axis=1)], np.uint8)
    observed = []
    for index, bias in enumerate(BIAS):
        p = root / "tune" / f"bias-{index:02d}"
        row = read(p.with_suffix(".json"))
        if ((index, bias, bank_sha) != (row["index"], row["log_odds"], row["bank_sha256"])
                or row["evidence_sha256"] != digest(p.with_suffix(".npz"))):
            raise ValueError("wrong or changed bias screen input")
        with np.load(p.with_suffix(".npz"), allow_pickle=False) as saved:
            if (not np.array_equal(saved["truth"], truth) or not np.array_equal(saved["strata"], strata)
                    or not np.array_equal(saved["syndrome"], syndrome) or not np.array_equal(saved["lower"], lower)):
                raise ValueError("biased screen does not use the prespecified strata")
            selected, winner, examined = (saved[k] for k in ("selected", "winner", "examined"))
            ok = winner >= 0
            outcome = np.where(ok, 2*np.any(observables(selected) != observables(truth), axis=1), 1)
            if (not np.array_equal(outcome, saved["outcome"])
                    or not np.array_equal(detectors(selected[ok]), syndrome[ok])
                    or np.any(examined > WIDTH["gb126"]) or np.any(winner >= examined)
                    or np.any((examined < WIDTH["gb126"]) & (~ok | (np.count_nonzero(selected, axis=1) != lower)))):
                raise ValueError("biased screen outcomes do not reconcile")
            if row["tallies"] != tallies({"outcome": outcome}, strata):
                raise ValueError("biased screen stratum counts do not reconcile")
            nonzero = 0
            for group in np.unique(winner[ok]):
                assigned = affine[group](selected[winner == group])
                nonzero += int(np.any(assigned != 0, axis=1).sum())
            if bias is None and nonzero:
                raise ValueError("all-zero screen violated its prescribed parity")
            row["nonzero_affine_winners"] = nonzero
        observed.append(row)
    return observed


def select(root):
    observed = audit_tuning(root)
    rows, choices = [], {}
    for code, rate in points():
        if code != "gb126":
            continue
        n = audit_material(root, code)[0]
        mass = binom.pmf(TUNE_WEIGHTS, n, rate)
        group = []
        for choice in observed:
            counts = np.asarray(choice["tallies"])
            fractions = counts[:, 1:] / counts.sum(axis=1, keepdims=True)
            i, ii = mass @ fractions
            group.append(dict(p=rate, mode=choice["mode"], log_odds=choice["log_odds"],
                              estimated_type_i=float(i), estimated_type_ii=float(ii), estimated_ler=float(i+ii),
                              omitted_tail=float(binom.sf(TUNE_WEIGHTS[-1], n, rate)),
                              screen_nonzero_winners=choice["nonzero_affine_winners"]))
        winner = min((r for r in group if r["log_odds"] is not None and r["log_odds"] >= MIN_STRONG),
                     key=lambda r: (r["estimated_ler"], r["estimated_type_i"], r["log_odds"]))
        choices[point_id(code, rate)] = winner
        rows.extend(group)
    write_csv(root / "bias-screen.csv", rows)
    atomic_json(root / "selection.json", choices)
    print("Selected finite zero log odds", {k: row["log_odds"] for k, row in choices.items()}, flush=True)


def confirm(root, index, seconds):
    code, rate = points()[index]
    selected = read(root/"selection.json")[point_id(code, rate)]
    run(root/"bias", index, "cuda", seconds, mode="bias", bias=selected["log_odds"])


def paired(left, right, code, rate):
    point = point_id(code, rate)
    a, b = (base / "points" / point for base in (left, right))
    counts = Counter()
    for left_record, right_record in zip(point_records(a), point_records(b)):
        index = left_record["block"]
        if right_record["block"] != index:
            raise ValueError("paired point batches are not aligned")
        n = min(left_record["retained"], right_record["retained"])
        with np.load(a/f"block-{index:07d}.npz", allow_pickle=False) as x, \
                np.load(b/f"block-{index:07d}.npz", allow_pickle=False) as y:
            if not np.array_equal(x["truth"][:n], y["truth"][:n]):
                raise ValueError("paired point samples differ")
            u, v = x["outcome"][:n], y["outcome"][:n]
            counts.update(shots=n, left_type_i=int(np.count_nonzero(u == 1)),
                          left_type_ii=int(np.count_nonzero(u == 2)), right_type_i=int(np.count_nonzero(v == 1)),
                          right_type_ii=int(np.count_nonzero(v == 2)),
                          left_only=int(np.count_nonzero((u != 0) & (v == 0))),
                          right_only=int(np.count_nonzero((u == 0) & (v != 0))))
    return dict(counts)


def write_csv(path, rows):
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def fields(prefix, row):
    ordered = ("shots", "errors", "type_i", "type_ii", "ler", "ci95_low", "ci95_high", "warm_seconds",
               "actual_paths", "nonzero_affine_winners", "cpu_replay_differences")
    return {f"{prefix}_{key}": row[key] for key in ordered}


def collect(root, zero):
    full, bias_results = [], []
    selection = read(root / "selection.json")
    for code, rate in points():
        a = audit_point(zero, code, rate)
        b = audit_point(root/"regular", code, rate)
        common = paired(zero, root/"regular", code, rate)
        if common["shots"] != min(a["shots"], b["shots"]):
            raise ValueError("paired comparison does not cover the common stream")
        row = dict(code=code, p=rate, K=a["K"], zero_graphs=a["K"], regular_graphs=a["K"]//4,
                   paper_ler=a["paper_ler"], **fields("zero", a), **fields("regular", b),
                   zero_over_regular_ler=a["ler"]/b["ler"],
                   **{f"paired_{k}": v for k, v in common.items()})
        full.append(row)
        if code == "gb126":
            c = audit_point(root/"bias", code, rate)
            sel = selection[point_id(code, rate)]
            if c["bias"] != sel["log_odds"]:
                raise ValueError("evaluated bias differs from the frozen calibration")
            cz = paired(root/"bias", zero, code, rate)
            cr = paired(root/"bias", root/"regular", code, rate)
            if (cz["shots"], cr["shots"]) != (min(c["shots"], a["shots"]), min(c["shots"], b["shots"])):
                raise ValueError("incomplete biased paired comparisons")
            bias_results.append(dict(**row, bias_log_odds=c["bias"], bias_P0=1/(1+np.exp(-c["bias"])),
                **fields("bias", c), bias_over_zero_ler=c["ler"]/a["ler"],
                bias_over_regular_ler=c["ler"]/b["ler"],
                **{f"bias_vs_zero_{k}": v for k, v in cz.items()}, **{f"bias_vs_regular_{k}": v for k, v in cr.items()}))
        print("Audited", code, rate, flush=True)
    write_csv(root/"paired-paper-grid.csv", full)
    write_csv(root/"gb126-biased.csv", bias_results)


def plot(root):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    with (root/"paired-paper-grid.csv").open(newline="") as handle:
        data = list(csv.DictReader(handle))
    with (root/"gb126-biased.csv").open(newline="") as handle:
        biased = list(csv.DictReader(handle))
    fig, axes = plt.subplots(1, 3, figsize=(12.8, 4.4))

    def panel(ax, rows, mode, label, color, marker):
        x = np.array([100*float(v["p"]) for v in rows])
        y, lo, hi = (np.array([float(v[f"{mode}_{k}"]) for v in rows])
                     for k in ("ler", "ci95_low", "ci95_high"))
        ax.errorbar(x, y, yerr=(y-lo,hi-y), color=color, marker=marker, markersize=4,
                    linewidth=1.3, capsize=2, label=label)

    for ax, (code, name) in zip(axes, (("gb46","GB46"),("toric128","Toric128"),("gb126","GB126")), strict=True):
        rows = [r for r in data if r["code"] == code]
        panel(ax, rows, "regular", "Regular aSCED", "#374151", "s")
        panel(ax, rows, "zero", "All-zero", "#007F7B", "o")
        if code == "gb126":
            panel(ax, biased, "bias", "Finite zero bias", "#AB431A", "^")
        ax.set_title(f"{name} · K={WIDTH[code]}", loc="left", fontweight="bold")
        ax.set_yscale("log")
        ax.set_xlabel("Physical depolarizing rate (%)")
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", color="#E3E6EC")
        ax.legend(frameon=False, fontsize=8)
    axes[0].set_ylabel("Logical block error rate")
    fig.tight_layout()
    for ext in ("pdf","png"):
        fig.savefig(root/f"paired-paper-grid.{ext}", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("stage", choices=("tune", "select", "confirm", "collect", "plot"))
    parser.add_argument("--task", type=int, default=0)
    parser.add_argument("--seconds", type=float, default=6800.)
    parser.add_argument("--zero", type=Path)
    args = parser.parse_args()
    if args.stage == "tune":
        tune(args.root, args.task)
    elif args.stage == "select":
        select(args.root)
    elif args.stage == "confirm":
        confirm(args.root, args.task, args.seconds)
    elif args.stage == "plot":
        plot(args.root)
    else:
        if args.zero is None:
            parser.error("provide the prior all-zero ledgers with --zero")
        collect(args.root, args.zero)
