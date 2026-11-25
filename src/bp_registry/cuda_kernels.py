"""CUDA realization of the float64 flooding contract; one block per shot.

Check/variable reductions retain canonical edge order. No floating point atomics
or fast math are used. Only integer status flags are reduced across threads.
"""
import math
from numba import cuda, config, int32, float32, float64
from .check_numerics import stable_boxplus, stabilized_log_ratio
from numba.cuda import libdevice

_boxplus = cuda.jit(device=True)(stable_boxplus)
_log_ratio = cuda.jit(device=True)(stabilized_log_ratio)
if config.ENABLE_CUDASIM:
    import numpy as np
    _rint = np.rint
else:
    _rint = libdevice.rint


@cuda.jit(device=True)
def _round_value(value, format_code, scale):
    # The same boundaries as resolution.round_message, using CUDA rint.
    if format_code == 2:
        return value
    if format_code == 1:
        bound = 3.4028234663852886e38
        return float64(float32(min(bound, max(-bound, value))))
    if format_code == 0:
        clipped = min(65504.0, max(-65504.0, value))
        if clipped == 0.0:
            return clipped
        absolute = abs(clipped)
        step = 2.0 ** -24 if absolute < 2.0 ** -14 else math.ldexp(1.0, math.frexp(absolute)[1] - 11)
        return math.copysign(_rint(absolute / step) * step, clipped)
    bits = 8 if format_code == 3 else 16 if format_code == 4 else 32
    bound = ((1 << (bits - 1)) - 1) / scale
    return min(bound, max(-bound, _rint(value * scale) / scale))



@cuda.jit(device=True)
def _clip(value, cap):
    return min(cap, max(-cap, value))


@cuda.jit(device=True)
def _ordered_boxplus(a, b, cap):
    small, large = min(abs(a), abs(b)), max(abs(a), abs(b))
    correction = math.log1p(math.exp(-(small + large))) - math.log1p(math.exp(-(large - small)))
    return _clip((-1.0 if a * b < 0.0 else 1.0) * (small + correction), cap)


@cuda.jit(device=True)
def _logaddexp(a, b):
    return max(a, b) + math.log1p(math.exp(-abs(a - b)))


@cuda.jit(device=True)
def _decision(x, y, z, code):
    if code == 2:
        best, result = 0.0, 0
        if x < best:
            best, result = x, 1
        if y < best:
            best, result = y, 2
        if z < best:
            result = 3
        return result
    if x > 0 and y > 0 and z > 0:
        return 0
    if code == 0:
        return 1 if x <= y and x <= z else 2 if y <= z else 3
    return 1 if x < y and x < z else 3 if z < x and z < y else 2


@cuda.jit(device=True)
def _finite(value, status):
    if not math.isfinite(value):
        cuda.atomic.max(status, 1, 1)
        return 0.0
    return value



