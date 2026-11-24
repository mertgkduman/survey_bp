"""Batched CUDA flooding min-sum on binary circuit fault graphs.

This is an experimental execution backend. Each row is an independent BP
trajectory, so callers may batch transformed paths and shots sharing a graph.
The matrix and syndromes must already encode any affine transformation.
The damping parameter is the weight of the previous variable-to-check message.
By default messages are not clipped, matching the PriorTilt circuit sweep.
An explicit finite limit clips only outgoing variable-to-check messages.
"""

from __future__ import annotations

import math

import numpy as np
from numba import cuda, int32
from numba.cuda import libdevice
from scipy.sparse import csr_matrix, issparse
from bp_registry.cuda_kernels import _boxplus, _decision, _finite


if cuda.config.ENABLE_CUDASIM:
    @cuda.jit(device=True)
    def _mix(damping, old, proposal):
        return damping * old + (1.0 - damping) * proposal
else:
    @cuda.jit(device=True)
    def _mix(damping, old, proposal):
        return libdevice.dadd_rn(libdevice.dmul_rn(damping, old),
                                 libdevice.dmul_rn(1.0 - damping, proposal))


@cuda.jit(fastmath=False)
def _decode(rows, columns, variable_ptr, variable_edges, priors, syndromes,
            cap, damping, alpha, beta, limit, tie_break_one,
            old, incoming, posterior, candidate, stats):
    shot, thread, stride = cuda.blockIdx.x, cuda.threadIdx.x, cuda.blockDim.x
    state = cuda.shared.array(2, int32)
    if thread == 0:
        state[1] = 0
    for edge in range(thread, len(columns), stride):
        old[shot, edge] = priors[shot, columns[edge]]
    cuda.syncthreads()
    for iteration in range(1, cap + 1):
        for check in range(thread, len(rows) - 1, stride):
            first, second, index = math.inf, math.inf, -1
            negative = int(syndromes[shot, check])
            for edge in range(rows[check], rows[check + 1]):
                value = old[shot, edge]
                negative += int(value < 0.0)
                magnitude = abs(value)
                if magnitude < first:
                    second, first, index = first, magnitude, edge
                elif magnitude < second:
                    second = magnitude
            for edge in range(rows[check], rows[check + 1]):
                magnitude = second if edge == index else first
                if rows[check + 1] - rows[check] == 1:
                    magnitude = 23.7189981105
                value = alpha * max(0.0, magnitude - beta)
                incoming[shot, edge] = -value if (negative - int(old[shot, edge] < 0.0)) % 2 else value
        cuda.syncthreads()
        for variable in range(thread, posterior.shape[1], stride):
            value = priors[shot, variable]
            for position in range(variable_ptr[variable], variable_ptr[variable + 1]):
                value += incoming[shot, variable_edges[position]]
            posterior[shot, variable] = value
            candidate[shot, variable] = int(value <= 0.0 if tie_break_one else value < 0.0)
            if not math.isfinite(value):
                cuda.atomic.max(state, 1, 1)
        cuda.syncthreads()
        for edge in range(thread, len(columns), stride):
            proposal = posterior[shot, columns[edge]] - incoming[shot, edge]
            value = _mix(damping, old[shot, edge], proposal)
            if not math.isfinite(value):
                cuda.atomic.max(state, 1, 1)
            old[shot, edge] = max(-limit, min(limit, value))
        if thread == 0:
            state[0] = 0
        cuda.syncthreads()
        for check in range(thread, len(rows) - 1, stride):
            parity = 0
            for edge in range(rows[check], rows[check + 1]):
                parity ^= candidate[shot, columns[edge]]
            if parity != syndromes[shot, check]:
                cuda.atomic.max(state, 0, 1)
        cuda.syncthreads()
        terminal = state[0] == 0 or state[1] != 0
        cuda.syncthreads()
        if terminal:
            break
    if thread == 0:
        stats[shot, 0] = int(state[0] == 0)
        stats[shot, 1] = iteration
        stats[shot, 2] = state[1]


