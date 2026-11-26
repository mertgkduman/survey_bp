"""Compare the independent model with the pinned author JSON, up to basis changes."""

import argparse
from collections import defaultdict
import csv
import json
import os
from pathlib import Path
import statistics
import subprocess
import time

import numpy as np
import stim

from bp_registry.circuit.nonbinary_dem import FaultGroup, NonbinaryDem

AUTHOR_EXPORT = ("analyze_errors_nb", "--format", "json", "--in")


def edge_mask(label, rank):
    if len(label) == rank and set(label) <= {"0", "1"}:
        return sum(int(bit) << i for i, bit in enumerate(label))
    mask = 0
    for site, symbol in enumerate(label):
        if symbol not in "IXYZ":
            raise ValueError(f"unknown author edge label {label}")
        mask |= int(symbol in "YZ") << (2 * site)
        mask |= int(symbol in "XY") << (2 * site + 1)
    if not 0 < mask < 1 << rank:
        raise ValueError(f"edge {label} exceeds its rank")
    return mask


def translate(value):
    detectors = value["num_detectors"]
    columns = []
    for c in value["columns"]:
        rank = c["rank"]
        axes = [[] for _ in range(rank)]
        edges = [*c["detector_edges"], *((detectors + o, label) for o, label in c["observable_edges"])]
        for index, label in edges:
            mask = edge_mask(label, rank)
            for i in range(rank):
                if mask & 1 << i:
                    axes[i].append(index)
        columns.append(FaultGroup(tuple(tuple(sorted(a)) for a in axes), tuple(c["prior"])))
    return NonbinaryDem(detectors, value["num_observables"], tuple(columns))


def group_masses(model):
    groups = defaultdict(list)
    for group in model.columns:
        distribution = [(0, group.probabilities[0])]
        masks = [sum(1 << i for i in support) for support in group.basis]
        for state, p in enumerate(group.probabilities[1:], 1):
            mask = 0
            for bit, axis in enumerate(masks):
                if state & 1 << bit:
                    mask ^= axis
            distribution.append((mask, p))
        distribution.sort()
        groups[tuple(outcome for outcome, _ in distribution)].append(tuple(p for _, p in distribution))
    return groups


def compare(our, author):
    if (our.detector_count, our.observable_count) != (author.detector_count, author.observable_count):
        raise ValueError("detector/observable dimension mismatch")
    a, b = group_masses(our), group_masses(author)
    if a.keys() != b.keys():
        raise ValueError(f"fault-group subspaces differ, {len(a.keys() - b.keys())} own and {len(b.keys() - a.keys())} author")
    max_delta = 0.0
    for support, mass in a.items():
        left, right = np.asarray(sorted(mass)), np.asarray(sorted(b[support]))
        if left.shape != right.shape or not np.allclose(left, right, atol=5e-14, rtol=2e-10):
            raise ValueError("physical fault-state priors differ")
        max_delta = max(max_delta, float(np.max(abs(left - right))))
    if our.graph_statistics() != author.graph_statistics():
        raise ValueError("equal symptom groups must yield equal graph statistics")
    return max_delta


def run(ours, native, circuits, output, measured_native=None):
    rows = []
    measured = {}
    for path in circuits:
        our_argv = (str(ours), str(path))
        their_argv = (str(native), *AUTHOR_EXPORT, str(path))
        our_raw = subprocess.check_output(our_argv)
        their_raw = subprocess.check_output(their_argv)
        a, raw_author = NonbinaryDem.from_dict(json.loads(our_raw)), json.loads(their_raw)
        b = translate(raw_author)
        maximum = compare(a, b)
        binary = NonbinaryDem.from_binary_dem(stim.Circuit.from_file(path).detector_error_model())
        binary_parts = {}
        for c in raw_author["columns"]:
            for part in c["parts"]:
                k = tuple(part["flipped_detectors"]) + tuple(a.detector_count + o for o in part["flipped_observables"])
                binary_parts[tuple(sorted(k))] = part["probability"]
        if binary_parts.keys() != {x.basis[0] for x in binary.columns}:
            raise ValueError("author binary image differs from installed Stim")
        binary_gap = max(abs(binary_parts[x.basis[0]] - x.probabilities[1]) for x in binary.columns)
        if binary_gap > 5e-14:
            raise ValueError("author binary priors differ from installed Stim")
        samples = {"canonical": [], "author": []}
        for i in range(21):
            pair = (("canonical", our_argv), ("author", their_argv))
            for name, command in (pair if i % 2 == 0 else reversed(pair)):
                start = time.perf_counter_ns()
                subprocess.run(command, stdout=subprocess.DEVNULL, check=True)
                samples[name].append(time.perf_counter_ns() - start)
        own, author = (statistics.median(samples[k][1:]) / 1e6 for k in ("canonical", "author"))
        rows.append({
            "circuit": path.stem, **a.graph_statistics(), "max_probability_difference": maximum,
            "same_ordered_basis": all(x.basis == y.basis for x, y in zip(a.columns, b.columns, strict=True)),
            "stim_binary_probability_difference": binary_gap,
            "canonical_json_bytes": len(our_raw), "author_json_bytes": len(their_raw),
            "canonical_cli_ms": own, "author_cli_ms": author, "author_over_canonical": author / own,
        })
        if measured_native is not None:
            env = dict(os.environ, NBDEM_MEASURE_REPEATS="31")
            samples["canonical_build"] = json.loads(subprocess.check_output([*our_argv, "--measure", "31"]))
            samples["author_build"] = json.loads(subprocess.check_output(
                [str(measured_native), *AUTHOR_EXPORT, str(path)], env=env))
            x, y = (statistics.median(samples[k]) / 1e6 for k in ("canonical_build", "author_build"))
            rows[-1].update(canonical_build_ms=x, author_build_ms=y, author_over_canonical_build=y / x)
        measured[path.stem] = samples
        print(rows[-1], flush=True)
    output.mkdir(parents=True, exist_ok=True)
    with (output / "producer.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (output / "producer-samples.json").write_text(json.dumps(
        {"affinity": sorted(os.sched_getaffinity(0)), "nanoseconds": measured}, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ours", type=Path, required=True)
    parser.add_argument("--native", type=Path, required=True)
    parser.add_argument("--measured-native", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("circuits", type=Path, nargs="+")
    args = parser.parse_args()
    run(args.ours.resolve(), args.native.resolve(), args.circuits, args.output, args.measured_native)
