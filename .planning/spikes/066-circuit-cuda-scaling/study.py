"""Matched CPU/CUDA timing on sealed detector and observable samples."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import platform
from statistics import median
from time import perf_counter_ns

import numpy as np
from numba import cuda, njit

from benchmark import Gpu, _candidate_matches, cpu_batch, screen

METHODS = ("priortilt", "relay", "beam", "bpsf")
CASES = [(code, basis, p) for code in ("BB144", "BB70", "GB102")
         for basis in ("x", "z") for p in (.001, .002)]
SIZES = (16, 128, 512, 1024)
HARD = 64
SCREEN_CAP = 40
CHUNK_LIMIT = 12
REPEATS = 3
SOURCE = Path("data/reproductions/priortilt-2611-13373")
spec = importlib.util.spec_from_file_location("frozen_prior", SOURCE / "run.py")
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)
PLAN = json.loads((SOURCE / "plan.json").read_text())


def case_data(case):
    code, basis, p = CASES[case]
    files = {job["method"]: job for job in PLAN["jobs"] if job["code"] == code and job["p"] == p}
    baseline = files["priortilt"]
    binding = baseline["bases"][basis]
    if run.sha(SOURCE / "circuits" / binding["file"]) != binding["sha256"]:
        raise ValueError("Circuit differs from the frozen campaign")
    return f"{code}-{basis}-p{round(p * 1e6):06d}", basis, files, run.case_model(baseline, basis)[1]


def graph_id(model):
    return {name: sha256(np.ascontiguousarray(getattr(model, name)).tobytes()).hexdigest()
            for name in ("row_ptr", "variables", "prior_llrs", "syndrome_bias",
                         "observable_matrix", "observable_bias")}


@njit(nogil=True)
def hard_offsets(rows, cols, prior, syndromes, limit):
    selected = []
    screened = 0
    for i in range(len(syndromes)):
        screened += 1
        if not screen(rows, cols, prior, syndromes[i], SCREEN_CAP)[1]:
            selected.append(i)
            if len(selected) == limit:
                break
    return selected, screened


def prepare(output, case):
    name, basis, files, model = case_data(case)
    baseline = files["priortilt"]
    base = SOURCE / "results/noise" / f'{baseline["code"]}-p{round(baseline["p"] * 1e6):06d}-{basis}'
    ids, det, obs, sources = [], [], [], []
    total_hard = 0
    batch = PLAN["protocol"]["batch"]
    for i in range(CHUNK_LIMIT):
        path = base / f"{i:08d}.npz"
        receipt = path.with_suffix(".json")
        if not receipt.exists():
            break
        meta = json.loads(receipt.read_text())
        run.verify_noise_binding(PLAN, baseline, basis, i * batch,
                                 {"noise_path": str(path.relative_to(SOURCE)),
                                  "noise_offset": 0, "noise_sha256": meta["sha256"]})
        with np.load(path, allow_pickle=False) as saved:
            syndromes = np.unpackbits(saved["detectors"], axis=1, bitorder="little",
                                      count=model.table.check_count) ^ model.syndrome_bias
            observable = np.unpackbits(saved["observables"], axis=1, bitorder="little",
                                       count=len(model.observable_bias))
        if len(syndromes) != meta["shots"] or len(observable) != meta["shots"]:
            raise ValueError(f"Sample count mismatch for {path}")
        start = max(SIZES) if i == 0 else 0
        if len(syndromes) < start:
            raise ValueError("Sealed prefix too short")
        hard, screened = hard_offsets(model.row_ptr, model.variables, model.prior_llrs,
                                      syndromes[start:], HARD - total_hard)
        offsets = np.r_[np.arange(start), np.asarray(hard, dtype=np.int64) + start]
        ids.append(offsets + i * batch)
        det.append(syndromes[offsets])
        obs.append(observable[offsets])
        sources.append({"chunk": i, "sha256": meta["sha256"], "screened": screened})
        total_hard += len(hard)
        if total_hard == HARD:
            break
    if not sources:
        raise ValueError(f"No sealed samples for {name}")
    target = output / "inputs" / f"{name}.npz"
    target.parent.mkdir(parents=True, exist_ok=True)
    run.write_npz(target, {"ids": np.concatenate(ids), "syndromes": np.concatenate(det),
                           "observed": np.concatenate(obs)})
    run.write_json(target.with_suffix(".json"), {
        "case": name, "code": baseline["code"], "basis": basis, "p": baseline["p"],
        "graph": graph_id(model), "circuit": baseline["bases"][basis], "chunks": sources,
        "input_sha256": run.sha(target), "hard": total_hard,
        "geometry": {"detectors": model.table.check_count, "faults": len(model.prior_llrs),
                     "edges": len(model.variables), "observables": len(model.observable_bias)},
    })
    print(name, "hard", total_hard, "chunks", len(sources), flush=True)


@njit
def parity_audit(rows, cols, candidates, syndromes):
    return np.array([_candidate_matches(rows, cols, candidates[i], syndromes[i])
                     for i in range(len(candidates))])


def timed(func, indices):
    start = perf_counter_ns()
    value = func(indices)
    return (perf_counter_ns() - start) / 1e9, value


def decode_case(output, task):
    case, method = divmod(task, len(METHODS))
    name, basis, files, model = case_data(case)
    target = output / "tasks" / f"{name}-{METHODS[method]}.json"
    if target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    path = output / "inputs" / f"{name}.npz"
    inputs = json.loads(path.with_suffix(".json").read_text())
    if run.sha(path) != inputs["input_sha256"] or graph_id(model) != inputs["graph"]:
        raise ValueError("Input graph or shots changed")
    with np.load(path, allow_pickle=False) as saved:
        ids, syndromes, observed = [saved[k] for k in ("ids", "syndromes", "observed")]
    rows, cols, prior = model.row_ptr, model.variables, model.prior_llrs
    parity = np.zeros((len(rows) - 1, len(prior)), np.uint8)
    parity[np.repeat(np.arange(len(rows) - 1), np.diff(rows)), cols] = 1
    degree = np.bincount(cols, minlength=len(prior))
    tilt = run.spec_for(files["priortilt"])
    relay = run.spec_for(files["relay"])
    ends, phases = np.array(tilt.ends, np.int64), np.array(tilt.phases, np.float64)
    memory = (relay.first_gamma, relay.gamma_low, relay.gamma_high)
    initial, cap, rounds = ((tilt.initial, tilt.round_len, tilt.rounds),
                            (80, 60, 300), (40, 30, 10), (20, 5, 4))[method]
    seed = run.seed(PLAN, files.get(METHODS[method], files["priortilt"]), basis, "policy")
    gpu = Gpu(model, max(SIZES), ends, phases)

    zero = ~np.any(syndromes, axis=1)

    def cpu_nonzero(indices):
        return cpu_batch(method, rows, cols, prior, syndromes[indices], ids[indices], parity,
                         degree, initial, cap, rounds, ends, phases, memory, seed)

    def device_nonzero(indices):
        det, shot_ids = syndromes[indices], ids[indices]
        if method == 2:
            return gpu.beam(det, shot_ids)
        if method == 3:
            return gpu.sf(det, shot_ids, parity)
        cand, stats = gpu.call(method + 1, det, shot_ids, initial, cap, rounds, seed, memory)
        return cand, np.column_stack((stats, 2 * len(cols) * stats[:, 1])), 0

    def shortcut(func, indices):
        detected = ~zero[indices]
        if detected.all():
            return func(indices)
        candidates = np.zeros((len(indices), len(prior)), np.uint8)
        work = np.zeros((len(indices), 3), np.int64)
        work[:, 0] = 1
        extra = 0
        if detected.any():
            result = func(indices[detected])
            candidates[detected], work[detected] = result[:2]
            if len(result) == 3:
                extra = result[2]
        return (candidates, work, extra) if func is device_nonzero else (candidates, work)

    if zero.any():
        def cpu(indices):
            return shortcut(cpu_nonzero, indices)

        def device(indices):
            return shortcut(device_nonzero, indices)
    else:
        cpu, device = cpu_nonzero, device_nonzero

    def evaluate(indices, candidates, work):
        matched = parity_audit(rows, cols, candidates, syndromes[indices])
        if np.any((work[:, 0] == 1) & ~matched):
            raise ValueError("Decoder reported convergence with inconsistent syndrome")
        prediction = ((candidates @ model.observable_matrix.T) % 2) ^ model.observable_bias
        return prediction, np.any(prediction != observed[indices], axis=1), matched

    cpu_model = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                     if line.startswith("model name"))
    record = {"task": task, "case": name, "method": METHODS[method], "inputs": inputs,
              "device": cuda.get_current_device().name.decode(), "cpu_model": cpu_model,
              "cpu_affinity": sorted(os.sched_getaffinity(0)), "node": platform.node(),
              "slurm_job": os.environ.get("SLURM_JOB_ID"),
              "config": {"initial": initial, "segment": cap, "rounds": rounds, "seed": seed},
              "zero_syndrome_shortcut": True, "batches": {}, "latency": {}}
    if len(record["cpu_affinity"]) < 4:
        raise ValueError("Four-thread baseline needs four allocated logical CPUs")
    cohorts = {"prefix": np.arange(max(SIZES)), "hard": np.arange(max(SIZES), len(ids))}
    warm = np.r_[cohorts["prefix"][:2], cohorts["hard"][:2]]
    cpu(warm)
    device(warm)
    ledger = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        def parallel(indices):
            # Multiple chunks per worker balance difficult syndromes while retaining output order.
            chunks = np.array_split(indices, min(len(indices), 16))
            results = list(pool.map(cpu, chunks))
            return tuple(np.concatenate(values) for values in zip(*results, strict=True))

        parallel(warm)
        for cohort, full in cohorts.items():
            if not len(full):
                continue
            sizes = SIZES if cohort == "prefix" else (len(full),)
            for size in sizes:
                label = f"{cohort}-{size}"
                indices = full[:size]
                print(name, METHODS[method], label, flush=True)
                funcs = {"cpu1": cpu, "cpu4": parallel, "gpu": device}
                timing = {backend: [] for backend in funcs}
                outputs = {}
                for repeat in range(REPEATS):
                    order = list(funcs)
                    for backend in order[repeat:] + order[:repeat]:
                        secs, value = timed(funcs[backend], indices)
                        if backend in outputs and not all(np.array_equal(x, y) for x, y in
                                                           zip(outputs[backend], value, strict=True)):
                            raise ValueError(f"{backend} changed on a repeated batch")
                        timing[backend].append(secs)
                        outputs[backend] = value
                cpu_c, cpu_work = outputs["cpu1"]
                par_c, par_work = outputs["cpu4"]
                if not np.array_equal(cpu_c, par_c) or not np.array_equal(cpu_work, par_work):
                    raise ValueError("CPU baseline changed with worker count")
                gpu_c, gpu_work, extra = outputs["gpu"]
                cpu_pred, cpu_fail, cpu_valid = evaluate(indices, cpu_c, cpu_work)
                gpu_pred, gpu_fail, gpu_valid = evaluate(indices, gpu_c, gpu_work)
                record["batches"][label] = {
                    "cohort": cohort, "shots": size, "timing_seconds": timing,
                    "speedup_cpu1": median(timing["cpu1"]) / median(timing["gpu"]),
                    "speedup_cpu4": median(timing["cpu4"]) / median(timing["gpu"]),
                    "candidate_diffs": int(np.any(cpu_c != gpu_c, axis=1).sum()),
                    "work_diffs": int(np.any(cpu_work != gpu_work, axis=1).sum()),
                    "prediction_diffs": int(np.any(cpu_pred != gpu_pred, axis=1).sum()),
                    "outcome_diffs": int((cpu_fail != gpu_fail).sum()),
                    "cpu_failures": int(cpu_fail.sum()), "gpu_failures": int(gpu_fail.sum()),
                    "cpu_nonconverged": int(np.count_nonzero(cpu_work[:, 0] == 0)),
                    "gpu_nonconverged": int(np.count_nonzero(gpu_work[:, 0] == 0)),
                    "cpu_sweeps": int(cpu_work[:, 1].sum()), "gpu_sweeps": int(gpu_work[:, 1].sum()),
                    "cpu_updates": int(cpu_work[:, 2].sum()), "gpu_updates": int(gpu_work[:, 2].sum()),
                    "gpu_extra_sweeps": int(extra),
                }
                ledger.update({f"{label}_{k}": v for k, v in
                               {"ids": ids[indices], "cpu_candidate": cpu_c, "gpu_candidate": gpu_c,
                                "cpu_work": cpu_work, "gpu_work": gpu_work, "cpu_prediction": cpu_pred,
                                "gpu_prediction": gpu_pred, "cpu_failure": cpu_fail, "gpu_failure": gpu_fail,
                                "cpu_syndrome_valid": cpu_valid, "gpu_syndrome_valid": gpu_valid}.items()})
            latency = {"ids": [], "cpu1": [], "gpu": []}
            for i, index in enumerate(full[:32 if cohort == "prefix" else 16]):
                indices = np.array([index])
                results = {}
                order = (("cpu1", cpu), ("gpu", device))
                for label, func in order if i % 2 == 0 else reversed(order):
                    secs, results[label] = timed(func, indices)
                    latency[label].append(secs)
                latency["ids"].append(int(ids[index]))
                for backend, result in results.items():
                    expected = outputs[backend]
                    if not all(np.array_equal(a[0], b[i]) for a, b in zip(result[:2], expected[:2], strict=True)):
                        raise ValueError(f"{backend} changed on an isolated shot")
            record["latency"][cohort] = latency
    ledger_path = target.with_suffix(".npz")
    run.write_npz(ledger_path, ledger)
    record["ledger_sha256"] = run.sha(ledger_path)
    run.write_json(target, record)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--prepare", action="store_true")
    actions.add_argument("--task", type=int, choices=range(len(CASES) * len(METHODS)))
    args = parser.parse_args()
    if args.prepare:
        # Warm JIT once before processing the independent contexts in parallel.
        prepare(args.output, 0)
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(lambda index: prepare(args.output, index), range(1, len(CASES))))
    else:
        decode_case(args.output, args.task)
