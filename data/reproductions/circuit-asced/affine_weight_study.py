"""Select uniform, then mixed affine row weights for the frozen BB70 recovery."""

from argparse import ArgumentParser
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import numpy as np

from campaign import AscedSpec, CircuitAsced, atomic, circuit_model, digest, evaluate, read, save, tally
from bp_registry.circuit.asced import CpuSegment, independent_assignment_groups
from bp_registry.circuit.asced_cuda import CudaSegment
from bp_registry.circuit.asced_soft import _graph


BATCH = 256
HARD = 512
SHARDS = 32
SHARD_SHOTS = 4096
WEIGHTS = (1, 2, 3, 4, 6, 8, 12, 16)
BASES = ("x", "z")
BRANCHES = ((np.arange(4)[:, None] >> np.arange(2)) & 1).astype(np.uint8)


def setup(root, basis):
    plan = read(root / "plan.json")
    spec = AscedSpec(**read(root / "xz-bb70.json")["winner"]["configuration"])
    point = plan["groups"]["xz-bb70"]
    return spec, circuit_model(root, point, basis)


def matrices(filename):
    with np.load(filename, allow_pickle=False) as f:
        return dict(f)


def sampler(circuit, basis, cohort, block, count):
    key = f"bb70-affine-261126:{basis}:{cohort}:{block}".encode()
    seed = int.from_bytes(sha256(key).digest()[:8], "little")
    return circuit.compile_detector_sampler(seed=seed).sample(
        count, separate_observables=True, bit_packed=True)


def unpack(bits, count):
    return np.unpackbits(bits, count=count, axis=1, bitorder="little")


def profile(pair, groups=16):
    return (tuple(pair),) * groups


def uniform_options():
    return [profile((w, w)) for w in WEIGHTS]


def mix_options(ranks):
    lead, second = ranks[0]["uniform_weight"], ranks[1]["uniform_weight"]
    shape = [((lead, lead),) * 16]
    other = sorted({1, 2, 4, 8, 16, second, max(1, lead-1), min(16, lead+1)} - {lead})
    for w in other:
        a, b = sorted((lead, w))
        shape.extend([profile((a, b)), ((a, a), (b, b)) * 8])
    for spread in (1, 2, 4):
        if 1 <= lead-spread and lead+spread <= 16:
            a, b = lead-spread, lead+spread
            shape.extend([profile((a, b)), ((a, a), (b, b)) * 8])
    return list(dict.fromkeys(shape))


