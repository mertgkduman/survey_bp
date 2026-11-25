"""Infer and progressively substitute virtual affine syndrome bits in canonical BP4."""

from dataclasses import dataclass

import numpy as np
from numba import njit, prange

from bp_registry.compiled_contracts import immutable_array
from bp_registry.css import gf2_rank

from .compiled import CompiledBp4Graph, _candidate_matches, _decode_v2, _map_pauli, _v2_sweep_into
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


def _augmented_graph(graph, virtual_map):
    """Insert virtual edges after physical edges in each ordered CSR row."""
    checks, delta = virtual_map.shape
    physical = len(graph.prior_llrs)
    row, virtual = np.nonzero(virtual_map)
    all_rows = np.r_[np.repeat(np.arange(checks), np.diff(graph.row_ptr)), row]
    order = np.argsort(all_rows, kind="stable")
    variables = np.r_[graph.variables, physical + virtual][order]
    # A Y-labelled edge sees X/Z as bit one and I/Y as bit zero.
    labels = np.r_[graph.labels, np.full(len(virtual), 2, dtype=np.uint8)][order]
    rows = np.r_[0, np.cumsum(np.bincount(all_rows, minlength=checks))]
    var_ptr = np.r_[0, np.cumsum(np.bincount(variables, minlength=physical + delta))]
    incidence = np.argsort(variables, kind="stable")
    return tuple(immutable_array(array, array.dtype)
                 for array in (rows, var_ptr, incidence, variables, labels))


@njit(cache=True)
def _substitute(rows, variables, labels, old, physical, live,
                next_rows, next_ptr, next_incidence, next_variables, next_labels, next_old, offsets):
    """Keep edge order and messages and rebuild adjacency for the surviving graph."""
    edge_count = 0
    next_ptr[:] = 0
    for check in range(len(rows) - 1):
        for edge in range(rows[check], rows[check + 1]):
            variable = variables[edge]
            if variable >= physical and not live & (1 << (variable - physical)):
                continue
            next_variables[edge_count] = variable
            next_labels[edge_count] = labels[edge]
            next_old[edge_count] = old[edge]
            next_ptr[variable + 1] += 1
            edge_count += 1
        next_rows[check + 1] = edge_count
    for variable in range(len(next_ptr) - 1):
        next_ptr[variable + 1] += next_ptr[variable]
        offsets[variable] = next_ptr[variable]
    for edge in range(edge_count):
        variable = next_variables[edge]
        next_incidence[offsets[variable]] = edge
        offsets[variable] += 1
    return edge_count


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
    base, augmented = graphs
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
        rows, ptr, incidence, variables, labels = base
        candidate, sweeps, ready = _decode_v2(
            rows, ptr[:physical + 1], incidence, variables, labels,
            prior[:physical], target, max_iterations, check_cap, epsilon, damping, True, True,
        )
        return candidate, sweeps, 2 * len(labels) * sweeps, ready, fixed, fix_time, reliabilities
    initial = augmented
    rows, ptr, incidence, variables, labels = (initial[0].copy(), initial[1].copy(),
                                               initial[2].copy(), initial[3].copy(), initial[4].copy())
    edge_count = len(variables)
    old = prior[variables].copy()
    new = np.empty_like(old)
    comm, c2v = np.empty(len(old)), np.empty(len(old))
    beliefs = prior.copy()
    candidate = np.empty(len(prior), np.uint8)
    for variable in range(len(prior)):
        candidate[variable] = _map_pauli(prior[variable, 0], prior[variable, 1], prior[variable, 2])
    scratch_size = edge_count
    next_rows, next_ptr = np.zeros_like(rows), np.empty_like(ptr)
    next_incidence = np.empty(scratch_size, np.int64)
    next_variables = np.empty(scratch_size, np.int64)
    next_labels = np.empty(scratch_size, np.uint8)
    offsets = np.empty(len(prior), np.int64)
    next_fix, directed_work = first, 0
    for done in range(max_iterations + 1):
        if mask and done == next_fix:
            while mask:
                bit = _pick(mask, beliefs, physical, delta, order)
                signed_llr = beliefs[physical + bit, 0]
                fix_time[bit], reliabilities[bit] = done, signed_llr
                if posterior and signed_llr < 0.:
                    fixed[bit] = 1
                    target ^= virtual_map[:, bit]
                mask ^= 1 << bit
                if interval:
                    next_fix += interval
                    break
            edge_count = _substitute(
                rows, variables, labels, old, physical, mask, next_rows, next_ptr,
                next_incidence, next_variables, next_labels, new, offsets,
            )
            rows, next_rows = next_rows, rows
            ptr, next_ptr = next_ptr, ptr
            incidence, next_incidence = next_incidence, incidence
            variables, next_variables = next_variables, variables
            labels, next_labels = next_labels, labels
            old, new = new, old
        if done and mask == 0 and _candidate_matches(
                rows, variables[:edge_count], labels[:edge_count], candidate, target):
            return candidate[:physical], done, directed_work, True, fixed, fix_time, reliabilities

        if done == max_iterations:
            break
        _v2_sweep_into(
            rows, ptr, incidence[:edge_count], variables[:edge_count],
            labels[:edge_count], old, prior, target, check_cap, epsilon, damping,
            comm[:edge_count], c2v[:edge_count], beliefs, new, candidate, True,
        )
        directed_work += 2 * edge_count
        old, new = new, old
    return candidate[:physical], max_iterations, directed_work, False, fixed, fix_time, reliabilities


