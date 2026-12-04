"""Construct independently checked affine banks for the BB144 mixed DEM."""

from collections import Counter

import numpy as np
from scipy.sparse import vstack

from bp_registry.circuit.asced_quaternary import _free_coordinates


def _joint_basis(matrix):
    """Build a GF(2) row basis with pivots opposite to the generator's."""
    matrix = matrix.tocsr()
    basis = {}
    for start, stop in zip(matrix.indptr[:-1], matrix.indptr[1:], strict=True):
        row = 0
        for index in matrix.indices[start:stop]:
            row ^= 1 << int(index)
        while row:
            pivot = row.bit_length() - 1
            if pivot not in basis:
                basis[pivot] = row
                break
            row ^= basis[pivot]
    return basis


def _independent(forms, basis):
    augmented = basis.copy()
    for form in forms:
        row = 0
        for coordinate in form:
            row ^= 1 << int(coordinate)
        while row:
            pivot = row.bit_length() - 1
            if pivot not in augmented:
                augmented[pivot] = row
                break
            row ^= augmented[pivot]
        if not row:
            return False
    return True


def _geometry(model):
    checks, observables = model.binary_image()
    joint = vstack((checks, observables), format="csr")
    free = _free_coordinates(joint)
    owners = np.repeat(np.arange(len(model.columns)), [group.rank for group in model.columns])
    grouped_neighbors = [set() for _ in model.columns]
    columns = checks.tocsc()
    for coordinate, owner in enumerate(owners):
        start, stop = columns.indptr[coordinate:coordinate + 2]
        grouped_neighbors[int(owner)].update(map(int, columns.indices[start:stop]))
    return checks, joint, free, owners, grouped_neighbors


def build_banks(model, legacy_forms, *, seed=26120471, k_max=64):
    """Return nested graph banks with complete assignments at each width.

    Free-coordinate supports in a graph are disjoint. The separated family
    greedily chooses from a randomized pool to reduce shared original detector
    neighbors inside each affine row. Assignment enumeration is left to the
    caller, which uses all ``2**depth`` assignments for every graph.
    """
    if type(k_max) is not int or k_max < 8 or k_max % 8:
        raise ValueError("k_max must be a positive multiple of eight")
    _, _, free, owners, neighborhoods = _geometry(model)
    candidates = {}
    for coordinate in free:
        candidates.setdefault(int(owners[coordinate]), []).append(int(coordinate))
    owner_ids = np.asarray(list(candidates), dtype=np.int64)
    families = (
        ("random-w2-d2", 2, 2, False),
        ("random-w6-d2", 6, 2, False),
        ("separated-w2-d2", 2, 2, True),
        ("separated-w4-d2", 4, 2, True),
        ("separated-w4-d1", 4, 1, True),
        ("separated-w4-d3", 4, 3, True),
    )
    if len(owner_ids) < max(weight * depth for _, weight, depth, _ in families):
        raise ValueError("too few free categorical groups for the requested banks")
    legacy = tuple(tuple(tuple(map(int, row)) for row in graph)
                   for graph in legacy_forms[:k_max // 4])
    if len(legacy) != k_max // 4 or any(len(graph) != 2 for graph in legacy):
        raise ValueError("the existing two-row bank cannot cover k_max")
    banks = {"legacy": legacy}
    for family_index, (name, weight, depth, separated) in enumerate(families):
        rng = np.random.default_rng(np.random.SeedSequence([seed, family_index]))
        graphs = []
        unique = set()
        while len(graphs) < k_max // (1 << depth):
            available = set(map(int, owner_ids))
            rows = []
            for _ in range(depth):
                row = []
                occupied = Counter()
                for _ in range(weight):
                    pool = np.asarray(sorted(available), dtype=np.int64)
                    choices = rng.choice(pool, size=min(len(pool), 96 if separated else 1), replace=False)
                    if separated and row:
                        owner = min(map(int, choices), key=lambda choice: sum(occupied[n] for n in neighborhoods[choice]))
                    else:
                        owner = int(choices[0])
                    available.remove(owner)
                    occupied.update(neighborhoods[owner])
                    row.append(int(rng.choice(candidates[owner])))
                rows.append(tuple(sorted(row)))
            graph = tuple(rows)
            if graph not in unique:
                unique.add(graph)
                graphs.append(graph)
        banks[name] = tuple(graphs)
    return banks


def bank_diagnostics(model, banks):
    """Check algebraic independence and summarize added Tanner geometry."""
    checks, joint, _, owners, neighborhoods = _geometry(model)
    basis = _joint_basis(joint)
    result = {}
    for name, graphs in banks.items():
        if not graphs:
            raise ValueError(f"empty affine bank: {name}")
        depths, weights, overlaps, extra_edges = [], [], [], []
        seen = set()
        for graph in graphs:
            graph = tuple(tuple(int(x) for x in row) for row in graph)
            if graph in seen:
                raise ValueError(f"repeated graph in {name}")
            seen.add(graph)
            coordinates = [x for row in graph for x in row]
            if (not graph or any(not row for row in graph)
                    or any(x < 0 or x >= checks.shape[1] for x in coordinates)
                    or len(coordinates) != len(set(coordinates))
                    or len({int(owners[x]) for x in coordinates}) != len(coordinates)):
                raise ValueError(f"invalid coordinates or repeated categorical owners in {name}")
            if not _independent(graph, basis):
                raise ValueError(f"affine rows dependent modulo joint rowspace in {name}")
            depths.append(len(graph))
            weights.extend(map(len, graph))
            extra_edges.append(sum(len({int(owners[x]) for x in row}) for row in graph))
            for row in graph:
                prior = Counter()
                overlap = 0
                for coordinate in row:
                    adjacent = neighborhoods[int(owners[coordinate])]
                    overlap += sum(prior[detector] for detector in adjacent)
                    prior.update(adjacent)
                overlaps.append(overlap)
        result[name] = {
            "graphs": len(graphs),
            "depths": sorted(set(depths)),
            "row_weights": sorted(set(weights)),
            "quotient_rank_verified": True,
            "assignments_per_graph": sorted({1 << depth for depth in depths}),
            "mean_added_group_edges": float(np.mean(extra_edges)),
            "mean_added_four_cycles_per_row": float(np.mean(overlaps)),
            "max_added_four_cycles_per_row": max(overlaps),
        }
    return result
