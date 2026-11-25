"""CPU/CUDA equivalence for guided fixation, early stopping and rounding."""
from dataclasses import replace

import numpy as np
import pytest
import stim
from numba import cuda

from bp_registry.canonical.compiled import CompiledBinaryFlooding
from bp_registry.circuit.dem import DemBinaryModel
from bp_registry.gpu import CudaFlooding
from bp_registry.gpu_decimation import CudaDecimation
from bp_registry.quaternary.compiled import CompiledBp4Graph
from bp_registry.quaternary.numerics import QBP4_F64_V2
from bp_registry.resolution import DEFAULT_BP4_MIN_SUM, ResolutionPolicy, STABLE_SPA_F64

PAULI_MS = replace(DEFAULT_BP4_MIN_SUM, version="bp-flooding-policy-v2",
                   check_stabilization="exact_unity", product_epsilon=1e-10)

pytestmark = pytest.mark.skipif(not cuda.is_available(), reason="requires CUDA or explicitly enabled CUDA simulation")

H = np.array([[1, 1, 0], [0, 1, 1]], np.uint8)
ROWS = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], np.uint8)


@pytest.mark.parametrize("family", ("binary", "pauli", "dem"))
def test_persistent_guided_matches_cpu_with_lineage(family):
    if family == "binary":
        gpu = CudaDecimation.from_binary(CompiledBinaryFlooding.from_check_matrix(H),
                                        error_rate=.13, allow_simulator=True)
    elif family == "pauli":
        graph = CompiledBp4Graph.from_working_checks(
            np.array([[1, 1, 0], [0, 2, 2]], np.uint8), np.tile([.85, .07, .05, .03], (3, 1)), profile=QBP4_F64_V2)
        gpu = CudaDecimation.from_pauli(graph, allow_simulator=True)
    else:
        dem = stim.DetectorErrorModel("error(0.14) D0 L0\nerror(0.24) D0 D1\nerror(0.09) D1")
        gpu = CudaDecimation.from_dem(DemBinaryModel.from_dem(dem), allow_simulator=True)
    cpu = gpu.cpu_reference(ROWS, sweeps_per_round=1, round_limit=3)
    got = gpu.run_batch(ROWS, sweeps_per_round=1, round_limit=3, workspace_bytes=550)
    for left, right in zip(cpu, (got.candidates, got.work, got.lineage), strict=True):
        np.testing.assert_array_equal(left, right)
    assert got.work[0].tolist() == [1, 0, 0, 0]
    assert np.any(got.fixations)
    assert gpu.run_batch(ROWS[:0]).work.shape == (0, 4)


def test_seeded_random_decimation_matches_cpu():
    graph = CompiledBinaryFlooding.from_check_matrix(H)
    gpu = CudaDecimation.from_binary(graph, error_rate=.13, allow_simulator=True)
    draws = np.random.default_rng(5).random((len(ROWS), 3))
    for order, gap in (("uniform_random", 0.0), ("top_gap_random", .5)):
        spec = dict(sweeps_per_round=1, round_limit=3, order=order, gap=gap, random_draws=draws)
        cpu = gpu.cpu_reference(ROWS, **spec)
        got = gpu.run_batch(ROWS, **spec)
        for left, right in zip(cpu, (got.candidates, got.work, got.lineage), strict=True):
            np.testing.assert_array_equal(left, right)


@pytest.mark.parametrize("fmt,scale", (("float16", None), ("float32", None), ("int8", 8),
                                     ("int16", 32), ("int32", 256)))
@pytest.mark.parametrize("pauli", (False, True))
def test_resolved_flooding_cpu_gpu(fmt, scale, pauli):
    policy = replace(PAULI_MS if pauli else STABLE_SPA_F64,
                     resolution=ResolutionPolicy(fmt, scale=scale, scope="all_state", coefficients="same"))
    if pauli:
        graph = CompiledBp4Graph.from_working_checks(np.array([[1, 1, 0], [0, 3, 3]], np.uint8),
                                                     np.tile([.85, .04, .05, .06], (3, 1)), policy=policy)
        gpu = CudaFlooding.from_pauli(graph, allow_simulator=True)
        kwargs = {}
    else:
        graph = CompiledBinaryFlooding.from_check_matrix(H, policy=policy)
        gpu = CudaFlooding.from_binary(graph, error_rate=.13, allow_simulator=True)
        kwargs = {"error_rate": .13}
    got = gpu.run_batch(ROWS, max_iterations=5)
    for i, syndrome in enumerate(ROWS):
        cpu = graph.run(syndrome, max_iterations=5, **kwargs)
        np.testing.assert_array_equal(cpu.candidate, got.candidates[i])
        assert (cpu.converged, cpu.iterations) == (got.converged[i], got.iterations[i])


def test_mbp4_flooding_matches_compiled_cpu():
    from bp_registry.quaternary.mbp4 import FixedAlphaMbp4Kernel, Mbp4Spec
    from bp_registry.quaternary.numerics import QBP4_F64_V1
    from bp_registry.quaternary.problems import PauliCode, QuaternaryOriginalProblem

    code = PauliCode(np.array([[1, 1, 0], [3, 3, 0]], np.uint8))
    priors = np.tile([.85, .04, .05, .06], (3, 1))
    graph = CompiledBp4Graph.from_code(code, priors, profile=QBP4_F64_V1)
    spec = Mbp4Spec(1.5, "qbp_flooding", max_iterations=6)
    gpu = CudaFlooding.from_mbp4(graph, spec=spec, allow_simulator=True)
    result = gpu.run_batch(ROWS, max_iterations=6)
    for i, row in enumerate(ROWS):
        expected = graph.run_mbp4(row, spec=spec)
        problem = QuaternaryOriginalProblem("original-mbp4-cuda-oracle", code, row)
        scalar = FixedAlphaMbp4Kernel(spec).new_session(problem, priors).run()
        np.testing.assert_array_equal(expected.candidate, scalar.candidate)
        assert (expected.converged, expected.iterations) == (scalar.termination == "converged", len(scalar.sweeps))
        np.testing.assert_array_equal(expected.candidate, result.candidates[i])
        assert (expected.converged, expected.iterations) == (result.converged[i], result.iterations[i])


def test_unicycle_gpu_hypotheses():
    from bp_registry.gpu_unicycle import CudaUnicycle
    from bp_registry.unicycle import unicycle_checks

    h = unicycle_checks(74)
    errors = np.zeros((3, 74), dtype=np.uint8)
    errors[1, 5] = errors[2, -1] = 1
    syndromes = errors @ h.T % 2
    gpu = CudaUnicycle(74, error_rate=.03, allow_simulator=True)
    expected = gpu.cpu_reference(syndromes, max_iterations=4)
    result = gpu.run_batch(syndromes, max_iterations=4)
    np.testing.assert_array_equal(expected.candidates, result.candidates)
    np.testing.assert_array_equal(expected.converged, result.converged)
    np.testing.assert_array_equal(expected.branch_iterations, result.branch_iterations)
    assert result.branch_iterations[0].sum() == 0
    np.testing.assert_array_equal((result.candidates @ h.T) % 2, syndromes)
