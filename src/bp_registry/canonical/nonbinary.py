"""Canonical scalar-message BP on mixed-alphabet variables with binary checks."""

from dataclasses import dataclass
import math

import numpy as np
from numba import njit

from bp_registry.check_numerics import minsum_summary, stabilized_log_ratio
from bp_registry.compiled_contracts import immutable_array

_PARITY = np.asarray([i.bit_count() % 2 for i in range(16)], np.uint8)


@njit(cache=True)
def _parity_llr(weight, scores, label, size, limit):
    left, right = 0.0, 0.0
    for state in range(size):
        if _PARITY[state & label]:
            right += weight[state]
        else:
            left += weight[state]
    if left > 0.0 and right > 0.0:
        return math.log(left) - math.log(right)
    # Recenter each half independently if its normalized masses underflowed.
    peaks = np.full(2, -math.inf)
    masses = np.zeros(2)
    for state in range(size):
        b = _PARITY[state & label]
        peaks[b] = max(peaks[b], scores[state])
    if peaks[0] == -math.inf:
        return -limit
    if peaks[1] == -math.inf:
        return limit
    for state in range(size):
        b = _PARITY[state & label]
        masses[b] += math.exp(scores[state] - peaks[b])
    return (peaks[0] - peaks[1]) + (math.log(masses[0]) - math.log(masses[1]))


@njit(cache=True)
def _walsh_in_place(sums, size):
    step = 1
    while step < size:
        for block in range(0, size, 2 * step):
            for state in range(block, block + step):
                a, b = sums[state], sums[state + step]
                sums[state], sums[state + step] = a + b, a - b
        step *= 2


@njit(cache=True)
def _check_update(outgoing, row_ptr, syndrome, epsilon, check, factor, prefix):
    for edge in range(len(outgoing)):
        factor[edge] = math.tanh(outgoing[edge] * 0.5)
    for row in range(len(syndrome)):
        start, end = row_ptr[row], row_ptr[row + 1]
        product = -1.0 if syndrome[row] else 1.0
        for edge in range(start, end):
            prefix[edge] = product
            product *= factor[edge]
        suffix = 1.0
        for edge in range(end - 1, start - 1, -1):
            check[edge] = stabilized_log_ratio(prefix[edge] * suffix, epsilon)
            suffix *= factor[edge]


@njit(cache=True)
def _minsum_check(outgoing, row_ptr, syndrome, limit, alpha, beta, check):
    for row in range(len(syndrome)):
        start, end = row_ptr[row], row_ptr[row + 1]
        first, second, minimum_edge, negatives = minsum_summary(outgoing, start, end)
        for edge in range(start, end):
            value = outgoing[edge]
            excluded_minimum = second if edge == minimum_edge else first
            magnitude = limit if end - start == 1 else max(0., alpha * excluded_minimum - beta)
            negative = (negatives - int(value < 0.0) + int(syndrome[row])) % 2
            check[edge] = -magnitude if negative else magnitude


@njit(cache=True)
def _variables(vptr, vedge, labels, sizes, priors, check, candidate,
               outgoing, posterior, limit, project, state_llrs):
    weight = np.empty(16, np.float64)
    label_sum = np.zeros(16, np.float64)
    projections = np.empty(16, np.float64)
    score = np.empty(16, np.float64)
    for v in range(len(sizes)):
        start, end = vptr[v], vptr[v + 1]
        size = sizes[v]
        if size == 2:
            prior = priors[v, 0] - priors[v, 1]
            if not math.isfinite(prior):
                prior = math.copysign(limit, prior)
            belief = prior
            for k in range(start, end):
                belief += check[vedge[k]]
            candidate[v] = int(belief < 0)
            if state_llrs:
                posterior[v, 0] = belief
            if project:
                for k in range(start, end):
                    edge = vedge[k]
                    outgoing[edge] = belief - check[edge]
            continue
        label_sum[:] = 0.0
        present = 0
        for k in range(start, end):
            edge = vedge[k]
            label = labels[edge]
            label_sum[label] += check[edge]
            present |= 1 << label
        _walsh_in_place(label_sum, size)
        score[0] = priors[v, 0]
        best = 0
        for state in range(1, size):
            score[state] = priors[v, state] - (label_sum[0] - label_sum[state]) * 0.5
            if score[state] > score[best]:
                best = state
        candidate[v] = best
        if project or state_llrs:
            for state in range(size):
                weight[state] = math.exp(score[state] - score[best])
        if project:
            for label in range(1, size):
                if present & (1 << label):
                    projections[label] = _parity_llr(weight, score, label, size, limit)
            for k in range(start, end):
                edge = vedge[k]
                outgoing[edge] = projections[labels[edge]] - check[edge]
        if state_llrs:
            for bit in range(4):
                if 1 << bit < size:
                    posterior[v, bit] = _parity_llr(weight, score, 1 << bit, size, limit)


@njit(cache=True)
def _matches(row_ptr, variables, labels, target, states):
    for row in range(len(target)):
        parity = 0
        for edge in range(row_ptr[row], row_ptr[row + 1]):
            parity ^= _PARITY[states[variables[edge]] & labels[edge]]
        if parity != target[row]:
            return False
    return True


