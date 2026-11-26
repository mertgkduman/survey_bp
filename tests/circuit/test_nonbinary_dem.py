"""Independent state enumeration for the circuit DEM and mixed BP interfaces."""
from itertools import product

import numpy as np
import pytest

from bp_registry.canonical.nonbinary import CompiledNonbinaryBP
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
