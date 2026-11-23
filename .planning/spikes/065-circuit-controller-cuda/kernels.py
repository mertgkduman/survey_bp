"""Ordered binary min-sum sweeps and persistent circuit control on CUDA."""

import math

from numba import cuda, int32
from numba.cuda import libdevice

from bp_registry.canonical.prior_tilt import indexed_uniform

_random = cuda.jit(device=True)(indexed_uniform.py_func)


@cuda.jit(device=True)
def _sweep(s, rows, cols, ptr, edges, syndrome, fixed, old, c2v, state, candidate, status):
    thread, stride = cuda.threadIdx.x, cuda.blockDim.x
    if thread == 0:
        status[0] = 0
    for check in range(thread, len(rows) - 1, stride):
        first, second, index, negative, active = math.inf, math.inf, -1, int(syndrome[s, check]), 0
        for e in range(rows[check], rows[check + 1]):
            v = cols[e]
            if fixed[s, v] >= 0:
                negative += int(fixed[s, v] == 1)
            else:
                active += 1
                value = old[s, e]
                magnitude = abs(value)
                negative += int(value < 0.)
                if magnitude < first:
                    first, second, index = magnitude, first, e
                elif magnitude < second:
                    second = magnitude
        for e in range(rows[check], rows[check + 1]):
            if fixed[s, cols[e]] < 0:
                value = 23.7189981105 if active == 1 else second if e == index else first
                c2v[s, e] = -value if (negative - int(old[s, e] < 0.)) % 2 else value
    cuda.syncthreads()
    for v in range(thread, candidate.shape[1], stride):
        value = state[s, 1, v]
        if fixed[s, v] < 0:
            for e in range(ptr[v], ptr[v + 1]):
                value += c2v[s, edges[e]]
            candidate[s, v] = int(value <= 0.)
        else:
            candidate[s, v] = fixed[s, v]
        state[s, 0, v] = value
    cuda.syncthreads()
    for e in range(thread, len(cols), stride):
        v = cols[e]
        if fixed[s, v] < 0:
            old[s, e] = 0. * old[s, e] + (state[s, 0, v] - c2v[s, e])
            if not math.isfinite(old[s, e]):
                cuda.atomic.max(status, 1, 1)
    for check in range(thread, len(rows) - 1, stride):
        parity = 0
        for e in range(rows[check], rows[check + 1]):
            parity ^= candidate[s, cols[e]]
        if parity != syndrome[s, check]:
            cuda.atomic.max(status, 0, 1)
    cuda.syncthreads()
    valid = status[0] == 0
    cuda.syncthreads()
    return valid


@cuda.jit(device=True)
def _observe(s, ptr, edges, old, state):
    for v in range(cuda.threadIdx.x, state.shape[2], cuda.blockDim.x):
        post = state[s, 0, v]
        state[s, 2, v] += post
        lo, hi = min(state[s, 3, v], post), max(state[s, 4, v], post)
        for i in range(ptr[v], ptr[v + 1]):
            value = old[s, edges[i]]
            lo, hi = min(lo, value), max(hi, value)
        state[s, 3, v], state[s, 4, v] = lo, hi
    cuda.syncthreads()


@cuda.jit(fastmath=False)
def decode(rows, cols, ptr, edges, prior, syndrome, shot_ids, fixed, seed, method,
           initial, segment, repeats, phase_ends, phase_values, g0, low, high, initialize,
           old, c2v, state, candidate, answer, oscillations, previous, results):
    """Methods 0/1/2/3 are a BP segment, PriorTilt, Relay-BP and BP-SF screening."""
    s, thread, stride = cuda.blockIdx.x, cuda.threadIdx.x, cuda.blockDim.x
    status = cuda.shared.array(2, int32)
    if thread == 0:
        status[1] = 0
    if initialize:
        for e in range(thread, len(cols), stride):
            old[s, e] = prior[cols[e]]
    for v in range(thread, len(prior), stride):
        for f in range(6):
            state[s, f, v] = 0.
        state[s, 0, v], state[s, 1, v] = prior[v], prior[v]
        previous[s, v], oscillations[s, v] = 0, 0
    cuda.syncthreads()
    steps, phase = 0, 0
    valid = False
    for stage in range(repeats + 1):
        if method == 2:
            for e in range(thread, len(cols), stride):
                old[s, e] = prior[cols[e]]
            for v in range(thread, len(prior), stride):
                state[s, 5, v] = (g0 if stage == 0 else libdevice.dadd_rn(
                    low, libdevice.dmul_rn(high-low, _random(seed, shot_ids[s], stage, v))))
        if method == 1 and stage:
            if phase < len(phase_ends) and stage > phase_ends[phase]:
                phase += 1
            pi, c1, c2, theta = (phase_values[phase, 0], phase_values[phase, 1],
                                  phase_values[phase, 2], phase_values[phase, 3])
            for v in range(thread, len(prior), stride):
                offset = 0.
                if state[s, 2, v] < theta * prior[v]:
                    if _random(seed, shot_ids[s], stage, v) < pi:
                        offset = -c1 * state[s, 3, v]
                    else:
                        offset = -c2 * state[s, 4, v]
                state[s, 1, v] = libdevice.dadd_rn(prior[v], offset)
                state[s, 2, v], state[s, 3, v], state[s, 4, v] = 0., 0., 0.
        cuda.syncthreads()
        cap = initial if stage == 0 else segment
        for i in range(cap):
            if method == 2:
                for v in range(thread, len(prior), stride):
                    gamma = state[s, 5, v]
                    state[s, 1, v] = libdevice.dadd_rn(libdevice.dmul_rn(1.-gamma, prior[v]),
                                                       libdevice.dmul_rn(gamma, state[s, 0, v]))
                cuda.syncthreads()
            valid = _sweep(s, rows, cols, ptr, edges, syndrome, fixed, old, c2v, state, candidate, status)
            steps += 1
            if method == 1 and (stage or i >= initial - segment):
                _observe(s, ptr, edges, old, state)
            elif method == 0:
                for v in range(thread, len(prior), stride):
                    if fixed[s, v] < 0:
                        state[s, 2, v] += state[s, 0, v]
            elif method == 3:
                for v in range(thread, len(prior), stride):
                    next_bit = candidate[s, v]
                    oscillations[s, v] += int(next_bit != previous[s, v])
                    previous[s, v] = next_bit
            cuda.syncthreads()
            if valid:
                break
        if valid or stage == 0 or method != 2:
            for v in range(thread, len(prior), stride):
                answer[s, v] = candidate[s, v]
        cuda.syncthreads()
        if valid:
            break
    if thread == 0:
        results[s, 0], results[s, 1], results[s, 2] = int(valid), steps, status[1]
