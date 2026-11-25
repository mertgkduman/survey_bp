"""Replay frozen circuit recipes and time the same detector batches."""

import argparse
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
from platform import node
from statistics import median
import sys
from time import perf_counter

import numpy as np
from numba import cuda
from scipy.sparse import csr_matrix

from benchmark import Gpu, cpu_batch
from campaign import atomic, circuit_model, cohort, digest, read, save
from bp_registry.circuit.asced import AscedSpec, CircuitAsced


METHODS = ("first", "recovery", "priortilt", "relay", "beam")
CASES = tuple((code, rate, basis) for code, rate in (("BB144", .003), ("BB70", .002))
              for basis in ("x", "z"))
FIRST = Path("/work/mg551/asced-circuit-261123")
RECOVERY = Path("/work/mg551/asced-circuit-recovery-261123")
REFERENCE = Path("data/reproductions/priortilt-2611-13373").resolve()
sys.path.insert(0, str(REFERENCE))
import run as paper


def selected(root, group):
    plan = root / "plan.json"
    selection = root / "selection" / f"{group}.json"
    outcome = read(selection)
    if outcome["plan_sha"] != digest(plan) or outcome["winner"]["plan_sha"] != outcome["plan_sha"]:
        raise ValueError("selected recipe does not belong to the frozen campaign")
    return AscedSpec(**outcome["winner"]["configuration"]), digest(selection)


def baselines(model, code, rate, basis, backend, capacity):
    plan = read(REFERENCE / "plan.json")
    jobs = {job["method"]: job for job in plan["jobs"] if job["code"] == code and job["p"] == rate}
    rows, cols, prior = model.row_ptr, model.variables, model.prior_llrs
    parity = np.zeros((len(rows) - 1, len(prior)), np.uint8)
    parity[np.repeat(np.arange(len(rows) - 1), np.diff(rows)), cols] = 1
    degree = np.bincount(cols, minlength=len(prior))
    tilt, relay = (paper.spec_for(jobs[name]) for name in ("priortilt", "relay"))
    ends, phases = np.array(tilt.ends, np.int64), np.array(tilt.phases, np.float64)
    memory = relay.first_gamma, relay.gamma_low, relay.gamma_high
    caps = ((tilt.initial, tilt.round_len, tilt.rounds), (80, 60, 300), (40, 30, 10))
    gpu = Gpu(model, capacity, ends, phases) if backend == "cuda" else None

    def decoder(method, name):
        initial, cap, repeats = caps[method]
        seed = paper.seed(plan, jobs[name], basis, "policy")

        def decode(detectors, ids):
            syndromes = detectors ^ model.syndrome_bias
            live = np.any(syndromes, axis=1)
            candidate = np.zeros((len(ids), len(prior)), np.uint8)
            work = np.zeros((len(ids), 3), np.int64)
            work[:, 0] = 1
            if live.any():
                det, shots = syndromes[live], ids[live]
                if gpu is None:
                    v, w = cpu_batch(method, rows, cols, prior, det, shots, parity, degree,
                                     initial, cap, repeats, ends, phases, memory, seed)
                elif method == 2:
                    v, w, _ = gpu.beam(det, shots)
                else:
                    v, stat = gpu.call(method + 1, det, shots, initial, cap, repeats, seed, memory)
                    w = np.column_stack((stat, 2 * len(cols) * stat[:, 1]))
                candidate[live], work[live] = v, w
            return candidate, work

        return decode

    return {name: decoder(i, name) for i, name in enumerate(METHODS[2:])}


def asced(decoder):
    def decode(detectors, ids):
        candidate, work, *_ = decoder.decode(detectors)
        return candidate, work[:, :3]
    return decode


