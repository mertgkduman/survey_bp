from itertools import product

import numpy as np
import pytest
import stim

from bp_registry.circuit.asced_quaternary import (
    CircuitBp4Asced, CircuitBp4Spec, GroupedCircuitDem, _bp4_graph,
    _free_coordinates, _group_values, _working_checks,
)
from bp_registry.circuit.dem import DemBinaryModel
from bp_registry.quaternary.compiled import _candidate_matches


def model(text):
    return DemBinaryModel.from_dem(stim.DetectorErrorModel(text))


def test_xor_priors_and_best_physical_lift_match_enumeration():
    prob = np.array([.2, .7, .05])
    llrs = np.log1p(-prob) - np.log(prob)
    masses, witnesses = _group_values(llrs)
    expected = np.zeros(4)
    best = np.zeros(4)
    for assignment in product((0, 1), repeat=3):
        a, b, c = assignment
        state = (a ^ c) + 2 * (b ^ c)
        weight = np.where(assignment, prob, 1 - prob).prod()
        expected[state] += weight
        best[state] = max(best[state], weight)
    np.testing.assert_allclose(np.exp(masses), expected)
    np.testing.assert_allclose(np.where(witnesses, prob, 1 - prob).prod(axis=1), best)


def test_grouping_preserves_the_full_detector_observable_distribution():
    dem = model("""
        error(0.11) D0 D1
        error(0.25) D0 D1 L0
        error(0.7) L0
        error(0.02) D1
        error(1) D2 L0
    """)
    groups = GroupedCircuitDem(dem)
    assert groups.triples == 1
    probabilities = 1 / (1 + np.exp(dem.prior_llrs))
    expected = {}
    observed = {}

    def signature(candidate):
        s = ((groups.original @ candidate) & 1) ^ dem.syndrome_bias
        obs = ((dem.observable_matrix @ candidate) & 1) ^ dem.observable_bias
        return tuple(np.r_[s, obs])

    for binary in product((0, 1), repeat=len(probabilities)):
        key = signature(np.array(binary, dtype=np.uint8))
        expected[key] = expected.get(key, 0.) + np.where(binary, probabilities, 1 - probabilities).prod()
    for states in product(range(4), repeat=len(groups.members)):
        key = signature(groups.lift(states))
        mass = np.exp(-groups.score(states))
        observed[key] = observed.get(key, 0.) + mass
    assert observed.keys() == expected.keys()
    np.testing.assert_allclose([observed[k] for k in expected], list(expected.values()))


