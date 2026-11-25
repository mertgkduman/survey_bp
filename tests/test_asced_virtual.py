import numpy as np
import pytest

from bp_registry.quaternary.asced_virtual import VirtualAscedGraph, VirtualFixSchedule
from bp_registry.quaternary.compiled import CompiledBp4Graph


def test_all_immediate_assignments_match_canonical_bp4():
    graph = CompiledBp4Graph.from_working_checks(
        [[1, 3, 0], [3, 1, 2], [0, 3, 3]], np.tile([.85, .05, .05, .05], (3, 1)),
    )
    mapping = np.array([[1, 0], [0, 1], [1, 1]], np.uint8)
    augmented = VirtualAscedGraph(graph, mapping)
    inputs = ((np.arange(8)[:, None] >> np.arange(3)) & 1).astype(np.uint8)
    for fixed in range(4):
        run = augmented.run_batch(inputs, max_iterations=5, fixed_assignment=fixed)
        bits = ((fixed >> np.arange(2)) & 1).astype(np.uint8)
        np.testing.assert_array_equal(run.fixed_bits, np.broadcast_to(bits, (8, 2)))
        assert (run.fix_sweeps == 0).all()
        for i, target in enumerate(inputs ^ ((mapping @ bits) & 1)):
            exact = graph.run(target, max_iterations=5)
            np.testing.assert_array_equal(run.candidates[i], exact.candidate)
            assert run.sweeps[i] == exact.iterations
            assert run.converged[i] == exact.converged
            assert run.directed_updates[i] == 2 * len(graph.labels) * exact.iterations


def test_virtual_bit_softens_first_then_fixes_nonzero_after_measured_feedback():
    graph = CompiledBp4Graph.from_working_checks(
        [[3, 0], [3, 3]], np.tile([.85, .05, .05, .05], (2, 1)),
    )
    mapping = np.array([[0], [1]], np.uint8)
    augmented = VirtualAscedGraph(graph, mapping)
    sample = np.array([[1, 0]], np.uint8)
    early = augmented.run_batch(sample, max_iterations=8, schedule=VirtualFixSchedule(1, 0))
    late = augmented.run_batch(sample, max_iterations=8, schedule=VirtualFixSchedule(2, 0))
    zero = augmented.run_batch(sample, max_iterations=8, schedule=VirtualFixSchedule(2, 0, "zero"))
    np.testing.assert_array_equal(early.fixed_bits, [[0]])
    np.testing.assert_array_equal(late.fixed_bits, [[1]])
    np.testing.assert_array_equal(zero.fixed_bits, [[0]])
    assert early.fix_llrs[0, 0] > 0 > late.fix_llrs[0, 0]
    assert late.converged[0]
    np.testing.assert_array_equal(late.candidates, [[1, 0]])
    assert late.directed_updates[0] == 2 * (3 * late.sweeps[0] + 2)


def test_fixing_frequency_limits_are_checked():
    graph = CompiledBp4Graph.from_working_checks(
        [[1, 0], [0, 3]], np.tile([.85, .05, .05, .05], (2, 1)),
    )
    augmented = VirtualAscedGraph(graph, np.eye(2, dtype=np.uint8))
    with pytest.raises(ValueError, match="finish within"):
        augmented.run_batch([[0, 1]], max_iterations=4, schedule=VirtualFixSchedule(3, 2))
    result = augmented.run_batch([[0, 1]], max_iterations=4, schedule=VirtualFixSchedule(1, 2))
    np.testing.assert_array_equal(np.sort(result.fix_sweeps[0]), [1, 3])


def test_six_virtual_bits_are_substituted_without_enumerating_assignments():
    size = 6
    graph = CompiledBp4Graph.from_working_checks(
        np.eye(size, dtype=np.uint8)*3, np.tile([.85, .05, .05, .05], (size, 1)),
    )
    virtual = VirtualAscedGraph(graph, np.eye(size, dtype=np.uint8))
    run = virtual.run_batch(np.zeros((1, size), dtype=np.uint8), max_iterations=8,
                            schedule=VirtualFixSchedule(1, 1, order="index"))
    assert run.converged[0] and run.sweeps[0] == size
    np.testing.assert_array_equal(run.fix_sweeps[0], np.arange(1, size+1))
    np.testing.assert_array_equal(run.fixed_bits[0], np.zeros(size))
    assert run.directed_updates[0] == 2 * (size * size + size * (size + 1) // 2)
