"""Infer and progressively substitute virtual affine syndrome bits in canonical BP4."""

from dataclasses import dataclass

import numpy as np
from numba import njit, prange

from bp_registry.compiled_contracts import immutable_array
from bp_registry.css import gf2_rank

from .compiled import CompiledBp4Graph, _candidate_matches, _map_pauli, _v2_sweep_into
from .numerics import QuaternaryNumericalProfileV3


@dataclass(frozen=True, slots=True)
class VirtualFixSchedule:
    """Fix after first_sweep completed sweeps and then every interval sweeps."""

    first_sweep: int = 1
    interval: int = 1
    decision: str = "posterior"
    order: str = "reliable"

    def __post_init__(self):
        if any(type(value) is not int or value < 0 for value in (self.first_sweep, self.interval)):
            raise ValueError("fixing sweeps must be nonnegative integers")
        if self.decision not in {"posterior", "zero"} or self.order not in {"reliable", "least", "index"}:
            raise ValueError("unknown virtual-bit decision or fixing order")


def _graph_masks(graph, virtual_map):
    """Pack CSR subsets and stable full-graph edge identities for exact elimination."""
    checks, delta = virtual_map.shape
    physical = len(graph.prior_llrs)
    auxiliary_degree = virtual_map.sum(axis=1, dtype=np.int64)
    full_ptr = graph.row_ptr + np.r_[0, np.cumsum(auxiliary_degree)]
    max_edges = int(full_ptr[-1])
    mask_count = 1 << delta
    row_ptr = np.empty((mask_count, checks + 1), np.int64)
    var_ptr = np.empty((mask_count, physical + delta + 1), np.int64)
    var_edges = np.zeros((mask_count, max_edges), np.int64)
    variables = np.zeros_like(var_edges)
    labels = np.zeros((mask_count, max_edges), np.uint8)
    edge_ids = np.zeros_like(var_edges)
    local = np.full_like(var_edges, -1)
    for mask in range(mask_count):
        end = 0
        row_ptr[mask, 0] = 0
        for row, (start, stop) in enumerate(zip(graph.row_ptr[:-1], graph.row_ptr[1:], strict=True)):
            size = stop - start
            to = end + size
            variables[mask, end:to], labels[mask, end:to] = graph.variables[start:stop], graph.labels[start:stop]
            edge_ids[mask, end:to] = full_ptr[row] + np.arange(size, dtype=np.int64)
            for number, variable in enumerate(np.flatnonzero(virtual_map[row])):
                if (mask >> int(variable)) & 1:
                    variables[mask, to] = physical + variable
                    # For a Y-labelled edge, the virtual bit is 1 in X/Z and 0 in I/Y.
                    labels[mask, to] = 2
                    edge_ids[mask, to] = full_ptr[row] + size + number
                    to += 1
            end = to
            row_ptr[mask, row + 1] = end
        var_ptr[mask] = np.r_[0, np.cumsum(np.bincount(variables[mask, :end], minlength=physical + delta))]
        var_edges[mask, :end] = np.argsort(variables[mask, :end], kind="stable")
        local[mask, edge_ids[mask, :end]] = np.arange(end)
    return tuple(immutable_array(array, array.dtype)
                 for array in (row_ptr, var_ptr, var_edges, variables, labels, edge_ids, local))


@njit(cache=True)
def _pick(mask, beliefs, physical, delta, order):
    best, best_score = -1, -np.inf
    for bit in range(delta):
        if mask & (1 << bit):
            llr = abs(beliefs[physical + bit, 0])
            score = llr if order == 0 else -llr if order == 1 else 0.
            if score > best_score:
                best, best_score = bit, score
    return best


@njit(cache=True)
def _decode_virtual(graphs, prior, observed, virtual_map, initial_assignment,
                    first, interval, posterior, order, max_iterations, check_cap, epsilon, damping):
    rows, ptrs, incidence, variables, labels, identities, local = graphs
    delta, physical = virtual_map.shape[1], len(prior) - virtual_map.shape[1]
    mask = (1 << delta) - 1 if initial_assignment < 0 else 0
    target = observed.copy()
    fix_time = np.full(delta, -1, np.int64)
    fixed = np.zeros(delta, np.uint8)
    reliabilities = np.zeros(delta, np.float64)
    if initial_assignment >= 0:
        for bit in range(delta):
            if (initial_assignment >> bit) & 1:
                target ^= virtual_map[:, bit]
                fixed[bit] = 1
            fix_time[bit] = 0
    edge_count = rows[mask, -1]
    old = np.empty((rows[-1, -1], 3), np.float64)
    old[:edge_count] = prior[variables[mask, :edge_count]]
    new = np.empty_like(old)
    comm, c2v = np.empty(len(old)), np.empty(len(old))
    beliefs = prior.copy()
    candidate = np.empty(len(prior), np.uint8)
    for variable in range(len(prior)):
        candidate[variable] = _map_pauli(prior[variable, 0], prior[variable, 1], prior[variable, 2])
    next_fix, directed_work = first, 0
    for done in range(max_iterations + 1):
        if mask and done == next_fix:
            before = mask
            while mask:
                bit = _pick(mask, beliefs, physical, delta, order)
                # The I/Y and X/Z pairs have identical costs within each pair.
                signed_llr = beliefs[physical + bit, 0]
                fix_time[bit], reliabilities[bit] = done, signed_llr
                if posterior and signed_llr < 0.:
                    fixed[bit] = 1
                    target ^= virtual_map[:, bit]
                mask ^= 1 << bit
                if interval:
                    next_fix += interval
                    break
            edge_count = rows[mask, -1]
            for edge in range(edge_count):
                new[edge] = old[local[before, identities[mask, edge]]]
            old, new = new, old
        if done and mask == 0 and _candidate_matches(
                rows[0], variables[0, :edge_count], labels[0, :edge_count], candidate, target):
            return candidate[:physical], done, directed_work, True, fixed, fix_time, reliabilities
        if done == max_iterations:
            break
        _v2_sweep_into(
            rows[mask], ptrs[mask], incidence[mask, :edge_count], variables[mask, :edge_count],
            labels[mask, :edge_count], old, prior, target, check_cap, epsilon, damping,
            comm[:edge_count], c2v[:edge_count], beliefs, new, candidate, True,
        )
        directed_work += 2 * edge_count
        old, new = new, old
    return candidate[:physical], max_iterations, directed_work, False, fixed, fix_time, reliabilities


