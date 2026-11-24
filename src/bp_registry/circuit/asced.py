"""Affine list decoding for binary Stim detector error models."""

from dataclasses import dataclass
from hashlib import sha256

import numpy as np
from numba import njit, prange
from scipy.sparse import csr_matrix

from .advanced_minsum import segment
from .dem import DemBinaryModel
from .tuned_minsum import MinSumSpec


@dataclass(frozen=True)
class AscedSpec:
    family: str = "original"
    redundancy: float = 0.0
    groups: int = 4
    delta: int = 2
    iterations: int = 60
    damping: float = 0.1
    alpha: float = 1.0
    beta: float = 0.0
    selection: str = "prior"
    split_order: str = "residual"
    quotient_splits: bool = False
    retry: bool = False

    def __post_init__(self):
        if self.family not in ("original", "duplicate", "xor", "mixed"):
            raise ValueError("invalid redundant graph family")
        if not 0 <= self.redundancy <= 2 or (self.family == "original") != (self.redundancy == 0):
            raise ValueError("invalid redundant row fraction")
        if (type(self.groups) is not int or type(self.delta) is not int or not 0 <= self.groups <= 32
                or not 0 <= self.delta <= 3 or (self.delta == 0 and self.groups > 1)):
            raise ValueError("invalid affine list dimensions")
        if self.selection not in ("prior", "weight") or self.split_order not in ("residual", "posterior"):
            raise ValueError("invalid selection or splitter rule")
        if self.retry and not self.groups:
            raise ValueError("retry paths require an ensemble")
        MinSumSpec(self.iterations, self.damping, self.alpha, self.beta)

    @property
    def affine_paths(self):
        return self.groups * (1 << self.delta)

    @property
    def paths(self):
        return self.affine_paths + int(self.retry) * (1 if self.family == "original" else 2)


def original_matrix(model):
    shape = model.table.check_count, model.table.variable_count
    return csr_matrix((np.ones(len(model.variables), np.uint8), model.variables, model.row_ptr), shape=shape)


def _echelon(model):
    pivots = {}
    for start, stop in zip(model.row_ptr[:-1], model.row_ptr[1:], strict=True):
        row = 0
        for column in model.variables[start:stop]:
            row |= 1 << int(column)
        while row:
            key = (row & -row).bit_length() - 1
            if key not in pivots:
                pivots[key] = row
                break
            row ^= pivots[key]
    return pivots


def free_coordinates(model):
    """Free columns of an echelon form of the original detector constraints."""
    pivots = _echelon(model)
    free = np.ones(model.table.variable_count, dtype=bool)
    free[list(pivots)] = False
    free &= np.bincount(model.variables, minlength=len(free)) > 0
    return free


def quotient_signatures(model):
    """Reduce pivot unit vectors into free coordinates for exact rank checks."""
    rows = _echelon(model)
    mask = sum(1 << p for p in rows)
    signatures = {}
    for pivot in sorted(rows, reverse=True):
        value = rows[pivot] ^ (1 << pivot)
        while remainder := value & mask:
            bit = remainder & -remainder
            value ^= bit ^ signatures[bit.bit_length() - 1]
        signatures[pivot] = value
    return signatures


def independent_assignment_groups(order, signatures, groups, delta):
    selected = []
    used = set()
    for _ in range(groups):
        basis = {}
        for v in order:
            v = int(v)
            if v in used:
                continue
            value = signatures[v] if v in signatures else 1 << v
            while value:
                key = (value & -value).bit_length() - 1
                if key not in basis:
                    basis[key] = value
                    selected.append(v)
                    used.add(v)
                    break
                value ^= basis[key]
            if len(basis) == delta:
                break
        else:
            raise ValueError("insufficient independent affine coordinates")
    return np.reshape(selected, (groups, delta))


