"""Audit every affine path against the original detector and observable maps."""

import argparse
from pathlib import Path

import numpy as np
from scipy.sparse import vstack

from factorial import (BLOCKS, CAP, DEPTHS, FAMILIES, PATHS, SHOTS, bank_file, check_receipt, graph_at,
                       ledger, prepare, segment_tasks, stimulus, task_identity, unique_detectors, variants)
from audit import independent_forms, parity_basis, read_json
from campaign import matrix_states, seal, setup
from run import atomic, digest

COUNTERS = ("logical", "detector", "block", "type_ii", "sweeps", "messages", "selected", "valid_paths")


def bank_audit(root):
    receipts = {}
    first_banks = {}
    for case, sha in prepare(root):
        bank = read_json(bank_file(root, case))
        _, _, model, identity = setup(root, case)
        h, logical = model.binary_image()
        joint = parity_basis(vstack((h, logical), format="csr"))
        if bank["identity"] != identity or len(joint) != bank["joint_rank"]:
            raise ValueError("bank problem binding failed")
        owners = np.repeat(np.arange(len(model.columns)), [c.rank for c in model.columns])
        for weight, forms in bank["graphs"].items():
            n = bank["max_paths"][weight] // 4
            for delta in DEPTHS:
                selected = [tuple(map(tuple, graph[:delta])) for graph in forms[:n * 4 // (1 << delta)]]
                if len(set(frozenset(g) for g in selected)) != len(selected):
                    raise ValueError("duplicate graph in depth bank")
                for rows in selected:
                    flat = [j for row in rows for j in row]
                    if (len(rows) != delta or any(len(row) != int(weight) for row in rows)
                            or len(set(owners[flat])) != len(flat) or not independent_forms(rows, joint)):
                        raise ValueError("affine rows fail rank or fault-group checks")
                key = identity["code"], weight, delta
                if key in first_banks:
                    previous = first_banks[key]
                    common = min(len(previous), len(selected))
                    if previous[:common] != selected[:common]:
                        raise ValueError("shared graph prefix changes with noise rate")
                first_banks[key] = selected
        receipts[str(case)] = sha
    atomic(root / "factorial-banks.json", {"status": "passed", "sha256": receipts,
                                          "rank_basis": "joint detector and observable rows"})
    print("audited", len(receipts), "graph banks", flush=True)


def independent_edges(h, owners, redundant):
    # A mixed-alphabet variable has one message edge to a check even when
    # the check depends on more than one of that variable's basis bits.
    checks = [set(h.indices[h.indptr[i]:h.indptr[i + 1]]) for i in range(h.shape[0])]
    rows = checks + [checks[a] ^ checks[b] for a, b in redundant]
    return sum(len({owners[j] for j in row}) for row in rows)


def row_key(weight, delta, width):
    return f"w{weight}_d{delta}_k{width}"


def audit_path(root, case, family, block, weight, delta, first, stop, bank, model, h, logical, priors,
               base_edges, syndrome, truth, unique, inverse, accumulators, snapshots, receipts):
    path = ledger(root, case, family, block, weight, delta, first)
    record = check_receipt(path, task_identity(bank, bank_file(root, case), case, family, block, weight,
                                              delta, first, stop))
    receipts[path.name] = record["ledger_sha256"]
    with np.load(path, allow_pickle=False) as file:
        for name, expected in (("syndrome", syndrome), ("truth", truth), ("unique", unique), ("inverse", inverse)):
            if not np.array_equal(file[name], expected):
                raise ValueError(f"sample mismatch in {path}")
        states, work = file["candidates"], file["work"]
    if (states.shape != (len(unique), stop - first, len(model.columns)) or
            work.shape != (len(unique), stop - first, 4)):
        raise ValueError(f"path ledger shape mismatch in {path}")
    best, selected, obs, det, sweep, msg, admitted = accumulators
    nonzero = unique.any(axis=1)
    for offset in range(stop - first):
        idx = first + offset
        graph_index, assignment = divmod(idx, 1 << delta)
        forms = graph_at(bank, weight, delta, graph_index)
        live = nonzero if idx else np.ones(len(unique), dtype=bool)
        recorded = states[:, offset]
        metering = work[:, offset]
        if np.any(recorded[~live] != 255) or np.any(metering[~live]):
            raise ValueError(f"nonzero work on bypassed path in {path}")
        safe = recorded.copy()
        safe[~live] = 0
        bits = matrix_states(model, safe)
        detector_valid = np.all((np.asarray(h @ bits.T).T & 1) == unique, axis=1)
        augmented_valid = detector_valid.copy()
        for i, form in enumerate(forms):
            augmented_valid &= (bits[:, form].sum(axis=1) & 1) == ((assignment >> i) & 1)
        iterations, c2v, v2c, converged = metering.T
        edges = base_edges + sum(map(len, forms))
        if (np.any(iterations < 0) or np.any(iterations > CAP) or np.any(nonzero & live & (iterations == 0))
                or np.any(iterations[~nonzero]) or
                not np.array_equal(c2v, edges * iterations) or
                not np.array_equal(v2c, edges * ((iterations > 0) + np.minimum(iterations, CAP - 1))) or
                not np.array_equal(converged, live & augmented_valid)):
            raise ValueError(f"augmented parity or work mismatch in {path}, path {idx}")
        prediction = np.asarray(logical @ bits.T).T & 1
        cost = np.add.accumulate(priors[np.arange(len(model.columns)), safe], axis=1)[:, -1]
        if idx == 0:
            obs[:] = prediction
            det[:] = ~detector_valid
        valid = live & detector_valid
        take = valid & ((selected == -1) | (cost < best))
        best[take] = cost[take]
        selected[take] = idx
        obs[take] = prediction[take]
        det[take] = False
        sweep += iterations
        msg += c2v + v2c
        admitted += valid
        width = idx + 1
        if width == 1 and delta == 0 or delta and width in PATHS and width % (1 << delta) == 0:
            wrong = np.any(obs[inverse] != truth, axis=1)
            invalid = det[inverse]
            snapshots[row_key(weight, delta, width)] = np.column_stack((
                wrong, invalid, wrong | invalid, wrong & ~invalid, sweep[inverse],
                msg[inverse], selected[inverse], admitted[inverse]))


def audit_tile(root, case, family, block):
    bank_path = bank_file(root, case)
    gate = read_json(root / "factorial-banks.json")
    if gate["status"] != "passed" or gate["sha256"][str(case)] != digest(bank_path):
        raise ValueError("bank audit does not bind this job")
    bank = read_json(bank_path)
    _, circuit, model, identity = setup(root, case)
    if bank["identity"] != identity:
        raise ValueError("audit model has a different identity")
    h, logical = model.binary_image()
    owners = np.repeat(np.arange(len(model.columns)), [g.rank for g in model.columns])
    base_edges = independent_edges(h, owners, bank["families"][family])
    priors = np.full((len(model.columns), 16), np.inf)
    with np.errstate(divide="ignore"):
        for i, g in enumerate(model.columns):
            priors[i, :len(g.probabilities)] = -np.log(g.probabilities)
    syndrome, truth = stimulus(circuit, case, block)
    unique, inverse = unique_detectors(syndrome)
    n = len(unique)
    snapshots, receipts = {}, {}
    current = None
    for _, _, _, weight, delta, first, stop in segment_tasks(bank, block, family):
        if current != (weight, delta):
            current = weight, delta
            accumulators = (np.full(n, np.inf), np.full(n, -1), np.zeros((n, truth.shape[1]), dtype=bool),
                            np.zeros(n, dtype=bool), np.zeros(n, dtype=np.int64),
                            np.zeros(n, dtype=np.int64), np.zeros(n, dtype=np.int64))
        audit_path(root, case, family, block, weight, delta, first, stop, bank, model, h, logical, priors, base_edges,
                   syndrome, truth, unique, inverse, accumulators, snapshots, receipts)
    expected = {row_key(w, d, k) for w, d, cap in variants(bank)
                for k in ((1,) if not d else PATHS) if k <= cap and k % (1 << d) == 0}
    if snapshots.keys() != expected:
        raise ValueError("audited outcome grid is incomplete")
    path = root / "audit" / f"{case:02d}-{family}-{block:02d}.npz"
    path.parent.mkdir(exist_ok=True)
    seal(path, snapshots)
    atomic(path.with_suffix(".json"), {"case": case, "family": family, "block": block, "shots": SHOTS,
            "bank_sha256": digest(bank_path), "auditor_sha256": digest(Path(__file__)),
            "ledger_sha256": digest(path), "events": receipts})
    print("audited", case, family, block, len(receipts), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("banks")
    tile = sub.add_parser("tile")
    tile.add_argument("case", type=int)
    tile.add_argument("family", choices=FAMILIES)
    tile.add_argument("block", type=int, choices=range(BLOCKS))
    a = parser.parse_args()
    if a.command == "banks":
        bank_audit(a.root)
    else:
        audit_tile(a.root, a.case, a.family, a.block)
