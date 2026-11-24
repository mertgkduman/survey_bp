"""Fixed BB144 qualification for a three-path aSCED prefix with PriorTilt fallback."""

from argparse import ArgumentParser
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.stats import binomtest
import stim

from benchmark_circuit_asced import SOURCE, baseline, digest, sample_digest, write_json, write_once
from bp_registry.circuit.asced_hybrid import CircuitAscedPriorTilt
from bp_registry.circuit.asced_quaternary import CircuitBp4Spec
from bp_registry.circuit.dem import DemBinaryModel


def run(output, basis, shard, count):
    manifest = json.loads((SOURCE / "source.json").read_bytes())
    case = next(row for row in manifest["circuits"]
                if row["code"] == "BB144" and row["p"] == .005 and row["basis"] == basis)
    path = SOURCE / "circuits" / case["file"]
    if digest(path) != case["sha256"]:
        raise ValueError("frozen circuit hash mismatch")
    circuit = stim.Circuit.from_file(path)
    model = DemBinaryModel.from_dem(circuit.detector_error_model(decompose_errors=False))
    seed = 20261123041600 + 1000 * (basis == "z") + shard
    policy_seed = seed + 10_000
    detectors, truth = circuit.compile_detector_sampler(seed=seed).sample(count, separate_observables=True)
    detectors, truth = detectors.astype(np.uint8), truth.astype(np.uint8)
    plain, paper_spec = baseline(model, case, "priortilt", policy_seed)
    iterations = 60 if basis == "x" else 100
    a_spec = CircuitBp4Spec(
        initial_iterations=iterations, iterations=iterations, groups=6, delta=3,
        redundancy="xor", extra_checks=128, damping=.2,
        alpha=1. if basis == "x" else .85, selection="first", max_affine_paths=3,
    )
    hybrid = CircuitAscedPriorTilt(model, a_spec, plain.spec, seed=policy_seed)
    events = []
    for shot, (observed, actual) in enumerate(zip(detectors, truth, strict=True)):
        trial = hybrid.decode(observed, shot=shot)
        target = observed ^ model.syndrome_bias
        control = plain.decode(target, shot=shot)
        predicted = ((model.observable_matrix @ control.candidate) & 1) ^ model.observable_bias
        original = hybrid.asced.grouped.original
        if (trial.syndrome_valid != np.array_equal((original @ trial.candidate) & 1, target)
                or control.converged != np.array_equal((original @ control.candidate) & 1, target)):
            raise ValueError("independent detector validation differs")
        fallback = trial.fallback is not None
        if fallback and (not np.array_equal(trial.candidate, control.candidate)
                         or trial.fallback.directed_edge_updates != control.directed_edge_updates):
            raise ValueError("fallback and paired PriorTilt trajectories differ")
        events.append(dict(
            shot=shot, truth=actual.tolist(), detectors=np.packbits(observed, bitorder="little").tobytes().hex(),
            hybrid_candidate=np.packbits(trial.candidate, bitorder="little").tobytes().hex(),
            baseline_candidate=np.packbits(control.candidate, bitorder="little").tobytes().hex(),
            hybrid_prediction=trial.prediction.tolist(), prior_tilt_prediction=predicted.tolist(),
            hybrid_error=bool(np.any(trial.prediction != actual)),
            prior_tilt_error=bool(np.any(predicted != actual)),
            hybrid_valid=trial.syndrome_valid, prior_tilt_valid=control.converged,
            hybrid_work=trial.directed_updates, prior_tilt_work=control.directed_edge_updates,
            fallback=fallback, a_paths=[asdict(record) for record in trial.asced.attempts],
        ))
    prefix = output / f"{basis}-{shard:04d}"
    payload = "".join(json.dumps(row, sort_keys=True) + "\n" for row in events).encode()
    write_once(prefix.with_suffix(".jsonl"), payload)
    write_json(prefix.with_suffix(".json"), dict(
        circuit_sha256=case["sha256"], dem_sha256=model.dem_sha256, stim=stim.__version__,
        sample_seed=seed, policy_seed=policy_seed, sample_sha256=sample_digest(detectors, truth),
        events_sha256=sha256(payload).hexdigest(), basis=basis, shard=shard,
        shots=count, asced=asdict(a_spec), prior_tilt=paper_spec,
    ))


def report(output, shards, count):
    summary = {}
    for basis in ("x", "z"):
        rows = []
        for shard in range(shards):
            prefix = output / f"{basis}-{shard:04d}"
            metadata = json.loads(prefix.with_suffix(".json").read_bytes())
            events = prefix.with_suffix(".jsonl")
            if digest(events) != metadata["events_sha256"] or metadata["shots"] != count:
                raise ValueError("holdout chunk identity differs")
            block = [json.loads(line) for line in events.read_text().splitlines()]
            if len(block) != count:
                raise ValueError("holdout chunk is incomplete")
            rows.extend(block)
        a = sum(row["hybrid_error"] and not row["prior_tilt_error"] for row in rows)
        b = sum(row["prior_tilt_error"] and not row["hybrid_error"] for row in rows)
        keys = ("hybrid_error", "prior_tilt_error", "hybrid_valid", "prior_tilt_valid",
                "hybrid_work", "prior_tilt_work", "fallback")
        result = {k: sum(row[k] for row in rows) for k in keys}
        summary[basis] = dict(
            shots=len(rows), **result, hybrid_only_failure=a, prior_tilt_only_failure=b,
            exact_mcnemar_p=binomtest(a, a + b).pvalue if a + b else 1.,
            directed_update_ratio=result["hybrid_work"] / result["prior_tilt_work"],
        )
    write_json(output / "report.json", summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--basis", choices=("x", "z"))
    parser.add_argument("--shard", type=int)
    parser.add_argument("--shots", type=int, default=128)
    parser.add_argument("--report-shards", type=int)
    args = parser.parse_args()
    if args.report_shards is not None:
        report(args.output, args.report_shards, args.shots)
    elif args.basis is not None and args.shard is not None:
        run(args.output, args.basis, args.shard, args.shots)
    else:
        parser.error("--basis and --shard are required for a paired run")
