from itertools import product

import numpy as np
import stim

from bp_registry.circuit.asced_soft import SoftAffineSpec, SoftCircuitAsced, _fixing_score
from bp_registry.circuit.dem import DemBinaryModel


def test_soft_and_zero_condition_same_rows_and_respect_original_dem():
    model = DemBinaryModel.from_dem(stim.DetectorErrorModel(
        "error(0.0625) D0 L0\nerror(0.0625) D0 L0\nerror(0.0625) D1\nerror(0.0625) D1"
    ))
    decoder = SoftCircuitAsced(model, family="original")
    detector = np.array([[1, 1], [0, 0]], np.uint8)
    zero = decoder.decode(detector, SoftAffineSpec((1, 1), 1, "zero"))
    hard = decoder.decode(detector, SoftAffineSpec((1, 1), 1, "enumerate"))
    assert np.array_equal(zero.supports, hard.supports)
    assert np.array_equal(zero.path_work[:, 0], hard.path_work[:, 0])
    assert np.array_equal(zero.stalled, [0])
    assert np.array_equal(zero.work[:, 0], [1, 1])
    assert np.array_equal(hard.assignments[0], [[0, 0], [1, 0], [0, 1], [1, 1]])
    for rule in ("posterior", "history", "history-least", "tilted"):
        spec = SoftAffineSpec((1, 1), 1, rule, first_sweep=2, interval=1)
        soft = decoder.decode(detector, spec)
        assert np.array_equal(soft.supports, zero.supports)
        assert soft.path_work.shape == (1, 1, 3)
        assert sorted(soft.fix_times[0, 0]) == [2, 3]
        assert soft.work[0, 0] == 1
        assert np.array_equal(soft.candidate[0, soft.supports[0, 0]], soft.assignments[0, 0])
        assert np.array_equal((decoder.original @ soft.candidate.T).T & 1, detector)


def test_free_supports_keep_every_joint_detector_and_logical_fiber():
    model = DemBinaryModel.from_dem(stim.DetectorErrorModel(
        "error(0.1) D0 L0\nerror(0.1) D0\nerror(0.1) D0 L0\nerror(0.1) D0"
    ))
    decoder = SoftCircuitAsced(model, family="original")
    support = decoder.free
    assert len(support) == 2
    vectors = np.array(list(product((0, 1), repeat=4)), np.uint8)
    syndrome = (decoder.original @ vectors.T).T & 1
    logical = (vectors @ model.observable_matrix.T) & 1
    for flags in product((0, 1), repeat=2):
        fiber = vectors[(syndrome[:, 0] == flags[0]) & (logical[:, 0] == flags[1])]
        assert {tuple(v) for v in fiber[:, support]} == set(product((0, 1), repeat=2))


def test_signed_history_can_reverse_an_oscillating_instantaneous_decision():
    args = (-6., 4., -6., 10., 2, 42, 0, 0, 0)
    assert _fixing_score(1, *args) == -6
    assert _fixing_score(2, *args) == 2
    assert _fixing_score(4, *args) in (5., -3.)