def cuda_decode_batch(matrix, syndromes, prior_llrs, *, max_iterations,
                      damping=0.0, alpha=1.0, beta=0.0, limit=math.inf,
                      tie_break_one=True):
    """Return candidates, posterior LLRs, convergence and sweep counts.

    ``matrix`` is a binary dense matrix or SciPy sparse matrix. Syndrome rows
    and prior rows correspond to independent trajectories. A one-dimensional
    prior is broadcast over trajectories. Output ordering follows input order.
    Convergence is evaluated against the supplied matrix and syndrome after
    every sweep. A missing CUDA device or nonfinite BP state raises an error.
    """
    if not cuda.is_available():
        raise RuntimeError("CUDA device required for circuit aSCED batch decoding")
    if type(max_iterations) is not int or max_iterations < 1:
        raise ValueError("max_iterations must be a positive integer")
    if (not math.isfinite(damping) or not 0 <= damping < 1
            or not math.isfinite(alpha) or not 0 < alpha <= 2
            or not math.isfinite(beta) or beta < 0
            or math.isnan(limit) or limit <= 0 or type(tie_break_one) is not bool):
        raise ValueError("invalid min-sum controls")
    if issparse(matrix):
        if matrix.ndim != 2 or not np.all((matrix.data == 0) | (matrix.data == 1)):
            raise ValueError("matrix entries must be binary")
        raw = matrix.astype(np.int64).tocsr(copy=True)
        raw.sum_duplicates()
        raw.data %= 2
        raw.eliminate_zeros()
        graph = raw
    else:
        raw = np.asarray(matrix)
        if raw.ndim != 2 or not np.all((raw == 0) | (raw == 1)):
            raise ValueError("matrix must be two-dimensional and binary")
        graph = csr_matrix(raw)
    graph.sort_indices()
    checks, variables = graph.shape
    syndrome_array = np.asarray(syndromes)
    if (syndrome_array.ndim != 2 or syndrome_array.shape[1] != checks
            or not np.all((syndrome_array == 0) | (syndrome_array == 1))):
        raise ValueError("syndromes must be a batch of binary check vectors")
    syndrome_array = np.ascontiguousarray(syndrome_array, dtype=np.uint8)
    batch = len(syndrome_array)
    prior_array = np.asarray(prior_llrs, dtype=np.float64)
    if prior_array.shape == (variables,):
        prior_array = np.broadcast_to(prior_array, (batch, variables))
    if prior_array.shape != (batch, variables) or not np.isfinite(prior_array).all():
        raise ValueError("priors must be finite and match the variables and batch")
    prior_array = np.ascontiguousarray(prior_array)
    if batch == 0:
        return (np.empty((0, variables), np.uint8), np.empty((0, variables), np.float64),
                np.empty(0, np.bool_), np.empty(0, np.int64))
    columns = np.ascontiguousarray(graph.indices, dtype=np.int64)
    counts = np.bincount(columns, minlength=variables)
    graph_arrays = (
        np.ascontiguousarray(graph.indptr, dtype=np.int64), columns,
        np.r_[0, np.cumsum(counts)].astype(np.int64),
        np.argsort(columns, kind="stable").astype(np.int64),
    )
    device_graph = tuple(cuda.to_device(array) for array in graph_arrays)
    device_prior, device_syndrome = (cuda.to_device(prior_array), cuda.to_device(syndrome_array))
    old = cuda.device_array((batch, len(columns)), np.float64)
    incoming = cuda.device_array_like(old)
    posterior = cuda.device_array((batch, variables), np.float64)
    candidate = cuda.device_array((batch, variables), np.uint8)
    stats = cuda.device_array((batch, 3), np.int64)
    _decode[batch, 128](*device_graph, device_prior, device_syndrome, max_iterations,
                        damping, alpha, beta, limit, tie_break_one,
                        old, incoming, posterior, candidate, stats)
    outcome = stats.copy_to_host()
    if np.any(outcome[:, 2]):
        raise FloatingPointError("nonfinite circuit aSCED CUDA BP state")
    return candidate.copy_to_host(), posterior.copy_to_host(), outcome[:, 0].astype(bool), outcome[:, 1]


