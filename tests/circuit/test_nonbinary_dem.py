"""Independent state enumeration for the circuit DEM and mixed BP interfaces."""
from itertools import product

import numpy as np
import pytest

from bp_registry.canonical.nonbinary import CompiledNonbinaryBP, NonbinaryBpControls, _minsum_check
from bp_registry.circuit.asced_nonbinary import MixedDemAsced, affine_bank
from bp_registry.circuit.nonbinary_dem import FaultGroup, NonbinaryDem
from bp_registry.postprocessing.osd_v2 import Osd


def test_mixed_flooding_matches_exact_marginals_on_a_single_check():
    groups = []
    expected_labels = [1, 3, 5, 11]
    index = 1
    for rank, label in enumerate(expected_labels, 1):
        axes = []
        for axis in range(rank):
            axes.append((0, index) if label & (1 << axis) else (index,))
            index += 1
        weights = np.exp(-np.arange(1 << rank, dtype=float) * (0.6 + 0.3 * rank))
        groups.append(FaultGroup(tuple(axes), tuple(weights / weights.sum())))
    tree = NonbinaryDem(1, index - 1, tuple(groups))
    decoder = CompiledNonbinaryBP(tree)
    actual = decoder.decode([1], max_iterations=1, posterior_on_failure=True)
    sums = [np.zeros(1 << g.rank) for g in groups]
    for states in product(*(range(1 << g.rank) for g in groups)):
        syndrome = sum((state & label).bit_count() for state, label in zip(states, expected_labels, strict=True)) % 2
        if syndrome == 1:
            p = np.prod([g.probabilities[state] for g, state in zip(groups, states, strict=True)])
            for state, marginal in zip(states, sums, strict=True):
                marginal[state] += p
    assert list(actual.candidate) == [int(x.argmax()) for x in sums]
    assert actual.converged == bool((decoder.h @ decoder.expand(actual.candidate))[0] % 2)
    assert actual.check_messages == actual.variable_messages == 4
    shortcut = decoder.decode([0], max_iterations=100)
    assert not shortcut.candidate.any() and shortcut.iterations == 0 and shortcut.converged


def test_grouped_osd_scores_the_canonical_candidate_list():
    h = np.array([[1, 1, 1, 1]], np.uint8)
    priors = [[0.51, 0.08, 0.40, 0.01], [0.70, 0.13, 0.16, 0.01]]
    osd = Osd(h, method="OSD_CS", order=2, channel_probabilities=[.09, .41, .14, .17],
              group_probabilities=priors)
    result = osd.decode([1], [-.5, -.4, -.3, -.2], materialize_candidates=True)
    candidates = result.candidates()
    score = -np.log(np.array(priors)[0, candidates[:, 0] + 2 * candidates[:, 1]])
    score -= np.log(np.array(priors)[1, candidates[:, 2] + 2 * candidates[:, 3]])
    np.testing.assert_allclose(result.candidate_weights, score)
    np.testing.assert_array_equal(result.candidate, candidates[np.argmin(score)])
    assert result.ledger["semantic"]["score"] == "grouped_prior"


def test_reject_dependent_axes():
    with pytest.raises(ValueError, match="dependent"):
        FaultGroup(((0,), (0,)), (0.25,) * 4)


def test_multiple_caps_match_independent_decoding():
    groups = (
        FaultGroup(((0, 1), (1, 2)), (.7, .1, .15, .05)),
        FaultGroup(((0,),), (.91, .09)),
        FaultGroup(((1, 2),), (.82, .18)),
        FaultGroup(((0, 2),), (.88, .12)),
        FaultGroup(((2,),), (.9, .1)),
    )
    model = NonbinaryDem(3, 0, groups)
    caps = (1, 2, 5, 12)
    controls = (NonbinaryBpControls(), NonbinaryBpControls('sum-product', .3),
                NonbinaryBpControls('min-sum', .2, .8, .1))
    for control in controls:
        decoder = CompiledNonbinaryBP(model, controls=control)
        for syndrome in product((0, 1), repeat=3):
            actual = decoder.decode_at_caps(syndrome, caps)
            for cap, result in zip(caps, actual, strict=True):
                expected = decoder.decode(syndrome, max_iterations=cap)
                np.testing.assert_array_equal(result.candidate, expected.candidate)
                assert (result.iterations, result.converged, result.check_messages, result.variable_messages) == (
                    expected.iterations, expected.converged, expected.check_messages, expected.variable_messages)
        for bad in ((), (0,), (2, 1), (1, 1), (1.,)):
            with pytest.raises(ValueError):
                decoder.decode_at_caps([0, 0, 0], bad)


def test_offset_check_excludes_the_destination_and_preserves_unary_checks():
    old = np.array([-2., 2., 4., -1.])
    result = np.empty_like(old)
    _minsum_check(old, np.array([0, 3, 4]), np.array([1, 1]), 25., .8, .1, result)
    np.testing.assert_allclose(result, [-1.5, 1.5, 1.5, -25.])


def test_affine_hypotheses_preserve_every_joint_class_and_budget():
    mixed = FaultGroup(((0,), (2,)), (.7, .1, .15, .05))
    binary = tuple(FaultGroup((support,), (.84 + i*.01, .16 - i*.01))
                   for i, support in enumerate(((0,), (0,), (0, 1), (1,), (1,), (0,), (1,), (0, 2))))
    model = NonbinaryDem(2, 1, (mixed, *binary))
    h, l = model.binary_image()
    _, _, graph = affine_bank(model, extra_checks=0)
    h_aug, l_aug = graph.model.binary_image()
    assert (h != h_aug[:2]).nnz == (l != l_aug).nnz == 0
    issued = {}
    for bits in product((0, 1), repeat=h.shape[1]):
        bits = np.asarray(bits, np.uint8)
        key = tuple((h @ bits) & 1) + tuple((l @ bits) & 1)
        issued.setdefault(key, set()).add(tuple((h_aug[-2:] @ bits) & 1))
    assert all(len(v) == 4 for v in issued.values())
    decoder = MixedDemAsced(graph, NonbinaryBpControls("min-sum", .15, .8, .1), budget=17)
    for syndrome in product((0, 1), repeat=2):
        states, paths, winner = decoder.decode(syndrome)
        assert sum(path.iterations for path in paths) <= 17
        if winner >= 0:
            np.testing.assert_array_equal((h @ decoder.bp.expand(states)) & 1, syndrome)
    assert decoder.decode([0, 0])[1][0].iterations == 0
