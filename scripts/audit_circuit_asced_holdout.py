"""Replay retained circuit aSCED holdout inputs, scoring, and search outcomes."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix
from scipy.stats import binomtest
import stim

from bp_registry.circuit.dem import DemBinaryModel


ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unpack(values, count):
    nbytes = (count + 7) // 8
    raw = bytes.fromhex(values)
    require(len(raw) == nbytes, "unexpected packed event width")
    unpacked = np.unpackbits(np.frombuffer(raw, dtype=np.uint8), bitorder="little")
    require(not unpacked[count:].any(), "nonzero padding in packed event")
    return unpacked[:count]


def check_paths(event, candidate):
    paths = event.get("attempts")
    counts = Counter()
    if paths is None:
        return counts
    require(0 <= event["selected"] < len(paths), "selected path index out of range")
    selected = paths[event["selected"]]
    require(selected["candidate_sha256"] == sha256(candidate.tobytes()).hexdigest(),
            "selected path does not bind the retained candidate")
    require(selected["syndrome_valid"] == event["valid"], "selected path validity mismatch")
    require(not event["valid"] or selected["observables"] == event["prediction"],
            "selected path observable mismatch")
    for key in ("iterations", "directed_updates"):
        require(sum(path[key] for path in paths) == event[key], f"attempt {key} mismatch")
    require(event["valid"] == any(p["syndrome_valid"] for p in paths), "path availability mismatch")
    any_correct = any(p["syndrome_valid"] and p["observables"] == event["truth"] for p in paths)
    counts["initial_valid"] = int(paths[0]["syndrome_valid"])
    counts["rescued_after_initial"] = int(not paths[0]["syndrome_valid"] and event["valid"])
    counts["oracle_correct_available"] = int(any_correct)
    counts["selection_errors_with_correct_candidate"] = int(event["error"] and any_correct)
    return counts


def audit(output):
    plan_path = output / "plan.json"
    plan, report = load(plan_path), load(output / "report.json")
    require(report["plan_sha256"] == digest(plan_path), "report plan mismatch")
    require(report["selection_sha256"] == digest(output / "selection.json"), "report selection mismatch")
    require(plan["software"]["stim"] == stim.__version__, "Stim version changed")
    evidence = {}
    for case, row in plan["cases"].items():
        source = ROOT / row["path"]
        require(row["sha256"] == digest(source), "circuit hash mismatch")
        circuit = stim.Circuit.from_file(source)
        dem = DemBinaryModel.from_dem(circuit.detector_error_model(decompose_errors=False))
        checks = csr_matrix((np.ones(len(dem.variables), dtype=np.uint8), dem.variables, dem.row_ptr),
                            shape=(dem.table.check_count, dem.table.variable_count))
        case_counts = {}
        case_errors = {}
        for arm, arm_report in report["cases"][case]["arms"].items():
            counts, errors, sample_keys = Counter(), [], []
            for shard in range(plan["config"].get("holdout_shards", 1)):
                stem = output / "holdout" / case / f"{arm}-{shard:06d}"
                meta, events_path = load(stem.with_suffix(".json")), stem.with_suffix(".jsonl")
                require(meta["dem_sha256"] == dem.dem_sha256, "DEM digest mismatch")
                require(meta["events_sha256"] == digest(events_path), "event digest mismatch")
                ds, os = circuit.compile_detector_sampler(seed=meta["sample_seed"]).sample(
                    meta["shots"], separate_observables=True,
                )
                sample_keys.append((meta["sample_seed"], meta["sample_sha256"]))
                h = sha256()
                for array in (ds.astype(np.uint8), os.astype(np.uint8)):
                    h.update(str(array.shape).encode())
                    h.update(array.tobytes())
                require(h.hexdigest() == meta["sample_sha256"], "regenerated sample hash differs")
                events = events_path.read_text().splitlines()
                require(len(events) == len(ds), "event count mismatch")
                for shot, line in enumerate(events):
                    event = json.loads(line)
                    candidate = unpack(event["candidate"], checks.shape[1])
                    detector = unpack(event["detectors"], checks.shape[0])
                    prediction = ((dem.observable_matrix @ candidate) & 1) ^ dem.observable_bias
                    valid = np.array_equal((checks @ candidate & 1) ^ dem.syndrome_bias, detector)
                    error = not np.array_equal(prediction, os[shot])
                    require(shot == event["shot"] and np.array_equal(detector, ds[shot]),
                            "shot or observed detectors mismatch")
                    require(os[shot].tolist() == event["truth"], "observable truth mismatch")
                    require(prediction.tolist() == event["prediction"], "prediction mismatch")
                    require(valid == event["valid"] and error == event["error"], "outcome mismatch")
                    counts.update(check_paths(event, candidate))
                    counts["shots"] += 1
                    counts["errors"] += error
                    counts["nonconverged"] += not valid
                    counts["detector_valid_observable_errors"] += valid and error
                    counts["nonconverged_observable_errors"] += not valid and error
                    counts["joint_failures"] += not valid or error
                    counts["directed_updates"] += event["directed_updates"]
                    counts["iterations"] += event["iterations"]
                    errors.append(error)
            for key in ("shots", "errors", "nonconverged", "directed_updates", "iterations"):
                require(counts[key] == arm_report[key], f"aggregate {key} mismatch")
            case_counts[arm], case_errors[arm] = dict(counts), (sample_keys, errors)
        matched = {}
        akeys, aerrors = case_errors["asced"]
        for arm, (keys, errors) in case_errors.items():
            require(keys == akeys, "different coordinated holdout sample identities")
            if arm == "asced":
                continue
            excess = sum(a and not b for a, b in zip(aerrors, errors, strict=True))
            avoided = sum(b and not a for a, b in zip(aerrors, errors, strict=True))
            paired_report = report["cases"][case]["paired"][arm]
            require(excess == paired_report["asced_only_errors"]
                    and avoided == paired_report["baseline_only_errors"], "paired count mismatch")
            matched[arm] = {"asced_only": excess, "baseline_only": avoided,
                            "exact_mcnemar_p": binomtest(excess, excess + avoided).pvalue
                            if excess + avoided else 1.}
        evidence[case] = {"counts": case_counts, "paired": matched}
    return {"plan_sha256": report["plan_sha256"], "report_sha256": digest(output / "report.json"),
            "comparison": "two-sided exact McNemar tests without multiplicity adjustment",
            "cases": evidence}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output_directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.output_directory), sort_keys=True, indent=2))
