"""Paired code-capacity screen and fixed holdout for BP-inferred affine bits."""

from argparse import ArgumentParser
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.stats import beta, binomtest

from bp_registry.quaternary.asced_virtual import VirtualAscedGraph, VirtualFixSchedule
from run import atomic_json, parity, prepare


CASES = {
    "gb46-ordinary": dict(code="gb46", p=.06, overcomplete=False, delta=2, paths=16),
    "gb46-overcomplete": dict(code="gb46", p=.06, overcomplete=True, delta=2, paths=16),
    "gb46-overcomplete-d4": dict(code="gb46", p=.06, overcomplete=True, delta=4, paths=16),
    "toric128-overcomplete": dict(code="toric128", p=.075, overcomplete=True, delta=2, paths=16),
}
SCHEDULES = {
    **{f"soft-{t}-{d}": VirtualFixSchedule(t, d)
       for t,d in [(1,0),(1,1),(1,2),(2,0),(2,1),(2,2),(3,0),(3,1),(4,1),(6,0)]},
    "soft-1-1-least": VirtualFixSchedule(1, 1, order="least"),
    "soft-1-1-index": VirtualFixSchedule(1, 1, order="index"),
}
CONTROL = ("enumerated", "all-zero", "staged-zero")
TUNE_SHOTS, HOLDOUT_SHOTS, SHARDS = 256, 512, 8


def wide_batches(case):
    return (2, 4) if CASES[case]["delta"] == 4 else (8, 16)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text())


def cohort(case, stage, shard, n):
    seed = 202611240670 + 1000 * list(CASES).index(case) + {"tune": 0, "holdout": 100, "wide": 200}[stage] + shard
    rng = np.random.default_rng(seed)
    size = (TUNE_SHOTS if stage == "tune" else HOLDOUT_SHOTS, n)
    active = rng.random(size) < CASES[case]["p"]
    truth = rng.integers(1, 4, size, dtype=np.uint8) * active
    return truth, seed


def specs(case):
    delta = CASES[case]["delta"]
    cap = 12 if CASES[case]["overcomplete"] else 25
    return {name: schedule for name, schedule in SCHEDULES.items()
            if schedule.first_sweep + (delta - 1) * schedule.interval <= cap}


def load_graphs(source, case, batches=None):
    point = dict(CASES[case])
    if batches is not None:
        point["paths"] = batches << point["delta"]
    original, logical, reference, cap, hashes = prepare(source, point)
    measured = len(original)
    graphs = [(VirtualAscedGraph(graph, mapping[:, measured:]), mapping[:, :measured])
              for graph, mapping in reference]
    return original, logical, graphs, cap, hashes, reference


def decode(physical_syndrome, prepared, arm, schedule=None):
    original, _, graphs, cap, _, _ = prepared
    count, n = len(physical_syndrome), original.shape[1] // 2
    best = np.zeros((count, n), np.uint8)
    best_weight = np.full(count, n+1)
    winners = np.full(count, -1)
    path_sweeps, path_work, path_valid, fixes, fix_times, margins = [], [], [], [], [], []
    for graph, measured_map in graphs:
        measured_targets = (physical_syndrome @ measured_map.T) & 1
        assignments = range(1 << graph.virtual_map.shape[1]) if arm == "enumerated" else (0,) if arm == "all-zero" else (None,)
        for fixed in assignments:
            result = graph.run_batch(measured_targets, max_iterations=cap, fixed_assignment=fixed,
                                     schedule=schedule or VirtualFixSchedule())
            original_valid = np.all(parity(result.candidates, original) == physical_syndrome, axis=1)
            if np.any(result.converged & ~original_valid):
                raise ValueError("virtual path violates the original stabilizer syndrome")
            weight = np.count_nonzero(result.candidates, axis=1)
            better = result.converged & (weight < best_weight)
            best[better], best_weight[better], winners[better] = result.candidates[better], weight[better], len(path_work)
            path_sweeps.append(result.sweeps)
            path_work.append(result.directed_updates)
            path_valid.append(result.converged)
            fixes.append(result.fixed_bits)
            fix_times.append(result.fix_sweeps)
            margins.append(result.fix_llrs)
    return dict(
        candidate=best, winner=winners, path_sweeps=np.stack(path_sweeps, axis=1),
        path_work=np.stack(path_work, axis=1), path_valid=np.stack(path_valid, axis=1),
        fixed_bits=np.stack(fixes, axis=1), fix_times=np.stack(fix_times, axis=1),
        fix_llrs=np.stack(margins, axis=1),
    )


