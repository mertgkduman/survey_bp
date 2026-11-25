"""Audit and compare complete paper-grid soft aSCED at measured CPU budgets."""

from argparse import ArgumentParser
from copy import copy
import csv
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
from platform import node
from time import perf_counter

import numpy as np
from scipy.stats import beta, binomtest

from bp_registry.quaternary.asced_virtual import VirtualAscedGraph, VirtualFixSchedule
from bp_registry.quaternary.compiled import CompiledBp4Graph
from run import CODES, atomic_json, bits, parity
from soft_asced_banks import HARD_WIDTH


HERE = Path(__file__).resolve().parent
FIGURE_CODE = {"2": "gb46", "3": "toric128", "4": "toric128", "5": "gb126"}
CAL_SHOTS = 32
SHARD_SHOTS = 128
SHARDS = 16
COST_SHARDS = 4
ANCHORS = {"gb46": .06, "toric128": .075, "gb126": .06}
SCHEDULES = {
    "gb46": {2: VirtualFixSchedule(1, 0), 4: VirtualFixSchedule(1, 2)},
    "toric128": {2: VirtualFixSchedule(2, 2), 4: VirtualFixSchedule(2, 2)},
    "gb126": {2: VirtualFixSchedule(1, 1), 4: VirtualFixSchedule(1, 2)},
}


def read(path):
    return json.loads(path.read_text())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def paper_points():
    with (HERE / "paper-points.csv").open(newline="") as handle:
        return tuple({**row, "code": FIGURE_CODE[row["figure"]], "p": float(row["p"]),
                      "reported": float(row["reported"])} for row in csv.DictReader(handle))


def points():
    return tuple(sorted({(row["code"], row["p"]) for row in paper_points()},
                        key=lambda point: (list(CODES).index(point[0]), point[1])))


def point_id(code, rate):
    return f"{code}-{round(rate*1000):03d}"


def cohort(code, rate, n, stage, shard):
    seed = 261124700_000 + 100_000*list(CODES).index(code) + 200*round(rate*1000) + 100*int(stage == "holdout") + shard
    rng = np.random.default_rng(seed)
    shape = (CAL_SHOTS if stage == "calibrate" else SHARD_SHOTS, n)
    return rng.integers(1, 4, shape, dtype=np.uint8) * (rng.random(shape) < rate), seed


class Bank:
    def __init__(self, root, code, delta, limit=None):
        path = root / "banks" / f"{code}-d{delta}.npz"
        self.meta = read(path.with_suffix(".json"))
        if self.meta["sha256"] != digest(path):
            raise ValueError("graph bank digest drift")
        _, _, _, p0, self.cap = CODES[code]
        with np.load(path, allow_pickle=False) as archive:
            self.measured = bits(archive["measured"])
            self.logical = bits(archive["logical"])
            matrices = archive["checks"][:limit]
            maps = archive["maps"][:limit]
        self.delta = delta
        self.measured_rows, self.n = len(self.measured), matrices.shape[2]
        prior = np.broadcast_to([1-p0, p0/3, p0/3, p0/3], (self.n, 4))
        self.graphs = tuple((VirtualAscedGraph(CompiledBp4Graph.from_working_checks(g, prior), m[:, self.measured_rows:]),
                             m[:, :self.measured_rows]) for g, m in zip(matrices, maps, strict=True))

    def __len__(self):
        return len(self.graphs)

    def warm(self, syndrome, hard, schedule):
        graph, mapping = self.graphs[0]
        target = (syndrome[:2] @ mapping.T) & 1
        graph.run_batch(target, max_iterations=self.cap, schedule=schedule or VirtualFixSchedule(),
                        fixed_assignment=0 if hard else None)


