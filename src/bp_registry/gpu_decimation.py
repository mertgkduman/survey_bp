"""Device-resident, persistent-message BPGD and Q-BPGD on canonical CSR graphs."""
from dataclasses import dataclass
from hashlib import sha256
import math
from pathlib import Path

import numpy as np
from numba import cuda, config, njit

from .canonical.compiled import CompiledBinaryFlooding, _paper_binary_run_priors
from .circuit.dem import DemBinaryModel
from .compiled_contracts import immutable_array
from .gpu import _digest, _json
from .quaternary.compiled import CompiledBp4Graph, _decode_qbpgd_v2
from .quaternary.numerics import QuaternaryNumericalProfileV2, QuaternaryNumericalProfileV3

ORDERS = {"most_reliable": 0, "uniform_random": 1, "top_gap_random": 2}


@dataclass(frozen=True)
class DecimationBatch:
    """Candidates and work in input order with immutable fixation lineage.

    Each lineage entry encodes four times the original variable ID plus its
    selected binary or Pauli state. Entries after the fixation count are -1.
    Work columns are convergence, sweeps, rounds, and fixations.
    """
    candidates: np.ndarray
    work: np.ndarray
    lineage: np.ndarray
    evidence_json: str

    @property
    def converged(self):
        return self.work[:, 0] != 0

    @property
    def iterations(self):
        return self.work[:, 1]

    @property
    def fixations(self):
        return self.work[:, 3]


@njit(nogil=True)
def _cpu_decimation(rows, vptr, vedges, cols, labels, prior, syndromes, rounds, sweeps,
                    order, gap, draws, fixation_epsilon, cap, product_epsilon, damping):
    size, (n, states) = len(syndromes), prior.shape
    candidates = np.zeros((size, n), np.uint8)
    work = np.zeros((size, 4), np.int64)
    lineage = np.full((size, rounds), -1, np.int64)
    for i in range(size):
        if not syndromes[i].any():
            work[i, 0] = 1
            continue
        if states == 1:
            candidate, valid, steps, used, fixed = _paper_binary_run_priors(
                rows, cols, syndromes[i], prior[:, 0], sweeps, rounds, order, gap, draws[i], lineage[i])
        else:
            candidate, steps, used, fixed, valid = _decode_qbpgd_v2(
                rows, vptr, vedges, cols, labels, prior, syndromes[i], sweeps,
                fixation_epsilon, rounds, cap, product_epsilon, damping, lineage[i])
        candidates[i], work[i, 0], work[i, 1], work[i, 2], work[i, 3] = candidate, valid, steps, used, fixed
    return candidates, work, lineage