def benchmark(output, index, backend, prefix_shots, hard_shots):
    code, rate, basis = CASES[index]
    group = f"xz-{code.lower()}"
    name = f"{code}-{basis}-{backend}"
    plan = read(RECOVERY / "plan.json")
    point = next(row for row in plan["points"] if row["code"] == code and row["p"] == rate)
    circuit, model, _ = circuit_model(RECOVERY, point, basis)
    bank = {name: selected(root, group) for name, root in (("first", FIRST), ("recovery", RECOVERY))}
    prefix = circuit.compile_detector_sampler(seed=202611251700 + index).sample(256, separate_observables=True)
    packed_det, packed_obs, indices = cohort(RECOVERY, plan, group, basis, 2)
    hard = tuple(np.unpackbits(values[:hard_shots], axis=1, count=width, bitorder="little")
                 for values, width in zip((packed_det, packed_obs),
                                          (model.table.check_count, len(model.observable_bias)), strict=True))
    batches = {"unfiltered": tuple(np.ascontiguousarray(a[:prefix_shots], np.uint8) for a in prefix),
               "hard": hard}
    functions = {key: asced(CircuitAsced(model, spec, backend, capacity=64)) for key, (spec, _) in bank.items()}
    functions.update(baselines(model, code, rate, basis, backend, capacity=256))
    graph = csr_matrix((np.ones(len(model.variables), np.uint8), model.variables, model.row_ptr),
                       shape=(model.table.check_count, model.table.variable_count))
    record = dict(code=code, p=rate, basis=basis, backend=backend, node=node(), affinity=sorted(os.sched_getaffinity(0)),
                  device=cuda.get_current_device().name.decode() if backend == "cuda" else None,
                  cpu=next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                           if line.startswith("model name")), job=os.environ.get("SLURM_JOB_ID"),
                  circuit_sha256=point["bases"][basis]["sha256"], dem_sha256=model.dem_sha256,
                  recipes={key: {"spec": asdict(spec), "selection_sha256": sha, "paths": spec.paths}
                           for key, (spec, sha) in bank.items()}, batches={})
    ledger = {}
    for key, decode in functions.items():
        decode(hard[0][:1], np.zeros(1, np.int64))
        print(name, "warmed", key, flush=True)
    for label, (det, truth) in batches.items():
        ids = np.arange(len(det), dtype=np.int64) if label == "unfiltered" else indices[:hard_shots].astype(np.int64)
        ledger.update({f"{label}_det": det, f"{label}_truth": truth, f"{label}_ids": ids})
        values, elapsed = {}, {method: [] for method in METHODS}
        for repetition in range(3):
            for key in METHODS[repetition:] + METHODS[:repetition]:
                start = perf_counter()
                result = functions[key](det, ids)
                elapsed[key].append(perf_counter() - start)
                print(name, label, key, repetition, elapsed[key][-1], flush=True)
                if key in values and not all(np.array_equal(x, y) for x, y in zip(result, values[key], strict=True)):
                    raise ValueError("repeated timed outputs differ")
                values[key] = result
        record["batches"][label] = {}
        for key, (candidate, work) in values.items():
            valid = np.all(((graph @ candidate.T).T & 1) == (det ^ model.syndrome_bias), axis=1)
            predicted = ((candidate @ model.observable_matrix.T) & 1) ^ model.observable_bias
            if np.any(work[:, 0].astype(bool) & ~valid):
                raise ValueError(f"{key} claimed convergence for an invalid correction")
            record["batches"][label][key] = dict(shots=len(det), seconds=elapsed[key],
                median_seconds=median(elapsed[key]), failures=int(np.count_nonzero(np.any(predicted != truth, axis=1))),
                detector_invalid=int(np.count_nonzero(~valid)), sweeps=int(work[:, 1].sum()),
                updates=int(work[:, 2].sum()))
            ledger.update({f"{label}_{key}_candidate": candidate, f"{label}_{key}_work": work})
    record["evidence_sha256"] = save(output / f"{name}.npz", ledger)
    atomic(output / f"{name}.json", record)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("task", type=int, choices=range(len(CASES)))
    parser.add_argument("backend", choices=("cpu", "cuda"))
    parser.add_argument("--prefix-shots", type=int, choices=range(1, 257), default=256, metavar="1–256")
    parser.add_argument("--hard-shots", type=int, choices=range(1, 17), default=16, metavar="1–16")
    args = parser.parse_args()
    benchmark(args.output, args.task, args.backend, args.prefix_shots, args.hard_shots)
