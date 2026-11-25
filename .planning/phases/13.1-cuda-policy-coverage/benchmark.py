"""Matched H200 and CPU qualification for guided decimation and resolution."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256
import importlib.util
import json
import os
import platform
from pathlib import Path
from statistics import median
from time import perf_counter

import numpy as np
from numba import cuda, config, njit

from bp_registry.canonical.compiled import CompiledBinaryFlooding
from bp_registry.canonical.numerics import BINARY_SPA_F64_V2
from bp_registry.css import CssCode
from bp_registry.gpu import CudaFlooding
from bp_registry.gpu_decimation import CudaDecimation
from bp_registry.quaternary.compiled import CompiledBp4Graph, _decode
from bp_registry.quaternary.mbp4 import Mbp4Spec
from bp_registry.quaternary.numerics import QBP4_F64_V1
from bp_registry.gpu_unicycle import CudaUnicycle
from bp_registry.resolution import DEFAULT_BP4_MIN_SUM, ResolutionPolicy, STABLE_SPA_F64

PAULI_MS = replace(DEFAULT_BP4_MIN_SUM, version="bp-flooding-policy-v2",
                   check_stabilization="exact_unity", product_epsilon=1e-10)

SIZES = (16, 128, 512, 1024)
CIRCUIT = [
    ("BB144", "x", .002), ("BB144", "z", .001), ("BB70", "x", .002),
    ("BB70", "z", .002), ("GB102", "x", .002), ("GB102", "z", .001),
]
CASE_LIST = (
    [("bpgd", code, p) for code in ("a5", "b2") for p in (.025, .045)] +
    [("qbpgd", code, p) for code in ("a5", "b2") for p in (.055, .08)] +
    [("dem", code, p, basis) for code, basis, p in CIRCUIT] +
    [(family, fmt, scale) for family in ("binary-resolution", "pauli-resolution")
     for fmt, scale in (("float64", None), ("float16", None), ("float32", None),
                        ("int8", 8), ("int16", 32), ("int32", 256))] +
    [("mbp4", "a5", .055), ("mbp4", "b2", .08), ("unicycle", "unicycle74", .025),
     ("unicycle", "unicycle274", .025), ("uniform", "BB144", .002, "x"), ("uniform", "GB102", .002, "z")]
)
REPLAY = Path("../circuit-cuda-scaling-261123")


def same(left, right):
    return all(np.array_equal(a, b) for a, b in zip(left, right, strict=True))


def load_circuit(code, p, basis):
    source = Path("data/reproductions/priortilt-2611-13373")
    spec = importlib.util.spec_from_file_location("frozen_prior", source / "run.py")
    run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run)
    plan = json.loads((source / "plan.json").read_text())
    job = next(j for j in plan["jobs"] if (j["method"], j["code"], j["p"]) == ("priortilt", code, p))
    _, model = run.case_model(job, basis)
    name = f"{code}-{basis}-p{round(p * 1e6):06d}"
    file = REPLAY / "inputs" / f"{name}.npz"
    receipt = json.loads(file.with_suffix(".json").read_text())
    if run.sha(file) != receipt["input_sha256"]:
        raise ValueError("Circuit sample digest differs")
    binding = job["bases"][basis]
    if run.sha(source / "circuits" / binding["file"]) != binding["sha256"]:
        raise ValueError("Circuit digest differs")
    with np.load(file, allow_pickle=False) as saved:
        syndromes = saved["syndromes"] ^ model.syndrome_bias
        observations, ids = saved["observed"], saved["ids"]

    def evaluate(candidate, indices):
        prediction = (candidate @ model.observable_matrix.T) % 2 ^ model.observable_bias
        return np.any(prediction != observations[indices], axis=1)

    return model, syndromes, ids, observations, evaluate, receipt


def load_css(name, p, pauli, rng, count):
    path = Path("web/research/inputs") / f"{name}.json"
    data = json.loads(path.read_text())
    hx, hz, lx, lz = (np.asarray(data[key], np.uint8) for key in ("hx", "hz", "lx", "lz"))
    css = CssCode(hx, hz, lx, lz)
    ids = np.arange(count, dtype=np.int64)
    errors = (rng.choice(4, size=(count, css.n), p=[1 - p, p / 3, p / 3, p / 3]).astype(np.uint8)
              if pauli else (rng.random((count, css.n)) < p).astype(np.uint8))
    if pauli:
        syndromes = np.column_stack((((errors >= 2).astype(np.uint8) @ hx.T) % 2,
                                     (((errors == 1) | (errors == 2)).astype(np.uint8) @ hz.T) % 2))
    else:
        syndromes = (errors @ hz.T) % 2

    def evaluate(candidate, indices):
        residual = errors[indices] ^ candidate
        if pauli:
            x = ((residual == 1) | (residual == 2)).astype(np.uint8)
            z = (residual >= 2).astype(np.uint8)
            return np.any((x @ lz.T) % 2, axis=1) | np.any((z @ lx.T) % 2, axis=1)
        return np.any((residual @ lz.T) % 2, axis=1)

    return css, syndromes, ids, errors, evaluate, {
        "code_artifact": str(path), "sha256": sha256(path.read_bytes()).hexdigest(), "p": p,
    }


def timed(func, indices):
    start = perf_counter()
    result = func(indices)
    return perf_counter() - start, result


def empty(indices):
    return np.empty((len(indices), 0))


@njit(nogil=True)
def mbp4_batch(rows, vptr, vedges, cols, labels, priors, syndromes, alpha, limit):
    result = np.empty((len(syndromes), len(priors)), np.uint8)
    work = np.empty((len(syndromes), 2), np.int64)
    for i in range(len(syndromes)):
        candidate, sweeps, valid = _decode(
            rows, vptr, vedges, cols, labels, priors, syndromes[i], 25.0, limit, True, alpha)
        result[i], work[i, 0], work[i, 1] = candidate, valid, sweeps
    return result, work, np.empty((len(syndromes), 0))


def main(output, task):
    if config.ENABLE_CUDASIM:
        raise RuntimeError("hardware required for performance measurements")
    case = CASE_LIST[task]
    method = case[0]
    pauli = method in ("qbpgd", "pauli-resolution", "mbp4")
    device = cuda.get_current_device().name.decode()
    seed = 261124
    rng = np.random.default_rng(seed)
    controls = {}
    guided = method in ("bpgd", "qbpgd", "dem")
    special = method in ("mbp4", "unicycle", "uniform")
    if method in ("dem", "uniform"):
        model, syndromes, ids, observations, evaluate, source = load_circuit(*case[1:])
        if guided:
            gpu = CudaDecimation.from_dem(model)
    else:
        name, p = ("a5", .055 if pauli else .025) if not (guided or special) else case[1:]
        css, syndromes, ids, observations, evaluate, source = load_css(
            name, p, pauli, rng, 2048 if guided else 1024)
        if guided:
            gpu = (CudaDecimation.from_pauli(CompiledBp4Graph.from_css(css, p)) if pauli else
                   CudaDecimation.from_binary(CompiledBinaryFlooding.from_check_matrix(
                       css.hz, profile=BINARY_SPA_F64_V2), error_rate=p))
        elif not special:
            resolution = ResolutionPolicy(case[1], scale=case[2], coefficients="same")
            policy = replace(PAULI_MS if pauli else STABLE_SPA_F64, resolution=resolution)
            graph = (CompiledBp4Graph.from_css(css, p, rule="min_sum", policy=policy) if pauli else
                     CompiledBinaryFlooding.from_check_matrix(css.hz, policy=policy))
            gpu = (CudaFlooding.from_pauli(graph) if pauli else CudaFlooding.from_binary(graph, error_rate=p))
            controls = {"max_iterations": 20}

    if method == "mbp4":
        priors = np.tile([1 - p, p / 3, p / 3, p / 3], (css.n, 1))
        graph = CompiledBp4Graph.from_working_checks(
            np.r_[css.hx, 3 * css.hz], priors, profile=QBP4_F64_V1)
        spec = Mbp4Spec(1.5, "qbp_flooding", max_iterations=20)
        gpu = CudaFlooding.from_mbp4(graph, spec=spec)
        controls = {"max_iterations": spec.max_iterations, "alpha": spec.alpha}

        def host(indices):
            return mbp4_batch(graph.row_ptr, graph.variable_ptr, graph.variable_edges, graph.variables,
                              graph.labels, graph.prior_llrs, syndromes[indices], spec.alpha, spec.max_iterations)

        def device_run(indices):
            result = gpu.run_batch(syndromes[indices], max_iterations=spec.max_iterations)
            return result.candidates, np.column_stack((result.converged, result.iterations)), empty(indices)

    elif method == "unicycle":
        gpu = CudaUnicycle(css.n, error_rate=p)
        controls = {"max_iterations": 80}

        def host(indices):
            result = gpu.cpu_reference(syndromes[indices], **controls)
            return result.candidates, np.column_stack((result.converged, result.branch_iterations)), empty(indices)

        def device_run(indices):
            result = gpu.run_batch(syndromes[indices], **controls)
            return result.candidates, np.column_stack((result.converged, result.branch_iterations)), empty(indices)

    elif method == "uniform":
        import sys
        sys.path.insert(0, str((REPLAY / "frozen").resolve()))
        from benchmark import Gpu, cpu_batch

        rows, cols, prior = model.row_ptr, model.variables, model.prior_llrs
        const_syndromes = syndromes ^ model.syndrome_bias
        n, m = len(prior), len(rows) - 1
        parity = np.zeros((m, n), np.uint8)
        parity[np.repeat(np.arange(m), np.diff(rows)), cols] = 1
        degree = np.bincount(cols, minlength=n)
        ends, phases = np.empty(0, np.int64), np.empty((0, 4), np.float64)
        initial, cap, additional = 40, 30, 12
        memory = (.5, .5, .5)
        controls = dict(initial=initial, leg_sweeps=cap, additional=additional, uniform_gamma=.5)
        gpu = Gpu(model, 1024, ends, phases)

        def host(indices):
            candidate, work = cpu_batch(
                1, rows, cols, prior, const_syndromes[indices], ids[indices], parity, degree,
                initial, cap, additional, ends, phases, memory, seed)
            return candidate, work, empty(indices)

        def device_run(indices):
            candidate, work = gpu.call(2, const_syndromes[indices], ids[indices], initial, cap, additional, seed, memory)
            return candidate, np.column_stack((work, 2 * len(cols) * work[:, 1])), empty(indices)

    if special:
        interesting = np.arange(1024, len(ids)) if method == "uniform" else np.empty(0, np.int64)
    elif guided:
        controls = {"sweeps_per_round": 8, "round_limit": 16}
        if method == "dem":
            interesting = np.arange(1024, len(ids))
        else:
            short = gpu.cpu_reference(syndromes[1024:], sweeps_per_round=8, round_limit=1)
            interesting = 1024 + np.flatnonzero(short[1][:, 0] == 0)[:64]

        def host(indices, workers=1):
            return gpu.cpu_reference(syndromes[indices], **controls)

        def device_run(indices):
            result = gpu.run_batch(syndromes[indices], **controls, workspace_bytes=768 * 1024**2)
            return result.candidates, result.work, result.lineage
    else:
        interesting = np.empty(0, np.int64)
        host_options = {} if pauli else {"error_rate": p}

        def host(indices, workers=1):
            result = graph.run_batch(syndromes[indices], workers=workers, **controls, **host_options)
            return result.candidates, np.column_stack((result.converged, result.iterations)), np.empty((len(indices), 0))

        def device_run(indices):
            result = gpu.run_batch(syndromes[indices], **controls)
            return result.candidates, np.column_stack((result.converged, result.iterations)), np.empty((len(indices), 0))

    warm = np.r_[np.arange(4), interesting[:4]]
    host(warm)
    device_run(warm)
    batches = []
    ledger = {"ids": ids, "syndromes": syndromes, "observations": observations}
    record = {"case": case, "device": device, "controls": controls, "seed": seed, "source": source,
              "node": platform.node(), "cpu_affinity": sorted(os.sched_getaffinity(0)),
              "comparisons": batches}
    with ThreadPoolExecutor(max_workers=4) as pool:
        def host4(indices):
            if guided or special:
                pieces = list(pool.map(host, np.array_split(indices, min(16, len(indices)))))
                return tuple(np.concatenate(field) for field in zip(*pieces, strict=True))
            return host(indices, workers=4)

        host4(warm)
        functions = {"cpu1": host, "cpu4": host4, "gpu": device_run}
        regimes = [(f"prefix-{n}", np.arange(n)) for n in SIZES]
        if len(interesting):
            regimes.append(("hard", interesting))
        for regime, indices in regimes:
            results, measurements = {}, {key: [] for key in functions}
            for rep in range(3):
                keys = list(functions)
                for key in keys[rep:] + keys[:rep]:
                    value, result = timed(functions[key], indices)
                    if key in results and not same(result, results[key]):
                        raise ValueError(f"{key} is unstable on repetition")
                    results[key] = result
                    measurements[key].append(value)
            cpu, device_output = results["cpu1"], results["gpu"]
            if not same(cpu, results["cpu4"]):
                raise ValueError("CPU worker-count dependent results")
            failures = [evaluate(x[0], indices) for x in (cpu, device_output)]
            counts = [int(np.any(a != b, axis=1).sum()) if a.shape[1] else 0
                      for a, b in zip(cpu, device_output, strict=True)]
            row = {"regime": regime, "shots": len(indices), "seconds": measurements,
                   "speedup_cpu4": median(measurements["cpu4"]) / median(measurements["gpu"]),
                   "candidate_diffs": counts[0], "work_diffs": counts[1], "lineage_diffs": counts[2],
                   "outcome_diffs": int((failures[0] != failures[1]).sum()),
                   "cpu_fixations": int(cpu[1][:, 3].sum()) if guided else 0,
                   "cpu_nonconverged": int((cpu[1][:, 0] == 0).sum()),
                   "cpu_failures": int(failures[0].sum()), "gpu_failures": int(failures[1].sum())}
            batches.append(row)
            for label, (candidate, work, lineage), fail in zip(("cpu", "gpu"), (cpu, device_output), failures, strict=True):
                ledger.update({f"{regime}_{label}_{key}": v for key, v in
                               {"candidate": candidate, "work": work, "lineage": lineage, "failure": fail}.items()})
            ledger[f"{regime}_picked"] = indices
            print(case, regime, {k: v for k, v in row.items() if k != "seconds"}, flush=True)
        serial = {"cpu1": [], "gpu": []}
        for index in range(16):
            indices = np.array([index])
            for key in serial:
                value, _ = timed(functions[key], indices)
                serial[key].append(value)
        record["serial_seconds"] = serial
    path = output / f"{task:02d}.npz"
    np.savez_compressed(path, **ledger)
    record["ledger_sha256"] = sha256(path.read_bytes()).hexdigest()
    path.with_suffix(".json").write_text(json.dumps(record, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("task", type=int, choices=range(len(CASE_LIST)))
    args = parser.parse_args()
    main(args.output, args.task)