def distributed_groups(count, size=16):
    return {i for i in range(size) if (i+1)*count//size != i*count//size}


def fraction_options(root):
    rank = read(root / "mixed-ranking.json")
    original = read(root / "choice.json")
    atomic(root / "coarse-choice.json", original)
    light = original["uniform"]["uniform_weight"]
    options = [profile((light, light)), tuple(map(tuple, original["mixed"]["profile"]))]
    alternatives = []
    for row in rank:
        weights = sorted(set(map(int, np.ravel(row["profile"]))))
        if len(weights) > 1:
            alternatives.extend(w for w in weights if w != light and w not in alternatives)
    levels = alternatives[:2]
    for heavy in levels:
        for count in (4, 8, 16, 24):
            paired = distributed_groups(count//2)
            options.append(tuple((heavy, heavy) if g in paired else (light, light) for g in range(16)))
            first = distributed_groups(min(count, 16))
            second = distributed_groups(max(0, count-16))
            options.append(tuple((heavy if g in second else light, heavy if g in first else light)
                                 for g in range(16)))
    if len(levels) == 2:
        options.append(tuple((light, levels[g % 2]) if g % 4 < 2 else (light, light) for g in range(16)))
    options = list(dict.fromkeys(options))
    atomic(root / "fraction-options.json", options)
    print("distribution-refinement profiles", len(options), levels, flush=True)


class WeightedRecovery(CircuitAsced):
    """Reuse the recovery graphs and update kernel with shot-specific sparse rows."""

    def __init__(self, model, spec, weights):
        super().__init__(model, spec, "cuda", capacity=BATCH)
        if len(weights) != spec.groups or any(len(pair) != 2 for pair in weights):
            raise ValueError("one pair of row weights per frozen splitter group required")
        self.weights = tuple(map(tuple, weights))
        self.degree = np.bincount(self.working.columns, minlength=model.table.variable_count)
        self.cuts = np.c_[np.zeros(spec.groups, int), np.cumsum(self.weights, axis=1)]
        self.max_support = int(self.cuts[:, -1].max())
        self.stages = {shape: CudaSegment(self.working, model.prior_llrs, BATCH*4, affine_weights=shape)
                       for shape in {tuple(w for w in p if w > 1) for p in self.weights}}

    def support_bank(self, post, target, candidates):
        free = np.flatnonzero(self.incident)
        residual = target ^ ((self.source @ candidates.T).T & 1)
        incident = (self.source.T @ residual.T.astype(np.int32)).T[:, free] > 0
        order = free[np.lexsort((np.abs(post[:, free]), ~incident), axis=1)]
        bank = np.full((len(post), self.spec.groups, self.max_support), -1, np.int32)
        for i, ranking in enumerate(order):
            anchors = independent_assignment_groups(ranking, self.signatures, self.spec.groups, 2)
            # Uniform and mixed profiles take prefixes of the same ranked support
            # per row. Each reserved extension is a distinct nonpivot coordinate.
            used = set(map(int, anchors.flat))
            reserve = [int(v) for v in ranking if self.free[v] and v not in used] if self.max_support > 2 else []
            for group, pair in enumerate(anchors):
                anchor_mask = 0
                for v in pair:
                    anchor_mask |= self.signatures.get(int(v), 1 << int(v))
                for bit, anchor in enumerate(pair):
                    start, end = self.cuts[group, bit:bit+2]
                    bank[i, group, start] = anchor
                    if self.max_support == 2:
                        continue
                    selected = []
                    for j, v in enumerate(reserve):
                        if not (anchor_mask >> v) & 1:
                            selected.append(j)
                            if len(selected) == WEIGHTS[-1]-1:
                                break
                    if len(selected) != WEIGHTS[-1]-1:
                        raise ValueError("insufficient free extensions for a ranked affine row")
                    bank[i, group, start+1:end] = [reserve[j] for j in selected[:end-start-1]]
                    for j in reversed(selected):
                        del reserve[j]
        return bank

    def run_group(self, support, mapped, group, *, posterior=False):
        size, variables = len(mapped), self.source.shape[1]
        fixed = np.full((4*size, variables), -1, np.int8)
        branch = np.repeat(BRANCHES, size, axis=0)
        row = np.arange(4*size)
        spans, bits = [], []
        for j, w in enumerate(self.weights[group]):
            left, right = self.cuts[group, j:j+2]
            if w == 1:
                fixed[row, np.tile(support[:, left], 4)] = branch[:, j]
            else:
                spans.append(support[:, left:right])
                bits.append(j)
        syn = np.tile(mapped, (4, 1))
        affine = np.tile(np.column_stack(spans), (4, 1)) if spans else None
        if bits:
            syn = np.column_stack((syn, branch[:, bits]))
        controls = self.spec.damping, self.spec.alpha, self.spec.beta
        segment = self.stages[tuple(w for w in self.weights[group] if w > 1)]
        return segment.run(syn, fixed, self.spec.iterations, controls, posterior, support=affine)

    def _decode(self, observed):
        spec = self.spec
        target = np.ascontiguousarray(observed ^ self.model.syndrome_bias)
        n, variables = len(target), self.source.shape[1]
        chosen = np.broadcast_to(self.map_candidate, (n, variables)).copy()
        stats = np.zeros((n, 4), np.int64)
        stats[:, 0] = np.all(target == self.map_syndrome, axis=1)
        winner = np.full(n, -1, np.int16)
        paths = np.zeros((n, spec.paths, 4), np.int64)
        costs = np.full((n, spec.paths), np.inf)
        supports = np.full((n, spec.groups, self.max_support), -1, np.int32)
        probe = np.flatnonzero(stats[:, 0] == 0)
        if not len(probe):
            return chosen, stats, winner, paths, supports, costs
        fixed = np.full((len(probe), variables), -1, np.int8)
        result, beliefs, meters = self.base.run(target[probe], fixed, 40, (0., 1., 0.), posterior=True)
        chosen[probe], stats[probe] = result, meters
        stalled = meters[:, 0] == 0
        active = probe[stalled]
        if not len(active):
            return chosen, stats, winner, paths, supports, costs
        support = self.support_bank(beliefs[stalled], target[active], result[stalled])
        supports[active] = support
        mapped = self.working.map(target[active])
        best = np.full(len(active), np.inf)

        def consider(trial, work, path):
            costs[active, path] = cost = np.where(work[:, 0], (trial * self.model.prior_llrs).sum(axis=1), np.inf)
            paths[active, path] = work
            good = cost < best
            chosen[active[good]] = trial[good]
            winner[active[good]] = path
            best[good] = cost[good]

        for group in range(spec.groups):
            trial, _, work = self.run_group(support[:, group], mapped, group)
            for branch, (candidate, trace) in enumerate(zip(np.split(trial, 4), np.split(work, 4), strict=True)):
                consider(candidate, trace, 4*group+branch)
        fixed = fixed[:len(active)]
        controls = spec.damping, spec.alpha, spec.beta
        for offset, (engine, syndrome) in enumerate(((self.base, target[active]), (self.ensemble, mapped))):
            trial, _, work = engine.run(syndrome, fixed, spec.iterations, controls)
            consider(trial, work, spec.affine_paths + offset)
        stats[active, 0] = winner[active] >= 0
        stats[active, 1:] += paths[active, :, 1:].sum(axis=1)
        return chosen, stats, winner, paths, supports, costs


def verify(data, model, masks, decoder):
    from bp_registry.circuit.memory_benchmark import audit_candidates

    counts = audit_candidates(data["candidate"], data["detectors"], data["observables"],
                              data["prediction"], data["stats"], *masks)
    stats, paths, costs, winner = (data[k] for k in ("stats", "path_stats", "path_costs", "winner"))
    probe = stats[:, [0, 1, 3]] - paths[:, :, 1:].sum(axis=1)
    base_edges = len(model.variables)
    edges = len(decoder.working.columns)
    cap = decoder.spec.iterations
    attempted = paths[..., 1] > 0
    active = attempted.any(axis=1)
    if (np.any(probe < 0) or np.any(probe[:, 0] > 40)
            or not np.array_equal(probe[:, 1], 2 * base_edges * probe[:, 0])
            or np.any(probe[active, 0] != 40) or np.any(attempted[active] == 0)
            or np.any(paths[..., 1] > cap) or np.any(paths[..., 3])
            or np.any(attempted & (paths[..., 0] == 0) & (paths[..., 1] != cap))
            or not np.array_equal(np.isfinite(costs), paths[..., 0] != 0)
            or not np.array_equal(winner, np.where(np.isfinite(costs).any(axis=1), costs.argmin(axis=1), -1))
            or np.any(stats[active, 2] != (winner[active] >= 0))):
        raise ValueError("inconsistent winner, path status, or probe work")
    active_index = np.flatnonzero(active)
    for i in active_index:
        used = set()
        for group, cuts in enumerate(decoder.cuts):
            terms = data["splitters"][i, group, :cuts[-1]]
            for v in terms:
                if v < 0 or not decoder.incident[v] or int(v) in used:
                    raise ValueError("affine splitter support is invalid or repeated")
                used.add(int(v))
            signatures = []
            for start, end in zip(cuts[:-1], cuts[1:], strict=True):
                syndrome_class = 0
                for v in terms[start:end]:
                    syndrome_class ^= decoder.signatures.get(int(v), 1 << int(v))
                signatures.append(syndrome_class)
            if 0 in signatures or signatures[0] == signatures[1]:
                raise ValueError("dependent affine rows over the original detector matrix")
    for group, weights in enumerate(decoder.weights):
        degrees = paths[active, 4*group:4*(group+1)]
        work = edges
        for bit, weight in enumerate(weights):
            if weight == 1:
                col = data["splitters"][active, group, decoder.cuts[group, bit]]
                work = work - decoder.degree[col]
            else:
                work = work + weight
        if not np.array_equal(degrees[..., 2], 2 * degrees[..., 1] * np.broadcast_to(work, (len(active_index),))[:, None]):
            raise ValueError("affine edge accounting failed")
    for slot, check_edges in ((-2, base_edges), (-1, edges)):
        if np.any(paths[:, slot, 2] != 2*check_edges*paths[:, slot, 1]):
            raise ValueError("retry edge accounting failed")
    selected = np.flatnonzero(winner >= 0)
    chosen = unpack(data["candidate"][selected], model.table.variable_count)
    if not np.array_equal((chosen * model.prior_llrs).sum(axis=1), costs[selected, winner[selected]]):
        raise ValueError("winner cost differs from recorded graph path")
    for i, choice in enumerate(selected):
        path = winner[choice]
        if path < decoder.spec.affine_paths:
            group, branch = divmod(path, 4)
            for bit, (left, right) in enumerate(zip(decoder.cuts[group, :-1], decoder.cuts[group, 1:], strict=True)):
                support = data["splitters"][choice, group, left:right]
                if int(np.bitwise_xor.reduce(chosen[i, support])) != BRANCHES[branch, bit]:
                    raise ValueError("winning correction violates an affine row")
    totals = tally(data, len(stats))
    if not np.array_equal(totals[:6], counts):
        raise ValueError("independent detector and observable outcome disagreed")
    return totals


def prepare(root, basis, *, fraction=False):
    _, (circuit, model, masks) = setup(root, basis)
    bp = CircuitAsced(model, AscedSpec(groups=0), "cuda", BATCH)
    parts, found = [], 0
    cohort = "fraction" if fraction else "train"
    target = HARD if fraction else 2*HARD
    for block in range(100):
        det, obs = sampler(circuit, basis, cohort, block, 2048)
        data, _ = evaluate(bp, det, obs, masks)
        ids = np.flatnonzero(data["stats"][:, 2] == 0)
        parts.append(dict(det=det[ids], obs=obs[ids], ids=2048*block+ids,
                          root=data["candidate"][ids]))
        found += len(ids)
        if found >= target:
            break
    if found < target:
        raise ValueError("not enough BP40 stalls in the fixed input stream")
    out = {key: np.concatenate([p[key] for p in parts])[:target] for key in parts[0]}
    print(basis, "unfiltered draws", 2048*(block+1), "retained stalls", target, flush=True)
    prefix = "fraction" if fraction else "training"
    atomic(root / f"{prefix}-{basis}.json", dict(sha256=save(root / f"{prefix}-{basis}.npz", out),
                                               blocks=block+1, seed_rule="sha256/bb70-affine-261126"))
    if fraction:
        return

    folder = root / "confirm-samples" / basis
    folder.mkdir(parents=True, exist_ok=True)
    per_shard = SHARD_SHOTS // (4*BATCH)
    for shard in range(SHARDS):
        blocks = [sampler(circuit, basis, "confirm", shard*per_shard+i, 4*BATCH)
                  for i in range(per_shard)]
        file = folder / f"{shard:02}.npz"
        atomic(file.with_suffix(".json"), dict(
            sha256=save(file, dict(det=np.stack([x[0] for x in blocks]),
                                   obs=np.stack([x[1] for x in blocks]))),
            basis=basis, shard=shard, shots=SHARD_SHOTS))


def qualification(root, basis):
    spec, (_, model, _) = setup(root, basis)
    old = matrices(root / "archived-bp40" / f"{basis}-cohort.npz")
    shots = unpack(old["detectors"][:16], model.table.check_count)
    control = CircuitAsced(model, spec, "cuda")
    actual = WeightedRecovery(model, spec, profile((1, 1)))
    x, y = control.decode(shots), actual.decode(shots)
    if any(not np.array_equal(a, b) for a, b in zip(x, y, strict=True)):
        raise ValueError("singleton route differs from original recovery")
    controls = spec.damping, spec.alpha, spec.beta
    tests = 0
    for pair in ((1, 4), (2, 2), (4, 8), (16, 16)):
        decoder = WeightedRecovery(model, replace(spec, iterations=13), profile(pair))
        normalized = shots[:4] ^ model.syndrome_bias
        parent, posterior, _ = decoder.base.run(normalized, np.full((4, decoder.source.shape[1]), -1, np.int8),
                                                40, (0., 1., 0.), posterior=True)
        support = decoder.support_bank(posterior, normalized, parent)[:, 0]
        targets = decoder.working.map(normalized)
        g_cand, g_post, g_stats = decoder.run_group(support, targets, 0, posterior=True)
        for b, assignment in enumerate(BRANCHES):
            for i in range(len(targets)):
                selected = []
                fixed = np.full((1, decoder.source.shape[1]), -1, np.int8)
                for bit, (left, right) in enumerate(zip(decoder.cuts[0, :-1], decoder.cuts[0, 1:], strict=True)):
                    terms = support[i, left:right]
                    if len(terms) == 1:
                        fixed[0, terms[0]] = assignment[bit]
                    else:
                        selected.append((terms, assignment[bit]))
                cuts = np.r_[0, np.cumsum([len(row) for row, _ in selected])]
                rows, columns = _graph(decoder.working.row_ptr, decoder.working.columns, cuts,
                                        np.concatenate([row for row, _ in selected]), fixed.shape[1], False)
                graph = type("CSR", (), dict(row_ptr=rows, columns=columns))
                cpu = CpuSegment(graph, model.prior_llrs, 1)
                syn = np.r_[targets[i], np.array([value for _, value in selected], np.uint8)]
                cand, post, stats = cpu.run(syn[None, :], fixed, 13, controls, posterior=True)
                idx = b*len(targets)+i
                if any(not np.array_equal(a, c) for a, c in ((cand[0], g_cand[idx]),
                                                           (post[0], g_post[idx]), (stats[0], g_stats[idx]))):
                    raise ValueError(f"weighted CPU/GPU qualification disagreed for {pair} / {b} / {i}")
                tests += 1
    atomic(root / f"qualified-{basis}.json", dict(singleton_shots=len(shots), weighted_paths=tests))
    print(basis, "qualified", tests, "weighted paths", flush=True)


def stage_choices(root, stage):
    if stage == "uniform":
        return uniform_options()
    if stage in ("mixed", "fraction"):
        return read(root / f"{stage}-options.json")
    selected = read(root / "choice.json")
    return [profile((1, 1)), selected["uniform"]["profile"], selected["mixed"]["profile"]]


def run_trial(root, stage, index, basis):
    choices = stage_choices(root, stage)
    if index >= len(choices):
        return
    frozen, (_, model, masks) = setup(root, basis)
    decoder = WeightedRecovery(model, frozen, choices[index])
    sample_prefix = "fraction" if stage == "fraction" else "training"
    prepared = root / f"{sample_prefix}-{basis}.npz"
    if read(prepared.with_suffix(".json"))["sha256"] != digest(prepared):
        raise ValueError("training archive changed")
    sample = matrices(prepared)
    sl = slice(HARD, 2*HARD) if stage == "mixed" else slice(0, HARD)
    start = perf_counter()
    data, _ = evaluate(decoder, sample["det"][sl], sample["obs"][sl], masks)
    elapsed = perf_counter() - start
    data["ids"] = sample["ids"][sl]
    tally = verify(data, model, masks, decoder)
    folder = root / stage / f"{index:02}"
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"{basis}.npz"
    atomic(file.with_suffix(".json"), dict(sha256=save(file, data), basis=basis,
                                           index=index, totals=tally.tolist(), seconds=elapsed))
    print(stage, index, basis, tally.tolist(), elapsed, flush=True)


def choose(root, stage):
    choices = stage_choices(root, stage)
    rank = []
    for i, layout in enumerate(choices):
        files = [root / stage / f"{i:02}" / f"{b}.json" for b in BASES]
        receipts = [read(f) for f in files]
        for basis, f, row in zip(BASES, files, receipts, strict=True):
            if row["index"] != i or row["basis"] != basis or row["sha256"] != digest(f.with_suffix(".npz")):
                raise ValueError("changed or misaligned screen receipt")
        n, errors, vg, vb, ig, ib, sweeps, updates, _ = map(int, np.sum([r["totals"] for r in receipts], axis=0))
        rank.append(dict(index=i, profile=layout, uniform_weight=layout[0][0] if stage == "uniform" else None,
                         shots=n, errors=errors, invalid=ig+ib, invalid_errors=ib,
                         sweeps=sweeps, updates=updates, basis_totals=[r["totals"] for r in receipts]))
    rank.sort(key=lambda r: (r["errors"], r["invalid"], r["updates"], r["index"]))
    atomic(root / f"{stage}-ranking.json", rank)
    if stage == "uniform":
        atomic(root / "mixed-options.json", mix_options(rank))
    else:
        atomic(root / "choice.json", dict(uniform=read(root / "uniform-ranking.json")[0], mixed=rank[0]))
    print(stage, rank[0], flush=True)


def confirm(root, arm, basis, shard):
    chosen_profiles = [tuple(map(tuple, layout)) for layout in stage_choices(root, "confirm")]
    first = chosen_profiles.index(chosen_profiles[arm])
    if arm != first:
        return
    spec, (_, model, masks) = setup(root, basis)
    decoder = WeightedRecovery(model, spec, chosen_profiles[arm])
    sample_file = root / "confirm-samples" / basis / f"{shard:02}.npz"
    if read(sample_file.with_suffix(".json"))["sha256"] != digest(sample_file):
        raise ValueError("paired confirmation sample changed")
    sample = matrices(sample_file)
    folder = root / "confirm" / str(arm) / basis / f"{shard:02}"
    folder.mkdir(parents=True, exist_ok=True)
    import fcntl
    with (folder / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for block in range(SHARD_SHOTS // (4*BATCH)):
            file = folder / f"{block:03}.npz"
            if file.with_suffix(".json").is_file():
                continue
            det, obs = sample["det"][block], sample["obs"][block]
            start = perf_counter()
            data, _ = evaluate(decoder, det, obs, masks)
            seconds = perf_counter() - start
            tally = verify(data, model, masks, decoder)
            atomic(file.with_suffix(".json"), dict(sha256=save(file, data), totals=tally.tolist(),
                                                  seconds=seconds, arm=arm, basis=basis, block=block, shard=shard))
            print(arm, basis, shard, block, tally.tolist(), seconds, flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("stage", choices=("prepare", "prepare-fraction", "fraction-options", "qualify", "uniform", "mixed",
                                          "fraction", "choose-uniform", "choose-mixed", "choose-fraction",
                                          "confirm", "collect"))
    parser.add_argument("--task", type=int, default=0)
    args = parser.parse_args()
    if args.stage in ("prepare", "qualify"):
        {"prepare": prepare, "qualify": qualification}[args.stage](args.root, BASES[args.task])
    elif args.stage == "prepare-fraction":
        prepare(args.root, BASES[args.task], fraction=True)
    elif args.stage == "fraction-options":
        fraction_options(args.root)
    elif args.stage in ("uniform", "mixed", "fraction"):
        run_trial(args.root, args.stage, args.task//2, BASES[args.task % 2])
    elif args.stage == "confirm":
        arm, left = divmod(args.task, SHARDS*len(BASES))
        side, shard = divmod(left, SHARDS)
        confirm(args.root, arm, BASES[side], shard)
    elif args.stage == "collect":
        from affine_weight_collect import collect
        collect(args.root)
    else:
        choose(args.root, args.stage.removeprefix("choose-"))


if __name__ == "__main__":
    main()