class WorkingGraph:
    def __init__(self, model, spec):
        source = original_matrix(model)
        m = source.shape[0]
        extra = round(m * spec.redundancy)
        sizes = np.diff(source.indptr)
        left = np.argsort(np.where(sizes > 0, sizes, np.iinfo(np.int32).max), kind="stable")
        duplicated = extra if spec.family == "duplicate" else extra // 2 if spec.family == "mixed" else 0
        pairs = [(int(a), -1) for a in np.resize(left[sizes[left] > 0], duplicated)]
        if extra > duplicated:
            integer = source.astype(np.int32)
            shared = (integer @ integer.T).tocoo()
            mask = (shared.row < shared.col) & (shared.data >= 2)
            a, b, overlap = shared.row[mask], shared.col[mask], shared.data[mask]
            weight = sizes[a] + sizes[b] - 2 * overlap
            keep = weight > 0
            a, b, overlap, weight = a[keep], b[keep], overlap[keep], weight[keep]
            order = np.lexsort((b, a, -overlap, weight))
            # Favor different detector neighborhoods when many pairs tie.
            use = np.zeros(m, np.int32)
            pending = extra - duplicated
            for bound in (1, 2, 4):
                for k in order:
                    u, v = int(a[k]), int(b[k])
                    if use[u] >= bound or use[v] >= bound or weight[k] == 0:
                        continue
                    pairs.append((u, v))
                    use[u] += 1
                    use[v] += 1
                    weight[k] = 0
                    pending -= 1
                    if pending == 0:
                        break
                if pending == 0:
                    break
        self.pairs = np.asarray(pairs, dtype=np.int64).reshape(-1, 2)
        columns = [source.indices[source.indptr[i]:source.indptr[i + 1]] for i in range(m)]
        rows = columns + [columns[u] if v < 0 else np.setxor1d(columns[u], columns[v], assume_unique=True)
                          for u, v in self.pairs]
        self.row_ptr = np.r_[0, np.cumsum([len(r) for r in rows], dtype=np.int64)]
        self.columns = np.concatenate(rows).astype(np.int64)
        self.sha256 = sha256(self.row_ptr.tobytes() + self.columns.tobytes() + self.pairs.tobytes()).hexdigest()

    def map(self, syndrome):
        a, b = self.pairs.T
        extension = syndrome[:, a] ^ (syndrome[:, np.maximum(b, 0)] * (b >= 0))
        return np.ascontiguousarray(np.column_stack((syndrome, extension)), dtype=np.uint8)


@njit(cache=True, parallel=True)
def _cpu_batch(rows, columns, prior, syndrome, fixed, cap, controls, posterior):
    count, n = fixed.shape
    candidates = np.empty((count, n), np.uint8)
    posts = np.empty((count, n if posterior else 0), np.float64)
    metrics = np.zeros((count, 4), dtype=np.int64)
    inherited = prior[columns]
    gamma = np.zeros(n, np.float64)
    for i in prange(count):
        kernel = controls.copy()
        result = segment(rows, columns, prior, syndrome[i], fixed[i], inherited, prior, gamma, cap, False, kernel)
        candidates[i] = result[0]
        if posterior:
            posts[i] = result[1]
        metrics[i, 0] = result[4]
        metrics[i, 1] = result[5]
        metrics[i, 2] = 2 * result[5] * result[6]
        metrics[i, 3] = int(kernel[3])
    return candidates, posts, metrics


class CpuSegment:
    def __init__(self, graph, prior, capacity):
        self.graph = graph
        self.prior = prior

    def run(self, syndrome, fixed, cap, controls, posterior=False):
        kernel = np.array([*controls, 0.0], np.float64)
        return _cpu_batch(self.graph.row_ptr, self.graph.columns, self.prior, syndrome, fixed, cap, kernel, posterior)