@njit(cache=True, parallel=True)
def _virtual_batch(graphs, prior, syndromes, virtual_map, initial_assignment,
                   first, interval, posterior, order, iterations, check_cap, epsilon, damping):
    count, delta = len(syndromes), virtual_map.shape[1]
    candidates = np.empty((count, len(prior) - delta), np.uint8)
    sweeps, work = np.empty(count, np.int64), np.empty(count, np.int64)
    valid = np.empty(count, np.bool_)
    fixed, times = np.empty((count, delta), np.uint8), np.empty((count, delta), np.int64)
    llrs = np.empty((count, delta))
    for shot in prange(count):
        result = _decode_virtual(
            graphs, prior, syndromes[shot], virtual_map, initial_assignment, first, interval,
            posterior, order, iterations, check_cap, epsilon, damping,
        )
        candidate, used, directed, converged, assignment, schedule, margins = result
        candidates[shot], sweeps[shot], work[shot], valid[shot] = candidate, used, directed, converged
        fixed[shot], times[shot], llrs[shot] = assignment, schedule, margins
    return candidates, sweeps, work, valid, fixed, times, llrs


@dataclass(frozen=True, slots=True)
class VirtualBatchResult:
    candidates: np.ndarray
    sweeps: np.ndarray
    directed_updates: np.ndarray
    converged: np.ndarray
    fixed_bits: np.ndarray
    fix_sweeps: np.ndarray
    fix_llrs: np.ndarray


class VirtualAscedGraph:
    """One released affine graph with unbiased auxiliary variables at unfixed coordinates."""

    def __init__(self, graph: CompiledBp4Graph, virtual_map):
        if (not isinstance(graph, CompiledBp4Graph) or graph.policy is not None
                or not isinstance(graph.profile, QuaternaryNumericalProfileV3)
                or graph.profile.check_rule != "tanh_product"):
            raise ValueError("virtual bits require canonical BP4 v3 sum-product")
        column_map = np.asarray(virtual_map)
        if (column_map.ndim != 2 or column_map.shape[0] + 1 != len(graph.row_ptr)
                or not 1 <= column_map.shape[1] <= 4 or column_map.dtype.kind not in "biu"
                or np.any((column_map != 0) & (column_map != 1)) or gf2_rank(column_map) != column_map.shape[1]):
            raise ValueError("expected one to four independent binary virtual syndrome columns")
        delta = column_map.shape[1]
        self.profile = graph.profile
        self.virtual_map = immutable_array(column_map, np.uint8)
        self.graphs = _graph_masks(graph, column_map)
        self.prior = immutable_array(np.vstack((graph.prior_llrs, np.zeros((delta, 3)))), np.float64)

    def run_batch(self, measured_targets, *, max_iterations: int, schedule=VirtualFixSchedule(),
                  fixed_assignment=None):
        """Decode M[s;0]. A supplied fixed assignment is substituted before sweep one."""
        targets = np.asarray(measured_targets)
        checks, delta = self.virtual_map.shape
        if (targets.ndim != 2 or targets.shape[1] != checks or not len(targets)
                or targets.dtype.kind not in "biu" or np.any((targets != 0) & (targets != 1))):
            raise ValueError("expected a nonempty batch of binary measured targets")
        if type(max_iterations) is not int or max_iterations < 1 or not isinstance(schedule, VirtualFixSchedule):
            raise ValueError("positive BP budget and explicit virtual fixing schedule required")
        if fixed_assignment is None:
            if schedule.first_sweep + (delta - 1) * schedule.interval > max_iterations:
                raise ValueError("virtual fixing must finish within the sweep budget")
        elif type(fixed_assignment) is not int or not 0 <= fixed_assignment < 1 << delta:
            raise ValueError("fixed assignment does not fit the affine dimension")
        return VirtualBatchResult(*_virtual_batch(
            self.graphs, self.prior, np.ascontiguousarray(targets, dtype=np.uint8), self.virtual_map,
            -1 if fixed_assignment is None else fixed_assignment, schedule.first_sweep, schedule.interval,
            schedule.decision == "posterior", ("reliable", "least", "index").index(schedule.order),
            max_iterations, np.inf if self.profile.check_cap is None else self.profile.check_cap,
            self.profile.product_epsilon, self.profile.v2c_damping,
        ))