def cuda_decode_quaternary_batch(matrix, syndromes, prior_llrs, *, max_iterations,
                                 damping=0.0, alpha=1.0, beta=0.0):
    """Decode labeled quaternary graphs using the existing float64 GPU kernel.

    Matrix entries 1, 2 and 3 encode nonidentity commutation labels. The
    The prior table contains log probability ratios for the three nonidentity
    states relative to identity. It can have shape ``(variables, 3)`` or
    ``(batch, variables, 3)``. The kernel uses MAP hard decisions with
    identity winning ties.
    """
    if not cuda.is_available():
        raise RuntimeError("CUDA device required for circuit aSCED batch decoding")
    if type(max_iterations) is not int or max_iterations < 1:
        raise ValueError("max_iterations must be a positive integer")
    if (not math.isfinite(damping) or not 0 <= damping < 1
            or not math.isfinite(alpha) or not 0 < alpha <= 2
            or not math.isfinite(beta) or beta < 0):
        raise ValueError("invalid min-sum controls")
    if isinstance(matrix, tuple) and len(matrix) == 5:
        rows, variable_ptr, variable_edges, columns, labels = matrix
        variables = len(variable_ptr) - 1
        graph = csr_matrix((labels, columns, rows), shape=(len(rows) - 1, variables))
        if not graph.has_canonical_format:
            raise ValueError("labeled sparse graph must have sorted unique edges")
        if not np.all(np.isin(graph.data, (1, 2, 3))):
            raise ValueError("graph edges must carry nonidentity quaternary labels")
    elif issparse(matrix):
        if not getattr(matrix, "has_canonical_format", False):
            raise ValueError("labeled sparse matrix must be sorted with no duplicate entries")
        if not np.all(np.isin(matrix.data, (0, 1, 2, 3))):
            raise ValueError("matrix entries must be quaternary labels")
        graph = matrix.tocsr(copy=True)
        graph.eliminate_zeros()
    else:
        raw = np.asarray(matrix)
        if raw.ndim != 2 or not np.all(np.isin(raw, (0, 1, 2, 3))):
            raise ValueError("matrix must be two-dimensional with quaternary labels")
        graph = csr_matrix(raw)
    graph.sort_indices()
    checks, variables = graph.shape
    syndromes = np.asarray(syndromes)
    if (syndromes.ndim != 2 or syndromes.shape[1] != checks
            or not np.all((syndromes == 0) | (syndromes == 1))):
        raise ValueError("syndromes must be a batch of binary check vectors")
    syndromes = np.ascontiguousarray(syndromes, dtype=np.uint8)
    batch, edges = len(syndromes), graph.nnz
    priors = np.asarray(prior_llrs, dtype=np.float64)
    if priors.shape == (variables, 3):
        priors = np.broadcast_to(priors, (batch, variables, 3))
    if priors.shape != (batch, variables, 3) or not np.isfinite(priors).all():
        raise ValueError("priors must have three finite relative LLRs per variable and trajectory")
    priors = np.ascontiguousarray(priors)
    if batch == 0:
        return (np.empty((0, variables), np.uint8), np.empty((0, variables, 3), np.float64),
                np.empty(0, np.bool_), np.empty(0, np.int64))
    columns = np.ascontiguousarray(graph.indices, dtype=np.int64)
    counts = np.bincount(columns, minlength=variables)
    arrays = (
        np.ascontiguousarray(graph.indptr, dtype=np.int64),
        np.r_[0, np.cumsum(counts)].astype(np.int64),
        np.argsort(columns, kind="stable").astype(np.int64), columns,
        np.ascontiguousarray(graph.data, dtype=np.uint8), priors, syndromes,
    )
    device_inputs = tuple(cuda.to_device(array) for array in arrays)
    shapes = (((batch, edges, 3), np.float64), ((batch, edges), np.float64),
              ((batch, edges), np.float64), ((batch, edges), np.float64),
              ((batch, variables, 3), np.float64), ((batch, variables), np.uint8),
              ((batch,), np.int64), ((batch,), np.uint8), ((batch,), np.uint8))
    old, comm, prefix, c2v, beliefs, candidate, iterations, valid, failures = (
        cuda.device_array(shape, dtype=dtype) for shape, dtype in shapes)
    _quaternary_flooding[batch, 128](*device_inputs, max_iterations, True, damping, 1.0 - damping,
                          alpha, beta, 1e-10, 2, True, True,
                          old, comm, prefix, c2v, beliefs, candidate, iterations, valid, failures)
    if np.any(failures.copy_to_host()):
        raise FloatingPointError("nonfinite circuit aSCED CUDA BP4 state")
    return candidate.copy_to_host(), beliefs.copy_to_host(), valid.copy_to_host().astype(bool), iterations.copy_to_host()


@cuda.jit(device=True)
def _q_logaddexp(a, b):
    return max(a, b) + math.log1p(math.exp(-abs(a - b)))


