"""Ordered float64 CUDA implementation of the masked circuit min-sum segment."""

import math

import numpy as np
from numba import cuda, int32
from numba.cuda import libdevice


@cuda.jit(device=True, inline=True)
def _variable(columns, affine, shot, edge):
    if affine is not None and edge >= len(columns):
        return affine[0][shot, edge - len(columns)]
    return columns[edge]


@cuda.jit(device=True, inline=True)
def _solve(rows, cols, vptr, vedges, prior, syndrome, fixed, cap, damping, alpha, beta,
           old, incoming, beliefs, candidate, stats, affine):
    shot, tid, stride = cuda.blockIdx.x, cuda.threadIdx.x, cuda.blockDim.x
    state = cuda.shared.array(4, int32)
    if tid == 0:
        for j in range(4):
            state[j] = 0
    cuda.syncthreads()
    local_active = 0
    edges = rows[len(rows) - 1]
    for e in range(tid, edges, stride):
        v = _variable(cols, affine, shot, e)
        old[shot, e] = prior[v]
        local_active += int(fixed[shot, v] < 0)
    cuda.atomic.add(state, 2, local_active)
    cuda.syncthreads()
    completed = 0
    for step in range(cap):
        for check in range(tid, len(rows) - 1, stride):
            first, second, index = math.inf, math.inf, -1
            negative, active = int(syndrome[shot, check]), 0
            for edge in range(rows[check], rows[check + 1]):
                v = _variable(cols, affine, shot, edge)
                if fixed[shot, v] >= 0:
                    negative += int(fixed[shot, v] == 1)
                else:
                    active += 1
                    message = old[shot, edge]
                    negative += int(message < 0.0)
                    magnitude = abs(message)
                    if magnitude < first:
                        second, first, index = first, magnitude, edge
                    elif magnitude < second:
                        second = magnitude
            for edge in range(rows[check], rows[check + 1]):
                if fixed[shot, _variable(cols, affine, shot, edge)] < 0:
                    magnitude = 23.7189981105 if active == 1 else second if edge == index else first
                    value = alpha * max(0.0, magnitude - beta)
                    incoming[shot, edge] = -value if (negative - int(old[shot, edge] < 0.0)) % 2 else value
        cuda.syncthreads()
        for v in range(tid, len(prior), stride):
            value = prior[v]
            if fixed[shot, v] < 0:
                for e in range(vptr[v], vptr[v + 1]):
                    value += incoming[shot, vedges[e]]
                if affine is not None:
                    edge = affine[1][shot, v]
                    if edge >= 0:
                        value += incoming[shot, edge]
                candidate[shot, v] = int(value <= 0.0)
            else:
                candidate[shot, v] = fixed[shot, v]
            beliefs[shot, v] = value
            if not math.isfinite(value):
                cuda.atomic.max(state, 3, 1)
        cuda.syncthreads()
        local_guards = 0
        for e in range(tid, edges, stride):
            v = _variable(cols, affine, shot, e)
            if fixed[shot, v] < 0:
                proposal = beliefs[shot, v] - incoming[shot, e]
                value = libdevice.dadd_rn(libdevice.dmul_rn(damping, old[shot, e]),
                                          libdevice.dmul_rn(1.0 - damping, proposal))
                if not math.isfinite(value):
                    cuda.atomic.max(state, 3, 1)
                if abs(value) > 2.0 ** 480:
                    value = math.copysign(2.0 ** 480, value)
                    local_guards += 1
                old[shot, e] = value
        if local_guards:
            cuda.atomic.add(state, 1, local_guards)
        if tid == 0:
            state[0] = 0
        cuda.syncthreads()
        for check in range(tid, len(rows) - 1, stride):
            parity = 0
            for edge in range(rows[check], rows[check + 1]):
                parity ^= candidate[shot, _variable(cols, affine, shot, edge)]
            if parity != syndrome[shot, check]:
                cuda.atomic.max(state, 0, 1)
        cuda.syncthreads()
        completed += 1
        terminal = state[0] == 0 or state[3] != 0
        cuda.syncthreads()
        if terminal:
            break
    if tid == 0:
        stats[shot, 0] = int(state[0] == 0)
        stats[shot, 1] = completed
        stats[shot, 2] = 2 * completed * int(state[2])
        stats[shot, 3] = state[1]
        stats[shot, 4] = state[3]


