"""Independently score sealed long-budget DEM observations and work."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from multiprocessing import get_context
from pathlib import Path

import numpy as np

from deep import BUDGET, NAMES, PATHS, block_path, load, open_point, sample, score
from campaign import atomic, cases, digest, matrix_states
from run import interval

COUNTERS = ("logical_errors", "detector_nonconvergence", "logical_when_nonconverged",
            "logical_when_converged", "controller_nonconvergence", "block_failures",
            "iterations", "check_messages", "variable_messages", "bp_ns", "osd_ns",
            "osd_calls", "osd_candidates", "osd_group_scores")


def path_specs(dem, maps, graphs):
    h, logical = maps
    specs = []
    for arm, count in enumerate(PATHS):
        graph = graphs[arm - 2] if arm >= 2 else None
        if graph:
            checks, observables = graph.model.binary_image()
            if (checks[:h.shape[0]] != h).nnz or (observables != logical).nnz:
                raise ValueError("augmented projections disagree with the original DEM")
            if any(a.probabilities != b.probabilities
                   for a, b in zip(graph.model.columns, dem.columns, strict=True)):
                raise ValueError("augmented priors differ")
            edges = graph.model.graph_statistics()["edges"]
        else:
            checks = h
            edges = dem.graph_statistics()["edges"]
        specs.append((graph, checks, edges, count))
    prior = np.full((len(dem.columns), 16), np.inf)
    with np.errstate(divide="ignore"):
        for i, group in enumerate(dem.columns):
            prior[i, :len(group.probabilities)] = -np.log(group.probabilities)
    return specs, prior


def audit_paths(dem, evidence, specs, prior):
    nonzero = evidence["syndromes"].any(axis=1)
    for arm, (graph, checks, edges, count) in enumerate(specs):
        limit = BUDGET // count
        work = evidence["path_work"][arm]
        sweeps = work[:, :, 0]
        chosen = evidence["selected"][arm]
        admitted = work[:, :count, 3].astype(bool)
        if (np.any(work < 0) or np.any(work[:, count:]) or np.any(work[~nonzero, 1:])
                or np.any(sweeps[~nonzero]) or np.any(sweeps > limit)
                or np.any(sweeps.sum(axis=1) > BUDGET)
                or not np.array_equal(work[:, :, 1], edges * sweeps)
                or not np.array_equal(work[:, :, 2], edges * ((sweeps > 0) + np.minimum(sweeps, limit - 1)))
                or not np.array_equal(work[:, :count, 3], admitted)
                or np.any(chosen < -1) or np.any(chosen >= count)):
            raise ValueError("path work outside the declared budget")
        scores = np.full(admitted.shape, np.inf)
        for path in range(count):
            live = nonzero if path else np.ones(len(nonzero), bool)
            states = evidence["candidates"][arm, live, path]
            bits = matrix_states(dem, states)
            syndromes = evidence["syndromes"][live]
            targets = np.asarray([graph.target(row, path) for row in syndromes]) if graph and len(states) else syndromes
            valid = np.all(((checks @ bits.T).T & 1) == targets, axis=1) if len(states) else np.empty(0, bool)
            if not np.array_equal(valid, admitted[live, path]):
                raise ValueError("reported path convergence differs from parity")
            if graph and valid.any():
                # Accumulate in the same order as the decoder, including ties.
                values = np.add.accumulate(prior[np.arange(len(dem.columns)), states], axis=1)[:, -1]
                scores[live, path] = np.where(valid, values, np.inf)
        has_solution = admitted.any(axis=1)
        if (not np.array_equal(chosen >= 0, has_solution)
                or not np.all(admitted[np.flatnonzero(has_solution), chosen[has_solution]])):
            raise ValueError("invalid selected path")
        if graph and np.any(scores[np.flatnonzero(has_solution), chosen[has_solution]] >
                            scores[has_solution].min(axis=1) + 1e-12):
            raise ValueError("selected path differs from the minimum joint cost")
        meters = evidence["meters"][arm]
        fallback = chosen < 0
        if np.any(meters < 0) or np.any(meters[~fallback, 1:]) or np.any(meters[fallback, 1] <= 0):
            raise ValueError("OSD must run exactly on controller nonconvergence")


def init_block_audit(state):
    global _BLOCK_AUDIT
    _BLOCK_AUDIT = state


def check_block(index):
    point, case, circuit, dem, maps, specs, prior, manifest_sha, full_size, last, final_size = _BLOCK_AUDIT
    path = block_path(point, index)
    receipt = load(path.with_suffix(".json"))
    if (receipt["block"] != index or receipt["manifest_sha256"] != manifest_sha
            or receipt["ledger_sha256"] != digest(path)):
        raise ValueError("unverified block")
    with np.load(path, allow_pickle=False) as sealed:
        event = {key: sealed[key] for key in sealed.files}
    syndrome, logical = sample(circuit, case, index, full_size)
    if not np.array_equal(syndrome, event["syndromes"]) or not np.array_equal(logical, event["truth"]):
        raise ValueError("Stim observations do not reproduce")
    audit_paths(dem, event, specs, prior)
    wrong, invalid, controller = score(dem, event, maps)
    if not np.array_equal(wrong, event["logical_wrong"]) or wrong.sum(axis=0).tolist() != receipt["logical_wrong"]:
        raise ValueError("logical observations changed")
    cut = final_size if index == last else full_size
    rows = np.zeros((len(NAMES), len(COUNTERS)), np.int64)
    for j in range(len(NAMES)):
        arm, with_osd = divmod(j, 2)
        logical_err, nonconv = wrong[:cut, j], invalid[:cut, j]
        sweeps, check, variable, _ = event["path_work"][arm, :cut].sum(axis=(0, 1))
        bp_ns, osd_ns, osd_candidates, osd_group_scores = event["meters"][arm, :cut].sum(axis=0)
        rows[j] = (
            logical_err.sum(), nonconv.sum(), (logical_err & nonconv).sum(), (logical_err & ~nonconv).sum(),
            controller[:cut, arm].sum(), (logical_err | nonconv).sum(), sweeps, check, variable, bp_ns,
            osd_ns if with_osd else 0, controller[:cut, arm].sum() if with_osd else 0,
            osd_candidates if with_osd else 0, osd_group_scores if with_osd else 0,
        )
    return rows, cut, receipt["cpu"], wrong[cut - 1]


def collect_blocks(results, done, blocks, target):
    counts = np.zeros((len(NAMES), len(COUNTERS)), np.int64)
    total = 0
    hardware = set()
    for index, (rows, cut, cpu, last_wrong) in enumerate(results):
        counts += rows
        total += cut
        hardware.add(cpu)
        eligible = bool(np.all(counts[:, 0] >= target))
        terminal = done is not None and index == blocks - 1
        if eligible != terminal or (terminal and np.all(counts[:, 0] - last_wrong >= target)):
            raise ValueError("terminal receipt does not select the first eligible prefix")
    if done and counts[:, 0].tolist() != done["logical_wrong"]:
        raise ValueError("terminal logical totals differ")
    return counts, total, hardware


def audit(root, case, partial=False, smoke=False, workers=1):
    point, circuit, dem, _, graphs, manifest = open_point(root, case, smoke)
    identity = point / "manifest.json"
    if load(identity) != manifest:
        raise ValueError("point manifest disagrees with source")
    identity_hash = digest(identity)
    done_file = point / "complete.json"
    done = load(done_file) if done_file.exists() else None
    if done is None and not partial:
        raise ValueError("logical target is incomplete")
    if done is not None and done["manifest_sha256"] != identity_hash:
        raise ValueError("terminal identity differs")
    progress = point / "progress.json"
    full_size = manifest["shots_per_block"]
    blocks = done["blocks"] if done else (load(progress)["next"] if progress.exists() else 0)
    if done and (blocks < 1 or not 1 <= done["final_block_shots"] <= full_size):
        raise ValueError("invalid terminal denominator")
    maps = dem.binary_image()
    specs, prior = path_specs(dem, maps, graphs)
    state = (point, case, circuit, dem, maps, specs, prior, identity_hash, full_size,
             blocks - 1 if done else -1, done["final_block_shots"] if done else full_size)
    if workers < 2 or blocks < 32:
        init_block_audit(state)
        counts, total, hardware = collect_blocks(map(check_block, range(blocks)), done, blocks, manifest["target"])
    else:
        with ProcessPoolExecutor(workers, mp_context=get_context("fork"),
                                 initializer=init_block_audit, initargs=(state,)) as pool:
            counts, total, hardware = collect_blocks(pool.map(check_block, range(blocks), chunksize=16),
                                                     done, blocks, manifest["target"])
    if not total:
        return []
    rows = []
    for name, values in zip(NAMES, counts, strict=True):
        numbers = dict(zip(COUNTERS, map(int, values), strict=True))
        failures, sweeps = numbers["logical_errors"], numbers["iterations"]
        bp_ns, osd_ns = numbers["bp_ns"], numbers["osd_ns"]
        lo, hi = interval(failures, total)
        rows.append(dict(case=case, code=manifest["code"], p=manifest["p"], arm=name, shots=total,
                         status="complete" if done else "partial", backend="cpu",
                         hardware=" | ".join(sorted(hardware)), **numbers,
                         logical_error_rate=failures / total, ci95_low=lo, ci95_high=hi,
                         basic_operations=numbers["check_messages"] + numbers["variable_messages"],
                         cpu_mean_us=(bp_ns + osd_ns) / total / 1000,
                         cpu_mean_us_per_bp_iteration=bp_ns / sweeps / 1000 if sweeps else None,
                         cpu_bp_mean_us=bp_ns / total / 1000, cpu_osd_mean_us=osd_ns / total / 1000,
                         cpu_total_s=(bp_ns + osd_ns) / 1e9,
                         gpu_mean_us=None, gpu_mean_us_per_bp_iteration=None, gpu_total_s=None))
    return rows


def publish(root, case, partial, smoke, workers, output):
    rows = audit(root, case, partial, smoke, workers)
    if rows:
        directory = output or root / "audits"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{case:02d}.csv"
        tmp = path.with_suffix(".tmp")
        with tmp.open("w", newline="") as file:
            writer = csv.DictWriter(file, list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        tmp.replace(path)
        atomic(path.with_suffix(".json"),
               {"table_sha256": digest(path), "rows": len(rows), "shots": rows[0]["shots"],
                "status": rows[0]["status"]})
        print(case, rows[0]["shots"], [row["logical_errors"] for row in rows], rows[0]["status"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("case", type=int, choices=range(len(cases())))
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    publish(args.root, args.case, args.partial, args.smoke, args.workers, args.output)