def scan(bank, syndrome, truth, *, width, hard=False, schedule=None, extra_mark=None, target_seconds=None):
    """Decode every graph in order and retain exact prefix outcomes and timings."""
    n = len(syndrome)
    candidate = np.zeros((n, bank.n), np.uint8)
    winner = np.full(n, -1, np.int32)
    best_weight = np.full(n, bank.n + 1, np.int16)
    chosen_assignment = np.zeros((n, bank.delta), np.uint8)
    fixed_at = np.zeros((n, bank.delta), np.int16)
    sweeps, work = np.zeros(n, np.int64), np.zeros(n, np.int64)
    valid_paths, path_nonzero = np.zeros(n, np.int32), np.zeros(n, np.int32)
    truth_logical = parity(truth, bank.logical)
    records = {}
    history = []
    elapsed = 0.
    best_gap = np.inf
    reached_target = False
    path_id = 0
    bank.warm(syndrome, hard, schedule)

    def record(count):
        physical_fit = winner >= 0
        predicted = parity(candidate, bank.logical)
        outcome = np.where(physical_fit, np.any(predicted != truth_logical, axis=1) * 2, 1).astype(np.uint8)
        return (dict(width=count, paths=path_id, seconds=elapsed),
                dict(candidate=candidate.copy(), outcome=outcome, winner=winner.copy(),
                     sweeps=sweeps.copy(), work=work.copy(), valid_paths=valid_paths.copy(),
                     nonzero_assignments=path_nonzero.copy(), fixed_bits=chosen_assignment.copy(),
                     fix_times=fixed_at.copy()))

    for batch, (graph, mapping) in enumerate(bank.graphs[:width], start=1):
        start = perf_counter()
        targets = (syndrome @ mapping.T) & 1
        assignments = range(1 << bank.delta) if hard else (None,)
        for assignment in assignments:
            result = graph.run_batch(targets, max_iterations=bank.cap, schedule=schedule or VirtualFixSchedule(),
                                     fixed_assignment=assignment)
            valid = result.converged
            if np.any(parity(result.candidates[valid], bank.measured) != syndrome[valid]):
                raise ValueError("a working path violated the measured syndrome")
            weight = np.count_nonzero(result.candidates, axis=1)
            better = valid & (weight < best_weight)
            candidate[better], winner[better], best_weight[better] = result.candidates[better], path_id, weight[better]
            chosen_assignment[better] = result.fixed_bits[better]
            fixed_at[better] = result.fix_sweeps[better]
            sweeps += result.sweeps
            work += result.directed_updates
            valid_paths += valid
            path_nonzero += result.fixed_bits.any(axis=1)
            path_id += 1
        elapsed += perf_counter() - start
        history.append(elapsed)
        if target_seconds is not None and not reached_target:
            gap = abs(elapsed - target_seconds)
            if gap < best_gap:
                records["matched"] = record(batch)
                best_gap = gap
            if elapsed >= target_seconds:
                reached_target = True
        if extra_mark == batch:
            records["same-width"] = record(batch)
        if target_seconds is not None and reached_target and batch >= (extra_mark or 0):
            break
    if target_seconds is None:
        records["matched"] = record(batch)
    return records, history, reached_target


def summary(arrays):
    outcome = arrays["outcome"]
    return dict(shots=len(outcome), type_i=int(np.count_nonzero(outcome == 1)),
                type_ii=int(np.count_nonzero(outcome == 2)), work=int(arrays["work"].sum()),
                sweeps=int(arrays["sweeps"].sum()), nonzero_assignments=int(arrays["nonzero_assignments"].sum()))


def save(root, stage, key, truth, syndrome, seed, results, **extra):
    folder = root / stage
    folder.mkdir(parents=True, exist_ok=True)
    payload = dict(seed=seed, sample_sha256=sha256(truth.tobytes()).hexdigest(),
                   node=node(), stage=stage, **extra)
    path = folder / (key + ".npz")
    data = {"truth": truth, "syndrome": syndrome}
    arms = {}
    for arm, (metadata, arrays) in results.items():
        arms[arm] = {**metadata, **summary(arrays)}
        data.update({f"{arm}__{field}": values for field, values in arrays.items()})
    temp = path.with_suffix(".tmp.npz")
    np.savez_compressed(temp, **data)
    os.replace(temp, path)
    payload.update(arms=arms, evidence_sha256=digest(path))
    atomic_json(path.with_suffix(".json"), payload)
    print(key, json.dumps(arms), flush=True)


