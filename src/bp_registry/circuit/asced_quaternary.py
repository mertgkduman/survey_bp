"""Circuit aSCED on exact rank-two regroupings of an independent Stim DEM."""

from dataclasses import dataclass
from hashlib import sha256
import math

import numpy as np
from numba import njit
from scipy.sparse import csr_matrix, vstack

from bp_registry.compiled_contracts import immutable_array
from bp_registry.quaternary.compiled import _candidate_matches, _policy_sweep_into

from .dem import DemBinaryModel


@dataclass(frozen=True)
class CircuitBp4Spec:
    initial_iterations: int = 30
    iterations: int = 40
    groups: int = 4
    delta: int = 2
    redundancy: str = "xor"
    extra_checks: int = 24
    damping: float = 0.2
    alpha: float = 0.85
    beta: float = 0.0
    selection: str = "grouped"
    split_order: str = "residual"
    regroup: bool = True
    split_classes: bool = True
    splitter_weight: int = 1
    max_affine_paths: int | None = None

    def __post_init__(self):
        for value, low, high in (
            (self.initial_iterations, 1, 4096), (self.iterations, 1, 4096),
            (self.groups, 0, 32), (self.delta, 0, 4), (self.extra_checks, 0, 16384),
            (self.splitter_weight, 1, 4),
        ):
            if type(value) is not int or not low <= value <= high:
                raise ValueError("invalid circuit BP4 work budget")
        if self.delta == 0 and self.groups > 1:
            raise ValueError("zero-depth identical paths add no diversity")
        if self.redundancy not in {"none", "xor", "duplicate", "mixed"}:
            raise ValueError("unknown circuit redundancy")
        if self.redundancy == "none" and self.extra_checks:
            raise ValueError("extra checks require a redundancy rule")
        if self.selection not in {"grouped", "prior", "logical_mass", "first"}:
            raise ValueError("unknown circuit list selection")
        if (self.max_affine_paths is not None
                and (type(self.max_affine_paths) is not int or self.max_affine_paths < 1)):
            raise ValueError("invalid affine path limit")
        if (self.split_order not in {"residual", "posterior"}
                or type(self.regroup) is not bool or type(self.split_classes) is not bool):
            raise ValueError("invalid grouping or splitter policy")
        if not all(math.isfinite(x) for x in (self.damping, self.alpha, self.beta)):
            raise ValueError("nonfinite circuit BP4 settings")
        if not 0 <= self.damping < 1 or not 0 < self.alpha <= 2 or not 0 <= self.beta <= 25:
            raise ValueError("circuit BP4 settings out of bounds")


def _columns(model):
    checks = csr_matrix(
        (np.ones(len(model.variables), dtype=np.uint8), model.variables, model.row_ptr),
        shape=(model.table.check_count, model.table.variable_count),
    )
    return checks, vstack((checks, csr_matrix(model.observable_matrix))).tocsc()


def _triples(columns):
    """Find disjoint a,b,a XOR b in overlapping detector/observable neighborhoods."""
    supports = [tuple(map(int, columns.indices[start:stop]))
                for start, stop in zip(columns.indptr[:-1], columns.indptr[1:], strict=True)]
    signatures = [sum(1 << row for row in support) for support in supports]
    by_signature = {}
    incident = [[] for _ in range(columns.shape[0])]
    for column, support in enumerate(supports):
        by_signature.setdefault(signatures[column], []).append(column)
        for row in support:
            incident[row].append(column)
    used = set()
    for a in sorted(range(len(supports)), key=lambda i: (-len(supports[i]), i)):
        if a in used or not supports[a]:
            continue
        neighbors = {b for row in supports[a] for b in incident[row]} - used
        pairs = []
        for b in neighbors:
            xor = signatures[a] ^ signatures[b]
            if not xor:
                continue
            for c in by_signature.get(xor, ()):
                if c in used:
                    continue
                # Prioritize removing repeated incidences, then a stable column order.
                benefit = (len(supports[a]) + len(supports[b]) + len(supports[c])) // 2
                pairs.append((-benefit, min(b, c), max(b, c)))
                break
        if pairs:
            _, b, c = min(pairs)
            used.update((a, b, c))
            yield a, b, c


