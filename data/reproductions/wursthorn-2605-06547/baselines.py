"""Comparator decoders for the toric and GB126 figure panels."""

from types import SimpleNamespace

import numpy as np
from numba import njit

from bp_registry.canonical.compiled import _candidate_matches, _policy_sweep_into
from bp_registry.postprocessing.osd_v2 import Osd


@njit(cache=True)
def _run_spa(row_ptr, columns, n, observed, prior, cap):
    old = prior[columns].copy()
    new, c2v = np.empty_like(old), np.empty_like(old)
    beliefs = np.empty(n, dtype=np.float64)
    candidate = np.empty(n, dtype=np.uint8)
    for iteration in range(1, cap + 1):
        _policy_sweep_into(row_ptr, columns, n, old, observed, prior,
                           2, 1., False, 0, 0., 1., 1., 0.,
                           c2v, beliefs, candidate, new, True, 1e-10)
        if _candidate_matches(row_ptr, columns, candidate, observed):
            return candidate, beliefs, True, iteration
        old, new = new, old
    return candidate, beliefs, False, cap


def _split(checks):
    x = np.flatnonzero(np.any(checks == 1, axis=1))
    z = np.flatnonzero(np.any(checks == 3, axis=1))
    if len(x) + len(z) != len(checks) or np.intersect1d(x, z).size or np.any(checks == 2):
        raise ValueError("Expected pure CSS rows")
    return x, z


def _joint(x, z):
    return np.asarray([[0, 3], [1, 2]], dtype=np.uint8)[x, z]


class BinaryBp:
    """Independent CSS component BP on one jointly sampled Pauli error."""

    bp_calls = 2

    def __init__(self, checks, p, policy):
        from bp_registry.canonical.compiled import CompiledBinaryFlooding
        from bp_registry.canonical.numerics import BINARY_SPA_F64_V2

        self.x_rows, self.z_rows = _split(checks)
        rule = "spa" if policy.check_rule == "sum_product" else "min_sum"
        self.x_graph, self.z_graph = (
            CompiledBinaryFlooding.from_check_matrix(
                (checks[rows] != 0).astype(np.uint8), rule=rule,
                profile=BINARY_SPA_F64_V2, policy=policy)
            for rows in (self.z_rows, self.x_rows)
        )
        if self.x_graph.table.edge_count != self.z_graph.table.edge_count:
            raise ValueError("Combined sweep accounting requires equal CSS component edge counts")
        self.edge_count = self.x_graph.table.edge_count
        self.error_rate = 2 * p / 3
        self.effective_numerics = {
            "decoder": "canonical separate CSS BP", "per_component_prior": self.error_rate,
            "schedule": "flooding", "policy": policy.as_evidence(),
        }

    def run_batch(self, syndrome, *, max_iterations, workers):
        x = self.x_graph.run_batch(syndrome[:, self.z_rows], error_rate=self.error_rate,
                                   max_iterations=max_iterations, workers=workers)
        z = self.z_graph.run_batch(syndrome[:, self.x_rows], error_rate=self.error_rate,
                                   max_iterations=max_iterations, workers=workers)
        return SimpleNamespace(candidates=_joint(x.candidates, z.candidates),
                               iterations=x.iterations + z.iterations,
                               converged=x.converged & z.converged)


def standalone_bp(checks, p, family, controls):
    """Build a matched ordinary-graph BP comparison arm."""
    from bp_registry.quaternary.compiled import CompiledBp4Graph
    from bp_registry.resolution import BpFloodingPolicy, ResolutionPolicy

    if family not in {"binary", "joint"}:
        raise ValueError(f"Unknown BP comparison family: {family}")
    policy = BpFloodingPolicy(
        **controls, resolution=ResolutionPolicy("float64"),
        hard_decision="map_pauli" if family == "joint" else "min_llr",
        zero_syndrome_shortcut=False, version="bp-flooding-policy-v2",
        check_stabilization="exact_unity", product_epsilon=1e-10)
    if family == "binary":
        return BinaryBp(checks, p, policy)
    prior = np.broadcast_to([1-p, p/3, p/3, p/3], (checks.shape[1], 4))
    return CompiledBp4Graph.from_working_checks(checks, prior, policy=policy)