def calibrate(root, code, rate):
    base_width = HARD_WIDTH[code]
    banks = {delta: Bank(root, code, delta) for delta in (2, 4)}
    truth, seed = cohort(code, rate, banks[2].n, "calibrate", 0)
    syndrome = parity(truth, banks[2].measured)
    hard, _, _ = scan(banks[2], syndrome, truth, width=base_width, hard=True)
    results = {"hard": hard["matched"]}
    target = hard["matched"][0]["seconds"]
    params = {}
    # Reverse soft timing order on alternate rates.
    for delta in ((2, 4) if round(rate*1000) % 2 else (4, 2)):
        schedule = SCHEDULES[code][delta]
        options, history, reached = scan(banks[delta], syndrome, truth, width=len(banks[delta]),
                                         schedule=schedule, extra_mark=base_width, target_seconds=target)
        results[f"soft{delta}"] = options["matched"]
        results[f"equalL{delta}"] = options["same-width"]
        params[str(delta)] = dict(schedule=asdict(schedule), reached_target=reached,
                                  measured_prefix_seconds=history, bank_sha256=banks[delta].meta["sha256"])
    ranks = [(m["type_i"], m["type_i"]+m["type_ii"], results[f"soft{delta}"][0]["seconds"], delta)
             for delta in (2, 4) for m in [summary(results[f"soft{delta}"][1])]]
    save(root,"calibrate",point_id(code,rate),truth,syndrome,seed,results,
         code=code, rate=rate, hard_reference=f"OBP4-aSCED{base_width*4}", delta_choice=min(ranks)[-1],
         profiles=params)


def holdout(root, code, rate, shard):
    key = point_id(code,rate)
    calibration_path = root / "calibrate" / f"{key}.json"
    calibration = read(calibration_path)
    if (calibration["code"], calibration["rate"]) != (code,rate):
        raise ValueError("calibration point mismatch")
    if calibration["evidence_sha256"] != digest(calibration_path.with_suffix(".npz")):
        raise ValueError("calibration ledger drift")
    widths = {delta: calibration["arms"][f"soft{delta}"]["width"] for delta in (2,4)}
    base_width = HARD_WIDTH[code]
    banks = {delta: Bank(root, code, delta,max(widths[delta],base_width)) for delta in (2,4)}
    for delta, bank in banks.items():
        if bank.meta["sha256"] != calibration["profiles"][str(delta)]["bank_sha256"]:
            raise ValueError("holdout graph bank differs from calibration")
    truth, seed = cohort(code,rate,banks[2].n,"holdout",shard)
    syndrome = parity(truth,banks[2].measured)
    order = [0,2,4]
    results = {}
    for arm in order[shard%3:] + order[:shard%3]:
        if arm == 0:
            records, _, _ = scan(banks[2],syndrome,truth,width=base_width,hard=True)
            results["hard"] = records["matched"]
        else:
            schedule = VirtualFixSchedule(**calibration["profiles"][str(arm)]["schedule"])
            # The equal-L prefix uses the same run, even if calibration selected fewer graphs.
            records, _, _ = scan(banks[arm],syndrome,truth,width=max(base_width,widths[arm]),
                                   schedule=schedule,extra_mark=min(base_width,widths[arm]))
            if widths[arm] < base_width:
                results[f"soft{arm}"], results[f"equalL{arm}"] = records["same-width"], records["matched"]
            else:
                results[f"soft{arm}"], results[f"equalL{arm}"] = records["matched"], records["same-width"]
    save(root,"holdout",f"{key}-{shard:02d}",truth,syndrome,seed,results,
         code=code,rate=rate,shard=shard,calibration_sha256=digest(calibration_path))


