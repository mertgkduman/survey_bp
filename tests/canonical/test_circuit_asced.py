import itertools

import numpy as np
import pytest
import stim

from bp_registry.circuit.asced import AscedSpec, CircuitAsced, WorkingGraph, free_coordinates, original_matrix
from bp_registry.circuit.dem import DemBinaryModel
from bp_registry.css import gf2_rank


@pytest.fixture
def model():
    dem = stim.DetectorErrorModel(
        "error(0.05) D0 D1 L0\nerror(0.01) D1\nerror(0.03) D0 L0\n"
        "error(0.05) D0 D1\nerror(0.01) D2\nerror(0.03) D1 D2\nerror(0.05) D0 D2"
    )
    return DemBinaryModel.from_dem(dem)


@pytest.mark.parametrize("family", ["duplicate", "xor", "mixed"])
def test_redundant_constraints_preserve_every_syndrome(model, family):
    graph = WorkingGraph(model, AscedSpec(family=family, redundancy=1))
    assert len(graph.pairs)
    n = model.table.variable_count
    choices = np.array(list(itertools.product((0, 1), repeat=n)), dtype=np.uint8)
    original = (original_matrix(model) @ choices.T).T & 1
    direct = np.column_stack([choices[:, graph.columns[a:b]].sum(axis=1) & 1
                              for a, b in zip(graph.row_ptr[:-1], graph.row_ptr[1:], strict=True)])
    assert np.array_equal(graph.map(original), direct)


def test_affine_coordinates_are_independent(model):
    base = original_matrix(model).toarray()
    extra = np.eye(base.shape[1], dtype=np.uint8)[free_coordinates(model)]
    assert gf2_rank(np.vstack((base, extra))) == gf2_rank(base) + len(extra)


def test_affine_winner_and_work(model):
    decoder = CircuitAsced(model, AscedSpec(family="mixed", redundancy=1, groups=2, delta=1), capacity=3)
    observed = np.array(list(itertools.product((0, 1), repeat=3)), dtype=np.uint8)
    candidates, totals, winner, trace, splitters, costs = decoder.decode(observed)
    used = np.flatnonzero(winner >= 0)
    assert len(used)
    assert np.array_equal(winner[used], costs[used].argmin(axis=1))
    assert np.all(candidates[used, splitters[used, winner[used] // 2, 0]] == winner[used] % 2)
    parity = (original_matrix(model) @ candidates.T).T & 1
    assert np.array_equal(totals[:, 0] != 0, (parity == observed).all(axis=1))
    assert np.all(totals[:, 2] >= trace[:, :, 2].sum(axis=1))