class Matching:
    cap = 0
    bp_calls = 0
    edge_count = 0

    def __init__(self, checks, p, correlated):
        import pymatching
        import stim

        self.correlated = correlated
        self.n = checks.shape[1]
        self.effective_numerics = {"decoder": "correlated MWPM" if correlated else "binary MWPM",
                                   "pymatching": pymatching.__version__, "stim": stim.__version__}
        if not correlated:
            self.x_rows, self.z_rows = _split(checks)
            self.x_matcher = pymatching.Matching(checks[self.z_rows] != 0)
            self.z_matcher = pymatching.Matching(checks[self.x_rows] != 0)
            return
        model = stim.DetectorErrorModel()
        for qubit, column in enumerate(checks.T):
            x_event = [stim.DemTarget.relative_detector_id(int(i)) for i in np.flatnonzero(column == 3)]
            z_event = [stim.DemTarget.relative_detector_id(int(i)) for i in np.flatnonzero(column == 1)]
            if not 1 <= len(x_event) <= 2 or not 1 <= len(z_event) <= 2:
                raise ValueError("Toric comparator needs graphlike X and Z events")
            x_event.append(stim.DemTarget.logical_observable_id(qubit))
            z_event.append(stim.DemTarget.logical_observable_id(self.n + qubit))
            for targets in (x_event, z_event, [*x_event, stim.DemTarget.separator(), *z_event]):
                model.append("error", p / 3, targets)
        self.matcher = pymatching.Matching.from_detector_error_model(model, enable_correlations=True)

    def run_batch(self, syndrome, **_):
        if self.correlated:
            components = self.matcher.decode_batch(syndrome, enable_correlations=True)
            x, z = np.split(components, (self.n,), axis=1)
        else:
            x = self.x_matcher.decode_batch(syndrome[:, self.z_rows])
            z = self.z_matcher.decode_batch(syndrome[:, self.x_rows])
        return SimpleNamespace(candidates=_joint(x, z), iterations=np.zeros(len(syndrome), dtype=np.uint16),
                               converged=np.ones(len(syndrome), dtype=bool), osd_calls=None)


class BpOsd:
    cap = 200
    bp_calls = 2

    def __init__(self, checks, p):
        self.x_rows, self.z_rows = _split(checks)
        n = checks.shape[1]
        hx, hz = np.asarray(checks[self.x_rows] != 0, dtype=np.uint8), np.asarray(checks[self.z_rows] != 0, dtype=np.uint8)
        self.x_processor = Osd(hz, method="OSD_CS", order=10, channel_probabilities=np.full(n, p))
        self.z_processor = Osd(hx, method="OSD_CS", order=10, channel_probabilities=np.full(n, p))
        if self.x_processor.nnz != self.z_processor.nnz:
            raise ValueError("Combined iteration counter requires equal CSS edge counts")
        self.edge_count = self.x_processor.nnz
        self.prior = np.full(n, np.log((1-p)/p))
        self.effective_numerics = {"decoder": "canonical SPA + OSD-CS", "order": 10, "per_component_prior": p,
                                   "schedule": "flooding", "sum_product": "stable_tanh"}

    def run_batch(self, syndrome, **_):
        results, iterations, osd_calls = [], [], []
        for shot in syndrome:
            selected = []
            count = fallback_calls = 0
            for processor, rows in ((self.x_processor, self.z_rows), (self.z_processor, self.x_rows)):
                observed = shot[rows]
                candidate, beliefs, converged, used = _run_spa(
                    processor.row_ptr, processor.columns, processor.n, observed, self.prior, self.cap)
                if not converged:
                    candidate = processor.decode(observed, beliefs).candidate
                    fallback_calls += 1
                selected.append(candidate)
                count += used
            results.append(_joint(*selected))
            iterations.append(count)
            osd_calls.append(fallback_calls)
        return SimpleNamespace(candidates=np.asarray(results), iterations=np.asarray(iterations),
                               converged=np.ones(len(syndrome), dtype=bool), osd_calls=np.asarray(osd_calls))