def delta_cost(root, code, shard):
    """Keep the physical graphs and L fixed while varying virtual bits and fixing times."""
    width, rate = 16, ANCHORS[code]
    full = Bank(root, code, 4, width)
    reduced = copy(full)
    # Substitute zero for the other two virtual bits before the first sweep.
    reduced.delta = 2
    graphs = []
    for graph, mapping in full.graphs:
        rows, ptr, incidence, variables, labels = graph.graphs[0]
        physical = CompiledBp4Graph(rows, ptr[:full.n+1], incidence, variables, labels,
                                    graph.prior[:full.n], graph.profile)
        graphs.append((VirtualAscedGraph(physical, graph.virtual_map[:, :2]), mapping))
    reduced.graphs = tuple(graphs)
    seed = 261124790_000 + list(CODES).index(code)*100 + shard
    rng = np.random.default_rng(seed)
    shape = (SHARD_SHOTS, full.n)
    truth = rng.integers(1,4,shape,dtype=np.uint8) * (rng.random(shape) < rate)
    syndrome = parity(truth, full.measured)
    early = VirtualFixSchedule(1,0)
    options = [("two-live-early",reduced,early),("four-live-early",full,early),
               ("four-live-staged",full,SCHEDULES[code][4])]
    results = {}
    for method,bank,schedule in options[shard%3:] + options[:shard%3]:
        record,_,_ = scan(bank,syndrome,truth,width=width,schedule=schedule)
        results[method] = record["matched"]
    save(root,"delta-cost",f"{code}-{shard:02d}",truth,syndrome,seed,results,
         code=code,rate=rate,shard=shard,bank_sha256=full.meta["sha256"])


def proportions(errors, n):
    return [float(beta.ppf(.025,errors,n-errors+1)) if errors else 0.,
            float(beta.ppf(.975,errors+1,n-errors)) if errors<n else 1.] if n else [None,None]


def audit_arm(ledger, name, row, truth, syndrome, original, logical):
    fields = ("candidate","outcome","winner","sweeps","work","valid_paths","nonzero_assignments","fixed_bits","fix_times")
    arrays = {field:ledger[f"{name}__{field}"] for field in fields}
    if any(row[key] != value for key,value in summary(arrays).items()):
        raise ValueError("incorrect work or failure totals")
    valid = arrays["winner"] >= 0
    candidate = arrays["candidate"]
    expected = np.where(valid, np.any(parity(candidate,logical) != parity(truth,logical),axis=1)*2, 1)
    if (not np.array_equal(expected,arrays["outcome"])
            or np.any(parity(candidate[valid],original) != syndrome[valid])
            or not np.array_equal(valid,arrays["valid_paths"] > 0)
            or np.any(arrays["winner"] >= row["paths"])
            or np.any(arrays["valid_paths"] > row["paths"])
            or np.any(arrays["work"] < arrays["sweeps"])):
        raise ValueError("invalid selected result or work")
    return arrays["outcome"]


def read_code(root, code):
    with np.load(root/"banks"/f"{code}-d2.npz",allow_pickle=False) as data:
        return bits(data["measured"]), bits(data["logical"])


