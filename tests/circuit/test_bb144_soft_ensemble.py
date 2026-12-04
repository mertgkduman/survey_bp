"""Soft affine auxiliaries preserve the physical detector-model semantics."""

import sys
from pathlib import Path

import numpy as np
import pytest

from bp_registry.canonical.nonbinary import CompiledNonbinaryBP, NonbinaryBpControls
from bp_registry.circuit.asced_nonbinary import _lift_rows
from bp_registry.circuit.nonbinary_dem import FaultGroup, NonbinaryDem

STANDALONE = (Path(__file__).resolve().parents[2] / "data/reproductions"
              / "tinelli-2611-26395/standalone")
sys.path.insert(0, str(STANDALONE))
from bb144_soft_ensemble import SoftEnsemble, ZeroEnsemble


class Reference:
    def __init__(self):
        self.model = NonbinaryDem(2, 1, (
            FaultGroup(((0, 2), (1,)), (.7, .1, .15, .05)),
            FaultGroup(((0,),), (.8, .2)),
            FaultGroup(((1,),), (.9, .1)),
            FaultGroup(((0, 1),), (.85, .15)),
        ))
        self.base = CompiledNonbinaryBP(self.model)

    def choice(self, states, syndrome):
        bits = self.base.expand(states)
        actual = (self.base.h @ bits) % 2
        expected = np.array([(syndrome >> bit) & 1 for bit in range(2)])
        valid = np.array_equal(actual, expected)
        logical = int(((self.base.observables @ bits) % 2)[0])
        cost = sum(-np.log(group.probabilities[state]) for group, state
                   in zip(self.model.columns, states, strict=True))
        return valid, logical, cost


def test_soft_auxiliary_coordinates_priors_and_original_scoring():
    ref = Reference()
    forms = (((0,), (3,)), ((1,), (4,)))
    controls = NonbinaryBpControls()
    decoder = SoftEnsemble(ref, forms, controls, 2.)
    depth, kernel = decoder.graph(0)
    lifted = _lift_rows(ref.model, ref.base.h, ref.base.observables, (), forms[0])
    assert kernel.model.columns[:-depth] == lifted.model.columns
    assert depth == 2
    assert kernel.model.detector_count == ref.model.detector_count + depth
    assert kernel.model.columns[-2].basis == ((2,),)
    assert kernel.model.columns[-1].basis == ((3,),)
    for group in kernel.model.columns[-2:]:
        assert np.log(group.probabilities[0] / group.probabilities[1]) == pytest.approx(2.)
    states, winners, trace, work = decoder.decode(np.array([1, 0], np.uint8), (1, 2), 8)
    assert states.shape == (2, len(ref.model.columns))
    for col, width in enumerate((1, 2)):
        valid, logical, cost = ref.choice(states[col], 1)
        assert (trace[winners[col]]["valid"], trace[winners[col]]["logical"]) == (valid, logical)
        assert trace[winners[col]]["cost"] == pytest.approx(cost)
        assert work[col].tolist() == [int(trace[name][:width].sum())
                                      for name in ("sweeps", "checks", "variables")]
    with pytest.raises(ValueError):
        SoftEnsemble(ref, forms, controls, -1.)
    with pytest.raises(ValueError):
        SoftEnsemble(ref, forms, controls, float("inf"))


def test_unbiased_auxiliary_does_not_change_physical_first_sweep():
    ref = Reference()
    controls = NonbinaryBpControls()
    detector = np.array([1, 0], np.uint8)
    soft = SoftEnsemble(ref, (((0,), (3,)),), controls, 0.)
    _, kernel = soft.graph(0)
    plain = CompiledNonbinaryBP(ref.model, controls=controls).decode(detector, max_iterations=1)
    result = kernel.decode(np.array([1, 0, 0, 0], np.uint8), max_iterations=1)
    np.testing.assert_array_equal(result.candidate[:len(ref.model.columns)], plain.candidate)
    assert result.check_messages == kernel.edge_count
    assert result.check_messages > plain.check_messages
    hard = ZeroEnsemble(ref, (((0,), (3,)),), controls)
    _, hard_kernel = hard.graph(0)
    assert len(hard_kernel.model.columns) == len(ref.model.columns)
    assert len(kernel.model.columns) == len(ref.model.columns) + 2
