"""Paired circuit aSCED tuning and holdout experiments on pinned Stim circuits.

Run ``prepare`` once, then one ``run`` per case and tuning arm, ``select``,
then one ``run`` per case and holdout arm, and finally ``report``. Each run
is independently schedulable. A frozen plan and source hashes bind each result.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import tempfile
import time

import numpy as np
import numba
import scipy
from scipy.stats import beta
import stim

from bp_registry.canonical.prior_tilt import PriorTiltDecoder, PriorTiltSpec
from bp_registry.circuit.dem import DemBinaryModel
from bp_registry.circuit.paper_decoders import CircuitPaperDecoder, PaperDecoderSpec

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/reproductions/priortilt-2611-13373"
BASELINES = ("priortilt", "relay", "beam")


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def write_once(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != payload:
            raise ValueError(f"Refusing to replace frozen artifact {path}")
        return
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(payload)
            output.flush()
            os.fsync(output.fileno())
        try:
            os.link(temp, path)
        except FileExistsError:
            if path.read_bytes() != payload:
                raise ValueError(f"Conflicting artifact written concurrently: {path}")
    finally:
        os.unlink(temp)


def write_json(path, value):
    write_once(path, json.dumps(value, sort_keys=True, indent=2, allow_nan=False).encode() + b"\n")


def read_json(path):
    return json.loads(Path(path).read_text())


def seeds(base, stage, case):
    return int.from_bytes(sha256(canonical([base, stage, case])).digest()[:8], "little") & ((1 << 63) - 1)


def prepare(args):
    from bp_registry.circuit.asced import AscedSpec
    from bp_registry.circuit.asced_quaternary import CircuitBp4Spec

    config = read_json(args.config)
    if not isinstance(config.get("arms"), dict) or not config["arms"]:
        raise ValueError("config requires a nonempty arms mapping")
    for name, spec in config["arms"].items():
        if not name.replace("-", "").replace("_", "").isalnum() or name in BASELINES or name == "asced":
            raise ValueError(f"invalid or reserved arm name {name!r}")
        params = dict(spec)
        kernel = params.pop("kernel", "binary")
        if kernel == "binary":
            AscedSpec(**params)
        elif kernel == "bp4":
            CircuitBp4Spec(**params)
        else:
            raise ValueError(f"unknown aSCED kernel {kernel!r}")
    for key in ("tune_shots", "holdout_shots", "sample_seed", "policy_seed"):
        if type(config.get(key)) is not int or config[key] < (1 if key.endswith("shots") else 0):
            raise ValueError(f"invalid {key}")
    for key in ("tune_shards", "holdout_shards"):
        if type(config.get(key, 1)) is not int or config.get(key, 1) < 1:
            raise ValueError(f"invalid {key}")
    source = read_json(SOURCE / "source.json")
    cases = {}
    for case in config["cases"]:
        code, rate, basis = case["code"], case["p"], case["basis"]
        matches = [item for item in source["circuits"] if item["code"] == code and item["p"] == rate and item["basis"] == basis]
        if len(matches) != 1:
            raise ValueError(f"circuit source is ambiguous or missing: {case}")
        info = matches[0]
        case_id = f"{code.lower()}-p{round(rate * 1_000_000):06d}-{basis}"
        if case_id in cases:
            raise ValueError(f"duplicate case {case_id}")
        circuit_path = SOURCE / "circuits" / info["file"]
        if digest(circuit_path) != info["sha256"]:
            raise ValueError(f"pinned circuit changed: {circuit_path}")
        cases[case_id] = {"code": code, "p": rate, "basis": basis,
                          "path": str(circuit_path.relative_to(ROOT)), "sha256": info["sha256"],
                          "rounds": info["syndrome_rounds"]}
    implementation = [Path(__file__), ROOT / "src/bp_registry/circuit/asced.py",
                      ROOT / "src/bp_registry/circuit/asced_quaternary.py",
                      ROOT / "src/bp_registry/quaternary/compiled.py",
                      ROOT / "src/bp_registry/circuit/advanced_minsum.py",
                      ROOT / "src/bp_registry/circuit/tuned_minsum.py",
                      ROOT / "src/bp_registry/circuit/dem.py",
                      ROOT / "src/bp_registry/circuit/paper_decoders.py",
                      ROOT / "src/bp_registry/canonical/prior_tilt.py",
                      ROOT / "src/bp_registry/canonical/compiled.py",
                      ROOT / "src/bp_registry/canonical/schedules.py",
                      ROOT / "src/bp_registry/compiled_contracts.py",
                      SOURCE / "source.json", SOURCE / "phase-schedules.json"]
    cuda = ROOT / "src/bp_registry/circuit/asced_cuda.py"
    if cuda.exists():
        implementation.append(cuda)
    cuda_batch = ROOT / "src/bp_registry/circuit/asced_cuda_batch.py"
    if cuda_batch.exists():
        implementation.append(cuda_batch)
    plan = {"schema": "circuit-asced-paired-v1", "config": config, "cases": cases,
            "implementation_sha256": {str(path.relative_to(ROOT)): digest(path) for path in implementation},
            "software": software(),
            "selection": "minimum tuning observable failures; ties by directed updates, then arm name",
            "sampling": "independently seeded Stim circuit samples per case and stage, shared across arms",
            "claim_scope": "controlled binary and grouped BP4 adaptations over an independent-mechanism Stim DEM; exploratory tuning and independent fixed-size holdout"}
    write_json(args.output / "plan.json", plan)
    print(json.dumps({"cases": list(cases), "tune_arms": list(config["arms"]), "holdout_arms": ["asced", *BASELINES]}))


def software():
    return {"python": platform.python_version(), "numpy": np.__version__,
            "stim": stim.__version__, "numba": numba.__version__, "scipy": scipy.__version__}


def load_plan(output):
    path = output / "plan.json"
    plan = read_json(path)
    if plan["schema"] != "circuit-asced-paired-v1":
        raise ValueError("invalid plan schema")
    if plan["software"] != software():
        raise ValueError("software versions differ from frozen plan")
    for file, expected in plan["implementation_sha256"].items():
        if digest(ROOT / file) != expected:
            raise ValueError(f"frozen implementation changed: {file}")
    for case in plan["cases"].values():
        if digest(ROOT / case["path"]) != case["sha256"]:
            raise ValueError("frozen circuit changed")
    return plan


def frozen_selection(output, plan):
    selection = read_json(output / "selection.json")
    if selection["plan_sha256"] != digest(output / "plan.json"):
        raise ValueError("selection does not match plan")
    for path, expected in selection["evidence_sha256"].items():
        if digest(output / path) != expected:
            raise ValueError(f"selection evidence changed: {path}")
    return selection


def baseline(model, case, method, policy_seed):
    code, rate = case["code"], case["p"]
    if method == "priortilt":
        schedule = read_json(SOURCE / "phase-schedules.json")[code][str(rate)]
        spec = PriorTiltSpec(ends=tuple(schedule["ends"]), phases=tuple(map(tuple, schedule["phases"])))
        return PriorTiltDecoder(model.table, model.prior_llrs, spec, policy_seed), asdict(spec)
    if method == "relay":
        g0, low, high = read_json(SOURCE / "source.json")["relay_gammas"][code]
        spec = PaperDecoderSpec(method="relay", first_gamma=g0, gamma_low=low, gamma_high=high)
    else:
        spec = PaperDecoderSpec(method="beam", initial=40, per_leg=30)
    return CircuitPaperDecoder(model, spec, policy_seed), asdict(spec)


def sample_digest(detectors, observables):
    h = sha256()
    for array in (detectors, observables):
        h.update(str(array.shape).encode())
        h.update(array.tobytes())
    return h.hexdigest()


def evaluate(args):
    from bp_registry.circuit.asced import AscedSpec, CircuitAsced
    from bp_registry.circuit.asced_quaternary import CircuitBp4Asced, CircuitBp4Spec

    plan = load_plan(args.output)
    config = plan["config"]
    case = plan["cases"][args.case]
    selection = frozen_selection(args.output, plan) if args.stage == "holdout" else None
    if not 0 <= args.shard < config.get(f"{args.stage}_shards", 1):
        raise ValueError("shard is outside the frozen plan")
    stem = f"{args.arm}-{args.shard:06d}"
    existing = args.output / args.stage / args.case / f"{stem}.json"
    if existing.exists():
        info, _ = checked_run(args.output, args.stage, args.case, args.arm, args.shard)
        if info["backend"] != args.backend:
            raise ValueError("existing result used a different backend")
        print(json.dumps(info, sort_keys=True))
        return
    if args.stage == "tune":
        if args.arm not in config["arms"]:
            raise ValueError("unknown tuning arm")
        spec_dict = config["arms"][args.arm]
    else:
        if args.arm == "asced":
            spec_dict = config["arms"][selection["selected"][args.case]]
        elif args.arm not in BASELINES:
            raise ValueError("unknown holdout arm")
    if args.backend == "cuda" and args.arm in BASELINES:
        raise ValueError("paper baseline implementations execute on CPU")
    circuit = stim.Circuit.from_file(str(ROOT / case["path"]))
    dem = circuit.detector_error_model(decompose_errors=False)
    model = DemBinaryModel.from_dem(dem)
    count = config[f"{args.stage}_shots"]
    sample_seed = seeds(config["sample_seed"], args.stage, f"{args.case}:{args.shard}")
    policy_seed = seeds(config["policy_seed"], args.stage, f"{args.case}:{args.shard}:{args.arm}")
    detectors, truth = circuit.compile_detector_sampler(seed=sample_seed).sample(count, separate_observables=True)
    detectors, truth = detectors.astype(np.uint8), truth.astype(np.uint8)
    sample_id = sample_digest(detectors, truth)
    records = []
    grouping = None
    if args.stage == "tune" or args.arm == "asced":
        params = dict(spec_dict)
        kernel = params.pop("kernel", "binary")
        if kernel == "bp4":
            spec = CircuitBp4Spec(**params)
            decoder = CircuitBp4Asced(model, spec, backend=args.backend)
            grouping = {"sha256": decoder.grouped.sha256, "triples": decoder.grouped.triples,
                        "redundant_rows": list(decoder.row_map), "actual_extra_checks": len(decoder.row_map),
                        "base_edges": len(decoder.base[-1])}
        else:
            spec = AscedSpec(**params)
            decoder = CircuitAsced(model, spec, backend=args.backend, capacity=args.capacity)
        start = time.perf_counter_ns()
        if kernel == "bp4":
            results = decoder.decode_batch(detectors)
        else:
            candidates, stats, selected, path_stats, splits = decoder.decode(detectors)
        elapsed = time.perf_counter_ns() - start
        for i in range(count):
            candidate = results[i].candidate if kernel == "bp4" else candidates[i]
            prediction = (model.observable_matrix @ candidate) % 2 ^ model.observable_bias
            source = decoder.grouped.original if kernel == "bp4" else decoder.source
            valid = np.array_equal((source @ candidate) % 2 ^ model.syndrome_bias, detectors[i])
            expected_valid = results[i].syndrome_valid if kernel == "bp4" else bool(stats[i, 0])
            if valid != expected_valid:
                raise ValueError("aSCED detector validity disagrees with original DEM")
            if kernel == "bp4" and not np.array_equal(prediction, results[i].prediction):
                raise ValueError("grouped prediction disagrees with original DEM")
            row = {"shot": i, "candidate": np.packbits(candidate, bitorder="little").tobytes().hex(),
                            "detectors": np.packbits(detectors[i], bitorder="little").tobytes().hex(),
                            "prediction": prediction.tolist(), "truth": truth[i].tolist(),
                            "valid": valid, "error": bool(np.any(prediction != truth[i]))}
            if kernel == "bp4":
                row.update(iterations=results[i].iterations, directed_updates=results[i].directed_updates,
                           selected=results[i].selected, attempts=[asdict(path) for path in results[i].attempts])
            else:
                row.update(iterations=int(stats[i, 1]), directed_updates=int(stats[i, 2]),
                           auxiliary_work=int(stats[i, 3]), selected=int(selected[i]),
                           path_stats=path_stats[i].tolist(), splitters=splits[i].tolist())
            records.append(row)
        actual_spec = {"kernel": kernel, **asdict(spec)}
    else:
        decoder, actual_spec = baseline(model, case, args.arm, policy_seed)
        start = time.perf_counter_ns()
        for i in range(count):
            target = detectors[i] ^ model.syndrome_bias if args.arm == "priortilt" else detectors[i]
            result = decoder.decode(target, shot=i)
            candidate = result.candidate
            prediction = (model.observable_matrix @ candidate) % 2 ^ model.observable_bias
            parity = np.zeros(model.table.check_count, dtype=np.uint8)
            for row in range(len(parity)):
                parity[row] = np.bitwise_xor.reduce(candidate[model.variables[model.row_ptr[row]:model.row_ptr[row + 1]]], initial=0)
            valid = np.array_equal(parity ^ model.syndrome_bias, detectors[i])
            if valid != bool(result.converged):
                raise ValueError("baseline detector validity disagrees with original DEM")
            records.append({"shot": i, "candidate": np.packbits(candidate, bitorder="little").tobytes().hex(),
                            "detectors": np.packbits(detectors[i], bitorder="little").tobytes().hex(),
                            "prediction": prediction.tolist(), "truth": truth[i].tolist(),
                            "valid": valid, "error": bool(np.any(prediction != truth[i])),
                            "iterations": int(result.iterations), "directed_updates": int(result.directed_edge_updates),
                            "random_draws": int(result.random_draws), "biased_node_updates": int(result.biased_node_updates),
                            "lineage": int(result.lineage), "trace": result.trace.tolist()})
        elapsed = time.perf_counter_ns() - start
    event_bytes = b"".join(canonical(row) + b"\n" for row in records)
    meta = {"schema": "circuit-asced-run-v1", "plan_sha256": digest(args.output / "plan.json"),
            "case": args.case, "stage": args.stage, "arm": args.arm, "shard": args.shard, "backend": args.backend,
            "spec": actual_spec, "sample_seed": sample_seed, "policy_seed": policy_seed,
            "sample_sha256": sample_id, "circuit_sha256": case["sha256"], "dem_sha256": model.dem_sha256,
            "execution_sha256": model.execution_sha256, "grouping": grouping, "shots": count,
            "errors": sum(row["error"] for row in records), "nonconverged": sum(not row["valid"] for row in records),
            "iterations": sum(row["iterations"] for row in records),
            "directed_updates": sum(row["directed_updates"] for row in records),
            "elapsed_ns": elapsed, "timing_scope": "full decode call including cold compilation; not a qualified latency comparison",
            "events_sha256": sha256(event_bytes).hexdigest()}
    directory = args.output / args.stage / args.case
    write_once(directory / f"{stem}.jsonl", event_bytes)
    write_json(directory / f"{stem}.json", meta)
    print(json.dumps(meta, sort_keys=True))


def checked_run(output, stage, case, arm, shard):
    directory = output / stage / case
    stem = f"{arm}-{shard:06d}"
    info = read_json(directory / f"{stem}.json")
    if (info["plan_sha256"] != digest(output / "plan.json") or info["stage"] != stage
            or info["case"] != case or info["arm"] != arm or info["shard"] != shard
            or info["events_sha256"] != digest(directory / f"{stem}.jsonl")):
        raise ValueError("result binding or event digest changed")
    rows = [json.loads(line) for line in (directory / f"{stem}.jsonl").read_text().splitlines()]
    if len(rows) != info["shots"] or sum(r["error"] for r in rows) != info["errors"]:
        raise ValueError("event ledger disagrees with summary")
    return info, rows


def select(args):
    plan = load_plan(args.output)
    selected, evidence = {}, {}
    for case in plan["cases"]:
        choices = []
        sample_ids = {}
        for arm in plan["config"]["arms"]:
            errors = updates = 0
            for shard in range(plan["config"].get("tune_shards", 1)):
                info, _ = checked_run(args.output, "tune", case, arm, shard)
                errors += info["errors"]
                updates += info["directed_updates"]
                sample_ids.setdefault(shard, set()).add(info["sample_sha256"])
                for suffix in ("json", "jsonl"):
                    rel = f"tune/{case}/{arm}-{shard:06d}.{suffix}"
                    evidence[rel] = digest(args.output / rel)
            choices.append((errors, updates, arm))
        if any(len(ids) != 1 for ids in sample_ids.values()):
            raise ValueError("tuning arms did not use identical samples")
        selected[case] = min(choices)[2]
    write_json(args.output / "selection.json", {"plan_sha256": digest(args.output / "plan.json"),
               "selected": selected, "evidence_sha256": evidence})
    print(json.dumps(selected, sort_keys=True))


def interval(errors, count):
    return [0.0 if errors == 0 else float(beta.ppf(.025, errors, count - errors + 1)),
            1.0 if errors == count else float(beta.ppf(.975, errors + 1, count - errors))]


def report(args):
    plan = load_plan(args.output)
    selection = frozen_selection(args.output, plan)
    result = {"plan_sha256": digest(args.output / "plan.json"), "selection_sha256": digest(args.output / "selection.json"),
              "cases": {}, "confidence": "95% exact binomial marginal intervals, unadjusted for multiple comparisons"}
    for case in plan["cases"]:
        arms = ("asced", *BASELINES)
        runs = {arm: [checked_run(args.output, "holdout", case, arm, shard)
                      for shard in range(plan["config"].get("holdout_shards", 1))] for arm in arms}
        for shard in range(plan["config"].get("holdout_shards", 1)):
            if len({runs[arm][shard][0]["sample_sha256"] for arm in arms}) != 1:
                raise ValueError("holdout arms did not use identical samples")
        arows = [row for _, rows in runs["asced"] for row in rows]
        case_result = {"selected_tuning_arm": selection["selected"][case], "arms": {}, "paired": {}}
        for arm, chunks in runs.items():
            totals = {key: sum(info[key] for info, _ in chunks) for key in
                      ("shots", "errors", "nonconverged", "iterations", "directed_updates", "elapsed_ns")}
            rows = [row for _, chunk in chunks for row in chunk]
            case_result["arms"][arm] = {**totals, "rate": totals["errors"] / totals["shots"],
                "ci95": interval(totals["errors"], totals["shots"])}
            if arm != "asced":
                case_result["paired"][arm] = {
                    "asced_only_errors": sum(a["error"] and not b["error"] for a, b in zip(arows, rows, strict=True)),
                    "baseline_only_errors": sum(b["error"] and not a["error"] for a, b in zip(arows, rows, strict=True))}
        result["cases"][case] = case_result
    write_json(args.output / "report.json", result)
    print(json.dumps(result, sort_keys=True, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("--config", required=True, type=Path)
    prep.set_defaults(func=prepare)
    run = sub.add_parser("run")
    run.add_argument("--stage", choices=("tune", "holdout"), required=True)
    run.add_argument("--case", required=True)
    run.add_argument("--arm", required=True)
    run.add_argument("--backend", choices=("cpu", "cuda"), default="cpu")
    run.add_argument("--capacity", type=int, default=64)
    run.add_argument("--shard", type=int, default=0)
    run.set_defaults(func=evaluate)
    sub.add_parser("select").set_defaults(func=select)
    sub.add_parser("report").set_defaults(func=report)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