def collect_point(root, code,rate, original,logical):
    key = point_id(code,rate)
    calibration_path = root / "calibrate" / f"{key}.json"
    calibration = read(calibration_path)
    records, failures = {}, {}
    for shard in range(SHARDS):
        path = root/"holdout"/f"{key}-{shard:02d}.json"
        run = read(path)
        truth,seed = cohort(code,rate,original.shape[1]//2,"holdout",shard)
        if (run["seed"] != seed or run["calibration_sha256"] != digest(calibration_path)
                or run["evidence_sha256"] != digest(path.with_suffix(".npz"))
                or run["sample_sha256"] != sha256(truth.tobytes()).hexdigest()):
            raise ValueError("holdout evidence does not bind the selected point")
        with np.load(path.with_suffix(".npz"),allow_pickle=False) as ledger:
            syndrome = parity(truth,original)
            if not np.array_equal(truth,ledger["truth"]) or not np.array_equal(syndrome,ledger["syndrome"]):
                raise ValueError("holdout sample or original checks differ")
            for method,row in run["arms"].items():
                outcomes = audit_arm(ledger, method, row, truth, syndrome, original, logical)
                records.setdefault(method,[]).append(row)
                failures.setdefault(method,[]).append(outcomes != 0)
    numbers = {}
    for method,rows in records.items():
        totals = {k:sum(row[k] for row in rows) for k in
                  ("shots","type_i","type_ii","work","sweeps","seconds","nonzero_assignments")}
        n, n_errors = totals["shots"], totals["type_i"]+totals["type_ii"]
        flags, hard = np.concatenate(failures[method]), np.concatenate(failures["hard"])
        a,b = int(np.count_nonzero(flags & ~hard)),int(np.count_nonzero(~flags & hard))
        numbers[method] = dict(**totals, errors=n_errors, width=rows[0]["width"], paths=rows[0]["paths"],
                               ler=n_errors/n, ci95=proportions(n_errors,n),
                               type_i_fraction=totals["type_i"]/n_errors if n_errors else None,
                               type_i_fraction_ci95=proportions(totals["type_i"],n_errors),
                               soft_only=a, hard_only=b, mcnemar_p=binomtest(a,a+b).pvalue if a+b else 1.)
    hard_seconds = numbers["hard"]["seconds"]
    for row in numbers.values():
        row["runtime_ratio"] = row["seconds"]/hard_seconds
    return dict(code=code,rate=rate,hard_reference=calibration["hard_reference"],
                delta_choice=calibration["delta_choice"], arms=numbers,
                calibration={str(d):{"width":calibration["arms"][f"soft{d}"]["width"],
                                     "runtime_ratio":calibration["arms"][f"soft{d}"]["seconds"]/calibration["arms"]["hard"]["seconds"],
                                     "reached_target":calibration["profiles"][str(d)]["reached_target"]}
                             for d in (2,4)})


def collect(root, *, extension=None, output=None):
    expanded = {}
    if extension is not None:
        manifest = read(extension/"extension.json")
        expanded = {tuple(point): extension for point in manifest["points"]}
        if not expanded.keys() <= set(points()):
            raise ValueError("expanded rates are outside the paper grid")
        for code in {code for code,_ in expanded}:
            for delta in (2,4):
                name = f"{code}-d{delta}.npz"
                with np.load(root/"banks"/name,allow_pickle=False) as initial, \
                        np.load(extension/"banks"/name,allow_pickle=False) as enlarged:
                    for field in ("checks","maps","splitters","measured","logical"):
                        if not np.array_equal(initial[field], enlarged[field][:len(initial[field])]):
                            raise ValueError("extension changed the original bank prefix")
    destination = output or root
    destination.mkdir(parents=True, exist_ok=True)
    original = {code:read_code(root,code) for code in CODES}
    data = []
    for code,rate in points():
        chosen = expanded.get((code,rate),root)
        row = collect_point(chosen,code,rate,*original[code])
        row["evidence_root"] = str(chosen)
        data.append(row)
    atomic_json(destination/"results.json",data)
    rows = []
    for point in data:
        for method,value in point["arms"].items():
            row = dict(code=point["code"],p=point["rate"],method=method,reference=point["hard_reference"],
                       tuned_delta=point["delta_choice"], **value)
            rows.append(row)
    write_csv(destination/"results.csv",rows)
    lookup = {(point["code"],point["rate"]):point["arms"] for point in data}
    overlays = []
    for row in paper_points():
        paired = lookup[(row["code"],row["p"])]
        for method in ("soft2","soft4"):
            measured = paired[method]
            estimate = measured[row["metric"]]
            overlays.append(dict(**row, soft_arm=method, soft_value=estimate,
                                 soft_over_paper=estimate/row["reported"] if estimate is not None and row["reported"] else None,
                                 soft_paths=measured["paths"], soft_shots=measured["shots"],
                                 soft_time_over_replayed_hard=measured["runtime_ratio"]))
    write_csv(destination/"paper-curve-comparison.csv",overlays)
    print(f"Audited {len(data)} rate points and {len(overlays)//2} published ordinates", flush=True)


def write_csv(path, rows):
    with path.open("w",newline="") as handle:
        writer=csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=("calibrate","holdout","collect","delta-cost"))
    parser.add_argument("--root",required=True,type=Path)
    parser.add_argument("--task",type=int,default=0)
    parser.add_argument("--extension",type=Path)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    rates = points()
    if args.stage == "collect":
        return collect(args.root,extension=args.extension,output=args.output)
    if args.stage == "calibrate" and 0 <= args.task < len(rates):
        return calibrate(args.root,*rates[args.task])
    if args.stage == "holdout" and 0 <= args.task < len(rates)*SHARDS:
        index,shard=divmod(args.task,SHARDS)
        return holdout(args.root,*rates[index],shard)
    if args.stage == "delta-cost" and 0 <= args.task < len(CODES)*COST_SHARDS:
        index,shard = divmod(args.task,COST_SHARDS)
        return delta_cost(args.root,list(CODES)[index],shard)
    parser.error("task index outside the frozen grid")


if __name__ == "__main__":
    main()
