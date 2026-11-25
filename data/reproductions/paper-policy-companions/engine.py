"""Canonical decoder adapters and outcome evaluation for one frozen campaign point."""
from dataclasses import replace
import json
import math
from types import SimpleNamespace

import numpy as np
from numba import njit
from scipy.sparse import csr_matrix

from bp_registry.canonical.compiled import CompiledBinaryFlooding, _candidate_matches, _paper_binary_run_priors
from bp_registry.canonical.numerics import BINARY_SPA_F64_V2
from bp_registry.canonical.policy_decoder import BinaryPolicyDecoder, BinaryPolicy
from bp_registry.canonical.schedules import EdgeTable
from bp_registry.canonical.vector_flooding import decode_vector_policy
from bp_registry.circuit import advanced_minsum as advanced
from bp_registry.circuit.dem import DemBinaryModel
from bp_registry.css import CssCode
from bp_registry.quaternary.compiled import CompiledBp4Graph, _decode, _decode_policy, _decode_qbpgd_policy, _decode_qbpgd_v2
from bp_registry.quaternary.numerics import QBP4_F64_V1, QBP4_F64_V2
from bp_registry.resolution import BpFloodingPolicy, ResolutionPolicy, STABLE_SPA_F64

from design import EXACT_DISTANCE, PAULI, REPO, SHARED, digest, key, read

MIN_SUM = BpFloodingPolicy(check_rule="min_sum", version="bp-flooding-policy-v2",
                          check_stabilization="exact_unity", product_epsilon=1e-10)
FORMATS = ("float64", "float32", "float16", "int8", "int16", "int32")
FAST = {m: k for k, m in enumerate(("spa", "bpgd", "tuned-bpgd", "priortilt", "relay", "beam"), 1)}


def seed(*value):
    return int(key(value)[:15], 16)


def thaw(binding):
    path = REPO / binding["path"]
    if digest(path) != binding["sha256"]:
        raise ValueError(f"Input hash differs {path}")
    return path


def binary_table(h, prior):
    base = CompiledBinaryFlooding.from_check_matrix(h, profile=BINARY_SPA_F64_V2)
    return base, np.full(base.table.variable_count, prior)


def resolution(controls):
    fmt = FORMATS[min(5, int(controls["format"]))]
    return ResolutionPolicy(fmt, scale={"int8": 8, "int16": 32, "int32": 256}.get(fmt), coefficients="same")


def numeric(method, controls):
    res = resolution(controls) if "resolution" in method else ResolutionPolicy()
    base = STABLE_SPA_F64 if method in ("spa", "damped", "bp4-spa") else MIN_SUM
    alpha = controls.get("alpha", 1.)
    beta = controls.get("beta", 0.)
    return replace(base, resolution=res, damping=controls.get("damping", 0.), alpha=alpha, beta=beta)