class CudaDecimation:
    """Reusable graph and float64 guided controller with no implicit CPU fallback."""

    @classmethod
    def from_binary(cls, graph, *, error_rate, allow_simulator=False):
        """Published binary SPA/finite-bias interpretation on a CSS half."""
        if not isinstance(graph, CompiledBinaryFlooding) or graph.rule != "spa" or graph.policy is not None:
            raise ValueError("BPGD requires a compiled paper SPA graph")
        _, prior = graph._inputs(np.zeros(graph.table.check_count, np.uint8), error_rate)
        n = graph.table.variable_count
        return cls._binary(graph.row_ptr, graph.variables, np.full(n, prior), "binary-css", None, allow_simulator)

    @classmethod
    def from_dem(cls, model, *, allow_simulator=False):
        """The same BPGD sweep with one canonical prior per Stim DEM fault."""
        if not isinstance(model, DemBinaryModel):
            raise ValueError("circuit BPGD requires a canonical DEM model")
        return cls._binary(model.row_ptr, model.variables, model.prior_llrs, "binary-dem", model, allow_simulator)

    @classmethod
    def _binary(cls, rows, cols, prior, family, model, allow_simulator):
        counts = np.bincount(cols, minlength=len(prior))
        return cls((rows, np.r_[0, np.cumsum(counts)], np.argsort(cols, kind="stable"),
                    cols, np.ones(len(cols), np.uint8), prior[:, None]), family, model,
                   math.inf, 1e-10, 0.0, allow_simulator)

    @classmethod
    def from_pauli(cls, graph, *, allow_simulator=False):
        """Historical exact-unity Q-BPGD with persistent BP4 messages."""
        if (not isinstance(graph, CompiledBp4Graph) or graph.policy is not None or
                not isinstance(graph.profile, QuaternaryNumericalProfileV2) or
                isinstance(graph.profile, QuaternaryNumericalProfileV3) or graph.profile.check_rule != "tanh_product"):
            raise ValueError("Q-BPGD requires an explicit tanh-product v2 Pauli graph")
        profile = graph.profile
        return cls((graph.row_ptr, graph.variable_ptr, graph.variable_edges, graph.variables,
                    graph.labels, graph.prior_llrs), "quaternary", None,
                   math.inf if profile.check_cap is None else profile.check_cap,
                   profile.product_epsilon, profile.v2c_damping, allow_simulator)

    def __init__(self, arrays, family, model, cap, product_epsilon, damping, allow_simulator):
        if not len(arrays[-1]):
            raise ValueError("guided decimation requires a nonempty variable set")
        if type(allow_simulator) is not bool:
            raise ValueError("allow_simulator must be boolean")
        if config.ENABLE_CUDASIM and not allow_simulator:
            raise RuntimeError("CUDA simulator requires explicit allow_simulator=True")
        if not cuda.is_available():
            raise RuntimeError("CUDA device unavailable")
        self._graph = tuple(immutable_array(a, a.dtype) for a in arrays)
        self._device = tuple(cuda.to_device(a) for a in self._graph)
        self._family, self._dem = family, model
        self._cap, self._product_epsilon, self._damping = cap, product_epsilon, damping
        self._graph_id = _digest(*self._graph)
        filename = Path(__file__).with_name("cuda_kernels.py")
        self._kernel_id = sha256(filename.read_bytes()).hexdigest()

    def _inputs(self, syndromes, sweeps_per_round, round_limit, epsilon, order, gap, random_draws):
        m, n = len(self._graph[0]) - 1, len(self._graph[-1])
        s = np.asarray(syndromes)
        if (s.ndim != 2 or s.shape[1] != m or s.dtype.kind not in "bui" or
                np.any((s != 0) & (s != 1))):
            raise ValueError("syndromes must be a binary shot-by-check matrix")
        s = np.array(s, np.uint8, order="C", copy=True)
        if self._dem is not None:
            s ^= self._dem.syndrome_bias
        if type(sweeps_per_round) is not int or sweeps_per_round < 1:
            raise ValueError("sweeps_per_round must be a positive integer")
        if round_limit is not None and (type(round_limit) is not int or round_limit < 1):
            raise ValueError("round_limit must be a positive integer")
        rounds = min(n, round_limit or n)
        if sweeps_per_round * rounds >= np.iinfo(np.int64).max:
            raise ValueError("sweep limits exceed int64")
        if isinstance(epsilon, (bool, np.bool_)) or not math.isfinite(epsilon) or not 0 < epsilon < 1:
            raise ValueError("epsilon must be in (0, 1)")
        if not math.isfinite(gap) or gap < 0 or order not in ORDERS:
            raise ValueError("unknown order or invalid gap")
        if self._family == "quaternary":
            if order != "most_reliable":
                raise ValueError("Q-BPGD admits most_reliable order")
            if not math.isfinite((1.0 - epsilon) / epsilon):
                raise ValueError("Q-BPGD fixation odds must be representable in float64")
        if self._family != "quaternary" and epsilon != 1e-10:
            raise ValueError("binary BPGD uses fixed magnitude 25")
        if order == "most_reliable":
            if random_draws is not None or gap != 0:
                raise ValueError("deterministic order accepts neither draws nor a gap")
            draws = np.empty((len(s), 0), np.float64)
        else:
            draws = np.asarray(random_draws)
            if (draws.shape != (len(s), rounds) or draws.dtype.kind not in "fui" or
                    not np.isfinite(draws).all() or np.any((draws < 0) | (draws >= 1))):
                raise ValueError("draws must provide one [0, 1) value per shot and round")
            draws = np.ascontiguousarray(draws, dtype=np.float64)
            if order == "uniform_random" and gap != 0:
                raise ValueError("a gap applies to top_gap_random")
        return s, rounds, draws

    def run_batch(self, syndromes, *, sweeps_per_round=10, round_limit=None, epsilon=1e-10,
                  order="most_reliable", gap=0.0, random_draws=None, workspace_bytes=256 * 1024**2):
        """Decode a batch and return selected fault or Pauli words and fixation work."""
        from .cuda_kernels import decimation

        s, rounds, draws = self._inputs(syndromes, sweeps_per_round, round_limit, epsilon, order, gap, random_draws)
        if type(workspace_bytes) is not int or workspace_bytes < 1:
            raise ValueError("workspace_bytes must be positive")
        n, states = self._graph[-1].shape
        edges = len(self._graph[3])
        per_shot = 8 * (edges * (states + 3) + 2 * n * states + draws.shape[1] + rounds + 5) + 2 * n + s.shape[1]
        size = min(65535, workspace_bytes // per_shot)
        if not size and len(s):
            raise ValueError("workspace cannot hold one shot")
        c = np.empty((len(s), n), np.uint8)
        work = np.empty((len(s), 4), np.int64)
        lineage = np.full((len(s), rounds), -1, np.int64)
        if self._family == "quaternary":
            total = 1.0 + 2.0 * epsilon
            high, low = (1.0 - epsilon) / total, epsilon / total
            pos, neg = math.log(high / low), math.log(low / high)
        else:
            pos, neg = 25.0, -25.0
        if len(s):
            k = min(size, len(s))
            buffers = tuple(cuda.device_array(shape, dtype) for shape, dtype in (
                ((k, edges, states), np.float64), *((((k, edges), np.float64),) * 3),
                ((k, n, states), np.float64), ((k, n), np.uint8),
                ((k, n, states), np.float64), ((k, n), np.uint8), ((k, rounds), np.int64),
                ((k, 5), np.int64),
            ))
            for first in range(0, len(s), k):
                last = min(first + k, len(s))
                count = last - first
                decimation[count, 128](*self._device, cuda.to_device(s[first:last]), sweeps_per_round, rounds,
                                       self._damping, self._cap, self._product_epsilon, pos, neg,
                                       ORDERS[order], float(gap), cuda.to_device(draws[first:last]), *buffers)
                stats = buffers[-1][:count].copy_to_host()
                if np.any(stats[:, 4]):
                    raise FloatingPointError("nonfinite CUDA decimation state; entire batch rejected")
                c[first:last], work[first:last] = buffers[5][:count].copy_to_host(), stats[:, :4]
                fixed = buffers[-2][:count].copy_to_host()
                lineage[first:last] = np.where(np.arange(rounds) < stats[:, 3, None], fixed, -1)
        header = {
            "schema": "cuda-decimation-v1", "family": self._family,
            "backend": "simulator" if config.ENABLE_CUDASIM else "cuda",
            "graph_and_priors_sha256": self._graph_id, "kernel_sha256": self._kernel_id,
            "dem_sha256": None if self._dem is None else self._dem.execution_sha256,
            "syndromes_sha256": _digest(s), "draws_sha256": _digest(draws),
            "sweeps_per_round": sweeps_per_round, "round_limit": rounds,
            "order": order, "gap": gap, "epsilon": epsilon, "damping": self._damping,
            "check_cap": None if math.isinf(self._cap) else self._cap, "product_epsilon": self._product_epsilon,
            "zero_syndrome_shortcut": True, "result_sha256": _digest(c, work, lineage),
        }
        return DecimationBatch(*(immutable_array(a, a.dtype) for a in (c, work, lineage)), _json(header))

    def cpu_reference(self, syndromes, *, sweeps_per_round=10, round_limit=None, epsilon=1e-10,
                      order="most_reliable", gap=0.0, random_draws=None):
        """Replay input rows via the existing compiled CPU decimation routines."""
        s, rounds, draws = self._inputs(syndromes, sweeps_per_round, round_limit, epsilon, order, gap, random_draws)
        return _cpu_decimation(*self._graph, s, rounds, sweeps_per_round, ORDERS[order], float(gap),
                               draws, float(epsilon), self._cap, self._product_epsilon, self._damping)
