"""Single-assignment affine parity ensembles on binary circuit DEMs."""

from dataclasses import dataclass

import numpy as np
from numba import njit, prange

from bp_registry.canonical.compiled import _candidate_matches
from bp_registry.canonical.prior_tilt import indexed_uniform
from .advanced_minsum import segment
from .asced import AscedSpec, CpuSegment, WorkingGraph, _echelon, original_matrix


RULES = ("zero", "posterior", "history", "history-least", "tilted", "enumerate")


@dataclass(frozen=True)
class SoftAffineSpec:
    """Choose one affine assignment per group, except for the exhaustive control."""

    weights: tuple[int, ...] = (2, 2)
    groups: int = 8
    rule: str = "posterior"
    first_sweep: int = 1
    interval: int = 1
    iterations: int = 60
    damping: float = .2
    alpha: float = .9
    beta: float = .15
    support_order: str = "uncertain"
    seed: int = 251125

    def __post_init__(self):
        if (not isinstance(self.weights, tuple) or not 1 <= len(self.weights) <= 8
                or any(type(w) is not int or not 1 <= w <= 16 for w in self.weights)):
            raise ValueError("provide one to eight affine row weights between one and sixteen")
        if self.rule not in RULES or self.support_order not in ("uncertain", "positive"):
            raise ValueError("unknown affine decision or support order")
        if (type(self.groups) is not int or not 1 <= self.groups <= 64
                or type(self.first_sweep) is not int or self.first_sweep < 1
                or type(self.interval) is not int or self.interval < 0
                or type(self.seed) is not int or not 0 <= self.seed < 2**63 - 1):
            raise ValueError("invalid graph count, fixing schedule, or seed")
        AscedSpec(iterations=self.iterations, alpha=self.alpha, beta=self.beta, damping=self.damping)
        last_fix = self.first_sweep + (len(self.weights) - 1) * self.interval
        if self.rule not in ("zero", "enumerate") and last_fix >= self.iterations:
            raise ValueError("leave at least one sweep after all auxiliary bits are fixed")

    @property
    def path_count(self):
        return self.groups * ((1 << len(self.weights)) if self.rule == "enumerate" else 1)


def joint_free_coordinates(model):
    """Nonpivot columns of [detectors; observables] restricted to detector-connected faults."""
    pivots = _echelon(model)
    for observable in model.observable_matrix:
        value = sum(1 << int(c) for c in np.flatnonzero(observable))
        while value:
            pivot = (value & -value).bit_length() - 1
            if pivot not in pivots:
                pivots[pivot] = value
                break
            value ^= pivots[pivot]
    free = np.bincount(model.variables, minlength=model.table.variable_count) > 0
    free[list(pivots)] = False
    return np.flatnonzero(free)


@njit(cache=True)
def _graph(rows, cols, cuts, support, n, augmented):
    delta = len(cuts) - 1
    ptr = np.empty(len(rows) + delta, np.int64)
    ptr[:len(rows)] = rows
    variables = np.empty(len(cols) + cuts[-1] + delta * augmented, np.int64)
    variables[:len(cols)] = cols
    edge = len(cols)
    for bit in range(delta):
        for i in range(cuts[bit], cuts[bit + 1]):
            variables[edge] = support[i]
            edge += 1
        if augmented:
            variables[edge] = n + bit
            edge += 1
        ptr[len(rows) + bit] = edge
    return ptr, variables


@njit(cache=True)
def _fixing_score(rule, current, total, low, high, count, seed, shot, stage, bit):
    if rule == 1:
        return current
    score = total / count
    if rule == 4 and low < 0. < high and abs(score) < .5 * max(-low, high):
        # Adapt the positive and negative extrema offsets to a zero-prior bit.
        score += .5 * (-low if indexed_uniform(seed, shot, stage, bit) < .5 else -high)
    return score


