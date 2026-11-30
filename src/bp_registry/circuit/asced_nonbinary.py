"""Affine subcodes over the basis bits of the original mixed DEM."""

from dataclasses import dataclass
import itertools

import numpy as np
from scipy.sparse import csr_matrix, vstack

from bp_registry.canonical.nonbinary import CompiledNonbinaryBP, NonbinaryBpControls
from .asced_quaternary import CircuitBp4Spec, _free_coordinates, _redundant_rows, _working_checks
from .nonbinary_dem import FaultGroup, NonbinaryDem


@dataclass(frozen=True, slots=True)
class AffineDem:
    """Keep the original detector rows, append redundant and affine rows."""

    model: NonbinaryDem
    rows: tuple[tuple[int, int], ...]
    forms: tuple[tuple[int, ...], ...]
    original_detectors: int

    def target(self, syndrome, assignment):
        s = np.asarray(syndrome)
        if (s.shape != (self.original_detectors,) or s.dtype.kind not in "bui"
                or np.any((s != 0) & (s != 1))):
            raise ValueError("binary original detector syndrome required")
        if type(assignment) is not int or not 0 <= assignment < 1 << len(self.forms):
            raise ValueError("affine assignment outside the graph")
        duplicate = [int(s[a]) ^ int(s[b]) for a, b in self.rows]
        affine = [(assignment >> bit) & 1 for bit in range(len(self.forms))]
        return np.concatenate((s.astype(np.uint8), np.asarray(duplicate + affine, np.uint8)))


def _lift_rows(model, h, obs, redundant, forms):
    checks = _working_checks(h, redundant)
    rows = [i for i, form in enumerate(forms) for _ in form]
    columns = [coordinate for form in forms for coordinate in form]
    affine = csr_matrix((np.ones(len(rows), np.uint8), (rows, columns)),
                        shape=(len(forms), h.shape[1]))
    matrix = vstack((checks, affine, obs), format="csc")
    matrix.sort_indices()
    groups = []
    start = 0
    for group in model.columns:
        stop = start + group.rank
        axes = tuple(tuple(map(int, matrix.indices[matrix.indptr[k]:matrix.indptr[k+1]]))
                     for k in range(start, stop))
        groups.append(FaultGroup(axes, group.probabilities))
        start = stop
    return AffineDem(NonbinaryDem(checks.shape[0] + len(forms), model.observable_count, tuple(groups)),
                     redundant, forms, model.detector_count)


def affine_bank(model, *, extra_checks=None, weight=2):
    """Build a redundancy control and two nested affine ensembles.

    Disjoint supports on free coordinates are independent modulo the joint
    detector/observable rowspace. Each logical class admits every assignment.
    """
    h, obs = model.binary_image()
    if type(weight) is not int or weight < 1:
        raise ValueError("positive affine row weight required")
    if extra_checks is None:
        extra_checks = min(24, max(1, h.shape[0] // 8))
    redundant = _redundant_rows(h, CircuitBp4Spec(extra_checks=extra_checks))
    free = np.intersect1d(_free_coordinates(h), _free_coordinates(vstack((h, obs), format="csr")),
                          assume_unique=True)
    probabilities = []
    owners = []
    for owner, group in enumerate(model.columns):
        for bit in range(group.rank):
            probabilities.append(sum(p for state, p in enumerate(group.probabilities) if state & (1 << bit)))
            owners.append(owner)
    ranked = sorted(map(int, free), key=lambda pos: (-probabilities[pos], pos))
    unique_owners = {}
    for pos in ranked:
        unique_owners.setdefault(owners[pos], pos)
    picked = list(itertools.islice(unique_owners.values(), 2 * weight))
    if len(picked) != 2 * weight:
        raise ValueError("insufficient independent fault groups for two affine equations")
    forms = (tuple(sorted(picked[:weight])), tuple(sorted(picked[weight:])))
    return tuple(_lift_rows(model, h, obs, redundant, forms[:depth]) for depth in range(3))


class MixedDemAsced:
    """Enumerate affine targets within an aggregate sweep cap."""

    def __init__(self, graph, controls=NonbinaryBpControls(), *, budget=100):
        self.graph = graph
        self.bp = CompiledNonbinaryBP(graph.model, controls=controls)
        self.assignments = 1 << len(graph.forms)
        if type(budget) is not int or budget < self.assignments:
            raise ValueError("budget must cover every affine path")
        quotient, remainder = divmod(budget, self.assignments)
        self.path_budgets = tuple(quotient + (i < remainder) for i in range(self.assignments))
        with np.errstate(divide="ignore"):
            self.cost = [-np.log(group.probabilities) for group in graph.model.columns]

    def decode(self, syndrome, *, posterior_on_failure=False):
        """Keep assignment zero's terminal posterior when requested for OSD."""
        target = self.graph.target(syndrome, 0)
        if not np.any(syndrome):
            result = self.bp.decode(target, max_iterations=1)
            return result.candidate, (result,), 0
        results = tuple(self.bp.decode(self.graph.target(syndrome, assignment), max_iterations=cap,
                                       posterior_on_failure=posterior_on_failure and assignment == 0)
                        for assignment, cap in enumerate(self.path_budgets))
        valid = [i for i, result in enumerate(results) if result.converged]
        if not valid:
            return results[0].candidate, results, -1
        selected = min(valid, key=lambda i: _joint_cost(self.cost, results[i].candidate))
        return results[selected].candidate, results, selected


def _joint_cost(cost, states):
    return sum(row[value] for row, value in zip(cost, states, strict=True))
