"""Nested affine row banks for mixed-alphabet soft aSCED experiments."""

from collections import Counter

import numpy as np

from bb144_opt_geometry import _geometry, _independent, _joint_basis


def build_bank(model, legacy_forms, *, seed, count=256, depth=64):
    """Build one deterministic bank whose rows are nested across depths.

    The existing two-row BB144 graphs are used as prefixes. Additional rows
    have four free coordinates from distinct fault groups and greedily avoid
    pairs of groups that share an original detector. Each graph uses a group
    at most once, making its disjoint free-coordinate rows independent modulo
    the original detector and observable equations.
    """
    if type(count) is not int or count < 1 or type(depth) is not int or depth < 2:
        raise ValueError("count must be positive and depth must be at least two")
    _, _, free, owners, neighborhoods = _geometry(model)
    coordinates = {}
    for coordinate in free:
        coordinates.setdefault(int(owners[coordinate]), []).append(int(coordinate))
    owner_ids = np.asarray(sorted(coordinates), dtype=np.int64)
    if len(owner_ids) < 4 * depth:
        raise ValueError("too few independent categorical groups for requested depth")
    legacy = tuple(tuple(tuple(map(int, row)) for row in graph) for graph in legacy_forms)
    if len(legacy) > count:
        legacy = legacy[:count]
    free_set = set(map(int, free))
    for graph in legacy:
        flat = [position for row in graph for position in row]
        if (len(graph) != 2 or any(len(row) != 4 for row in graph)
                or any(position not in free_set for position in flat)
                or len({int(owners[position]) for position in flat}) != len(flat)):
            raise ValueError("legacy graph does not have disjoint free-coordinate rows")

    rng = np.random.default_rng(seed)
    graphs = []
    seen = set()
    for index in range(count):
        rows = list(legacy[index]) if index < len(legacy) else []
        used = {int(owners[position]) for row in rows for position in row}
        order = rng.permutation(owner_ids)
        position = 0
        while len(rows) < depth:
            row = []
            occupied = set()
            while len(row) < 4:
                if position == len(order):
                    raise ValueError("insufficient disjoint detector neighborhoods for this bank")
                owner = int(order[position])
                position += 1
                if owner in used or not occupied.isdisjoint(neighborhoods[owner]):
                    continue
                used.add(owner)
                occupied.update(neighborhoods[owner])
                options = coordinates[owner]
                row.append(options[int(rng.integers(len(options)))])
            rows.append(tuple(sorted(row)))
        graph = tuple(rows)
        if graph in seen:
            raise ValueError("duplicate affine graph in constructed bank")
        seen.add(graph)
        graphs.append(graph)
    return tuple(graphs)


def validate_bank(model, graphs, legacy_forms=()):
    """Independently verify quotient rank, geometry, and legacy prefixes."""
    checks, joint, _, owners, neighborhoods = _geometry(model)
    basis = _joint_basis(joint)
    seen = set()
    overlaps = []
    depths = set()
    for index, graph in enumerate(graphs):
        graph = tuple(tuple(map(int, row)) for row in graph)
        if graph in seen or not graph or any(len(row) != 4 for row in graph):
            raise ValueError("duplicate graph or invalid affine row")
        seen.add(graph)
        flat = [position for row in graph for position in row]
        if (any(position < 0 or position >= checks.shape[1] for position in flat)
                or len(flat) != len(set(flat))
                or len({int(owners[position]) for position in flat}) != len(flat)):
            raise ValueError("invalid coordinates or repeated categorical groups")
        if not _independent(graph, basis):
            raise ValueError("affine rows dependent modulo joint detector/logical equations")
        if index < len(legacy_forms):
            expected = tuple(tuple(map(int, row)) for row in legacy_forms[index])
            if graph[:len(expected)] != expected:
                raise ValueError("legacy graph prefix changed")
        depths.add(len(graph))
        for row in graph:
            visited = Counter()
            overlap = 0
            for coordinate in row:
                adjacent = neighborhoods[int(owners[coordinate])]
                overlap += sum(visited[detector] for detector in adjacent)
                visited.update(adjacent)
            overlaps.append(overlap)
    if not seen:
        raise ValueError("empty graph bank")
    return {
        "graphs": len(seen),
        "depths": sorted(depths),
        "row_weights": [4],
        "quotient_rank_verified": True,
        "legacy_prefixes": min(len(legacy_forms), len(seen)),
        "mean_added_four_cycles_per_row": float(np.mean(overlaps)),
        "max_added_four_cycles_per_row": max(overlaps),
        "rows_with_added_four_cycles": sum(value > 0 for value in overlaps),
    }