@njit(cache=True)
def _path(rows, cols, prior, syndrome, n, delta, rule, assignment,
          cap, first, interval, kernel, seed, shot, group):
    fixed = np.full(len(prior), -1, np.int8)
    incoming = prior[cols].copy()
    start = prior.copy()
    gamma = np.zeros_like(prior)
    bits = np.zeros(delta, np.int8)
    times = np.zeros(delta, np.int16)
    if rule == 0 or rule == 5:
        for bit in range(delta):
            bits[bit] = (assignment >> bit) & 1
            syndrome[len(syndrome) - delta + bit] = bits[bit]
        result = segment(rows, cols, prior, syndrome, fixed, incoming, start, gamma, cap, False, kernel)
        return result[0], result[4], result[5], 2 * result[5] * result[6], bits, times
    total, low, high = np.zeros(delta), np.zeros(delta), np.zeros(delta)
    fixed_count, count, next_fix, updates = 0, 0, first, 0
    for done in range(1, cap):
        result = segment(rows, cols, prior, syndrome, fixed, incoming, start, gamma, 1, False, kernel)
        current = result[1][n:]
        incoming, start = result[3], result[1]
        updates += 2 * result[6]
        count += 1
        for bit in range(delta):
            total[bit] += current[bit]
            low[bit] = min(low[bit], current[bit])
            high[bit] = max(high[bit], current[bit])
        if done != next_fix:
            continue
        while fixed_count < delta:
            selected, chosen = -1, 0.
            rank = -np.inf
            for bit in range(delta):
                if fixed[n + bit] >= 0:
                    continue
                score = _fixing_score(rule, current[bit], total[bit], low[bit], high[bit],
                                      count, seed, shot, group * 32768 + done, bit)
                priority = -abs(score) if rule == 3 else abs(score)
                if priority > rank:
                    selected, chosen, rank = bit, score, priority
            bits[selected] = int(chosen < 0.)
            times[selected] = done
            fixed[n + selected] = bits[selected]
            fixed_count += 1
            if interval:
                break
        if fixed_count == delta:
            candidate = result[0]
            candidate[n:] = bits
            if _candidate_matches(rows, cols, candidate, syndrome):
                return candidate[:n], True, done, updates, bits, times
            tail = segment(rows, cols, prior, syndrome, fixed, incoming, start, gamma,
                           cap - done, False, kernel)
            return tail[0][:n], tail[4], done + tail[5], updates + 2 * tail[5] * tail[6], bits, times
        total[:] = 0.
        low[:] = 0.
        high[:] = 0.
        count = 0
        next_fix += interval
    raise ValueError("fixing did not finish within validated budget")


@njit(cache=True, parallel=True)
def _bank(rows, cols, original_prior, targets, supports, cuts, rule, cap, first, interval, controls, seed, ids):
    shots, groups = supports.shape[:2]
    n, delta = len(original_prior), len(cuts) - 1
    branches = (1 << delta) if rule == 5 else 1
    augmented = rule != 0 and rule != 5
    prior = np.zeros(n + delta * augmented)
    prior[:n] = original_prior
    candidates = np.zeros((shots, n), np.uint8)
    winners = np.full(shots, -1, np.int16)
    work = np.zeros((shots, 3), np.int64)
    assignments = np.zeros((shots, groups * branches, delta), np.int8)
    fix_times = np.zeros((shots, groups * branches, delta), np.int16)
    path_work = np.zeros((shots, groups * branches, 3), np.int64)
    for shot in prange(shots):
        best = np.inf
        for group in range(groups):
            ptr, variables = _graph(rows, cols, cuts, supports[shot, group], n, augmented)
            for branch in range(branches):
                path = group * branches + branch
                candidate, valid, sweeps, updates, bits, times = _path(
                    ptr, variables, prior, targets[shot].copy(), n, delta, rule, branch,
                    cap, first, interval, controls.copy(), seed, ids[shot], group)
                assignments[shot, path] = bits
                fix_times[shot, path] = times
                path_work[shot, path, 0] = valid
                path_work[shot, path, 1] = sweeps
                path_work[shot, path, 2] = updates
                work[shot, 1] += sweeps
                work[shot, 2] += updates
                if valid:
                    cost = np.dot(candidate.astype(np.float64), original_prior)
                    if cost < best:
                        best = cost
                        winners[shot] = path
                        candidates[shot] = candidate
                        work[shot, 0] = 1
    return candidates, winners, work, assignments, fix_times, path_work


@dataclass(frozen=True)
class SoftAffineResult:
    candidate: np.ndarray
    winner: np.ndarray
    work: np.ndarray
    stalled: np.ndarray
    supports: np.ndarray
    assignments: np.ndarray
    fix_times: np.ndarray
    path_work: np.ndarray


