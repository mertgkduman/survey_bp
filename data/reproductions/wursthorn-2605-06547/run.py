"""Canonical BP4 reproduction using pinned Wursthorn et al. graph data."""

from __future__ import annotations

import argparse
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import time

import numpy as np

from bp_registry.css import gf2_rank
from bp_registry.quaternary.algebra import to_symplectic
from bp_registry.quaternary.compiled import CompiledBp4Graph
from bp_registry.quaternary.numerics import DEFAULT_QBP4_F64

AUTHOR_COMMIT = "816772071486615dfc7d71d1e15df597edc58a26"
# Author numeric labels are I, X, Z, Y. Convert once at the file boundary.
NATIVE_TO_CANONICAL = np.array([0, 1, 3, 2], dtype=np.uint8)
CODES = {"gb46": ("GB_46_2", 44, 800, .3, 12),
         "toric128": ("Toric_128_2", 126, 384, .49, 12),
         "gb126": ("GB_126_28", 98, 126, .1, 200)}
BATCH = 256
MAX_SHOTS = 1_000_000
TARGET = 400


def read_alist(path, *, pauli):
    lines = path.read_text().splitlines()
    n, m = map(int, lines[0].split())
    degrees = list(map(int, lines[3].split()))
    matrix = np.zeros((m, n), dtype=np.uint8)
    if len(degrees) != m:
        raise ValueError(f"Bad alist dimensions: {path}")
    for index, degree in enumerate(degrees):
        cols = np.array(list(map(int, lines[4+n+index].split()[:degree])), dtype=int) - 1
        labels = np.array(list(map(int, lines[4+n+m+index].split()[:degree]))) if pauli else np.ones(degree, dtype=int)
        if (len(cols) != degree or len(labels) != degree or np.any((cols < 0) | (cols >= n))
                or len(set(cols)) != degree or np.any((labels < 1) | (labels > (3 if pauli else 1)))):
            raise ValueError(f"Bad alist row {index}: {path}")
        matrix[index, cols] = NATIVE_TO_CANONICAL[labels] if pauli else labels
    return matrix


def bits(matrix):
    sym = to_symplectic(matrix)
    return np.concatenate((sym[..., 0], sym[..., 1]), axis=-1)


def parity(errors, check_bits):
    x, z = np.split(bits(errors), 2, axis=-1)
    hx, hz = np.split(check_bits, 2, axis=-1)
    return (x @ hz.T + z @ hx.T) & 1


def span_map(basis, target):
    """Solve target = transform @ basis over GF(2), preserving row order."""
    reduced = basis.copy()
    transform = np.eye(len(basis), dtype=np.uint8)
    pivots = []
    for i in range(len(basis)):
        support = np.flatnonzero(reduced[i])
        if not len(support):
            raise ValueError("Dependent original basis")
        col = int(support[0])
        rows = np.flatnonzero(reduced[i+1:, col]) + i + 1
        reduced[rows] ^= reduced[i]
        transform[rows] ^= transform[i]
        pivots.append(col)
    remaining = target.copy()
    mapping = np.zeros((len(target), len(basis)), dtype=np.uint8)
    for col, row, identity in zip(pivots, reduced, transform, strict=True):
        active = remaining[:, col] != 0
        remaining[active] ^= row
        mapping[active] ^= identity
    if remaining.any():
        raise ValueError("Overcomplete baseline contains rows outside the original span")
    return mapping