def evidence(result):
    phase = result["outcome"]
    return dict(
        shots=len(phase), type_i=int(np.count_nonzero(phase == 1)), type_ii=int(np.count_nonzero(phase == 2)),
        edge_updates=int(result["path_work"].sum()), sweeps=int(result["path_sweeps"].sum()),
        paths=result["path_sweeps"].shape[1], nonzero_assignments=int(np.any(result["fixed_bits"], axis=2).sum()),
    )


def run_arm(output, case, stage, shard, arm, prep, sample, seed, schedule):
    physical_syndrome = parity(sample, prep[0])
    decode(physical_syndrome[:2], prep, arm, schedule)
    start = perf_counter()
    result = decode(physical_syndrome, prep, arm, schedule)
    seconds = perf_counter() - start
    failed = np.any(parity(result["candidate"], prep[1]) != parity(sample, prep[1]), axis=1)
    result["outcome"] = np.where(result["winner"] < 0, 1, np.where(failed, 2, 0)).astype(np.uint8)
    result.update(truth=sample, syndrome=physical_syndrome)
    folder = output / stage / case
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{arm}-{shard:02d}.npz"
    temp = path.with_suffix(".tmp.npz")
    np.savez_compressed(temp, **result)
    os.replace(temp, path)
    row = dict(
        **evidence(result), code=case, stage=stage, shard=shard, arm=arm,
        schedule=asdict(schedule) if schedule else None, seed=seed, warm_seconds=seconds,
        input_sha256=prep[4], sample_sha256=sha256(sample.tobytes()).hexdigest(), ledger_sha256=digest(path),
    )
    atomic_json(path.with_suffix(".json"), row)
    print(json.dumps({key: value for key,value in row.items() if key != "input_sha256"}), flush=True)


def arm_record(output, stage, case, arm, shard):
    path = output / stage / case / f"{arm}-{shard:02d}.json"
    row = read(path)
    archive = path.with_suffix(".npz")
    if row["ledger_sha256"] != digest(archive):
        raise ValueError("altered per-shot ledger")
    return row, archive


def select(output):
    result = {}
    for case in CASES:
        rows = [(name, arm_record(output, "tune", case, name, 0)[0]) for name in specs(case)]
        if len({row["sample_sha256"] for _,row in rows}) != 1:
            raise ValueError("tuning shots differ across the arms")
        ranked = sorted(rows, key=lambda item: (
            item[1]["type_i"], item[1]["type_i"] + item[1]["type_ii"], item[1]["edge_updates"], item[0],
        ))
        result[case] = {"winner": ranked[0][0], "ranked": dict(ranked)}
    atomic_json(output / "selection.json", result)


def interval(k, n):
    return [float(beta.ppf(.025,k,n-k+1)) if k else 0., float(beta.ppf(.975,k+1,n-k)) if k<n else 1.]


def verify_ledger(ledger, prep, row, sample):
    for k,v in evidence(ledger).items():
        if row[k] != v:
            raise ValueError(f"ledger aggregate mismatch in {k}")
    measured = parity(sample, prep[0])
    candidate = ledger["candidate"]
    terms = ledger["path_valid"]
    selected = ledger["winner"] >= 0
    truth_logical = parity(sample, prep[1])
    result_logical = parity(candidate, prep[1])
    full = np.where(selected, np.any(truth_logical != result_logical, axis=1) * 2, 1)
    if (not np.array_equal(ledger["truth"], sample)
            or row["sample_sha256"] != sha256(sample.tobytes()).hexdigest()
            or not np.array_equal(ledger["syndrome"], measured)
            or not np.array_equal(full, ledger["outcome"])
            or not np.array_equal(selected, terms.any(axis=1))
            or np.any(parity(candidate, prep[0])[selected] != measured[selected])):
        raise ValueError("holdout ledger disagrees with the original-code evaluator")
    i = 0
    for graph, _ in prep[2]:
        for _ in range(1 << graph.virtual_map.shape[1] if row["arm"] == "enumerated" else 1):
            physical = int(graph.graphs[0][0, -1])
            sweeps = ledger["path_sweeps"][:, i]
            times = ledger["fix_times"][:, i]
            work = 2 * (physical * sweeps + times @ graph.virtual_map.sum(axis=0, dtype=np.int64))
            if np.any(times < 0) or np.any(times > sweeps[:,None]) or not np.array_equal(work, ledger["path_work"][:,i]):
                raise ValueError("affine fixation cost disagrees with executed edge work")
            i += 1