class SoftCircuitAsced:
    """Probe the measured checks, then run independent affine parity groups."""

    def __init__(self, model, *, family="xor", redundancy=.5):
        self.model = model
        self.original = original_matrix(model)
        self.free = joint_free_coordinates(model)
        base = WorkingGraph(model, AscedSpec(groups=0))
        self.working = base if family == "original" else WorkingGraph(
            model, AscedSpec(family=family, redundancy=redundancy, groups=0))
        self.probe = CpuSegment(base, model.prior_llrs, 0)
        self.root_candidate = (model.prior_llrs <= 0.).astype(np.uint8)
        self.root_target = (self.original @ self.root_candidate) & 1

    def decode(self, detectors, spec=SoftAffineSpec(), *, shot_ids=None):
        shots = np.asarray(detectors)
        n = self.original.shape[1]
        if (shots.ndim != 2 or not len(shots) or shots.shape[1] != self.original.shape[0]
                or shots.dtype.kind not in "biu" or np.any((shots != 0) & (shots != 1))):
            raise ValueError("expected a nonempty binary detector batch")
        ids = np.arange(len(shots), dtype=np.int64) if shot_ids is None else np.asarray(shot_ids)
        if ids.shape != (len(shots),) or ids.dtype.kind not in "iu" or np.any(ids < 0) or np.any(ids >= 2**63 - 1):
            raise ValueError("expected one nonnegative policy shot identity per sample")
        cuts = np.r_[0, np.cumsum(spec.weights)]
        if spec.groups * cuts[-1] > len(self.free):
            raise ValueError("insufficient free detector-connected coordinates for disjoint affine groups")
        target = np.ascontiguousarray(shots ^ self.model.syndrome_bias, np.uint8)
        candidate = np.broadcast_to(self.root_candidate, (len(shots), n)).copy()
        work = np.zeros((len(shots), 3), np.int64)
        work[:, 0] = np.all(self.root_target == target, axis=1)
        probe = np.flatnonzero(work[:, 0] == 0)
        if len(probe):
            fixed = np.full((len(probe), n), -1, np.int8)
            candidate[probe], posterior, root_work = self.probe.run(
                target[probe], fixed, 40, (0., 1., 0.), posterior=True)
            work[probe] = root_work[:, :3]
            failed = root_work[:, 0] == 0
            stalled, posterior = probe[failed], posterior[failed]
        else:
            stalled, posterior = probe, np.empty((0, n))
        winner = np.full(len(shots), -1, np.int16)
        support = np.empty((0, spec.groups, cuts[-1]), np.int64)
        bits = np.empty((0, spec.path_count, len(spec.weights)), np.int8)
        times = np.empty(bits.shape, np.int16)
        path_work = np.empty((0, spec.path_count, 3), np.int64)
        if len(stalled):
            residual = target[stalled] ^ ((self.original @ candidate[stalled].T).T & 1)
            near = ((self.original.T @ residual.T.astype(np.int32)).T[:, self.free] > 0)
            beliefs = posterior[:, self.free]
            ranking = ((np.abs(beliefs), ~near) if spec.support_order == "uncertain"
                       else (-beliefs, ~near))
            order = np.lexsort(ranking, axis=1)[:, :spec.groups * cuts[-1]]
            support = self.free[order].reshape(len(stalled), spec.groups, cuts[-1])
            # Sort within each parity row to keep a canonical edge order.
            for start, end in zip(cuts[:-1], cuts[1:], strict=True):
                support[:, :, start:end].sort(axis=2)
            mapped = self.working.map(target[stalled])
            targets = np.pad(mapped, ((0, 0), (0, len(spec.weights))))
            selected, paths, meters, bits, times, path_work = _bank(
                self.working.row_ptr, self.working.columns, self.model.prior_llrs,
                targets, support, cuts, RULES.index(spec.rule), spec.iterations,
                spec.first_sweep, spec.interval, np.array([spec.damping, spec.alpha, spec.beta, 0.]),
                spec.seed, np.ascontiguousarray(ids[stalled], np.int64))
            valid = meters[:, 0].astype(bool)
            if np.any(((self.original @ selected[valid].T).T & 1) != target[stalled[valid]]):
                raise ValueError("an affine path violated the original detector parity")
            candidate[stalled[valid]] = selected[valid]
            winner[stalled], work[stalled, 0] = paths, meters[:, 0]
            work[stalled, 1:] += meters[:, 1:]
        return SoftAffineResult(candidate, winner, work, stalled, support, bits, times, path_work)