def gb126_weight_six(original, baseline, count):
    """Reconstruct 126-row working graphs with independent weight-six splitters."""
    rank = len(original)
    for label in (1, 3):
        for index in np.flatnonzero(np.any(baseline == label, axis=1))[::-1]:
            reduced = np.delete(baseline, index, axis=0)
            if gf2_rank(bits(reduced)) == rank:
                baseline = reduced
                break
        else:
            raise ValueError("GB126 baseline needs a removable redundant row for each CSS role")
    prior = bits(original)
    used = set()
    for batch in range(count):
        rng = np.random.default_rng(np.random.SeedSequence([260506547, batch]))
        splitters = []
        for label in (1, 3):
            peers = (baseline[np.any(baseline == label, axis=1)] == label)
            for _ in range(10_000):
                support = tuple(sorted(rng.choice(original.shape[1], size=6, replace=False)))
                if (label, support) in used or np.any(peers[:, support].sum(axis=1) > 1):
                    continue
                row = np.zeros(original.shape[1], dtype=np.uint8)
                row[list(support)] = label
                if not parity(row[None, :], prior).any():
                    continue
                splitters.append(row)
                used.add((label, support))
                break
            else:
                raise ValueError(f"No GB126 weight-six splitter for batch {batch}, label {label}")
        extended = np.vstack((original, splitters))
        graph = np.vstack((baseline, splitters))
        mapping = span_map(bits(extended), bits(graph))
        if gf2_rank(mapping) != rank+2 or gf2_rank(parity(np.asarray(splitters), prior)) != 2:
            raise ValueError("GB126 reconstructed graph must preserve both virtual constraints")
        yield graph, mapping