def configure(method, controls, cap):
    steps = max(1, min(cap, round(controls["sweeps"])))
    initial = max(1, min(cap, round(controls.get("initial", 20))))
    repeats = max(0, (cap - initial) // steps)
    gamma = controls.get("gamma", .125)
    center, half = controls.get("center", .21), controls.get("span", .9) / 2
    lo, hi = max(-.74, center - half), min(.98, center + half)
    ends = np.array(sorted({repeats // 3, 2 * repeats // 3} - {0, repeats}), dtype=np.int64)
    phases = np.array([[controls.get(f"pi{i}", .5), controls.get(f"c1{i}", .15),
                        controls.get(f"c2{i}", .1), controls.get(f"theta{i}", 1.)]
                       for i in range(len(ends) + 1)])
    width = round(controls.get("width", 4))
    depth = 0
    while depth < 10 and initial + steps * sum(2 * min(width, 2**d) for d in range(depth + 1)) <= cap:
        depth += 1
    return steps, initial, repeats, (gamma, lo, hi), ends, phases, width, depth


@njit(cache=True)
def tuned_bpgd(rows, cols, prior, syndrome, steps, rounds, damping, alpha, beta):
    live = prior.copy()
    old = live[cols]
    new, c2v, beliefs = np.empty_like(old), np.empty_like(old), live.copy()
    candidate = np.zeros(len(live), np.uint8)
    eligible = np.ones(len(live), np.bool_)
    kernel = np.array([damping, alpha, beta, 0.])
    done = 0
    for r in range(rounds):
        for _ in range(steps):
            advanced.sweep(rows, cols, len(live), old, syndrome, live, c2v, beliefs, candidate, new, kernel)
            old, new = new, old
            done += 1
        if _candidate_matches(rows, cols, candidate, syndrome):
            return candidate, done, r, int(kernel[3])
        best, target = -1., -1
        for v in range(len(live)):
            if eligible[v] and abs(beliefs[v]) > best:
                target, best = v, abs(beliefs[v])
        eligible[target] = False
        live[target] = 25. if beliefs[target] > 0. else -25.
    return candidate, done, rounds, int(kernel[3])


@njit(cache=True, nogil=True)
def binary_batch(rows, cols, prior, syndromes, ids, method, cap, knob, policy,
                 controls, starts, phases, memory, width, depth, rng_seed):
    n, edges = len(prior), len(cols)
    candidates = np.zeros((len(ids), n), np.uint8)
    work = np.zeros((len(ids), 4), np.int64)
    t, initial, repeats = controls
    degree = np.bincount(cols, minlength=n)
    for i in range(len(ids)):
        s = syndromes[i]
        if not s.any():
            continue
        if method == 2:
            candidate, _, sweeps, _, fixes = _paper_binary_run_priors(
                rows, cols, s, prior, t, min(n, cap // t), 0, 0., np.empty(0))
            work[i] = np.array([sweeps, 2 * edges * sweeps, fixes, 0])
        elif method == 3:
            candidate, sweeps, fixes, guards = tuned_bpgd(rows, cols, prior, s, t, min(n, cap // t), *knob)
            work[i] = np.array([sweeps, 2 * edges * sweeps, fixes, guards])
        elif method in (4, 5, 6):
            kernel = np.array([knob[0], knob[1], knob[2], 0.])
            if method == 4:
                r = advanced.tilt(rows, cols, prior, s, initial, min(t, initial), repeats, starts, phases,
                                  rng_seed, ids[i], kernel)
            elif method == 5:
                r = advanced.relay(rows, cols, prior, s, initial, t, repeats, memory[0], memory[1], memory[2],
                                   rng_seed, ids[i], kernel)
            else:
                r = advanced.beam(rows, cols, prior, s, initial, t, width, depth, degree, kernel)
            candidate = r[0]
            work[i] = np.array([r[3], r[4], r[6] + r[7], int(kernel[3])])
        elif method == 7:
            kernel = np.array([knob[0], knob[1], knob[2], 0.])
            fixed = np.full(n, -1, np.int8)
            r = advanced.segment(rows, cols, prior, s, fixed, prior[cols], prior, np.zeros(n), cap, False, kernel)
            candidate, k = r[0], r[5]
            work[i] = np.array([k, 2 * edges * k, 0, int(kernel[3])])
        else:
            fmt, scale, rule, d, f, alpha, beta, stab = policy
            candidate, _, measured, _ = decode_vector_policy(
                rows, cols, prior, s, cap, int(fmt), int(scale), False, int(rule), d, f, alpha, beta,
                True, int(stab), 1e-10)
            work[i, 0], work[i, 1] = measured, 2 * edges * measured
        candidates[i] = candidate
    return candidates, work


@njit(cache=True, nogil=True)
def pauli_batch(rows, vptr, vedges, cols, labels, prior, syndromes, method, cap, t,
                eps, inh, policy, stab):
    c = np.zeros((len(syndromes), len(prior)), np.uint8)
    w = np.zeros((len(syndromes), 4), np.int64)
    for i in range(len(syndromes)):
        s = syndromes[i]
        if not s.any():
            continue
        fixes = 0
        if method == 1:
            cand, k, _, fixes, _ = _decode_qbpgd_v2(
                rows, vptr, vedges, cols, labels, prior, s, t, eps, min(len(prior), cap // t), np.inf, 1e-10, .1)
        elif method == 2:
            cand, k, _, fixes, _ = _decode_qbpgd_policy(
                rows, vptr, vedges, cols, labels, prior, s, t, eps, min(len(prior), cap // t),
                2, 1, 1, 1, policy[0], policy[1], policy[2], policy[3], 2, True)
        elif method == 3:
            cand, k, _ = _decode(rows, vptr, vedges, cols, labels, prior, s, 25., cap, True, inh)
        else:
            cand, k, _ = _decode_policy(rows, vptr, vedges, cols, labels, prior, s, cap,
                                         int(policy[4]), int(policy[5]), 1, int(policy[6]),
                                         policy[0], policy[1], policy[2], policy[3], 2, True, True, stab, 1e-10, True)
        c[i] = cand
        w[i] = np.array([k, 4 * len(cols) * k, fixes, 0])
    return c, w


def color_checks(h):
    used = [set() for _ in range(h.shape[1])]
    partition = []
    for i, row in enumerate(h):
        incident = np.flatnonzero(row)
        colors = set().union(*(used[v] for v in incident))
        c = next(k for k in range(len(partition) + 1) if k not in colors)
        if c == len(partition):
            partition.append([])
        partition[c].append(i)
        for v in incident:
            used[v].add(c)
    return tuple(tuple(x) for x in partition)


def policy_counts(execution):
    names = ("check_to_variable_updates", "variable_to_check_updates")
    work = execution.get("work")
    receipt = execution.get("receipt", {})
    if work is None:
        work = receipt.get("work")
    if work is None and receipt.get("leaves") is not None:
        return sum(policy_counts({"work": leaf[-1]}) for leaf in receipt["leaves"])
    if work is None:
        leaves = receipt.get("work_leaves")
        if leaves is None:
            raise ValueError("policy receipt lacks attributable directed work")
        return sum(policy_counts({"work": leaf["delta"]}) for leaf in leaves)
    return sum(int(work[k]) for k in names)


def shared_policy(method, ctrl, cap, h, code, identity):
    from bp_registry.canonical.contracts import MemoryCompositionSpec

    t = min(max(1, cap // 4), round(ctrl["sweeps"]))
    settings = {"max_iterations": cap}
    if method in {"layered", "check-serial", "variable-serial", "group-shuffled", "residual"}:
        settings["schedule"] = {"check-serial": "check_node_serial", "variable-serial": "variable_node_serial",
                                "group-shuffled": "group_shuffled"}.get(method, method)
        if method == "layered":
            settings["partitions"] = color_checks(h)
    elif method in {"uniform-memory", "pdbp", "pdprime", "momentum"}:
        kind, target, params = {
            "uniform-memory": ("affine_prior", "prior", {"alpha": ctrl["mix"]}),
            "pdbp": ("pdbp_field_mix", "belief", {"gamma": ctrl["mix"]}),
            "pdprime": ("pdprime_delta_mix", "belief", {"gamma": ctrl["mix"]}),
            "momentum": ("posterior_momentum", "posterior", {"gamma": ctrl["mix"], "alpha": ctrl.get("inhibit", .2)}),
        }[method]
        binding = dict(binding_id=kind, target=target, kind=kind, parameters=params, order=0,
                       history_owner=kind, state_lifetime="attempt", advance_boundary="source_iteration",
                       refresh_boundary="attempt_start", source_status="canonical_adaptation")
        settings["memory"] = MemoryCompositionSpec.model_validate_json(json.dumps({"bindings": [binding]}))
    else:
        controller = {"bpsf": "syndrome_flip", "sign-flip": "sign_flip", "restart": "restart_belief",
                      "mbbp": "mbbp"}.get(method, method)
        damping = ctrl.get("damping")
        options = {
            "bpsf": dict(baseline_sweeps=max(2, t), attempt_sweeps=t, top_k=2, max_weight=1,
                         test_cap=min(2, (cap - max(2, t)) // t), root_seed=identity),
            "impulse": dict(realization="exact_shortening", selection="first_convergence",
                            baseline_sweeps=t, attempt_sweeps=t, attempt_cap=2),
            "freezing": dict(period_sweeps=t, lifetime_sweeps=t, retry_cap=2, root_seed=identity),
            "sign-flip": dict(alpha=ctrl.get("mix", .8), trunk_sweeps=t, continuation_sweeps=t),
        }.get(method)
        if method == "restart":
            distance = EXACT_DISTANCE.get(code)
            bound = 8 if code == "b1" else (distance - 1) // 2
            options = dict(preset="b1_tcap8_mechanism" if code == "b1" else "source_exact_distance",
                           code_id="b1-ghp-882" if code == "b1" else code, eta=1, t_cap=bound,
                           exact_distance=distance, root_sweeps=min(t, max(1, cap-bound)), residual_sweeps=1)
        if method == "mbbp":
            # Augment with GF(2) combinations of original, overlapping check rows.
            h = csr_matrix(h, dtype=np.int64)
            overlaps = (h @ h.T).tocoo()
            ordered = sorted((int(i), int(j)) for i, j in zip(overlaps.row, overlaps.col) if i < j)
            if not ordered:
                raise ValueError("MBBP needs two overlapping checks for a distinct derived basis")
            transform = [int(i in ordered[0]) for i in range(h.shape[0])]
            options = {"max_iterations": t, "bases": [
                dict(member_id="original", local_ordinal=0, partition_identity="original",
                     permutation_identity="matrix-order", redundant_transforms=[]),
                dict(member_id="augmented", local_ordinal=1, partition_identity="first-overlap",
                     permutation_identity="matrix-order", redundant_transforms=[transform])]}
            damping = None
        settings = dict(controller=controller, options=options, damping_gamma=damping)
    return BinaryPolicy(**settings)


class Point:
    def __init__(self, case):
        self.case = case
        self.model = {}
        self.code = None
        self.bsc = None
        self.qgraphs = {}
        self.routes = {}
        if case["channel"] == "embedded_circuit":
            import stim
            for basis, binding in case["inputs"].items():
                circuit = stim.Circuit.from_file(str(thaw(binding)))
                self.model[basis] = (circuit, DemBinaryModel.from_dem(circuit.detector_error_model()))
        else:
            data = read(thaw(case["inputs"]))
            self.code = CssCode(*(np.asarray(data[k], np.uint8) for k in ("hx", "hz", "lx", "lz")))
            p = case["p"] if case["channel"] == "x_only" else 2 * case["p"] / 3
            self.bsc = max(1e-10, p)
            prior = np.log1p(-self.bsc) - np.log(self.bsc)
            self.model["x"] = binary_table(self.code.hz, prior)
            if case["channel"] != "x_only":
                self.model["z"] = binary_table(self.code.hx, prior)

    def cached(self, name, factory):
        if name not in self.routes:
            if len(self.routes) >= 12:
                self.routes.pop(next(iter(self.routes)))
            self.routes[name] = factory()
        return self.routes[name]

    def samples(self, group, chunk, n):
        source = seed(self.case["id"], group, chunk)
        if self.code is None:
            return {basis: circuit.compile_detector_sampler(seed=seed(source, basis)).sample(
                n, separate_observables=True)
                    for basis, (circuit, _) in self.model.items()}
        p = self.case["p"]
        rng = np.random.default_rng(source)
        prob = [1 - p, p, 0., 0.] if self.case["channel"] == "x_only" else [1 - p, p / 3, p / 3, p / 3]
        text = rng.choice(4, p=prob, size=(n, self.code.n)).astype(np.uint8)
        x, z = (text == 1) | (text == 2), text >= 2
        return {"x": (((self.code.hz @ x.astype(np.uint8).T).T % 2), text),
                "z": (((self.code.hx @ z.astype(np.uint8).T).T % 2), text)}

    def get_qgraph(self, profile, scale):
        k = (profile.profile_id, scale)
        if k not in self.qgraphs:
            p = max(1e-9, min(.49, self.case["p"] * scale))
            prior = [1 - p - 2e-8, p, 1e-8, 1e-8] if self.case["channel"] == "x_only" else [1-p,p/3,p/3,p/3]
            q = CompiledBp4Graph.from_working_checks(np.r_[self.code.hx, 3 * self.code.hz],
                                                      np.tile(prior, (self.code.n, 1)), profile=profile)
            self.qgraphs[k] = q
        return self.qgraphs[k]

    def search_cpu(self, basis, method, raw, ids, controls, cap, policy_seed):
        graph, prior, syndrome = self.binary_input(basis, raw)
        rows, cols = graph.row_ptr, graph.variables
        if method in SHARED or method == "bpsf":
            h = self.code.hz if basis == "x" and self.code is not None else (
                self.code.hx if self.code is not None else csr_matrix(
                    (np.ones(len(cols), np.uint8), cols, rows), shape=(len(rows) - 1, len(prior))).toarray())
            shared = self.cached((basis, method, key(controls), cap, policy_seed),
                lambda: BinaryPolicyDecoder(graph.table, shared_policy(method, controls, cap, h, self.case["code"], str(policy_seed))))
            candidates = np.zeros((len(ids), len(prior)), np.uint8)
            work = np.zeros((len(ids), 4), np.int64)
            for i, shot in enumerate(ids):
                if syndrome[i].any():
                    r = shared.decode(syndrome[i], prior_llrs=prior, shot_identity=str(int(shot)))
                    execution = r.ledger["execution"]
                    if method == "mbbp":
                        members = execution["receipt"]["members"]
                        check_counts = (h.shape[0], h.shape[0] + 1)
                        work[i, 0] = sum(
                            math.ceil(m["work"]["candidate_constructions"] / nchecks)
                            for m, nchecks in zip(members, check_counts, strict=True))
                    else:
                        work[i, 0] = execution.get("completed_source_iterations", r.iterations)
                    work[i, 1] = policy_counts(execution)
                    work[i, 2] = r.iterations
                    candidates[i] = r.candidate
            return candidates, work
        if method == "unicycle":
            from bp_registry.gpu_unicycle import CudaUnicycle
            u = self.cached(("unicycle", False), lambda: self.unicycle(False))
            r = u.cpu_reference(raw, max_iterations=max(1, cap // 2))
            itr = r.branch_iterations.sum(axis=1)
            return r.candidates, np.column_stack((itr, 2 * len(u._graph.variables) * itr, itr * 0, itr * 0))
        if method == "bpgd" and self.code is not None:
            _, channel_prior = graph._inputs(syndrome[0], self.bsc)
            prior = np.full_like(prior, channel_prior)
        if method.startswith("tuned-") and method != "tuned-bpgd":
            method = method.removeprefix("tuned-")
        c = numeric(method, controls)
        t, initial, reps, memory, ends, phases, width, depth = configure(method, controls, cap)
        knobs = (controls.get("damping", 0.), controls.get("alpha", 1.), controls.get("beta", 0.))
        policy = np.array([c.resolution.format_code, c.resolution.fixed_scale, int(c.check_rule == "min_sum"),
                           *c.coefficients, c.stabilization_args[0]], dtype=np.float64)
        mode = 7 if self.code is None and method in {"min-sum", "joint-min-sum"} else FAST.get(method, 0)
        return binary_batch(rows, cols, prior, syndrome, ids, mode, cap, knobs,
                            policy, (t, initial, reps), ends, phases, memory, width, depth, policy_seed)

    def binary_input(self, basis, raw):
        if self.code is None:
            model = self.model[basis][1]
            return model, model.prior_llrs, raw.astype(np.uint8) ^ model.syndrome_bias
        graph, prior = self.model[basis]
        return graph, prior, raw.astype(np.uint8)

    def unicycle(self, device):
        from bp_registry.gpu_unicycle import CudaUnicycle
        if device:
            return CudaUnicycle(self.code.n, error_rate=self.bsc)
        # Only the CPU graph and the study's distance bound are needed for replay.
        from bp_registry.unicycle import unicycle_checks
        u = object.__new__(CudaUnicycle)
        u._bound = {74: 10, 274: 18}[self.code.n]
        u._graph = CompiledBinaryFlooding.from_check_matrix(unicycle_checks(self.code.n)[:, :-1],
                          profile=replace(BINARY_SPA_F64_V2, v2c_damping=0., check_cap=None))
        _, u._prior = u._graph._inputs(np.zeros(u._graph.table.check_count, np.uint8), self.bsc)
        return u

    def binary_gpu(self, basis, method, raw, ids, ctrl, cap, rng_seed):
        from bp_registry.gpu import CudaFlooding
        from bp_registry.gpu_decimation import CudaDecimation

        if method == "unicycle":
            u = self.cached(("unicycle", True), lambda: self.unicycle(True))
            r = u.run_batch(raw.astype(np.uint8), max_iterations=max(1, cap // 2))
            itr = r.branch_iterations.sum(axis=1)
            return r.candidates, np.column_stack((itr, 2 * len(u._graph.variables) * itr, itr * 0, itr * 0))
        graph, prior, syndrome = self.binary_input(basis, raw)
        n, edges = len(prior), len(graph.variables)
        t, initial, reps, memory, ends, phases, _, _ = configure(method, ctrl, cap)
        if method == "bpgd":
            route = self.cached((basis, method), lambda: CudaDecimation.from_dem(graph) if self.code is None else
                                CudaDecimation.from_binary(graph, error_rate=self.bsc))
            result = route.run_batch(raw.astype(np.uint8), sweeps_per_round=t, round_limit=min(n, cap // t))
            return result.candidates, np.column_stack((result.iterations, 2 * edges * result.iterations,
                                                       result.fixations, result.iterations * 0))
        if self.code is not None:
            policy = numeric(method, ctrl)
            h = self.code.hz if basis == "x" else self.code.hx
            def compiled():
                g = CompiledBinaryFlooding.from_check_matrix(h, policy=policy,
                    rule="min_sum" if policy.check_rule == "min_sum" else "spa")
                return CudaFlooding.from_binary(g, error_rate=self.bsc)
            result = self.cached((basis, method, key(ctrl)), compiled).run_batch(syndrome, max_iterations=cap)
            itr = result.iterations
            return result.candidates, np.column_stack((itr, 2 * edges * itr, itr * 0, itr * 0))
        active = np.flatnonzero(syndrome.any(axis=1))
        out = np.zeros((len(ids), n), np.uint8)
        work = np.zeros((len(ids), 4), dtype=np.int64)
        if len(active):
            if method in {"priortilt", "relay"}:
                from controller_replay import Gpu
                g = self.cached((basis, method, key(ctrl), cap), lambda: Gpu(graph, 64, ends, phases))
                word, stats = g.call(1 if method == "priortilt" else 2, syndrome[active], ids[active],
                                     initial, min(t, initial) if method == "priortilt" else t,
                                     reps, rng_seed, memory)
                work[active, 0] = stats[:, 1]
                work[active, 1] = 2 * edges * stats[:, 1]
            else:
                from bp_registry.circuit.asced_cuda import CudaSegment
                g = self.cached((basis, method), lambda: CudaSegment(
                    SimpleNamespace(columns=graph.variables, row_ptr=graph.row_ptr), prior, 64))
                word, _, stats = g.run(syndrome[active], np.full((len(active), n), -1, np.int8), cap,
                                       (ctrl.get("damping", 0.), ctrl.get("alpha", 1.), ctrl.get("beta", 0.)))
                work[active, :2] = stats[:, 1:3]
                work[active, 3] = stats[:, 3]
            out[active] = word
        return out, work

    def pauli_serial(self, method, samples, s, ctrl, cap):
        from bp_registry.quaternary.kernel import ScalarLlrBp4Kernel
        from bp_registry.quaternary.mbp4 import FixedAlphaMbp4Kernel, Mbp4Spec
        from bp_registry.quaternary.problems import PauliCode, QuaternaryOriginalProblem
        from bp_registry.quaternary.schedules import QbpVariableSerialSchedule, QuaternaryCheckTransform

        code = self.cached(("serial-pauli-code",), lambda: PauliCode(np.r_[self.code.hx, 3*self.code.hz]))
        p = self.case["p"]
        distribution = [1-p-2e-8,p,1e-8,1e-8] if self.case["channel"] == "x_only" else [1-p,p/3,p/3,p/3]
        priors = np.tile(distribution, (code.n, 1))
        out = np.zeros((len(s), code.n), np.uint8)
        work = np.zeros((len(s), 4), dtype=np.int64)
        if method.startswith("mbp4"):
            kernel = FixedAlphaMbp4Kernel(Mbp4Spec(ctrl.get("inhibit", 1.5), "qbp_variable_serial", cap))
        else:
            kernel = ScalarLlrBp4Kernel(profile=replace(QBP4_F64_V2, v2c_damping=ctrl.get("damping", .1)))
        for i in np.flatnonzero(s.any(axis=1)):
            problem = QuaternaryOriginalProblem(f"original-serial-{i}", code, s[i])
            session = kernel.new_session(problem, priors)
            if method.startswith("mbp4"):
                r = session.run()
                out[i] = r.candidate
                counts, count = r.work, len(r.sweeps)
            else:
                transforms = tuple(
                    fn(ctrl[name]) for name, fn in (("alpha", QuaternaryCheckTransform.normalization),
                                                   ("beta", QuaternaryCheckTransform.offset))
                    if ctrl.get(name, 0.) > 0)
                schedule = QbpVariableSerialSchedule(session, transforms=transforms)
                for count in range(1, cap + 1):
                    r = schedule.sweep().result
                    if r.converged:
                        break
                out[i], counts = r.candidate, r.work
            work[i, 0] = count
            work[i, 1] = counts.check_to_variable_updates + 3 * counts.variable_to_check_updates
        return out, work

    def pauli(self, method, samples, ctrl, cap, device):
        from bp_registry.quaternary.mbp4 import Mbp4Spec

        s = np.column_stack([samples["z"][0], samples["x"][0]])
        if method.endswith("variable-serial"):
            if device:
                raise ValueError("Pauli variable serial uses CPU")
            return self.pauli_serial(method, samples, s, ctrl, cap)
        profile = QBP4_F64_V1 if method == "mbp4" else QBP4_F64_V2
        graph = self.get_qgraph(profile, ctrl.get("prior_scale", 1.))
        t = min(cap, max(1, round(ctrl["sweeps"])))
        eps = 10. ** ctrl.get("log_epsilon", -10.)
        inh = ctrl.get("inhibit", 1.5)
        p = numeric(method, ctrl)
        mode = {"qbpgd": 1, "tuned-qbpgd": 2, "mbp4": 3}.get(method, 0)
        if not device:
            c, w = pauli_batch(graph.row_ptr, graph.variable_ptr, graph.variable_edges, graph.variables,
                graph.labels, graph.prior_llrs, s, mode, cap, t, eps, inh,
                np.array([*p.coefficients, p.resolution.format_code, p.resolution.fixed_scale,
                          int(p.check_rule == "min_sum")]), p.stabilization_args[0])
            return c, w
        from bp_registry.gpu import CudaFlooding
        from bp_registry.gpu_decimation import CudaDecimation

        if mode == 1:
            g = self.cached((method, ctrl.get("prior_scale", 1.)), lambda: CudaDecimation.from_pauli(graph))
            r = g.run_batch(s, sweeps_per_round=t, epsilon=eps, round_limit=min(self.code.n, cap // t))
            k, fx = r.iterations, r.fixations
        else:
            g = self.cached((method, key(ctrl), cap), lambda:
                CudaFlooding.from_mbp4(graph, spec=Mbp4Spec(inh, "qbp_flooding", cap)) if mode == 3 else
                CudaFlooding.from_pauli(replace(graph, policy=replace(p, hard_decision="map_pauli"))))
            r = g.run_batch(s, max_iterations=cap)
            k, fx = r.iterations, r.iterations * 0
        return r.candidates, np.column_stack((k, 4 * len(graph.variables) * k, fx, k * 0))

    def decode(self, samples, ids, method, ctrl, cap, device, policy_seed):
        if method in PAULI:
            c, work = self.pauli(method, samples, ctrl, cap, device)
            return {"x": ((c == 1) | (c == 2)).astype(np.uint8), "z": (c >= 2).astype(np.uint8)}, work
        words, work = {}, None
        per_basis = cap if self.code is None else max(1, cap // len(self.model))
        call = self.binary_gpu if device else self.search_cpu
        for b in self.model:
            word, w = call(b, method, samples[b][0], ids, ctrl, per_basis, policy_seed)
            if np.any(w[:, 0] > per_basis):
                raise ValueError("Decoder exceeded the per-component paper sweep ceiling")
            words[b] = word
            work = w if work is None else work + w
        return words, work

    def score(self, samples, words):
        out = {}
        for basis, word in words.items():
            raw, truth = samples[basis]
            if self.code is None:
                graph = self.model[basis][1]
                masks = csr_matrix((np.ones(len(graph.variables), np.uint8),
                                    graph.variables, graph.row_ptr),
                                   shape=(graph.table.check_count, graph.table.variable_count))
                detector = (masks @ word.T).T % 2 ^ graph.syndrome_bias
                prediction = word @ graph.observable_matrix.T % 2 ^ graph.observable_bias
                out[basis] = (np.any(prediction != truth, axis=1), np.any(detector != raw, axis=1))
            else:
                hx, lx = (self.code.hz, self.code.lz) if basis == "x" else (self.code.hx, self.code.lx)
                actual = (((truth == 1) | (truth == 2)) if basis == "x" else truth >= 2).astype(np.uint8)
                detector = (csr_matrix(hx) @ word.T).T % 2
                inconsistent = np.any(detector != raw, axis=1)
                failure = np.any((word ^ actual) @ lx.T % 2, axis=1)
                out[basis] = (failure | inconsistent, inconsistent)
        return out
