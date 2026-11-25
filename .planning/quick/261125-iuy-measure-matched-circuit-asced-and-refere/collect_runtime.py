"""Re-score candidate ledgers and consolidate the matched timings."""

from argparse import ArgumentParser
import csv
from pathlib import Path
from statistics import median

import numpy as np
from scipy.sparse import csr_matrix

from benchmark_runtime import CASES, METHODS, RECOVERY
from campaign import circuit_model, digest, read


def audit(path, detector_model):
    record = read(path)
    if record["evidence_sha256"] != digest(path.with_suffix(".npz")):
        raise ValueError("timing ledger SHA differs")
    model = detector_model
    if record["dem_sha256"] != model.dem_sha256:
        raise ValueError("timing result uses a different detector model")
    graph = csr_matrix((np.ones(len(model.variables), np.uint8), model.variables, model.row_ptr),
                       shape=(model.table.check_count, model.table.variable_count))
    rows = []
    with np.load(path.with_suffix(".npz"), allow_pickle=False) as ledger:
        for cohort, block in record["batches"].items():
            det, truth = ledger[f"{cohort}_det"], ledger[f"{cohort}_truth"]
            for name, stats in block.items():
                candidate = ledger[f"{cohort}_{name}_candidate"]
                work = ledger[f"{cohort}_{name}_work"]
                valid = np.all(((graph @ candidate.T).T & 1) == (det ^ model.syndrome_bias), axis=1)
                predicted = ((candidate @ model.observable_matrix.T) & 1) ^ model.observable_bias
                observed = (len(det), int(np.count_nonzero(np.any(predicted != truth, axis=1))),
                            int(np.count_nonzero(~valid)), int(work[:, 1].sum()), int(work[:, 2].sum()))
                if observed != tuple(stats[k] for k in ("shots", "failures", "detector_invalid", "sweeps", "updates")):
                    raise ValueError("recomputed logical, detector or work totals differ")
                if set(block) != set(METHODS) or np.any(work[:, 0].astype(bool) & ~valid):
                    raise ValueError("invalid timing method set or convergence declaration")
                samples = stats["seconds"]
                if len(samples) != 3 or not all(t > 0 for t in samples) or median(samples) != stats["median_seconds"]:
                    raise ValueError("timing summary differs")
                rows.append(dict(**{k: record[k] for k in ("code", "p", "basis", "backend", "device", "cpu", "node", "job")},
                                 cohort=cohort, arm=name, **stats,
                                 ms_per_shot=1000 * stats["median_seconds"] / len(det),
                                 ratio_to_first=stats["median_seconds"] / block["first"]["median_seconds"],
                                 ratio_to_priortilt=stats["median_seconds"] / block["priortilt"]["median_seconds"]))
    return record, rows


def compare(cpu, gpu):
    with np.load(cpu.with_suffix(".npz"), allow_pickle=False) as left, \
            np.load(gpu.with_suffix(".npz"), allow_pickle=False) as right:
        differences = {}
        for label in ("unfiltered", "hard"):
            n = len(left[f"{label}_ids"])
            for key in ("ids", "det", "truth"):
                if not np.array_equal(left[f"{label}_{key}"], right[f"{label}_{key}"][:n]):
                    raise ValueError("paired CPU and GPU input ledgers differ")
            for arm in METHODS:
                diff = []
                for key in ("candidate", "work"):
                    field = f"{label}_{arm}_{key}"
                    diff.append(int(np.count_nonzero(np.any(left[field] != right[field][:n], axis=1))))
                differences[label, arm] = diff
        return differences


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cuda-only", action="store_true")
    args = parser.parse_args()
    plan = read(RECOVERY / "plan.json")
    results = []
    for code, rate, basis in CASES:
        point = next(row for row in plan["points"] if row["code"] == code and row["p"] == rate)
        _, model, _ = circuit_model(RECOVERY, point, basis)
        gpu = args.root / f"{code}-{basis}-cuda.json"
        record, rows = audit(gpu, model)
        results.extend(rows)
        if not args.cuda_only:
            root = args.root / "cpu-short" if code == "BB144" else args.root
            cpu = root / f"{code}-{basis}-cpu.json"
            cpu_record, rows = audit(cpu, model)
            if record["recipes"] != cpu_record["recipes"]:
                raise ValueError("paired recipes differ")
            results.extend(rows)
            print(code, basis, "candidate and work difference counts",
                  {k: v for k, v in compare(cpu, gpu).items() if any(v)})
    with args.output.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(results[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    print(f"Audited {len(results)} timing rows", flush=True)
