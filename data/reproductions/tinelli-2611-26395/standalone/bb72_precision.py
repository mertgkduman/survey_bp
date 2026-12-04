"""Standalone BB72 widths on exact physical fault-count strata."""
import argparse
import csv
from functools import cached_property
import math
from pathlib import Path

import numpy as np
from numba import njit

from bb72_faults import fault_table, qualify, samples, save_table
from factorial import graph_at, read_json
from campaign import setup, seal
from run import atomic, block_seed, cases, digest
from bp_registry.canonical.nonbinary import CompiledNonbinaryBP, NonbinaryBpControls
from bp_registry.circuit.asced_nonbinary import _lift_rows

SEED = 26120371
CAP = 32
CUTOFF = 15
WIDTHS = (1, 4, 8, 16, 32, 64, 128, 256)
CASES = (0, 1, 2, 3)
SINGLE_CHUNK = 320
DET_BYTES = 54
DETECTOR_MASK = (1 << (8 * DET_BYTES)) - 1
TRACE_DTYPE = np.dtype([("sweeps", "i1"), ("valid", "?"), ("logical", "<u2"), ("nll", "<f8")])


def prepare(root, parent):
    single = root / "single.npz"
    selection_file = root / "selection.csv"
    with selection_file.open(newline="") as stream:
        controls = {int(row["case"]): row for row in csv.DictReader(stream)}
    bank_gate = read_json(parent / "factorial-banks.json")
    reference_path = parent / "banks/03.json"
    if bank_gate["status"] != "passed" or bank_gate["sha256"]["3"] != digest(reference_path):
        raise ValueError("the reference bank must pass the factorial audit")
    reference = read_json(reference_path)
    graphs = [graph_at(reference, 4, 2, i) for i in range(64)]
    if len(set(frozenset(x) for x in graphs)) != 64:
        raise ValueError("expected 64 distinct augmented Tanner graphs")
    for case in CASES:
        path = parent / "banks" / f"{case:02d}.json"
        if digest(path) != bank_gate["sha256"][str(case)]:
            raise ValueError("reference bank changed")
        bank = read_json(path)
        prefix = [graph_at(bank, 4, 2, i) for i in range(bank["max_paths"]["4"] // 4)]
        if graphs[:len(prefix)] != prefix:
            raise ValueError("reference graph prefixes vary with physical noise")
        _, circuit, model, identity = setup(root, case)
        frozen = controls[case]
        parameters = {"rule": frozen["rule"], **{k: float(frozen[k]) for k in ("alpha", "beta", "damping")}}
        if (frozen["circuit_sha256"] != identity["circuit_sha256"] or
                parameters != bank["controls"] or bank["identity"]["producer_sha256"] != identity["producer_sha256"]):
            raise ValueError("selected tuned parameters or original model changed")
        if model.detector_count != 8 * DET_BYTES or model.observable_count != 12:
            raise ValueError("the BB72 data shape changed")
        atomic(root / f"bank-{case}.json", dict(identity=identity, controls=parameters, forms=graphs,
                                              cap=CAP, reference_sha256=digest(reference_path),
                                              selection_sha256=digest(selection_file)))
        if case == 0:
            table = fault_table(circuit)
            checked = qualify(circuit, table)
            save_table(root / "physical-faults.npz", table)
            raw, sizes, _ = table
            physical = raw[np.arange(len(sizes))[:, None], np.arange(15) % sizes[:, None] + 1]
            flat = physical.reshape(-1, raw.shape[-1])
            unique, counts = np.unique(flat, axis=0, return_counts=True)
            seal(single, dict(signature=unique, multiplicity=counts))
            print("Stim fault replays", checked, "one-fault states", len(unique),
                  "total multiplicity", int(counts.sum()), flush=True)
    atomic(root / "design.json", dict(seed=SEED, widths=WIDTHS, cutoff=CUTOFF, cases=list(CASES),
                                     fault_table_sha256=digest(root / "physical-faults.npz"),
                                     single_sha256=digest(single),
                                     banks={str(i):digest(root / f"bank-{i}.json") for i in CASES}))


def parity_tables(model):
    table = np.zeros((len(model.columns), 16, 7), dtype="<u8")
    priors = np.full((len(model.columns), 16), np.inf)
    with np.errstate(divide="ignore"):
        for group_id, group in enumerate(model.columns):
            priors[group_id, :len(group.probabilities)] = -np.log(group.probabilities)
            for state in range(1, 1 << group.rank):
                word = 0
                for i, axis in enumerate(group.basis):
                    if state & (1 << i):
                        for b in axis:
                            word ^= 1 << b
                table[group_id, state] = np.frombuffer(word.to_bytes(56, "little"), "<u8")
    return table, priors


@njit(cache=True)
def summarize(state, signatures, priors):
    word = np.zeros(7, dtype=np.uint64)
    cost = 0.
    for index in range(len(state)):
        code = state[index]
        cost += priors[index, code]
        if code:
            for i in range(7):
                word[i] ^= signatures[index, code, i]
    return word, cost


class LogicalCertificate:
    """Sufficient exhaustive low-cost proof that further paths preserve the logical output."""

    def __init__(self, signatures, priors):
        self.singles = {}
        self.entries = []
        self.zero_cost = float(np.add.accumulate(priors[:, 0])[-1])
        finite = np.isfinite(priors)
        # Bounds sequential summation on both original scores with margin.
        epsilon = np.finfo(float).eps
        largest = np.max(np.where(finite, priors, 0.0), axis=1).sum()
        self.margin = 16 * epsilon * (len(priors) + 1) * (max(1., self.zero_cost) + largest)
        cheapest = []
        for owner, group in enumerate(priors):
            relative = group[1:] - group[0]
            available = np.flatnonzero(np.isfinite(relative))
            cheapest.append(float(np.min(relative[available])) if len(available) else np.inf)
            for state in available:
                cost = float(relative[state])
                sig = int.from_bytes(signatures[owner, state+1].tobytes(), "little")
                det, obs = sig & DETECTOR_MASK, sig >> (8 * DET_BYTES)
                self.singles.setdefault(det, []).append((cost, owner, obs))
                self.entries.append((cost, owner, det, obs))
        self.entries.sort()
        low = sorted(cheapest)[:3]
        self.min_cost = low[0]
        self.min_pair = sum(low[:2])
        self.min_triple = sum(low)

    def same_logical(self, syndrome, logical, cost):
        cap = cost - self.zero_cost + self.margin
        if self.min_cost <= 0. or not cap < self.min_triple:
            return False
        if any(obs != logical and w <= cap for w, _, obs in self.singles.get(syndrome, ())):
            return False
        if cap >= self.min_pair:
            for w, group, det, obs in self.entries:
                if w + self.min_cost > cap:
                    break
                for other, other_group, other_obs in self.singles.get(syndrome ^ det, ()):
                    if group != other_group and w + other <= cap and obs ^ other_obs != logical:
                        return False
        return True


class Decoder:
    def __init__(self, root, case):
        bank = read_json(root / f"bank-{case}.json")
        _, _, model, identity = setup(root, case)
        if bank["identity"] != identity or bank["cap"] != CAP:
            raise ValueError("unexpected frozen BB72 bank")
        self.forms = bank["forms"]
        self.model = model
        self.controls = NonbinaryBpControls(**bank["controls"])
        self.base = CompiledNonbinaryBP(model, controls=self.controls)
        self.sig, self.priors = parity_tables(model)
        self.certificate = LogicalCertificate(self.sig, self.priors)

    @cached_property
    def graphs(self):
        return {}

    def graph(self, index):
        if index not in self.graphs:
            graph = _lift_rows(self.model, self.base.h, self.base.observables, (),
                               tuple(map(tuple, self.forms[index])))
            self.graphs[index] = graph, CompiledNonbinaryBP(graph.model, controls=self.controls)
        return self.graphs[index]

    def decode(self, packed, *, use_certificate=True):
        width_count = len(WIDTHS)
        states = np.empty((width_count, len(self.priors)), np.uint8)
        trace = np.zeros(1 + WIDTHS[-1], dtype=TRACE_DTYPE)
        trace["sweeps"] = -1
        winner = np.empty(width_count, np.int16)
        target = np.unpackbits(packed, bitorder="little")
        syndrome = int.from_bytes(packed.tobytes(), "little")

        def save(index, result):
            word, cost = summarize(result.candidate, self.sig, self.priors)
            key = int.from_bytes(word.tobytes(), "little")
            valid, logical = (key & DETECTOR_MASK) == syndrome, key >> (8 * DET_BYTES)
            trace[index] = result.iterations, valid, logical, cost
            return valid, logical, cost

        baseline = self.base.decode(target, max_iterations=CAP)
        save(0, baseline)
        states[0], winner[0] = baseline.candidate, 0
        if syndrome == 0:
            trace[1] = trace[0]
            states[1:], winner[1:] = baseline.candidate, 1
            return trace, winner, states, 1
        snapshots = {k:i for i,k in enumerate(WIDTHS) if k != 1}
        best = None
        for path in range(WIDTHS[-1]):
            index = path + 1
            graph, decoder = self.graph(path // 4)
            result = decoder.decode(graph.target(target, path % 4), max_iterations=CAP)
            valid, logical, cost = save(index, result)
            if index == 1 or (valid and (not trace[best]["valid"] or cost < trace[best]["nll"])):
                best, chosen = index, result.candidate
                if use_certificate and valid and self.certificate.same_logical(syndrome, logical, cost):
                    for width, column in snapshots.items():
                        if width >= index:
                            states[column], winner[column] = chosen, best
                    return trace, winner, states, index
            if index in snapshots:
                states[snapshots[index]], winner[snapshots[index]] = chosen, best
        return trace, winner, states, 0


def stimulus(root, case, stratum, block, size):
    if stratum == 1:
        with np.load(root / "single.npz", allow_pickle=False) as file:
            start = block * SINGLE_CHUNK
            return file["signature"][start:start+size], file["multiplicity"][start:start+size]
    _, p = cases()[case]
    seed = block_seed(block_seed(block_seed(SEED, case), stratum), block)
    raw = samples(root / "physical-faults.npz", p, stratum, size, seed, CUTOFF)
    return raw, np.ones(size, np.int64)


def work(root, case, stratum, block, size, decoder=None):
    design = read_json(root / "design.json")
    bank = root / f"bank-{case}.json"
    if digest(bank) != design["banks"][str(case)]:
        raise ValueError("the graph bank changed")
    if stratum == 1 and digest(root / "single.npz") != design["single_sha256"]:
        raise ValueError("the exhaustive one-fault inventory changed")
    if stratum != 1 and digest(root / "physical-faults.npz") != design["fault_table_sha256"]:
        raise ValueError("the physical fault lookup changed")
    target = root / "events" / f"{case}-{stratum:02d}-{block:05d}.npz"
    marker = target.with_suffix(".json")
    identity = dict(case=case, stratum=stratum, block=block, requested=size, design_sha256=digest(root/"design.json"),
                    worker_sha256=digest(Path(__file__)))
    if marker.exists():
        saved = read_json(marker)
        if any(saved.get(k) != v for k,v in identity.items()) or saved["event_sha256"] != digest(target):
            raise ValueError("existing BB72 width ledger has changed")
        return
    raw, multiplicity = stimulus(root, case, stratum, block, size)
    if len(raw) == 0:
        raise ValueError("attempted an empty exhaustive shard")
    unique, inverse = np.unique(raw[:, :DET_BYTES], axis=0, return_inverse=True)
    inverse = inverse.reshape(-1)
    decoder = Decoder(root, case) if decoder is None else decoder
    trace = np.empty((len(unique), WIDTHS[-1]+1), TRACE_DTYPE)
    winner = np.empty((len(unique), len(WIDTHS)), np.int16)
    states = np.empty((len(unique), len(WIDTHS), len(decoder.priors)), np.uint8)
    stopped = np.empty(len(unique), np.int16)
    for i, syndrome in enumerate(unique):
        trace[i], winner[i], states[i], stopped[i] = decoder.decode(syndrome)
    target.parent.mkdir(exist_ok=True)
    seal(target, dict(raw=raw, multiplicity=multiplicity, inverse=inverse,
                      trace=trace, winner=winner, states=states, stopped=stopped))
    atomic(marker, identity | dict(event_sha256=digest(target), shots=int(multiplicity.sum()),
                                   distinct_syndromes=len(unique), proof_count=int(np.count_nonzero(stopped))))
    print("sealed", case, stratum, block, len(unique), int(np.count_nonzero(stopped)), flush=True)


def task_table(root, destination, mode):
    with np.load(root / "single.npz", allow_pickle=False) as file:
        unique = len(file["signature"])
    with destination.open("w") as stream:
        for case in CASES:
            if mode == "pilot":
                for stratum in (0, 1, 2, 3, 4, 6, 8, 10, 12, 15, 16):
                    count = 1 if stratum == 0 else min(24, unique) if stratum == 1 else 32
                    # Exhaustive chunks cannot be partially populated.
                    if stratum == 1:
                        continue
                    print(case, stratum, 0, count, sep="\t", file=stream)
            if mode == "single":
                for start in range(0, unique, SINGLE_CHUNK):
                    print(case, 1, start // SINGLE_CHUNK, min(SINGLE_CHUNK, unique-start), sep="\t", file=stream)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    p = commands.add_parser("prepare")
    p.add_argument("parent", type=Path)
    p = commands.add_parser("tasks")
    p.add_argument("destination", type=Path)
    p.add_argument("mode", choices=("pilot","single"))
    p = commands.add_parser("work")
    for name in ("case", "stratum", "block", "size"):
        p.add_argument(name, type=int)
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.root, args.parent)
    elif args.action == "tasks":
        task_table(args.root, args.destination, args.mode)
    else:
        work(args.root, args.case, args.stratum, args.block, args.size)