class CircuitAsced:
    """Decode a measured detector batch. The evaluator owns observable truth."""

    def __init__(self, model: DemBinaryModel, spec: AscedSpec, backend="cpu", capacity=64):
        if type(capacity) is not int or capacity < 1 or min(model.table.check_count, model.table.variable_count) == 0:
            raise ValueError("positive capacity and a nonempty detector model required")
        self.model = model
        self.spec = spec
        self.source = original_matrix(model)
        self.free = free_coordinates(model)
        self.signatures = quotient_signatures(model) if spec.quotient_splits else None
        self.incident = np.bincount(model.variables, minlength=model.table.variable_count) > 0
        self.working = WorkingGraph(model, spec)
        if spec.paths and spec.family != "original" and not len(self.working.pairs):
            raise ValueError("no eligible redundant parity rows for this model")
        if spec.groups * spec.delta > np.count_nonzero(self.free):
            raise ValueError("insufficient independent fault coordinates for the affine list")
        if backend == "cuda":
            from .asced_cuda import CudaSegment
            engine = CudaSegment
        elif backend == "cpu":
            engine = CpuSegment
        else:
            raise ValueError("unsupported aSCED backend")
        base = self.working if spec.family == "original" else WorkingGraph(model, AscedSpec(groups=0))
        self.base = engine(base, model.prior_llrs, capacity)
        self.ensemble = self.base if base is self.working else engine(self.working, model.prior_llrs, capacity)
        self.capacity = capacity
        self.map_candidate = (model.prior_llrs <= 0).astype(np.uint8)
        self.map_syndrome = np.asarray(self.source @ self.map_candidate, dtype=np.uint8) & 1

    def splitters(self, post, target, candidates):
        spec = self.spec
        free = np.flatnonzero(self.incident if spec.quotient_splits else self.free)
        if spec.delta == 0:
            return np.empty((len(post), spec.groups, 0), np.int64)
        if spec.split_order == "residual":
            residual = target ^ ((self.source @ candidates.T).T & 1)
            incident = (self.source.T @ residual.T.astype(np.int32)).T[:, free] > 0
        else:
            incident = np.zeros((len(post), len(free)), bool)
        order = np.lexsort((np.abs(post[:, free]), ~incident), axis=1)
        if self.signatures is not None:
            return np.array([independent_assignment_groups(free[row], self.signatures, spec.groups, spec.delta)
                             for row in order])
        return free[order[:, :spec.groups * spec.delta]].reshape(len(post), spec.groups, spec.delta)

    def _decode(self, observed):
        model, spec = self.model, self.spec
        target = np.ascontiguousarray(observed ^ model.syndrome_bias)
        size, n = len(target), model.table.variable_count
        candidates = np.broadcast_to(self.map_candidate, (size, n)).copy()
        stats = np.zeros((size, 4), np.int64)
        stats[:, 0] = np.all(target == self.map_syndrome, axis=1)
        selected = np.full(size, -1, np.int16)
        path_stats = np.zeros((size, spec.paths, 4), np.int64)
        costs = np.full((size, spec.paths), np.inf)
        splits = np.full((size, spec.groups, spec.delta), -1, np.int32)
        probe = np.flatnonzero(stats[:, 0] == 0)
        if len(probe):
            fixed = np.full((len(probe), n), -1, np.int8)
            res, post, work = self.base.run(target[probe], fixed, 40, (0., 1., 0.), posterior=bool(spec.paths))
            candidates[probe], stats[probe] = res, work
            failed = work[:, 0] == 0
            active = probe[failed]
            if spec.paths and len(active):
                splits[active] = self.splitters(post[failed], target[active], res[failed])
                best = np.full(len(active), np.inf)
                mapped = self.working.map(target[active])
                fixed = np.full((len(active), n), -1, np.int8)
                for path in range(spec.paths):
                    fixed.fill(-1)
                    engine, syndrome = self.ensemble, mapped
                    if path < spec.affine_paths:
                        group, virtual = divmod(path, 1 << spec.delta)
                        pins = splits[active, group]
                        fixed[np.arange(len(active))[:, None], pins] = (virtual >> np.arange(spec.delta)) & 1
                    elif path == spec.affine_paths:
                        engine, syndrome = self.base, target[active]
                    trial, _, meters = engine.run(syndrome, fixed, spec.iterations, (spec.damping, spec.alpha, spec.beta))
                    valid = meters[:, 0].astype(bool)
                    if np.any(valid & np.any(((self.source @ trial.T).T & 1) != target[active], axis=1)):
                        raise ValueError("working convergence disagrees with original detector equations")
                    path_stats[active, path] = meters
                    cost = (trial * model.prior_llrs).sum(axis=1) if spec.selection == "prior" else trial.sum(axis=1)
                    costs[active[valid], path] = cost[valid]
                    better = valid & (cost < best)
                    selected[active[better]] = path
                    candidates[active[better]] = trial[better]
                    best[better] = cost[better]
                stats[active, 0] = selected[active] >= 0
                stats[active, 1:] += path_stats[active, :, 1:].sum(axis=1)
        return candidates, stats, selected, path_stats, splits, costs

    def decode(self, detector_samples):
        samples = np.asarray(detector_samples)
        if (samples.ndim != 2 or samples.shape[1] != self.source.shape[0] or not len(samples)
                or samples.dtype.kind not in "biu" or np.any((samples != 0) & (samples != 1))):
            raise ValueError("expected nonempty binary detector shots")
        blocks = [self._decode(np.asarray(samples[i:i + self.capacity], np.uint8))
                  for i in range(0, len(samples), self.capacity)]
        return tuple(np.concatenate(block) for block in zip(*blocks, strict=True))
