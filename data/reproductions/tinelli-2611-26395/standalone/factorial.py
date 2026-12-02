"""Frozen assignment-depth and graph-count comparisons on mixed detector models."""

import argparse
import csv
import fcntl
from pathlib import Path

import numpy as np
from scipy.sparse import vstack

from width import ANCHORS, generate
from audit import independent_forms, parity_basis, read_json
from campaign import setup, seal
from run import atomic, block_seed, cases, digest
from bp_registry.canonical.nonbinary import CompiledNonbinaryBP, NonbinaryBpControls
from bp_registry.circuit.asced_nonbinary import _lift_rows
from bp_registry.circuit.asced_quaternary import _free_coordinates
from runner import make_graphs

SEED = 26120281
SHOTS = 128
CAP = 32
BLOCKS = 8
DEPTHS = (2, 4, 6)
FAMILIES = ("bp", "obp")
PATHS = (4, 8, 16, 32, 64, 128, 256)
ANCHOR_CASES = frozenset(ANCHORS.values())


def stimulus(circuit, case, block):
    seed = block_seed(block_seed(SEED, case), block)
    return circuit.compile_detector_sampler(seed=seed).sample(SHOTS, separate_observables=True)


def graph_forms(model, h, logical, basis, case, weight, n):
    pairs = [g["forms"] for g in generate(model, "bp", weight)[:n]]
    free = np.asarray(_free_coordinates(vstack((h, logical), format="csr")), dtype=int)
    owners = np.repeat(np.arange(len(model.columns)), [g.rank for g in model.columns])
    graphs = []
    for index, pair in enumerate(pairs):
        forms = [tuple(f) for f in pair]
        seen = {owners[i] for form in forms for i in form}
        if len(seen) != 2 * weight:
            raise ValueError("seed graph repeats a fault group")
        extra_rows = 4 if index < n // 16 else 2 if index < n // 4 else 0
        if extra_rows:
            rng = np.random.default_rng(block_seed(block_seed(SEED, cases()[case][0]), weight * 101 + index))
            tail = []
            for column in rng.permutation(free):
                owner = owners[column]
                if owner in seen:
                    continue
                seen.add(owner)
                tail.append(int(column))
                if len(tail) == extra_rows * weight:
                    break
            if len(tail) != extra_rows * weight:
                raise ValueError("not enough independent fault groups to extend a graph")
            forms.extend(tuple(sorted(tail[j:j + weight])) for j in range(0, len(tail), weight))
        if any(len(f) != weight or len(set(f)) != weight for f in forms) or not independent_forms(forms, basis):
            raise ValueError("invalid independent affine rows")
        graphs.append(forms)
    for delta in DEPTHS:
        prefixes = [frozenset(g[:delta]) for g in graphs[:n * 4 // (1 << delta)]]
        if any(len(g) != delta for g in prefixes) or len(set(prefixes)) != len(prefixes):
            raise ValueError("duplicate graph or incomplete affine depth")
    return graphs


def bank_file(root, case):
    return root / "banks" / f"{case:02d}.json"


def prepare(root, only_case=None):
    (root / "banks").mkdir(exist_ok=True)
    with (root / "selection.csv").open(newline="") as stream:
        picks = {int(r["case"]): r for r in csv.DictReader(stream)}
    output = []
    for case in range(len(cases())) if only_case is None else (only_case,):
        _, _, model, identity = setup(root, case)
        row = picks[case]
        if row["circuit_sha256"] != identity["circuit_sha256"]:
            raise ValueError("the tuned settings are for a different circuit")
        controls = {"rule": row["rule"], **{k: float(row[k]) for k in ("damping", "alpha", "beta")}}
        h, logical = model.binary_image()
        joint = parity_basis(vstack((h, logical), format="csr"))
        families = {family: [list(row) for row in make_graphs(model, family, 1, 0)[0].rows]
                    for family in FAMILIES}
        weights = (4, 6) if case in ANCHOR_CASES else (4,)
        max_paths = {str(w): 256 if w == 4 and case in ANCHOR_CASES else 64 for w in weights}
        banks = {str(w): graph_forms(model, h, logical, joint, case, w, max_paths[str(w)] // 4)
                 for w in weights}
        path = bank_file(root, case)
        data = dict(identity=identity, case=case, seed=SEED, shots=SHOTS, blocks=BLOCKS, cap=CAP,
                    controls=controls, families=families, max_paths=max_paths, graphs=banks,
                    joint_rank=len(joint), selection_sha256=digest(root / "selection.csv"))
        if path.exists() and read_json(path) != serializable(data):
            raise ValueError("recreated graph bank changed")
        if not path.exists():
            atomic(path, data)
        output.append((case, digest(path)))
    return output


def serializable(data):
    # Frozen JSON uses lists for support rows.
    import json
    return json.loads(json.dumps(data))


def variants(bank):
    yield 0, 0, 1
    for weight, max_paths in bank["max_paths"].items():
        for delta in DEPTHS:
            yield int(weight), delta, max_paths


def segment_tasks(bank, block, family):
    for weight, delta, limit in variants(bank):
        if not delta:
            yield bank["case"], family, block, weight, delta, 0, 1
        else:
            for start in range(0, limit, 64):
                yield bank["case"], family, block, weight, delta, start, min(start + 64, limit)


def ledger(root, case, family, block, weight, delta, first):
    return (root / "events" / f"{case:02d}-{family}-{block:02d}" /
            f"w{weight}-d{delta}-{first:03d}.npz")


def graph_at(bank, weight, delta, at):
    return tuple(map(tuple, bank["graphs"][str(weight)][at][:delta])) if delta else ()


def check_receipt(path, identity):
    record = read_json(path.with_suffix(".json"))
    if any(record.get(k) != v for k, v in identity.items()) or record["ledger_sha256"] != digest(path):
        raise ValueError(f"ledger identity mismatch for {path}")
    return record


def task_identity(bank, bank_path, case, family, block, weight, delta, first, stop):
    return dict(case=case, family=family, block=block, weight=weight, delta=delta, first=first, stop=stop,
                seed=block_seed(block_seed(bank["seed"], case), block), bank_sha256=digest(bank_path),
                worker_sha256=digest(Path(__file__)))


def unique_detectors(samples):
    unique, inverse = np.unique(samples, axis=0, return_inverse=True)
    return unique, inverse.reshape(-1)


def work(root, case, family, block, weight, delta, first, stop):
    bank_path = bank_file(root, case)
    bank = read_json(bank_path)
    if (case, family, block, weight, delta, first, stop) not in segment_tasks(bank, block, family):
        raise ValueError("unknown tile in frozen design")
    path = ledger(root, case, family, block, weight, delta, first)
    path.parent.mkdir(exist_ok=True, parents=True)
    bound = task_identity(bank, bank_path, case, family, block, weight, delta, first, stop)
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.with_suffix(".json").exists():
            check_receipt(path, bound)
            return
        _, circuit, model, identity = setup(root, case)
        if bank["identity"] != identity:
            raise ValueError("worker model differs from graph bank")
        syndrome, truth = stimulus(circuit, case, block)
        unique, inverse = unique_detectors(syndrome)
        npaths = stop - first
        candidate = np.full((len(unique), npaths, len(model.columns)), 255, np.uint8)
        counters = np.zeros((len(unique), npaths, 4), dtype=np.int64)
        original_h, original_l = model.binary_image()
        controls = NonbinaryBpControls(**bank["controls"])
        redundant = tuple(map(tuple, bank["families"][family]))
        assignments = 1 << delta
        for graph_idx in range(first // assignments, stop // assignments):
            graph = _lift_rows(model, original_h, original_l, redundant, graph_at(bank, weight, delta, graph_idx))
            decoder = CompiledNonbinaryBP(graph.model, controls=controls)
            for shot, s in enumerate(unique):
                nonzero = s.any()
                for assignment in range(assignments if nonzero else int(graph_idx == 0)):
                    p = graph_idx * assignments + assignment - first
                    result = decoder.decode(graph.target(s, assignment), max_iterations=CAP)
                    candidate[shot, p] = result.candidate
                    counters[shot, p] = (result.iterations, result.check_messages, result.variable_messages,
                                         int(result.converged))
        seal(path, dict(syndrome=syndrome, truth=truth, unique=unique, inverse=inverse,
                        candidates=candidate, work=counters))
        atomic(path.with_suffix(".json"), bound | {"ledger_sha256": digest(path)})
    print("sealed", case, family, block, weight, delta, first, stop, len(unique), flush=True)


def tasks(root):
    with (root / "factorial-work.tsv").open("w") as workers, (root / "factorial-audit.tsv").open("w") as auditors:
        banks = [read_json(bank_file(root, case)) for case in range(len(cases()))]
        for block in range(BLOCKS):
            for case, bank in enumerate(banks):
                for family in FAMILIES:
                    print(case, family, block, sep="\t", file=auditors)
                    for row in segment_tasks(bank, block, family):
                        print(*row, sep="\t", file=workers)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("--case", type=int, choices=range(len(cases())))
    sub.add_parser("tasks")
    tile = sub.add_parser("work")
    for field in ("case", "family", "block", "weight", "delta", "first", "stop"):
        tile.add_argument(field, type=str if field == "family" else int)
    a = parser.parse_args()
    if a.command == "prepare":
        print(prepare(a.root, a.case))
    elif a.command == "tasks":
        tasks(a.root)
    else:
        work(a.root, a.case, a.family, a.block, a.weight, a.delta, a.first, a.stop)