@cuda.jit(fastmath=False)
def _quaternary_flooding(rows, var_ptr, var_edges, variables, labels, prior, syndromes,
             max_iterations, min_sum, old_weight, fresh_weight, alpha, beta,
             epsilon, decision_code, shortcut, stop_on_convergence,
             old, comm, prefix, c2v, beliefs, candidates, iterations, valid, failures):
    shot, tid, stride = cuda.blockIdx.x, cuda.threadIdx.x, cuda.blockDim.x
    n, states, edges = prior.shape[1], prior.shape[2], len(variables)
    status = cuda.shared.array(2, int32)
    if tid == 0:
        status[0], status[1] = 0, 0
        iterations[shot] = 0
    for v in range(tid, n, stride):
        candidates[shot, v] = int(prior[shot, v, 0] < 0) if states == 1 else _decision(
            prior[shot, v, 0], prior[shot, v, 1], prior[shot, v, 2], decision_code)
        for state in range(states):
            beliefs[shot, v, state] = prior[shot, v, state]
    for e in range(tid, edges, stride):
        for state in range(states):
            old[shot, e, state] = prior[shot, variables[e], state]
    cuda.syncthreads()
    for iteration in range(max_iterations + 1):
        # Check initial/final decision at one uniform block boundary.
        for check in range(tid, len(rows) - 1, stride):
            parity = 0
            for e in range(rows[check], rows[check + 1]):
                candidate = candidates[shot, variables[e]]
                parity ^= int(candidate != 0 and (states == 1 or candidate != labels[e]))
            if parity != syndromes[shot, check]:
                cuda.atomic.max(status, 0, 1)
        cuda.syncthreads()
        stop_now = (status[1] != 0 or iteration == max_iterations or
                    (stop_on_convergence and status[0] == 0 and (iteration > 0 or shortcut)))
        # Every thread must read the completed status before thread zero can
        # reset it. Otherwise even a uniform termination condition can race.
        cuda.syncthreads()
        if stop_now:
            if tid == 0:
                valid[shot] = status[0] == 0
                iterations[shot] = iteration
                failures[shot] = status[1]
            return
        if tid == 0:
            status[0] = 0
        for e in range(tid, edges, stride):
            if states == 1:
                projected = old[shot, e, 0]
            else:
                x, y, z = old[shot, e, 0], old[shot, e, 1], old[shot, e, 2]
                label = labels[e]
                if label == 1:
                    projected = _q_logaddexp(0.0, -x) - _q_logaddexp(-y, -z)
                elif label == 2:
                    projected = _q_logaddexp(0.0, -y) - _q_logaddexp(-x, -z)
                else:
                    projected = _q_logaddexp(0.0, -z) - _q_logaddexp(-x, -y)
            comm[shot, e] = _finite(projected, status)
        cuda.syncthreads()
        for check in range(tid, len(rows) - 1, stride):
            start, stop = rows[check], rows[check + 1]
            if min_sum:
                first, second, minimum, negatives = math.inf, math.inf, -1, 0
                for e in range(start, stop):
                    value = comm[shot, e]
                    magnitude = abs(value)
                    negatives += int(value < 0)
                    if magnitude < first:
                        second, first, minimum = first, magnitude, e
                    elif magnitude < second:
                        second = magnitude
                for e in range(start, stop):
                    magnitude = second if e == minimum else first
                    if stop - start == 1:
                        magnitude = 23.7189981105
                    value = alpha * max(0.0, magnitude - beta)
                    if (int(syndromes[shot, check]) + negatives - int(comm[shot, e] < 0)) % 2:
                        value = -value
                    c2v[shot, e] = _finite(value, status)
            else:
                accumulated = math.inf
                for e in range(start, stop):
                    prefix[shot, e] = accumulated
                    accumulated = _boxplus(accumulated, comm[shot, e])
                suffix = math.inf
                for e in range(stop - 1, start - 1, -1):
                    value = (math.log1p(1.0 - epsilon) - math.log(epsilon) if stop - start == 1
                             else _boxplus(prefix[shot, e], suffix))
                    c2v[shot, e] = _finite(-value if syndromes[shot, check] else value, status)
                    suffix = _boxplus(comm[shot, e], suffix)
        cuda.syncthreads()
        for v in range(tid, n, stride):
            for state in range(states):
                value = prior[shot, v, state]
                for position in range(var_ptr[v], var_ptr[v + 1]):
                    e = var_edges[position]
                    if states == 1 or labels[e] != state + 1:
                        value += c2v[shot, e]
                beliefs[shot, v, state] = _finite(value, status)
            candidates[shot, v] = int(beliefs[shot, v, 0] < 0) if states == 1 else _decision(
                beliefs[shot, v, 0], beliefs[shot, v, 1], beliefs[shot, v, 2], decision_code)
        cuda.syncthreads()
        for e in range(tid, edges, stride):
            v = variables[e]
            for state in range(states):
                proposal = beliefs[shot, v, state]
                if states == 1 or labels[e] != state + 1:
                    proposal -= c2v[shot, e]
                proposal = _finite(proposal, status)
                old[shot, e, state] = _finite(_mix(old_weight, old[shot, e, state], proposal), status)
        cuda.syncthreads()
