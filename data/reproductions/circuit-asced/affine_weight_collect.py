"""Audit and summarize the paired BB70 affine-weight experiment."""

from argparse import ArgumentParser
from collections import Counter
import csv
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from scipy.stats import binomtest

from affine_weight_study import BASES, BATCH, HARD, SHARDS, SHARD_SHOTS, choose, matrices, setup, stage_choices, verify
from bp_registry.circuit.asced import WorkingGraph, quotient_signatures
from campaign import atomic, digest, interval, read


def audit_view(model, spec, layout):
    graph = WorkingGraph(model, spec)
    degree = np.bincount(graph.columns, minlength=model.table.variable_count)
    return SimpleNamespace(spec=spec, weights=layout, working=graph, degree=degree,
                           cuts=np.c_[np.zeros(spec.groups, int), np.cumsum(layout, axis=1)],
                           incident=np.bincount(model.variables, minlength=len(degree)) > 0,
                           signatures=quotient_signatures(model))


def write_table(path, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def layout_label(layout):
    counts = Counter(map(tuple, layout))
    return " + ".join(f"{a}x{b}:{count}" for (a, b), count in sorted(counts.items()))


def recheck_screen(root, stage):
    for basis in BASES:
        spec, (_, model, masks) = setup(root, basis)
        sample_prefix = "fraction" if stage == "fraction" else "training"
        prepared = root / f"{sample_prefix}-{basis}.npz"
        receipt = read(prepared.with_suffix(".json"))
        if digest(prepared) != receipt["sha256"]:
            raise ValueError("training receipt changed")
        sample = matrices(prepared)
        sl = slice(HARD, 2*HARD) if stage == "mixed" else slice(0, HARD)
        for index, layout in enumerate(stage_choices(root, stage)):
            file = root / stage / f"{index:02}" / f"{basis}.npz"
            stats = read(file.with_suffix(".json"))
            if stats["sha256"] != digest(file):
                raise ValueError("screen result changed")
            data = matrices(file)
            if (not np.array_equal(data["ids"], sample["ids"][sl])
                    or not np.array_equal(data["detectors"], sample["det"][sl])
                    or not np.array_equal(data["observables"], sample["obs"][sl])
                    or not np.all(data["path_stats"][:, 0, 1] > 0)):
                raise ValueError("screen used a different set of stalls")
            check = verify(data, model, masks, audit_view(model, spec, layout))
            if check.tolist() != stats["totals"]:
                raise ValueError("audited screen count differs from receipt")


def choose_verified(root, stage):
    recheck_screen(root, stage)
    choose(root, stage)
    ranking = read(root / f"{stage}-ranking.json")
    rows = []
    for i, row in enumerate(ranking, 1):
        stats = {k: row[k] for k in ("shots", "errors", "invalid", "invalid_errors", "sweeps", "updates")}
        rows.append(dict(rank=i, arm=row["index"], layout=layout_label(row["profile"]), **stats,
                         mean_row_weight=float(np.mean(row["profile"])),
                         x_errors=row["basis_totals"][0][1], z_errors=row["basis_totals"][1][1]))
    write_table(root / f"{stage}-ranking.csv", rows)
    if stage in ("mixed", "fraction"):
        chosen = read(root / "choice.json")
        mixed = next(r for r in ranking if len(set(np.asarray(r["profile"]).flat)) > 1)
        chosen["mixed_stage_winner"] = chosen["mixed"]
        chosen["mixed"] = mixed
        atomic(root / "choice.json", chosen)
        print("Final uniform and mixed arms", layout_label(chosen["uniform"]["profile"]),
              layout_label(chosen["mixed"]["profile"]), flush=True)


def collect(root):
    profiles = [tuple(map(tuple, layout)) for layout in stage_choices(root, "confirm")]
    totals = {arm: {} for arm in range(3)}
    outcomes = {arm: {} for arm in range(3)}
    seconds = {arm: {} for arm in range(3)}
    for basis in BASES:
        spec, (_, model, masks) = setup(root, basis)
        views = [audit_view(model, spec, layout) for layout in profiles]
        for arm, layout in enumerate(profiles):
            use = profiles.index(layout)
            nums = np.zeros(9, np.int64)
            failures = []
            sample_time = 0.
            for shard in range(SHARDS):
                source = root / "confirm-samples" / basis / f"{shard:02}.npz"
                receipt = read(source.with_suffix(".json"))
                if (receipt["basis"], receipt["shard"], receipt["shots"], receipt["sha256"]) != (
                        basis, shard, SHARD_SHOTS, digest(source)):
                    raise ValueError("confirmation input disagrees with its manifest")
                expected = matrices(source)
                for block in range(SHARD_SHOTS//(4*BATCH)):
                    file = root / "confirm" / str(use) / basis / f"{shard:02}" / f"{block:03}.npz"
                    receipt = read(file.with_suffix(".json"))
                    if (receipt["basis"], receipt["arm"], receipt["shard"], receipt["block"],
                            receipt["sha256"]) != (basis, use, shard, block, digest(file)):
                        raise ValueError("confirmation result disagrees with its manifest")
                    data = matrices(file)
                    if (not np.array_equal(data["detectors"], expected["det"][block])
                            or not np.array_equal(data["observables"], expected["obs"][block])):
                        raise ValueError("confirmation did not replay common paired samples")
                    audited = verify(data, model, masks, views[arm])
                    if audited.tolist() != receipt["totals"]:
                        raise ValueError("confirmation count changed during independent scoring")
                    nums += audited
                    failures.append(np.any(data["prediction"] != data["observables"], axis=1))
                    if block:
                        sample_time += receipt["seconds"]
            if nums[0] != SHARDS*SHARD_SHOTS:
                raise ValueError("fixed confirmation horizon changed")
            totals[arm][basis] = nums
            outcomes[arm][basis] = np.concatenate(failures)
            seconds[arm][basis] = sample_time
            print("audited", arm, basis, nums.tolist(), flush=True)
    results = []
    for arm, label in enumerate(("singleton", "uniform", "mixed")):
        row = dict(arm=label, layout=layout_label(profiles[arm]),
                   alias_of=("" if arm == profiles.index(profiles[arm]) else
                             ("singleton", "uniform", "mixed")[profiles.index(profiles[arm])]))
        ler, low, high = 0., 0., 0.
        for basis in BASES:
            n, e, vg, vb, ig, ib, sweeps, updates, _ = map(int, totals[arm][basis])
            a, b = interval(e, n, True, -1)
            ler += e/n
            low += a
            high += b
            values = dict(shots=n, errors=e, invalid=ig+ib, invalid_errors=ib, valid_errors=vb,
                          sweeps=sweeps, directed_updates=updates,
                          warm_seconds=seconds[arm][basis])
            row.update({basis + "_" + k: v for k, v in values.items()})
        row.update(ler_per_cycle=ler/9, ci95_low=low/9, ci95_high=high/9)
        results.append(row)
    write_table(root / "confirmation.csv", results)
    comparisons = []
    for new, old in ((1, 0), (2, 0), (2, 1)):
        for basis in (*BASES, "pooled"):
            parts = BASES if basis == "pooled" else (basis,)
            a = np.concatenate([outcomes[new][b] for b in parts])
            b = np.concatenate([outcomes[old][b] for b in parts])
            rescued = int((~a & b).sum())
            lost = int((a & ~b).sum())
            comparisons.append(dict(arm=results[new]["arm"], against=results[old]["arm"], basis=basis,
                                    shots=len(a), rescued=rescued, lost=lost,
                                    p_exact=binomtest(rescued, rescued+lost).pvalue if rescued+lost else 1.))
    write_table(root / "paired.csv", comparisons)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("stage", choices=("choose-uniform", "choose-mixed", "choose-fraction", "collect"))
    args = p.parse_args()
    if args.stage == "collect":
        collect(args.root)
    else:
        choose_verified(args.root, args.stage.removeprefix("choose-"))


if __name__ == "__main__":
    main()