def _group_values(llrs):
    """Return log masses and maximum-probability physical witnesses for one group."""
    if len(llrs) == 1:
        llr = llrs[0]
        log_p0, log_p1 = -np.logaddexp(0., -llr), -np.logaddexp(0., llr)
        # The unused high bit is a fair dummy. Its prior factor cancels in BP.
        return np.array([log_p0, log_p1, log_p0, log_p1]) - math.log(2), np.array(
            [[0, 0, 0], [1, 0, 0], [0, 0, 0], [1, 0, 0]], np.uint8,
        )
    log_mass = np.full(4, -np.inf)
    best_cost = np.full(4, np.inf)
    witnesses = np.zeros((4, 3), dtype=np.uint8)
    for physical in range(8):
        bits = (physical >> np.arange(3)) & 1
        state = (int(bits[0]) ^ int(bits[2])) | ((int(bits[1]) ^ int(bits[2])) << 1)
        cost = float(bits @ llrs)
        log_mass[state] = np.logaddexp(log_mass[state], -cost)
        if cost < best_cost[state]:
            best_cost[state], witnesses[state] = cost, bits
    log_mass -= np.logaddexp.reduce(log_mass)
    return log_mass, witnesses


class GroupedCircuitDem:
    """Distribution-preserving state change with an original-space witness per state."""

    def __init__(self, model: DemBinaryModel, *, regroup=True):
        if not isinstance(model, DemBinaryModel) or not model.table.variable_count:
            raise ValueError("nonempty validated Stim DEM required")
        original, columns = _columns(model)
        triples = list(_triples(columns)) if regroup else []
        used = {column for triple in triples for column in triple}
        groups = [*triples, *((i,) for i in range(columns.shape[1]) if i not in used)]
        self.model = model
        self.original = original
        self.triples = len(triples)
        self.members = tuple(groups)
        probabilities = np.empty((len(groups), 4))
        choices = np.empty((len(groups), 4, 3), dtype=np.uint8)
        indices = np.full((len(groups), 3), columns.shape[1], dtype=np.int64)
        coordinates = np.full(columns.shape[1], -1, dtype=np.int64)
        for group, members in enumerate(groups):
            indices[group, :len(members)] = members
            for axis, column in enumerate(members[:2]):
                coordinates[column] = 2 * group + axis
            probabilities[group], choices[group] = _group_values(model.prior_llrs[list(members)])
        source_coo = columns.tocoo()
        mapped = coordinates[source_coo.col]
        keep = mapped >= 0
        paired = csr_matrix((source_coo.data[keep], (source_coo.row[keep], mapped[keep])),
                            shape=(columns.shape[0], 2 * len(groups)), dtype=np.uint8)
        self.checks = paired[:original.shape[0]]
        self.observables = paired[original.shape[0]:]
        self.log_mass = immutable_array(probabilities, np.float64)
        self.witnesses = immutable_array(choices, np.uint8)
        self.indices = immutable_array(indices, np.int64)
        identity = sha256(model.execution_sha256.encode("ascii"))
        identity.update(self.indices.tobytes())
        identity.update(self.log_mass.tobytes())
        self.sha256 = identity.hexdigest()

    def lift(self, states):
        states = np.asarray(states)
        if (states.shape != (len(self.members),) or states.dtype.kind not in "biu"
                or np.any(states < 0) or np.any(states > 3)):
            raise ValueError("invalid group-state vector")
        fault_count = self.model.table.variable_count
        candidate = np.zeros(fault_count + 1, dtype=np.uint8)
        candidate[self.indices] = self.witnesses[np.arange(len(states)), states.astype(np.intp)]
        return candidate[:-1]

    def score(self, states):
        return -float(self.log_mass[np.arange(len(states)), states].sum())


def _free_coordinates(matrix):
    pivots = {}
    for start, stop in zip(matrix.indptr[:-1], matrix.indptr[1:], strict=True):
        row = sum(1 << int(column) for column in matrix.indices[start:stop])
        while row:
            pivot = (row & -row).bit_length() - 1
            if pivot not in pivots:
                pivots[pivot] = row
                break
            row ^= pivots[pivot]
    free = np.bincount(matrix.indices, minlength=matrix.shape[1]) > 0
    free[list(pivots)] = False
    return np.flatnonzero(free)