@cuda.jit(fastmath=False)
def _segment(rows, cols, vptr, vedges, prior, syndrome, fixed, cap, damping, alpha, beta,
             old, incoming, beliefs, candidate, stats):
    _solve(rows, cols, vptr, vedges, prior, syndrome, fixed, cap, damping, alpha, beta,
           old, incoming, beliefs, candidate, stats, None)


@cuda.jit(fastmath=False)
def _affine_segment(rows, cols, vptr, vedges, prior, syndrome, fixed, cap, damping, alpha, beta,
                    old, incoming, beliefs, candidate, stats, affine):
    _solve(rows, cols, vptr, vedges, prior, syndrome, fixed, cap, damping, alpha, beta,
           old, incoming, beliefs, candidate, stats, affine)


class CudaSegment:
    def __init__(self, graph, prior, capacity, *, affine_weights=()):
        if not cuda.is_available():
            raise RuntimeError("CUDA device required")
        self.capacity = capacity
        n, e = len(prior), len(graph.columns)
        if any(type(w) is not int or w < 2 for w in affine_weights):
            raise ValueError("use the fixed mask for singleton affine rows")
        self.extra_edges = sum(affine_weights)
        self.base_edges = e
        rows = np.r_[graph.row_ptr, e + np.cumsum(affine_weights, dtype=np.int64)]
        counts = np.bincount(graph.columns, minlength=n)
        self.arrays = tuple(cuda.to_device(x) for x in (
            rows, graph.columns, np.r_[0, np.cumsum(counts)],
            np.argsort(graph.columns, kind="stable"), np.ascontiguousarray(prior)))
        self.syndrome = cuda.device_array((capacity, len(rows) - 1), np.uint8)
        self.fixed = cuda.device_array((capacity, n), np.int8)
        self.buffers = (
            cuda.device_array((capacity, e + self.extra_edges), np.float64),
            cuda.device_array((capacity, e + self.extra_edges), np.float64),
            cuda.device_array((capacity, n), np.float64),
            cuda.device_array((capacity, n), np.uint8),
            cuda.device_array((capacity, 5), np.int64),
        )

    def run(self, syndrome, fixed, cap, controls, posterior=False, *, support=None):
        size = len(syndrome)
        affine = None
        if self.extra_edges:
            if (support is None or support.shape != (size, self.extra_edges)
                    or support.dtype.kind not in "iu" or np.any(support < 0)
                    or np.any(support >= fixed.shape[1])
                    or np.any(np.diff(np.sort(support, axis=1), axis=1) == 0)):
                raise ValueError("affine supports must be disjoint edges in each shot")
            inverse = np.full(fixed.shape, -1, np.int32)
            inverse[np.arange(size)[:, None], support] = self.base_edges + np.arange(self.extra_edges)
            affine = (cuda.to_device(np.ascontiguousarray(support)), cuda.to_device(inverse))
        elif support is not None:
            raise ValueError("affine support supplied to a segment without affine rows")
        self.syndrome[:size].copy_to_device(np.ascontiguousarray(syndrome))
        self.fixed[:size].copy_to_device(np.ascontiguousarray(fixed))
        inputs = (*self.arrays, self.syndrome, self.fixed, cap, *controls, *self.buffers)
        if affine is None:
            _segment[size, 128](*inputs)
        else:
            _affine_segment[size, 128](*inputs, affine)
        stats = self.buffers[4][:size].copy_to_host()
        if stats[:, 4].any():
            raise FloatingPointError("nonfinite circuit aSCED CUDA state")
        candidates = self.buffers[3][:size].copy_to_host()
        post = self.buffers[2][:size].copy_to_host() if posterior else np.empty((size, 0))
        return candidates, post, stats[:, :4]