@njit(cache=True, nogil=True)
def _decode(row_ptr, variables, labels, vptr, vedge, sizes, priors,
            syndrome, max_iterations, epsilon, initial, posterior_on_failure,
            minsum, damping, alpha, beta):
    candidate = np.zeros(len(sizes), np.uint8)
    posterior = np.zeros((len(sizes), 4), np.float64)
    if not np.any(syndrome):
        return candidate, 0, True, posterior
    outgoing = initial.copy()
    check = np.empty(len(labels), np.float64)
    factors, prefix = np.empty_like(check), np.empty_like(check)
    limit = math.log1p(1.0 - epsilon) - math.log(epsilon)
    previous = np.empty_like(outgoing) if damping else np.empty(0, np.float64)
    for it in range(1, max_iterations + 1):
        if minsum:
            _minsum_check(outgoing, row_ptr, syndrome, limit, alpha, beta, check)
        else:
            _check_update(outgoing, row_ptr, syndrome, epsilon, check, factors, prefix)
        project = it < max_iterations
        if damping and project:
            previous[:] = outgoing
        _variables(vptr, vedge, labels, sizes, priors, check, candidate,
                   outgoing, posterior, limit, project, False)
        if _matches(row_ptr, variables, labels, syndrome, candidate):
            return candidate, it, True, posterior
        if damping and project:
            for edge in range(len(outgoing)):
                outgoing[edge] = (1. - damping) * outgoing[edge] + damping * previous[edge]
    if posterior_on_failure:
        _variables(vptr, vedge, labels, sizes, priors, check, candidate,
                   outgoing, posterior, limit, False, True)
    return candidate, max_iterations, False, posterior


@njit(cache=True, nogil=True)
def _decode_caps(row_ptr, variables, labels, vptr, vedge, sizes, priors,
                 syndrome, caps, epsilon, initial, minsum, damping, alpha, beta):
    candidates = np.zeros((len(caps), len(sizes)), np.uint8)
    sweeps = np.zeros(len(caps), np.int64)
    valid = np.zeros(len(caps), np.bool_)
    if not np.any(syndrome):
        valid[:] = True
        return candidates, sweeps, valid
    candidate = np.zeros(len(sizes), np.uint8)
    posterior = np.zeros((len(sizes), 4), np.float64)
    outgoing = initial.copy()
    check = np.empty(len(labels), np.float64)
    factors, prefix = np.empty_like(check), np.empty_like(check)
    limit = math.log1p(1.0 - epsilon) - math.log(epsilon)
    previous = np.empty_like(outgoing) if damping else np.empty(0, np.float64)
    index = 0
    for it in range(1, caps[-1] + 1):
        if minsum:
            _minsum_check(outgoing, row_ptr, syndrome, limit, alpha, beta, check)
        else:
            _check_update(outgoing, row_ptr, syndrome, epsilon, check, factors, prefix)
        project = it < caps[-1]
        if damping and project:
            previous[:] = outgoing
        _variables(vptr, vedge, labels, sizes, priors, check, candidate,
                   outgoing, posterior, limit, project, False)
        converged = _matches(row_ptr, variables, labels, syndrome, candidate)
        if converged:
            for j in range(index, len(caps)):
                candidates[j] = candidate
                sweeps[j] = it
                valid[j] = True
            break
        if it == caps[index]:
            candidates[index] = candidate
            sweeps[index] = it
            index += 1
        if damping and project:
            for edge in range(len(outgoing)):
                outgoing[edge] = (1. - damping) * outgoing[edge] + damping * previous[edge]
    return candidates, sweeps, valid


@dataclass(frozen=True, slots=True)
class NonbinaryBpResult:
    candidate: np.ndarray
    iterations: int
    converged: bool
    posterior_bit_llr: np.ndarray | None
    check_messages: int
    variable_messages: int


@dataclass(frozen=True, slots=True)
class NonbinaryBpControls:
    """Check rule and V2C damping for the shared mixed-alphabet sweep."""

    rule: str = "sum-product"
    damping: float = 0.0
    alpha: float = 1.0
    beta: float = 0.0

    def __post_init__(self):
        if self.rule not in {"sum-product", "min-sum"}:
            raise ValueError("unknown mixed-alphabet check rule")
        if not all(math.isfinite(v) for v in (self.damping, self.alpha, self.beta)):
            raise ValueError("finite BP controls required")
        if not (0 <= self.damping < 1 and 0 < self.alpha <= 2 and 0 <= self.beta <= 25):
            raise ValueError("BP controls outside supported bounds")
        if self.rule == "sum-product" and (self.alpha != 1 or self.beta != 0):
            raise ValueError("scale and offset require min-sum")


