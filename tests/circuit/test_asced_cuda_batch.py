"""CUDA trajectories must match the canonical ordered CPU min-sum sweep."""

import numpy as np
import pytest
from numba import cuda
from scipy.sparse import csr_matrix

from bp_registry.canonical.compiled import _candidate_matches, _policy_sweep_into
from bp_registry.circuit.asced_cuda_batch import cuda_decode_batch, cuda_decode_quaternary_batch
from bp_registry.quaternary.compiled import _candidate_matches as _q_matches
from bp_registry.quaternary.compiled import _policy_sweep_into as _q_sweep


@pytest.mark.skipif(not cuda.is_available(), reason="CUDA device required")
@pytest.mark.parametrize("damping,alpha,beta,limit", [(0.0, 1.0, 0.0, np.inf),
                                                      (0.3, 0.8, 0.1, 6.0)])
def test_batch_matches_canonical_cpu(damping, alpha, beta, limit):
    matrix = csr_matrix(np.array([[1, 1, 0, 1, 0], [0, 1, 1, 0, 0],
                                  [0, 0, 0, 1, 0], [0, 0, 0, 0, 0]], np.uint8))
    syndromes = np.array([[1, 0, 1, 0], [0, 1, 0, 0], [1, 1, 0, 1]], np.uint8)
    priors = np.array([[1.2, 0.0, 0.7, 1.5, 0.0], [0.3, 1.1, -0.5, 1.9, 2.0],
                       [1.4, 0.1, 1.1, 0.5, -1.0]])
    actual = cuda_decode_batch(matrix, syndromes, priors, max_iterations=8,
                               damping=damping, alpha=alpha, beta=beta, limit=limit)
    expected_candidates = []
    expected_posterior = []
    expected_status = []
    expected_steps = []
    for prior, syndrome in zip(priors, syndromes, strict=True):
        old = prior[matrix.indices].copy()
        new = np.empty_like(old)
        incoming = np.empty_like(old)
        post = np.empty_like(prior)
        candidate = np.empty(len(prior), np.uint8)
        for step in range(1, 9):
            _policy_sweep_into(matrix.indptr, matrix.indices, len(prior), old, syndrome, prior,
                               2, 1, False, 1, damping, 1.0 - damping, alpha, beta,
                               incoming, post, candidate, new, False, 1e-10)
            candidate[:] = post <= 0
            np.clip(new, -limit, limit, out=new)
            valid = _candidate_matches(matrix.indptr, matrix.indices, candidate, syndrome)
            if valid:
                break
            old, new = new, old
        expected_candidates.append(candidate.copy())
        expected_posterior.append(post.copy())
        expected_status.append(valid)
        expected_steps.append(step)
    np.testing.assert_array_equal(actual[0], expected_candidates)
    np.testing.assert_allclose(actual[1], expected_posterior, atol=1e-12, rtol=1e-12)
    np.testing.assert_array_equal(actual[2], expected_status)
    np.testing.assert_array_equal(actual[3], expected_steps)


@pytest.mark.skipif(not cuda.is_available(), reason="CUDA device required")
@pytest.mark.parametrize("damping,alpha,beta", [(0.0, 1.0, 0.0), (0.2, 0.8, 0.1)])
def test_quaternary_batch_matches_canonical_cpu(damping, alpha, beta):
    graph = csr_matrix(np.array([[1, 2, 0, 3], [0, 1, 3, 0],
                                 [0, 0, 0, 2], [0, 0, 0, 0]], np.uint8))
    syndrome = np.array([[1, 0, 1, 0], [0, 1, 0, 0], [1, 1, 0, 1], [0, 0, 0, 0]], np.uint8)
    priors = np.array([[[1.2, 1.8, 0.7], [0.0, 0.1, 0.3], [1.1, 1.9, 0.7], [2, 1, 1.4]],
                       [[0.3, 1.1, 0.4], [1.1, 1.0, 1.3], [-0.5, 0.2, 0.4], [1.9, 0.1, 0.7]],
                       [[1.4, 0.8, 0.2], [0.1, 0.5, 1], [1.1, 2, 0.3], [0.5, -0.4, 0.8]],
                       [[1., 1., 1.], [1., 1., 1.], [1., 1., 1.], [1., 1., 1.]]])
    columns, labels = graph.indices, graph.data
    variable_edges = np.argsort(columns, kind="stable")
    variable_ptr = np.r_[0, np.cumsum(np.bincount(columns, minlength=graph.shape[1]))]
    graph_tuple = (graph.indptr, variable_ptr, variable_edges, columns, labels)
    actual = cuda_decode_quaternary_batch(graph_tuple, syndrome, priors, max_iterations=6,
                                          damping=damping, alpha=alpha, beta=beta)
    candidates, posteriors, statuses, steps = [], [], [], []
    for prior, observation in zip(priors, syndrome, strict=True):
        old = prior[columns].copy()
        new = np.empty_like(old)
        comm, incoming = np.empty(len(columns)), np.empty(len(columns))
        post = prior.copy()
        candidate = np.argmin(np.column_stack((np.zeros(len(prior)), prior)), axis=1).astype(np.uint8)
        valid = _q_matches(graph.indptr, columns, labels, candidate, observation)
        step = 0
        if not valid:
            for step in range(1, 7):
                _q_sweep(graph.indptr, variable_ptr, variable_edges, columns, labels,
                         old, prior, observation, 2, 1, 0, 1, damping, 1 - damping,
                         alpha, beta, 2, comm, incoming, post, new, candidate)
                valid = _q_matches(graph.indptr, columns, labels, candidate, observation)
                if valid:
                    break
                old, new = new, old
        candidates.append(candidate.copy())
        posteriors.append(post.copy())
        statuses.append(valid)
        steps.append(step)
    np.testing.assert_array_equal(actual[0], candidates)
    np.testing.assert_allclose(actual[1], posteriors, atol=1e-12, rtol=1e-12)
    np.testing.assert_array_equal(actual[2], statuses)
    np.testing.assert_array_equal(actual[3], steps)