def test_pins_partition_solutions_and_overcomplete_checks_are_equivalent():
    dem = model("""
        error(0.01) D0 D1
        error(0.02) D0 D1 L0
        error(0.03) D0 D1 D2
        error(0.04) D2 L0
        error(0.05) D1
    """)
    groups = GroupedCircuitDem(dem, regroup=False)
    checks = groups.checks
    row_map = ((0, -1), (0, 1))
    working = _working_checks(checks, row_map)
    pins = _free_coordinates(checks)
    assert len(pins) == 2
    graph = _bp4_graph(working, pins)
    for state in product((0, 1), repeat=len(groups.members)):
        state = np.array(state, dtype=np.uint8)
        physical = groups.lift(state)
        target = (groups.original @ physical) & 1
        rhs = np.r_[target, target[0], target[0] ^ target[1]]
        pinned_values = state[pins // 2]
        shifted = rhs ^ ((working[:, pins] @ pinned_values) & 1)
        cleared = state.copy()
        cleared[pins // 2] = 0
        assert _candidate_matches(graph[0], graph[3], graph[4], cleared, shifted)
    targets = np.unique(np.array([
        (groups.original @ np.array(e, dtype=np.uint8)) & 1
        for e in product((0, 1), repeat=len(groups.members))
    ]), axis=0)
    for target in targets:
        feasible = set()
        for e in product((0, 1), repeat=len(groups.members)):
            e = np.array(e, dtype=np.uint8)
            if np.array_equal((groups.original @ e) & 1, target):
                feasible.add(tuple(e[pins // 2]))
        assert feasible == set(product((0, 1), repeat=len(pins)))


@pytest.mark.parametrize("selection", ["grouped", "prior", "logical_mass"])
def test_affine_paths_preserve_original_detector_and_work_lineage(selection):
    dem = model("""
        error(0.01) D0 D1
        error(0.01) D1 D2 L0
        error(0.01) D0 D2 L0
        error(0.01) D0
        error(0.01) D1
        error(0.01) D2
        error(1) D3 L0
    """)
    spec = CircuitBp4Spec(initial_iterations=1, iterations=8, groups=1, delta=1,
                          extra_checks=3, redundancy="mixed", selection=selection)
    decoder = CircuitBp4Asced(dem, spec)
    results = [decoder.decode(np.array([*bits, 1], np.uint8))
               for bits in product((0, 1), repeat=3)]
    assert any(len(result.attempts) == 3 for result in results)
    assert any(result.syndrome_valid and result.selected > 0 for result in results)
    for bits, result in zip(product((0, 1), repeat=3), results, strict=True):
        expected = ((decoder.grouped.original @ result.candidate) & 1) ^ dem.syndrome_bias
        prediction = ((dem.observable_matrix @ result.candidate) & 1) ^ dem.observable_bias
        assert result.syndrome_valid == np.array_equal(expected, [*bits, 1])
        np.testing.assert_array_equal(result.prediction, prediction)
        assert result.iterations == sum(path.iterations for path in result.attempts)
        assert result.directed_updates == sum(path.directed_updates for path in result.attempts)
        assert result.attempts[result.selected].syndrome_valid == result.syndrome_valid


def test_sparse_multi_coordinate_splitters_cover_all_virtual_targets():
    dem = model("""
        error(0.011) D0
        error(0.012) D1
        error(0.013) D2
        error(0.014) D0 D1
        error(0.015) D0 D2
        error(0.016) D1 D2
        error(0.017) D0 D1 D2
    """)
    spec = CircuitBp4Spec(initial_iterations=1, groups=1, delta=2, splitter_weight=2,
                          extra_checks=0, redundancy="none", regroup=False)
    decoder = CircuitBp4Asced(dem, spec)
    splitters = decoder.free.reshape(2, 2)
    for target in product((0, 1), repeat=3):
        target = np.array(target, np.uint8)
        graph, _, extended, masks, offsets = decoder._affine_batch(splitters, target)
        assert masks is None and offsets is None
        for assignment, virtual_target in enumerate(extended):
            solutions = []
            for states in product((0, 1), repeat=7):
                states = np.array(states, dtype=np.uint8)
                if _candidate_matches(graph[0], graph[3], graph[4], states, virtual_target):
                    solutions.append(states)
            assert len(solutions) == 4
            for states in solutions:
                np.testing.assert_array_equal(decoder.grouped.original @ states & 1, target)
                parity = states[splitters // 2].sum(axis=1) & 1
                np.testing.assert_array_equal(parity, (assignment >> np.arange(2)) & 1)


def test_bounded_first_valid_prefix_and_detector_gated_fallback():
    from bp_registry.canonical.prior_tilt import PriorTiltSpec
    from bp_registry.circuit.asced_hybrid import CircuitAscedPriorTilt

    dem = model("error(0.02) D0 L0\nerror(1) D1")
    hybrid = CircuitAscedPriorTilt(
        dem,
        CircuitBp4Spec(groups=0, redundancy="none", extra_checks=0, selection="first", max_affine_paths=3),
        PriorTiltSpec(initial=1, round_len=1, rounds=1, phases=((.5, 1., 1., 1.),)),
    )
    accepted = hybrid.decode([0, 1], shot=0)
    assert accepted.syndrome_valid and accepted.fallback is None
    failed = hybrid.decode([0, 0], shot=1)
    assert not failed.syndrome_valid and failed.fallback is not None
    assert failed.directed_updates == failed.asced.directed_updates + failed.fallback.directed_edge_updates