@cuda.jit(device=True)
def _sweep(shot, rows, var_ptr, var_edges, variables, labels, prior, syndromes,
           check_mode, old_weight, fresh_weight, alpha, beta, epsilon, decision_code,
           format_code, scale, scope, check_cap, clip_v2c, mbp4_alpha,
           old, comm, prefix, c2v, beliefs, candidates, status):
    tid, stride = cuda.threadIdx.x, cuda.blockDim.x
    n, states, edges = prior.shape[0], prior.shape[1], len(variables)
    bits = 8 if format_code == 3 else 16 if format_code == 4 else 32
    bound = ((1 << (bits - 1)) - 1) / scale if format_code >= 3 else math.inf
    for e in range(tid, edges, stride):
        if states == 1:
            projected = old[shot, e, 0]
        else:
            x, y, z = old[shot, e, 0], old[shot, e, 1], old[shot, e, 2]
            label = labels[e]
            if label == 1:
                commute, anti = _logaddexp(0.0, -x), _logaddexp(-y, -z)
            elif label == 2:
                commute, anti = _logaddexp(0.0, -y), _logaddexp(-x, -z)
            else:
                commute, anti = _logaddexp(0.0, -z), _logaddexp(-x, -y)
            projected = (_clip(_clip(commute, check_cap) - _clip(anti, check_cap), check_cap)
                         if check_mode == 3 else commute - anti)
        projected = _finite(projected, status)
        if states == 3 and format_code != 2:
            projected = _round_value(projected, format_code, scale)
        if check_mode == 2:
            projected = (1.0 if projected > 40.0 else -1.0 if projected < -40.0
                         else math.tanh(projected / 2.0))
        comm[shot, e] = projected
    cuda.syncthreads()
    for check in range(tid, len(rows) - 1, stride):
        start, stop = rows[check], rows[check + 1]
        if check_mode == 0:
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
                magnitude = min(bound, second if e == minimum else first)
                if stop - start == 1 and format_code < 3:
                    magnitude = 23.7189981105
                value = alpha * max(0.0, magnitude - beta)
                if (int(syndromes[shot, check]) + negatives - int(comm[shot, e] < 0)) % 2:
                    value = -value
                c2v[shot, e] = _round_value(_finite(value, status), format_code, scale)
        elif check_mode == 2:
            for e in range(start, stop):
                product = -1.0 if syndromes[shot, check] else 1.0
                for other in range(start, stop):
                    if other != e:
                        product *= comm[shot, other]
                value = _finite(_log_ratio(product, epsilon, False), status)
                c2v[shot, e] = min(check_cap, max(-check_cap, value))
        elif check_mode == 3:
            for e in range(start, stop):
                message, first = check_cap, True
                for other in range(start, stop):
                    if other != e:
                        neighbor = comm[shot, other]
                        message = neighbor if first else _ordered_boxplus(message, neighbor, check_cap)
                        first = False
                c2v[shot, e] = -message if syndromes[shot, check] else message
        else:
            accumulated = math.inf
            for e in range(start, stop):
                prefix[shot, e] = accumulated
                accumulated = _boxplus(accumulated, comm[shot, e])
            suffix = math.inf
            for e in range(stop - 1, start - 1, -1):
                value = (math.log1p(1.0 - epsilon) - math.log(epsilon) if stop - start == 1
                         else _boxplus(prefix[shot, e], suffix))
                c2v[shot, e] = _round_value(_finite(-value if syndromes[shot, check] else value, status),
                                            format_code, scale)
                suffix = _boxplus(comm[shot, e], suffix)
    cuda.syncthreads()
    for v in range(tid, n, stride):
        for state in range(states):
            prior_value = prior[v, state]
            value = 0.0 if mbp4_alpha > 0.0 else prior_value
            for position in range(var_ptr[v], var_ptr[v + 1]):
                e = var_edges[position]
                if states == 1 or labels[e] != state + 1:
                    value += c2v[shot, e]
            if mbp4_alpha > 0.0:
                value = _clip(_finite(prior_value + value / mbp4_alpha, status), check_cap)
            value = _finite(value, status)
            beliefs[shot, v, state] = _round_value(value, format_code, scale) if scope == 2 else value
        candidates[shot, v] = int(beliefs[shot, v, 0] <= 0 if clip_v2c else beliefs[shot, v, 0] < 0) if states == 1 else _decision(
            beliefs[shot, v, 0], beliefs[shot, v, 1], beliefs[shot, v, 2], decision_code)
    cuda.syncthreads()
    for e in range(tid, edges, stride):
        v = variables[e]
        for state in range(states):
            proposal = beliefs[shot, v, state]
            if states == 1 or labels[e] != state + 1:
                proposal -= c2v[shot, e]
            proposal = _finite(proposal, status)
            round_v2c = states == 1 or scope >= 1
            if round_v2c:
                proposal = _round_value(proposal, format_code, scale)
            updated = _finite(old_weight * old[shot, e, state] + fresh_weight * proposal, status)
            if mbp4_alpha > 0.0:
                updated = _clip(updated, check_cap)
            elif clip_v2c:
                updated = _clip(updated, 25.0)
            old[shot, e, state] = _round_value(updated, format_code, scale) if round_v2c else updated
    cuda.syncthreads()


@cuda.jit
def flooding(rows, var_ptr, var_edges, variables, labels, prior, syndromes,
             max_iterations, min_sum, old_weight, fresh_weight, alpha, beta,
             epsilon, decision_code, shortcut, stop_on_convergence,
             format_code, scale, scope,
             old, comm, prefix, c2v, beliefs, candidates, iterations, valid, failures,
             mode_override=-1, check_cap=math.inf, mbp4_alpha=0.0):
    shot, tid, stride = cuda.blockIdx.x, cuda.threadIdx.x, cuda.blockDim.x
    n, states, edges = prior.shape[0], prior.shape[1], len(variables)
    status = cuda.shared.array(2, int32)
    if tid == 0:
        status[0], status[1] = 0, 0
        iterations[shot] = 0
    for v in range(tid, n, stride):
        x = _round_value(prior[v, 0], format_code, scale) if scope == 2 else prior[v, 0]
        if states == 1:
            candidates[shot, v] = int(x < 0)
        else:
            y = _round_value(prior[v, 1], format_code, scale) if scope == 2 else prior[v, 1]
            z = _round_value(prior[v, 2], format_code, scale) if scope == 2 else prior[v, 2]
            candidates[shot, v] = _decision(x, y, z, decision_code)
    for e in range(tid, edges, stride):
        for state in range(states):
            value = prior[variables[e], state]
            old[shot, e, state] = _round_value(value, format_code, scale) if states == 1 or scope >= 1 else value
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
        _sweep(shot, rows, var_ptr, var_edges, variables, labels, prior, syndromes,
               mode_override if mode_override >= 0 else (0 if min_sum else 1),
               old_weight, fresh_weight, alpha, beta, epsilon, decision_code,
               format_code, scale, scope, check_cap, False, mbp4_alpha,
               old, comm, prefix, c2v, beliefs, candidates, status)