def prepare(source, point):
    code = point["code"]
    stem, m, m_oc, p0_oc, iterations_oc = CODES[code]
    file_hashes = {}

    def load(path, *, pauli=True):
        file_hashes[path] = sha256((source / path).read_bytes()).hexdigest()
        return read_alist(source / path, pauli=pauli)

    original = load(f"Codes/{stem}/{stem}_H_{m}.alist")
    logical = load(f"Codes/{stem}/{stem}_L.alist")
    orig_bits, logical_bits = bits(original), bits(logical)
    n = original.shape[1]
    if (gf2_rank(orig_bits) != m or len(logical) != 2*(n-m)
            or gf2_rank(np.vstack((orig_bits, logical_bits))) != 2*n-m
            or parity(logical, orig_bits).any() or parity(original, orig_bits).any()):
        raise ValueError(f"Invalid stabilizer or logical basis for {stem}")
    k, delta, oc = point["paths"], point["delta"], point["overcomplete"]
    iterations = iterations_oc if oc else 25
    p0 = p0_oc if oc else point["p"]
    profile = DEFAULT_QBP4_F64
    if "asced_damping" in point:
        if k <= 1 or not oc or any(point.get(key) for key in ("bp_family", "comparator", "hard_decision")):
            raise ValueError("aSCED damping requires the canonical overcomplete ensemble")
        profile = replace(profile, v2c_damping=point["asced_damping"])
    if family := point.get("bp_family"):
        from baselines import standalone_bp
        cap = point["iteration_limit"]
        if k != 1 or delta or oc or type(cap) is not int or not 1 <= cap <= 200:
            raise ValueError("Standalone BP comparison requires the original graph and a bounded sweep cap")
        graph = standalone_bp(original, p0, family, point["controls"])
        return orig_bits, logical_bits, [(graph, np.eye(m, dtype=np.uint8))], cap, file_hashes
    if method := point.get("comparator"):
        from baselines import BpOsd, Matching
        graph = BpOsd(original, p0) if method == "osd" else Matching(original, p0, method == "cmwpm")
        return orig_bits, logical_bits, [(graph, np.eye(m, dtype=np.uint8))], graph.cap, file_hashes
    prior = np.broadcast_to([1-p0, p0/3, p0/3, p0/3], (n, 4))
    matrices = []
    if k == 1:
        if oc:
            graph = load(f"Codes/{stem}/{stem}_H_{m_oc}.alist")
            matrices.append((graph, span_map(orig_bits, bits(graph))))
        else:
            matrices.append((original, np.eye(m, dtype=np.uint8)))
    elif point.get("construction") == "reconstructed_weight6":
        baseline = load(f"Codes/{stem}/{stem}_H_{m_oc}.alist")
        matrices.extend(gb126_weight_six(original, baseline, k // (1 << delta)))
        for index, (graph, mapping) in enumerate(matrices):
            file_hashes[f"generated:graph_and_map_{index}"] = sha256(graph.tobytes() + mapping.tobytes()).hexdigest()
    else:
        for i in range(k // (1 << delta)):
            folder = f"Extended_PCMs/{stem}_H_{m_oc}_delta{delta}"
            extended = load(f"{folder}/H0/H0_l{i}.alist")
            extended_bits = bits(extended)
            splitters = extended[m:]
            weight = 4
            split_bits = parity(splitters, orig_bits)
            if (not np.array_equal(extended[:m], original) or len(splitters) != delta
                    or gf2_rank(extended_bits) != m+delta or gf2_rank(split_bits) != delta
                    or not np.all(np.count_nonzero(splitters, axis=1) == weight)):
                raise ValueError(f"Invalid splitter basis for {stem} batch {i}")
            if oc:
                graph = load(f"{folder}/H/H_l{i}.alist")
                mapping = load(f"{folder}/M/M_l{i}.alist", pauli=False)
                if (mapping.shape != (m_oc, m+delta) or gf2_rank(mapping) != m+delta
                        or not np.array_equal((mapping @ extended_bits) & 1, bits(graph))):
                    raise ValueError(f"Invalid overcomplete map for {stem} batch {i}")
            else:
                graph, mapping = extended, np.eye(m+delta, dtype=np.uint8)
            matrices.append((graph, mapping))
    if (len(matrices) * (1 << delta)) != k:
        raise ValueError("Path count must use complete batches")
    policy = None
    if point.get("hard_decision") == "strict_pauli":
        from bp_registry.resolution import BpFloodingPolicy, ResolutionPolicy
        policy = BpFloodingPolicy(check_rule="sum_product", resolution=ResolutionPolicy("float64", None, "scalar_edges"),
                                  hard_decision="strict_pauli", zero_syndrome_shortcut=False,
                                  version="bp-flooding-policy-v2", check_stabilization="exact_unity",
                                  product_epsilon=1e-10)
    graphs = [(CompiledBp4Graph.from_working_checks(graph, prior, profile=profile, policy=policy), mapping)
              for graph, mapping in matrices]
    return orig_bits, logical_bits, graphs, iterations, file_hashes


def decode(errors, prepared, point, workers):
    original, logical, graphs, cap, _ = prepared
    n_shots, n = errors.shape
    syndrome = parity(errors, original)
    best = np.zeros_like(errors)
    best_weight = np.full(n_shots, n+1, dtype=np.int16)
    winner = np.full(n_shots, -1, dtype=np.int16)
    path_iters = np.empty((n_shots, point["paths"]), dtype=np.uint16)
    path_weight = np.empty_like(path_iters, dtype=np.uint8)
    path_valid = np.empty_like(path_iters, dtype=bool)
    osd_calls = np.zeros(n_shots, dtype=np.uint8)
    delta = point["delta"]
    for batch, (graph, mapping) in enumerate(graphs):
        for idx in range(1 << delta):
            path = batch * (1 << delta) + idx
            virtual = np.broadcast_to([(idx >> bit) & 1 for bit in range(delta)], (n_shots, delta))
            extended = np.concatenate((syndrome, virtual.astype(np.uint8)), axis=1)
            working = (extended @ mapping.T) & 1
            result = graph.run_batch(working, max_iterations=cap, workers=workers)
            if getattr(result, "osd_calls", None) is not None:
                osd_calls += result.osd_calls.astype(np.uint8)
            valid_original = np.all(parity(result.candidates, original) == syndrome, axis=1)
            if np.any(result.converged & ~valid_original):
                raise RuntimeError("Working convergence must imply original syndrome validity")
            weights = np.count_nonzero(result.candidates, axis=1)
            valid = result.converged & valid_original
            better = valid & (weights < best_weight)
            best[better], best_weight[better], winner[better] = result.candidates[better], weights[better], path
            path_iters[:, path], path_weight[:, path], path_valid[:, path] = result.iterations, weights, valid
    logical_failure = np.any(parity(best, logical) != parity(errors, logical), axis=1)
    outcomes = np.where(winner < 0, 1, np.where(logical_failure, 2, 0)).astype(np.uint8)
    return dict(truth=errors, syndrome=syndrome, selected=best, winner=winner, outcome=outcomes,
                path_iterations=path_iters, path_weight=path_weight, path_valid=path_valid, osd_calls=osd_calls)


def atomic_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    tmp.replace(path)


def run(source, output, point_id, point, workers, max_shots, target):
    prepared = prepare(source, point)
    manifest = {"schema": "asced-point-v1", "point_id": point_id, **point,
                "author_commit": AUTHOR_COMMIT, "input_sha256": prepared[-1],
                "driver_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
                "iterations": prepared[3], "cap": max_shots, "target": target,
                "kernel": prepared[2][0][0].effective_numerics,
                "sampling": "PCG64 SeedSequence([20261119,point_id,start]); retain first target failures or cap",
                "batch_size": BATCH, "path_validity": "extended_syndrome (implies original)", "ties": "first_minimum"}
    if "asced_damping" in point and "seed_point_id" in point:
        manifest["sampling"] = "PCG64 SeedSequence([20261119,seed_point_id,start]); retain first target failures or cap"
    output.mkdir(parents=True, exist_ok=True)
    identity = output / "manifest.json"
    if identity.exists() and json.loads(identity.read_text()) != manifest:
        raise ValueError(f"Existing point manifest changed: {output}")
    atomic_json(identity, manifest)
    totals = np.zeros(3, dtype=np.int64)
    calls = sweeps = edges = osd_calls = 0
    chunks = []
    edge_weights = np.repeat([2*(graph.edge_count if hasattr(graph, "edge_count") else len(graph.labels))
                              for graph, _ in prepared[2]], 1 << point["delta"])
    calls_per_path = getattr(prepared[2][0][0], "bp_calls", 1)
    for start in range(0, max_shots, BATCH):
        batch_path = output / f"{start:07d}.npz"
        expected = min(max_shots-start, BATCH)
        if not batch_path.exists():
            rng = np.random.default_rng(np.random.SeedSequence([20261119, point.get("seed_point_id", point_id), start]))
            draws = rng.random((expected, prepared[0].shape[1]//2))
            thresholds = (1-point["p"]) + np.arange(3)*point["p"]/3
            data = decode(np.searchsorted(thresholds, draws, side="right").astype(np.uint8), prepared, point, workers)
            tmp = batch_path.with_suffix(".tmp")
            with tmp.open("wb") as handle:
                np.savez_compressed(handle, **data)
            tmp.replace(batch_path)
        with np.load(batch_path, allow_pickle=False) as ledger:
            outcome = ledger["outcome"]
            if outcome.shape != (expected,):
                raise ValueError(f"Invalid checkpoint shape: {batch_path}")
            remaining = target - int(totals[1:].sum())
            failures = np.flatnonzero(outcome)
            kept = int(failures[remaining-1]+1) if len(failures) >= remaining else expected
            totals += np.bincount(outcome[:kept], minlength=3)
            iterations = ledger["path_iterations"][:kept]
            calls += iterations.size * calls_per_path
            sweeps += int(iterations.sum())
            edges += int(np.sum(iterations * edge_weights))
            osd_calls += int(ledger["osd_calls"][:kept].sum())
        chunks.append({"file": batch_path.name, "stored": expected, "retained": kept,
                       "sha256": sha256(batch_path.read_bytes()).hexdigest()})
        n = int(totals.sum())
        errors = int(totals[1:].sum())
        complete = errors == target or n == max_shots
        summary = {"point_id": point_id, **point, "status": "complete" if complete else "running",
                   "shots": n, "type_i": int(totals[1]), "type_ii": int(totals[2]), "logical_failures": errors,
                   "ler": errors/n, "calls": calls, "iterations": sweeps, "directed_edge_updates": edges,
                   "osd_calls": osd_calls,
                   "ledger_chunks": chunks}
        if complete or len(chunks) % 16 == 1:
            atomic_json(output / "summary.json", summary)
        if complete:
            return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--grid", type=Path, required=True)
    parser.add_argument("--point", type=int, required=True)
    parser.add_argument("--workers", type=int, default=int(os.environ.get("SLURM_CPUS_PER_TASK", "1")))
    parser.add_argument("--max-shots", type=int, default=MAX_SHOTS)
    parser.add_argument("--target", type=int, default=TARGET)
    args = parser.parse_args()
    point = json.loads(args.grid.read_text())[args.point]
    start = time.monotonic()
    summary = run(args.source, args.output / f"{args.point:03d}", args.point, point,
                  args.workers, args.max_shots, args.target)
    print(json.dumps({k: v for k, v in summary.items() if k != "ledger_chunks"}))
    print(f"Seconds: {time.monotonic() - start:.3f}")


if __name__ == "__main__":
    main()