def _redundant_rows(checks, spec):
    sizes = np.diff(checks.indptr)
    order = np.flatnonzero(sizes)
    order = order[np.argsort(sizes[order], kind="stable")]
    repeat = {"duplicate": spec.extra_checks, "mixed": spec.extra_checks // 2}.get(spec.redundancy, 0)
    duplicates = [(int(row), -1) for row in np.resize(order, repeat)] if len(order) else []
    xor_count = spec.extra_checks - repeat
    if not xor_count:
        return tuple(duplicates)
    supports = [tuple(checks.indices[start:stop])
                for start, stop in zip(checks.indptr[:-1], checks.indptr[1:], strict=True)]
    known = set(supports)
    counts = np.zeros(len(sizes), dtype=np.int64)
    overlap = (checks.astype(np.int32) @ checks.T.astype(np.int32)).tocoo()
    best = sorted((int(sizes[a] + sizes[b] - 2 * shared), -int(shared), int(a), int(b))
                  for a, b, shared in zip(overlap.row, overlap.col, overlap.data, strict=True)
                  if a < b and shared >= 2 and sizes[a] + sizes[b] > 2 * shared)
    combinations = []
    for _, _, a, b in best:
        if max(counts[a], counts[b]) >= 2:
            continue
        support = tuple(sorted(set(supports[a]) ^ set(supports[b])))
        if support in known:
            continue
        known.add(support)
        counts[a] += 1
        counts[b] += 1
        combinations.append((a, b))
        if len(combinations) == xor_count:
            break
    return tuple(duplicates + combinations)


def _working_checks(checks, row_map):
    extra = []
    for a, b in row_map:
        row = checks[a] if b < 0 else checks[a] + checks[b]
        row.data %= 2
        row.eliminate_zeros()
        extra.append(row)
    return vstack([checks, *extra], format="csr") if extra else checks


def _bp4_graph(matrix, pins=()):
    """Convert paired binary coordinates into canonical anticommutation labels."""
    coordinates = matrix.tocoo()
    keep = ~np.isin(coordinates.col, pins) if len(pins) else slice(None)
    columns = coordinates.col[keep]
    masks = csr_matrix(
        ((1 << (columns & 1)).astype(np.uint8), (coordinates.row[keep], columns // 2)),
        shape=(matrix.shape[0], matrix.shape[1] // 2),
    )
    labels = np.array([0, 2, 1, 3], dtype=np.uint8)[masks.data]
    variables = masks.indices.astype(np.int64)
    ptr = np.r_[0, np.cumsum(np.bincount(variables, minlength=masks.shape[1]))]
    edges = np.argsort(variables, kind="stable").astype(np.int64)
    return masks.indptr.astype(np.int64), ptr, edges, variables, labels


@njit(cache=True)
def _attempt(graph, prior, target, cap, damping, alpha, beta):
    rows, ptr, edges, variables, labels = graph
    candidate = np.zeros(len(prior), dtype=np.uint8)
    beliefs = prior.copy()
    for v in range(len(prior)):
        best = 0.0
        for state in range(3):
            if prior[v, state] < best:
                best = prior[v, state]
                candidate[v] = state + 1
    if _candidate_matches(rows, variables, labels, candidate, target):
        return candidate, beliefs, 0, True
    old = prior[variables].copy()
    new = np.empty_like(old)
    projected = np.empty(len(labels))
    checks = np.empty(len(labels))
    for iteration in range(1, cap + 1):
        _policy_sweep_into(rows, ptr, edges, variables, labels, old, prior, target,
                           2, 1., 0, 1, damping, 1. - damping, alpha, beta, 2,
                           projected, checks, beliefs, new, candidate)
        if _candidate_matches(rows, variables, labels, candidate, target):
            return candidate, beliefs, iteration, True
        old, new = new, old
    return candidate, beliefs, cap, False


@dataclass(frozen=True)
class CircuitBp4Path:
    pins: tuple[int, ...]
    assignment: int
    iterations: int
    directed_updates: int
    syndrome_valid: bool
    cost: float | None
    observables: tuple[int, ...] | None
    candidate_sha256: str
    splitter_weight: int
    original_detector_valid: bool


@dataclass(frozen=True)
class CircuitBp4Result:
    candidate: np.ndarray
    prediction: np.ndarray
    syndrome_valid: bool
    iterations: int
    directed_updates: int
    attempts: tuple[CircuitBp4Path, ...]
    selected: int


class CircuitBp4Asced:
    """Apply affine paths and redundant checks to grouped circuit fault variables."""

    def __init__(self, model, spec=CircuitBp4Spec(), *, backend="cpu"):
        if not isinstance(spec, CircuitBp4Spec):
            raise TypeError("explicit circuit BP4 specification required")
        if backend not in {"cpu", "cuda"}:
            raise ValueError("unknown circuit BP4 backend")
        self.backend = backend
        self.spec = spec
        self.grouped = GroupedCircuitDem(model, regroup=spec.regroup)
        self.model = model
        self.row_map = _redundant_rows(self.grouped.checks, spec)
        self.working = _working_checks(self.grouped.checks, self.row_map)
        self.base = _bp4_graph(self.grouped.checks)
        self.free = _free_coordinates(self.grouped.checks)
        if spec.split_classes:
            joint = vstack((self.grouped.checks, self.grouped.observables), format="csr")
            self.free = np.intersect1d(self.free, _free_coordinates(joint), assume_unique=True)
        if spec.groups * spec.delta * spec.splitter_weight > len(self.free):
            raise ValueError("insufficient free detector-connected grouped coordinates")
        mass = self.grouped.log_mass
        self.prior = np.ascontiguousarray(mass[:, :1] - mass[:, 1:])

    def _predict(self, state):
        candidate = self.grouped.lift(state)
        prediction = ((self.model.observable_matrix @ candidate) & 1) ^ self.model.observable_bias
        return candidate, prediction

    def _pins(self, beliefs, residual):
        coords = self.free
        costs = np.column_stack((np.zeros(len(beliefs)), beliefs))[coords // 2]
        bit = (np.arange(4)[None, :] >> (coords[:, None] & 1)) & 1
        zero = np.min(np.where(bit == 0, costs, np.inf), axis=1)
        one = np.min(np.where(bit == 1, costs, np.inf), axis=1)
        incident = (self.grouped.checks.T @ residual.astype(np.int32))[coords] > 0
        if self.spec.split_order == "posterior":
            incident[:] = False
        order = coords[np.lexsort((coords, np.abs(zero - one), ~incident))]
        spec = self.spec
        size = spec.groups * spec.delta * spec.splitter_weight
        return order[:size].reshape(spec.groups, spec.delta, spec.splitter_weight)

    def _score(self, state, candidate):
        if self.spec.selection == "prior":
            return float(candidate @ self.model.prior_llrs)
        return self.grouped.score(state)

    def _record(self, state, target, pins, assignment, updates, sweeps, path_valid, splitter_weight=1):
        candidate, prediction = self._predict(state)
        detector_valid = np.array_equal((self.grouped.original @ candidate) & 1, target)
        if path_valid and not detector_valid:
            raise RuntimeError("a valid grouped path violated the original detector constraints")
        if splitter_weight == 1 and bool(path_valid) != detector_valid:
            raise RuntimeError("conditioned and original detector consistency disagree")
        valid = bool(path_valid and detector_valid)
        path = CircuitBp4Path(
            tuple(map(int, pins)), assignment, sweeps, updates, valid,
            self._score(state, candidate) if valid else None,
            tuple(map(int, prediction)) if valid else None, sha256(candidate.tobytes()).hexdigest(),
            splitter_weight, bool(detector_valid),
        )
        return path, candidate, prediction

    def decode(self, detector_bits):
        bits = np.asarray(detector_bits)
        if bits.ndim != 1:
            raise ValueError("expected one detector sample")
        return self.decode_batch(bits[None, :])[0]

    def _attempts(self, graph, priors, targets, iterations, damping, alpha, beta):
        if self.backend == "cuda":
            from .asced_cuda_batch import cuda_decode_quaternary_batch

            candidates, beliefs, fits, sweeps = cuda_decode_quaternary_batch(
                graph, targets, priors, max_iterations=iterations, damping=damping,
                alpha=alpha, beta=beta,
            )
            return zip(candidates, beliefs, sweeps.tolist(), fits.tolist(), strict=True)
        if priors.ndim == 2:
            priors = np.broadcast_to(priors, (len(targets), *priors.shape))
        return (_attempt(graph, prior, target, iterations, damping, alpha, beta)
                for prior, target in zip(priors, targets, strict=True))

    def decode_batch(self, detector_samples):
        bits = np.asarray(detector_samples)
        if (bits.ndim != 2 or bits.shape[1] != self.model.table.check_count or not len(bits)
                or bits.dtype.kind not in "biu" or np.any((bits != 0) & (bits != 1))):
            raise ValueError("expected a nonempty batch of binary detector samples")
        targets = np.ascontiguousarray(bits ^ self.model.syndrome_bias, dtype=np.uint8)
        base = self._attempts(self.base, self.prior, targets, self.spec.initial_iterations, 0., 1., 0.)
        return tuple(self._finish(target, *result) for target, result in zip(targets, base, strict=True))

    def _affine_batch(self, splitters, mapped, cap=None):
        depth, width = splitters.shape
        assignments = np.arange((1 << depth) if cap is None else min(1 << depth, cap))
        values = ((assignments[:, None] >> np.arange(depth)) & 1).astype(np.uint8)
        pins = splitters.ravel()
        if width > 1:
            rows = np.repeat(np.arange(depth), width)
            virtual = csr_matrix(
                (np.ones(len(pins), np.uint8), (rows, pins)), shape=(depth, self.working.shape[1]),
            )
            graph = _bp4_graph(vstack((self.working, virtual), format="csr"))
            targets = np.column_stack((np.broadcast_to(mapped, (len(values), len(mapped))), values))
            return graph, self.prior, targets, None, None
        graph = _bp4_graph(self.working, pins)
        incidence = self.working[:, pins]
        offsets = np.zeros((len(assignments), len(self.prior)), dtype=np.uint8)
        masks = np.full(len(self.prior), 3, dtype=np.uint8)
        for pin, column in zip(pins, values.T, strict=True):
            coordinate = 1 << (int(pin) & 1)
            masks[pin // 2] ^= coordinate
            offsets[:, pin // 2] |= column * coordinate
        relative = self.prior[None, ...].repeat(len(assignments), axis=0)
        if len(pins):
            variables = np.unique(pins // 2)
            space = np.arange(4, dtype=np.uint8)
            path_states = (space & masks[variables, None]) | offsets[:, variables, None]
            log_priors = self.grouped.log_mass[variables[:, None], path_states]
            relative[:, variables] = log_priors[:, :, :1] - log_priors[:, :, 1:]
        conditioned = np.ascontiguousarray(mapped ^ (((incidence @ values.T).T) & 1))
        return graph, relative, conditioned, masks, offsets

    def _finish(self, target, state, beliefs, sweeps, valid):
        spec = self.spec
        base, candidate, prediction = self._record(
            state, target, (), 0, 2 * len(self.base[-1]) * sweeps, sweeps, valid,
        )
        receipts = [base]
        selected = 0
        if not valid and spec.groups:
            residual = target ^ ((self.grouped.original @ candidate) & 1)
            mapped = np.r_[target, np.array([target[a] ^ (target[b] if b >= 0 else 0)
                                             for a, b in self.row_map], dtype=np.uint8)]
            valid_trials = []
            for splitters in self._pins(beliefs, residual):
                cap = None if spec.max_affine_paths is None else spec.max_affine_paths - len(receipts) + 1
                if cap == 0 or (valid_trials and spec.selection == "first"):
                    break
                graph, relative, conditioned, masks, offsets = self._affine_batch(splitters, mapped, cap)
                attempts = self._attempts(
                    graph, relative, conditioned, spec.iterations, spec.damping, spec.alpha, spec.beta,
                )
                for assignment, (trial, _, length, fits) in enumerate(attempts):
                    lifted_state = trial if masks is None else (trial & masks) | offsets[assignment]
                    path, correction, logical = self._record(
                        lifted_state, target, splitters.ravel(), assignment,
                        2 * len(graph[-1]) * length, length, fits, spec.splitter_weight,
                    )
                    receipts.append(path)
                    if path.syndrome_valid:
                        valid_trials.append((path.cost, len(receipts) - 1, correction, logical, lifted_state))
                        if spec.selection == "first" and self.backend == "cpu":
                            break
            if valid_trials:
                if spec.selection == "logical_mass":
                    masses = {}
                    seen = set()
                    for cost, index, _, _, states in valid_trials:
                        # Disregard the unused fair dummy bit of singleton groups.
                        key = np.r_[states[:self.grouped.triples], states[self.grouped.triples:] & 1].tobytes()
                        if key not in seen:
                            seen.add(key)
                            logical = receipts[index].observables
                            masses[logical] = float(np.logaddexp(masses.get(logical, -np.inf), -cost))
                    winner = min(masses, key=lambda key: (-masses[key], key))
                    valid_trials = [trial for trial in valid_trials if receipts[trial[1]].observables == winner]
                winner = valid_trials[0] if spec.selection == "first" else min(valid_trials, key=lambda item: item[:2])
                _, selected, candidate, prediction, _ = winner
        return CircuitBp4Result(
            immutable_array(candidate, np.uint8), immutable_array(prediction, np.uint8),
            receipts[selected].syndrome_valid, sum(path.iterations for path in receipts),
            sum(path.directed_updates for path in receipts), tuple(receipts), selected,
        )