def report(output, source, stage="holdout"):
    selection = read(output / "selection.json")
    result = {}
    for case in CASES:
        base = load_graphs(source, case)
        wider = {f"soft-{count}-graphs": load_graphs(source, case, count) for count in wide_batches(case)} if stage == "wide" else {}
        arms = ("soft", "enumerated", *wider) if wider else ("soft", *CONTROL)
        records, flags = {}, {}
        for arm in arms:
            prep = wider.get(arm, base)
            rows, outcomes = [], []
            for shard in range(SHARDS):
                sample, seed = cohort(case, stage, shard, prep[0].shape[1]//2)
                row, path = arm_record(output, stage, case, arm, shard)
                if row["seed"] != seed or row["input_sha256"] != prep[4]:
                    raise ValueError("holdout provenance mismatch")
                with np.load(path, allow_pickle=False) as ledger:
                    verify_ledger(ledger, prep, row, sample)
                    outcomes.append(ledger["outcome"])
                rows.append(row)
            totals = {k:sum(row[k] for row in rows) for k in
                      ("shots","type_i","type_ii","edge_updates","sweeps","warm_seconds","nonzero_assignments")}
            errors = totals["type_i"] + totals["type_ii"]
            records[arm] = dict(**totals, paths=rows[0]["paths"], fer=errors/totals["shots"], ci95=interval(errors,totals["shots"]))
            flags[arm] = np.concatenate(outcomes) != 0
        paired = {}
        for arm in (("soft", *wider) if wider else CONTROL):
            left, right = (arm, "enumerated") if wider else ("soft", arm)
            a = int(np.count_nonzero(flags[left] & ~flags[right]))
            b = int(np.count_nonzero(~flags[left] & flags[right]))
            paired[arm] = dict(left=left, right=right, left_only=a, right_only=b,
                               p_value=binomtest(a,a+b).pvalue if a+b else 1.)
        result[case] = {"schedule": selection[case]["winner"], "methods": records, "paired": paired}
    atomic_json(output / ("wide-report.json" if stage == "wide" else "report.json"), result)
    print(json.dumps(result, indent=2))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("tune","select","holdout","report","wide","wide-report"))
    parser.add_argument("--source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--arm", choices=SCHEDULES)
    parser.add_argument("--shard", type=int, default=0)
    args = parser.parse_args()
    if args.stage == "select":
        return select(args.output)
    if args.source is None:
        parser.error("--source is required to load the released graphs")
    if args.stage in {"report", "wide-report"}:
        return report(args.output, args.source, "wide" if args.stage == "wide-report" else "holdout")
    if args.case is None:
        parser.error("--case is required for a decoding run")
    if args.stage == "tune" and (args.arm not in specs(args.case) or args.shard != 0):
        parser.error("tuning requires an eligible --arm and shard 0")
    if args.stage != "tune" and not 0 <= args.shard < SHARDS:
        parser.error("--shard is outside the declared holdout")
    prep = load_graphs(args.source, args.case)
    sample, seed = cohort(args.case, args.stage, args.shard, prep[0].shape[1]//2)
    if args.stage == "tune":
        return run_arm(args.output,args.case,"tune",0,args.arm,prep,sample,seed,specs(args.case)[args.arm])
    winner = read(args.output / "selection.json")[args.case]["winner"]
    selected = specs(args.case)[winner]
    if args.stage == "wide":
        arms = [("soft", prep, selected), ("enumerated", prep, None)]
        for count in wide_batches(args.case):
            arms.append((f"soft-{count}-graphs", load_graphs(args.source, args.case, count), selected))
        for arm, model, schedule in arms[args.shard%4:] + arms[:args.shard%4]:
            run_arm(args.output, args.case, "wide", args.shard, arm, model, sample, seed, schedule)
        return
    arms = [("soft", selected), ("all-zero", None), ("enumerated", None),
            ("staged-zero", VirtualFixSchedule(selected.first_sweep, selected.interval, "zero", selected.order))]
    for arm, schedule in arms[args.shard%4:] + arms[:args.shard%4]:
        run_arm(args.output,args.case,"holdout",args.shard,arm,prep,sample,seed,schedule)


if __name__ == "__main__":
    main()