@njit(cache=True, parallel=True)
def _virtual_batch(base_rows, base_ptr, base_incidence, base_variables, base_labels,
                   full_rows, full_ptr, full_incidence, full_variables, full_labels,
                   prior, syndromes, virtual_map, initial_assignment,
                   first, interval, posterior, order, iterations, check_cap, epsilon, damping):
    count, delta = len(syndromes), virtual_map.shape[1]
    candidates = np.empty((count, len(prior) - delta), np.uint8)
    sweeps, work = np.empty(count, np.int64), np.empty(count, np.int64)
    valid = np.empty(count, np.bool_)
    fixed, times = np.empty((count, delta), np.uint8), np.empty((count, delta), np.int64)
    llrs = np.empty((count, delta))
    for shot in prange(count):
        base = (base_rows, base_ptr, base_incidence, base_variables, base_labels)
        augmented = (full_rows, full_ptr, full_incidence, full_variables, full_labels)
        result = _decode_virtual(
            (base, augmented), prior, syndromes[shot], virtual_map, initial_assignment, first, interval,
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
                or not 1 <= column_map.shape[1] <= 8 or column_map.dtype.kind not in "biu"
                or np.any((column_map != 0) & (column_map != 1)) or gf2_rank(column_map) != column_map.shape[1]):
            raise ValueError("expected one to eight independent binary virtual syndrome columns")
        delta = column_map.shape[1]
        self.profile = graph.profile
        self.virtual_map = immutable_array(column_map, np.uint8)
        base = (graph.row_ptr, immutable_array(np.r_[graph.variable_ptr, np.repeat(len(graph.labels), delta)], np.int64),
                graph.variable_edges, graph.variables, graph.labels)
        self.graphs = (base, _augmented_graph(graph, column_map))
        self.physical_edges = len(graph.labels)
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
            *self.graphs[0], *self.graphs[1], self.prior,
            np.ascontiguousarray(targets, dtype=np.uint8), self.virtual_map,
            -1 if fixed_assignment is None else fixed_assignment, schedule.first_sweep, schedule.interval,
            schedule.decision == "posterior", ("reliable", "least", "index").index(schedule.order),
            max_iterations, np.inf if self.profile.check_cap is None else self.profile.check_cap,
            self.profile.product_epsilon, self.profile.v2c_damping,
        ))