class CompiledNonbinaryBP:
    """Mixed 2/4/8/16-state scalar-message flooding on a fixed circuit graph."""

    def __init__(self, model, *, epsilon=1e-12, controls=NonbinaryBpControls()):
        if not 0 < epsilon < 0.5:
            raise ValueError("invalid unary check convention")
        if not isinstance(controls, NonbinaryBpControls):
            raise TypeError("explicit mixed-alphabet BP controls required")
        self.model, self.epsilon = model, float(epsilon)
        self.controls = controls
        self.ranks = np.asarray([c.rank for c in model.columns], np.int64)
        sizes = 1 << self.ranks
        variables, detectors = len(sizes), model.detector_count
        rows = [[] for _ in range(detectors)]
        log_mass = np.full((variables, 16), -math.inf)
        for v, group in enumerate(model.columns):
            labels = {}
            for bit, axis in enumerate(group.basis):
                for detector in axis:
                    if detector < detectors:
                        labels[detector] = labels.get(detector, 0) | (1 << bit)
            for detector, label in labels.items():
                rows[detector].append((v, label))
            with np.errstate(divide="ignore"):
                log_mass[v, :sizes[v]] = np.log(group.probabilities)
        flat = [edge for row in rows for edge in row]
        reversed_edges = [[] for _ in range(variables)]
        for e, (v, _) in enumerate(flat):
            reversed_edges[v].append(e)
        self._row_ptr = np.asarray([0, *np.cumsum(list(map(len, rows)))], np.int64)
        self._variables = np.asarray([v for v, _ in flat], np.int64)
        self._labels = np.asarray([label for _, label in flat], np.uint8)
        self._vptr = np.asarray([0, *np.cumsum(list(map(len, reversed_edges)))], np.int64)
        self._vedge = np.asarray([e for edges in reversed_edges for e in edges], np.int64)
        self._sizes, self._log_mass = sizes, log_mass
        self.h, self.observables = model.binary_image()
        self._active_bits = np.arange(4) < self.ranks[:, np.newaxis]
        check = np.zeros(len(flat), np.float64)
        initial = np.empty_like(check)
        _variables(self._vptr, self._vedge, self._labels, sizes, log_mass, check,
                   np.empty(variables, np.uint8), initial, np.empty((variables, 4)),
                   math.log1p(1 - epsilon) - math.log(epsilon), True, False)
        self._initial = immutable_array(initial, np.float64)
        self.edge_count = len(flat)

    def decode(self, syndrome, *, max_iterations=100, posterior_on_failure=False):
        s = np.asarray(syndrome)
        if (s.shape != (self.model.detector_count,) or s.dtype.kind not in "bui"
                or np.any((s != 0) & (s != 1))):
            raise ValueError("a binary detector vector is required")
        if type(max_iterations) is not int or max_iterations < 1:
            raise ValueError("a positive sweep ceiling is required")
        candidate, sweeps, valid, posterior = _decode(
            self._row_ptr, self._variables, self._labels, self._vptr, self._vedge,
            self._sizes, self._log_mass, np.ascontiguousarray(s, dtype=np.uint8),
            max_iterations, self.epsilon, self._initial, posterior_on_failure,
            self.controls.rule == "min-sum", self.controls.damping,
            self.controls.alpha, self.controls.beta)
        prior_messages = int(sweeps > 0)
        variable_updates = min(sweeps, max_iterations - 1) if sweeps else 0
        return NonbinaryBpResult(candidate, sweeps, valid,
            posterior[self._active_bits] if posterior_on_failure and not valid else None,
            self.edge_count * sweeps, self.edge_count * (prior_messages + variable_updates))

    def decode_at_caps(self, syndrome, caps):
        """Decode one flooding trajectory at strictly increasing sweep ceilings."""
        s = np.asarray(syndrome)
        if (s.shape != (self.model.detector_count,) or s.dtype.kind not in "bui"
                or np.any((s != 0) & (s != 1))):
            raise ValueError("a binary detector vector is required")
        caps = tuple(caps)
        if (not caps or any(type(cap) is not int or cap < 1 for cap in caps)
                or any(a >= b for a, b in zip(caps, caps[1:]))):
            raise ValueError("strictly increasing positive sweep ceilings are required")
        candidates, sweeps, valid = _decode_caps(
            self._row_ptr, self._variables, self._labels, self._vptr, self._vedge,
            self._sizes, self._log_mass, np.ascontiguousarray(s, dtype=np.uint8),
            np.asarray(caps, dtype=np.int64), self.epsilon, self._initial,
            self.controls.rule == "min-sum", self.controls.damping,
            self.controls.alpha, self.controls.beta)
        results = []
        for candidate, steps, converged, cap in zip(candidates, sweeps, valid, caps):
            steps = int(steps)
            updates = int(steps > 0) + (min(steps, cap - 1) if steps else 0)
            results.append(NonbinaryBpResult(candidate.copy(), steps, bool(converged), None,
                                              self.edge_count * steps, self.edge_count * updates))
        return tuple(results)

    def expand(self, states):
        """Expand compact states into contiguous basis-bit coordinates."""
        c = np.asarray(states)
        if c.shape != self._sizes.shape or c.dtype.kind not in "bui" or np.any(c < 0) or np.any(c >= self._sizes):
            raise ValueError("invalid mixed-alphabet state vector")
        return ((c[:, None] >> np.arange(4)) & 1)[self._active_bits].astype(np.uint8)

    def predict(self, states):
        return (self.observables @ self.expand(states)) & 1