@cuda.jit(device=True)
def _most_likely(x, y, z):
    maximum = max(0.0, -x, -y, -z)
    wi = math.exp(-maximum)
    wx, wy, wz = math.exp(-x - maximum), math.exp(-y - maximum), math.exp(-z - maximum)
    total = ((wi + wx) + wy) + wz
    # Compare the normalized values in the same I/X/Y/Z order as the CPU.
    best = 1.0 / total
    state = 0 if wi / total == best else 1 if wx / total == best else 2 if wy / total == best else 3
    return best, state


@cuda.jit
def decimation(rows, var_ptr, var_edges, variables, labels, prior, syndromes,
               sweeps_per_round, round_limit, old_weight, check_cap, epsilon,
               fixation_llr, negative_fixation_llr, order, gap, draws,
               old, comm, prefix, c2v, beliefs, candidates, live_priors, eligible, lineage, stats):
    shot, tid, stride = cuda.blockIdx.x, cuda.threadIdx.x, cuda.blockDim.x
    n, states = prior.shape
    status = cuda.shared.array(2, int32)
    best_rank = cuda.shared.array(128, float64)
    best_node = cuda.shared.array(128, int32)
    best_state = cuda.shared.array(128, int32)
    if tid == 0:
        status[0], status[1] = 0, 0
    cuda.syncthreads()
    for v in range(tid, n, stride):
        candidates[shot, v] = 0
    for check in range(tid, len(rows) - 1, stride):
        if syndromes[shot, check]:
            cuda.atomic.max(status, 0, 1)
    cuda.syncthreads()
    if status[0] == 0:
        if tid == 0:
            stats[shot, 0], stats[shot, 1], stats[shot, 2], stats[shot, 3], stats[shot, 4] = 1, 0, 0, 0, 0
        return
    for v in range(tid, n, stride):
        eligible[shot, v] = True
        for state in range(states):
            live_priors[shot, v, state] = prior[v, state]
    for e in range(tid, len(variables), stride):
        for state in range(states):
            old[shot, e, state] = prior[variables[e], state]
    cuda.syncthreads()
    for round_index in range(round_limit):
        for _ in range(sweeps_per_round):
            _sweep(shot, rows, var_ptr, var_edges, variables, labels, live_priors[shot], syndromes,
                   2, old_weight, 1.0 - old_weight, 1.0, 0.0, epsilon, 1,
                   2, 1, 1, check_cap, states == 1, 0.0, old, comm, prefix, c2v, beliefs, candidates, status)
        if tid == 0:
            status[0] = 0
        cuda.syncthreads()
        for check in range(tid, len(rows) - 1, stride):
            parity = 0
            for e in range(rows[check], rows[check + 1]):
                call = candidates[shot, variables[e]]
                parity ^= int(call != 0 and (states == 1 or call != labels[e]))
            if parity != syndromes[shot, check]:
                cuda.atomic.max(status, 0, 1)
        cuda.syncthreads()
        success, failed = status[0] == 0, status[1] != 0
        if success or failed:
            if tid == 0:
                stats[shot, 0] = int(success)
                stats[shot, 1] = (round_index + 1) * sweeps_per_round
                stats[shot, 2] = round_index + 1
                stats[shot, 3], stats[shot, 4] = round_index, int(failed)
            return
        rank, node, state_value = -1.0, n, 0
        for v in range(tid, n, stride):
            if eligible[shot, v]:
                if states == 1:
                    x = beliefs[shot, v, 0]
                    score, decision = abs(x), int(x <= 0.0)
                else:
                    score, decision = _most_likely(beliefs[shot, v, 0], beliefs[shot, v, 1], beliefs[shot, v, 2])
                if score > rank:
                    rank, node, state_value = score, v, decision
        best_rank[tid], best_node[tid], best_state[tid] = rank, node, state_value
        cuda.syncthreads()
        if tid == 0:
            for t in range(1, stride):
                if best_rank[t] > rank or (best_rank[t] == rank and best_node[t] < node):
                    rank, node, state_value = best_rank[t], best_node[t], best_state[t]
            if order != 0:
                threshold = -1.0 if order == 1 else rank - gap
                count = 0
                for v in range(n):
                    count += int(eligible[shot, v] and abs(beliefs[shot, v, 0]) >= threshold)
                pick = min(count - 1, int(draws[shot, round_index] * count))
                for v in range(n):
                    if eligible[shot, v] and abs(beliefs[shot, v, 0]) >= threshold:
                        if pick == 0:
                            node, state_value = v, int(beliefs[shot, v, 0] <= 0.0)
                            break
                        pick -= 1
            lineage[shot, round_index] = 4 * node + state_value
            eligible[shot, node] = False
            for state in range(states):
                if states == 1:
                    value = fixation_llr if state_value == 0 else negative_fixation_llr
                elif state_value == 0:
                    value = fixation_llr
                else:
                    value = negative_fixation_llr if state + 1 == state_value else 0.0
                live_priors[shot, node, state] = value
        cuda.syncthreads()
    if tid == 0:
        stats[shot, 0], stats[shot, 1], stats[shot, 2] = 0, round_limit * sweeps_per_round, round_limit
        stats[shot, 3], stats[shot, 4] = round_limit, 0
