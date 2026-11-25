"""GPU flooding for the two certified Construction U hypotheses."""
from dataclasses import dataclass, replace

import numpy as np
from numba import njit

from .canonical.compiled import CompiledBinaryFlooding, _decode_v2
from .canonical.numerics import BINARY_SPA_F64_V2
from .compiled_contracts import immutable_array
from .gpu import CudaFlooding
from .unicycle import unicycle_checks


@dataclass(frozen=True)
class UnicycleBatch:
    candidates: np.ndarray
    converged: np.ndarray
    branch_iterations: np.ndarray


@njit(nogil=True)
def _cpu_attempts(rows, cols, n, prior, syndromes, limit):
    c = np.empty((len(syndromes), n), np.uint8)
    v = np.empty(len(syndromes), np.bool_)
    work = np.empty(len(syndromes), np.int64)
    for i in range(len(syndromes)):
        candidate, valid, count = _decode_v2(rows, cols, n, syndromes[i], prior, limit, np.inf, 1e-10, 0.0)
        c[i], v[i], work[i] = candidate, valid, count
    return c, v, work


class CudaUnicycle:
    """Fixed source-derived extra-column hypotheses with exact host pruning."""

    def __init__(self, length, *, error_rate, allow_simulator=False):
        matrix = unicycle_checks(length)
        self._bound = {74: 10, 274: 18}[length]
        self._graph = CompiledBinaryFlooding.from_check_matrix(
            matrix[:, :-1], profile=replace(BINARY_SPA_F64_V2, v2c_damping=0.0, check_cap=None))
        self._gpu = CudaFlooding.from_historical_binary_spa(self._graph, error_rate=error_rate,
                                                          allow_simulator=allow_simulator)
        _, self._prior = self._graph._inputs(np.zeros(matrix.shape[0], np.uint8), error_rate)

    def _apply(self, syndromes, max_iterations, attempt):
        s = np.asarray(syndromes)
        n = self._graph.table.variable_count
        if (s.ndim != 2 or s.shape[1] != self._graph.table.check_count or
                s.dtype.kind not in "bui" or np.any((s != 0) & (s != 1))):
            raise ValueError("syndromes must be a binary shot-by-check matrix")
        if type(max_iterations) is not int or not 0 < max_iterations <= 44100:
            raise ValueError("branch iteration limit must be in [1, 44100]")
        s = np.ascontiguousarray(s, dtype=np.uint8)
        active = np.flatnonzero(np.any(s != 0, axis=1))
        candidates = np.zeros((len(s), n + 1), np.uint8)
        valid = np.ones(len(s), bool)
        work = np.zeros((len(s), 2), np.int64)
        if len(active):
            first = (2 * s[active].sum(axis=1) > s.shape[1]).astype(np.uint8)
            c, v, k = attempt(s[active] ^ first[:, None], max_iterations)
            candidates[active, :-1], candidates[active, -1] = c, first
            valid[active], work[active, first] = v, k
            unproven = np.flatnonzero(~v | (2 * candidates[active].sum(axis=1) >= self._bound))
            if len(unproven):
                group = active[unproven]
                second = first[unproven] ^ 1
                other, other_valid, other_k = attempt(s[group] ^ second[:, None], max_iterations)
                work[group, second] = other_k
                w0, w1 = candidates[group].sum(axis=1), other.sum(axis=1) + second
                choose = (other_valid & ~valid[group]) | (
                    (other_valid == valid[group]) & ((w1 < w0) | ((w1 == w0) & (second == 0))))
                chosen = group[choose]
                candidates[chosen, :-1], candidates[chosen, -1] = other[choose], second[choose]
                valid[chosen] = other_valid[choose]
        return UnicycleBatch(*(immutable_array(a, a.dtype) for a in (candidates, valid, work)))

    def run_batch(self, syndromes, *, max_iterations=44100):
        def attempt(s, limit):
            result = self._gpu.run_batch(s, max_iterations=limit)
            return result.candidates, result.converged, result.iterations

        return self._apply(syndromes, max_iterations, attempt)

    def cpu_reference(self, syndromes, *, max_iterations=44100):
        def attempt(s, limit):
            graph = self._graph
            return _cpu_attempts(graph.row_ptr, graph.variables, graph.table.variable_count, self._prior, s, limit)

        return self._apply(syndromes, max_iterations, attempt)
