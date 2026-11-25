"""Audit frozen hardware run artifacts and regenerate the paired timing table."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

import numpy as np

from benchmark import CASE_LIST, SIZES, load_circuit, load_css


def verify_source(directory):
    for line in (directory / "source.sha256").read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        path = directory / Path(name).name
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Frozen source changed {path}")


def collect(root):
    rows = []
    verify_source(root / "paired")
    verify_source(root / "extras")
    for task, case in enumerate(CASE_LIST):
        directory = root / ("paired" if task < 26 else "extras")
        path = directory / f"{task:02d}.json"
        record = json.loads(path.read_text())
        ledger = path.with_suffix(".npz")
        if (tuple(record["case"]) != case or record["device"] != "NVIDIA H200" or
                sha256(ledger.read_bytes()).hexdigest() != record["ledger_sha256"]):
            raise ValueError(f"Case, hardware or ledger identity differs {path}")
        method = case[0]
        pauli = method in ("qbpgd", "pauli-resolution", "mbp4")
        circuit = method in ("dem", "uniform")
        guided = method in ("bpgd", "qbpgd", "dem")
        if circuit:
            graph, test, ids, obs, evaluate, binding = load_circuit(*case[1:])
            h = np.zeros((graph.table.check_count, graph.table.variable_count), np.uint8)
            h[np.repeat(np.arange(len(graph.row_ptr) - 1), np.diff(graph.row_ptr)), graph.variables] = 1
            offset = graph.syndrome_bias
        else:
            name, p = ("a5", .055 if pauli else .025) if method.endswith("resolution") else case[1:]
            graph, test, ids, obs, evaluate, binding = load_css(
                name, p, pauli, np.random.default_rng(record["seed"]), 2048 if guided else 1024)
            h, offset = graph.hz, 0
        if record["source"] != binding:
            raise ValueError(f"Source binding changed {path}")
        with np.load(ledger, allow_pickle=False) as saved:
            if not all(np.array_equal(saved[k], a) for k, a in (("ids", ids), ("syndromes", test),
                                                                ("observations", obs))):
                raise ValueError(f"Replay sample bytes differ {path}")
            long_batch = {}
            for item in reversed(record["comparisons"]):
                regime = item["regime"]
                indices = saved[f"{regime}_picked"]
                n = len(indices)
                if n != item["shots"] or np.any(np.diff(indices) <= 0):
                    raise ValueError(f"Bad shot selection {path} {regime}")
                if regime == "hard":
                    if n > 64 or np.any(indices < max(SIZES)):
                        raise ValueError(f"Hard cohort overlaps the prefix {path}")
                elif not np.array_equal(indices, np.arange(n)) or n not in SIZES:
                    raise ValueError(f"Bad unfiltered prefix {path} {regime}")
                fields = {}
                for backend in ("cpu", "gpu"):
                    candidate, work, lineage, failure = [
                        saved[f"{regime}_{backend}_{k}"] for k in ("candidate", "work", "lineage", "failure")]
                    if np.any(candidate > (3 if pauli else 1)):
                        raise ValueError(f"Candidate out of range {path} {regime}")
                    if pauli:
                        x = ((candidate == 1) | (candidate == 2)).astype(np.uint8)
                        z = (candidate >= 2).astype(np.uint8)
                        actual = np.column_stack(((z @ graph.hx.T) % 2, (x @ h.T) % 2))
                    else:
                        actual = ((candidate @ h.T) % 2) ^ offset
                    valid = np.all(actual == test[indices], axis=1)
                    if np.any((work[:, 0] != 0) & ~valid) or not np.array_equal(evaluate(candidate, indices), failure):
                        raise ValueError(f"Original-problem audit failed {path} {regime} {backend}")
                    if guided:
                        counts = work[:, 3]
                        encoded = lineage >= 0
                        if (np.any(encoded.sum(axis=1) != counts) or np.any(lineage[encoded] // 4 >= candidate.shape[1]) or
                                np.any(work[:, 1] != work[:, 2] * record["controls"]["sweeps_per_round"])):
                            raise ValueError(f"Lineage and committed work disagree {path} {regime}")
                        zero = ~np.any(test[indices] ^ offset, axis=1)
                        if np.any(candidate[zero]) or np.any(work[zero] != np.array([1, 0, 0, 0])):
                            raise ValueError(f"Zero syndrome performed work {path} {regime}")
                    if regime == f"prefix-{max(SIZES)}":
                        long_batch[backend] = (candidate, work, lineage, failure)
                    elif regime != "hard":
                        for actual, expected in zip((candidate, work, lineage, failure), long_batch[backend], strict=True):
                            if not np.array_equal(actual, expected[:n]):
                                raise ValueError(f"Input-dependent batching changed results {path} {regime}")
                    fields[backend] = (candidate, work, lineage, failure)
                computed = [int(np.any(a != b, axis=1).sum()) if a.ndim > 1 else int((a != b).sum())
                            for a, b in zip(fields["cpu"], fields["gpu"], strict=True)]
                for count, key in zip(computed, ("candidate_diffs", "work_diffs", "lineage_diffs", "outcome_diffs")):
                    if item[key] != count:
                        raise ValueError(f"Receipt counts disagree with ledger {path} {regime}")
                med = {name: 1000 * median(values) for name, values in item["seconds"].items()}
                rows.append({"task": task, "method": method, "code_or_format": case[1],
                             "p_or_scale": case[2], "basis": case[3] if len(case) == 4 else "",
                             **{k: v for k, v in item.items() if k != "seconds"},
                             "stopping_flag_diffs": int((fields["cpu"][1][:, 0] != fields["gpu"][1][:, 0]).sum()),
                             **{f"{key}_ms": value for key, value in med.items()},
                             "gpu_shots_s": n * 1000 / med["gpu"],
                             "cpu_single_ms": 1000 * median(record["serial_seconds"]["cpu1"]),
                             "gpu_single_ms": 1000 * median(record["serial_seconds"]["gpu"]),
                             "node": record["node"]})
    with (root / "comparison.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Audited {len(rows)} comparison rows across {len(CASE_LIST)} completed H200 trials.")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    collect(parser.parse_args().root)
