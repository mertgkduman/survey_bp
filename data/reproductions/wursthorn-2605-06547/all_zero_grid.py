"""Run all-zero affine ensembles to a fixed logical-failure target."""

from argparse import ArgumentParser
from collections import OrderedDict
import csv
import fcntl
from functools import lru_cache
from hashlib import file_digest
import itertools
import os
from pathlib import Path
from time import perf_counter

import numpy as np
from numba import cuda

from bp_registry.quaternary.compiled import CompiledBp4Graph
from report import interval
from run import CODES, atomic_json, bits, parity
from soft_asced_curves import paper_points, point_id, points, read


TARGET = 10
WIDTH = {"gb46": 64, "toric128": 256, "gb126": 256}
CAPACITY = 4096
CACHE_LIMIT = 120_000
AFFINE_BITS = ((np.arange(4)[:, None] >> np.arange(2)) & 1).astype(np.uint8)


def digest(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def recipe(root, code):
    filename = root / "banks" / f"{code}-d2.npz"
    metadata = read(filename.with_suffix(".json"))
    if digest(filename) != metadata["sha256"]:
        raise ValueError("affine bank digest changed")
    with np.load(filename, allow_pickle=False) as data:
        paths = WIDTH[code]
        checks, mapping, splitters = (data[key][:paths] for key in ("checks", "maps", "splitters"))
        original, logical = bits(data["measured"]), bits(data["logical"])
    if len(checks) != paths or len({row.tobytes() for row in splitters}) != paths:
        raise ValueError("bank must provide distinct splitter graphs at the requested width")
    return checks, mapping, splitters, original, logical, metadata


class WeightBound:
    """An exact lower bound from all syndromes attainable with up to two Pauli errors."""

    def __init__(self, original):
        n = original.shape[1] // 2
        one = np.zeros((3 * n, n), np.uint8)
        one[np.arange(3 * n), np.repeat(np.arange(n), 3)] = np.tile(np.arange(1, 4), n)
        single = [int.from_bytes(row, "little") for row in np.packbits(parity(one, original), axis=1)]
        self.one = set(single)
        self.two = {single[i] ^ single[j] for i in range(3 * n) for j in range(3 * (i // 3 + 1), 3 * n)}

    def get(self, key):
        value = int.from_bytes(key, "little")
        return 0 if value == 0 else 1 if value in self.one else 2 if value in self.two else 3


class ParityTable:
    """Independently score sparse Pauli vectors with packed column XORs."""

    def __init__(self, check_bits):
        self.checks = len(check_bits)
        hx, hz = np.split(np.asarray(check_bits, np.uint8), 2, axis=1)
        columns = np.stack((np.zeros_like(hz.T), hz.T, (hx ^ hz).T, hx.T), axis=1)
        packed = np.packbits(columns, axis=-1)
        self.table = np.ascontiguousarray(np.pad(packed, ((0, 0), (0, 0), (0, -packed.shape[-1] % 8)))).view(np.uint64)

    def __call__(self, errors):
        shot, col = np.nonzero(errors)
        result = np.zeros((len(errors), self.table.shape[-1]), np.uint64)
        np.bitwise_xor.at(result, shot, self.table[col, errors[shot, col]])
        return np.unpackbits(result.view(np.uint8), axis=1, count=self.checks)


class CpuScan:
    def __init__(self, graphs, cap, physical=None, branches=1):
        self.graphs, self.cap = graphs, cap
        self.n = len(graphs[0][0].prior_llrs) if physical is None else physical
        self.branches = branches

    def __call__(self, syndrome, begin, end):
        nshots = len(syndrome)
        n = self.n
        candidate = np.zeros((nshots, n), np.uint8)
        winner = np.full(nshots, -1, np.int16)
        weight = np.full(nshots, n + 1, np.int16)
        for index in range(begin, end):
            group, assignment = divmod(index, self.branches)
            graph, mapping = self.graphs[group]
            m = syndrome.shape[1]
            targets = (syndrome @ mapping[:, :m].T) & 1
            if self.branches > 1:
                targets ^= (AFFINE_BITS[assignment] @ mapping[:, m:].T) & 1
            result = graph.run_batch(targets, max_iterations=self.cap)
            physical = result.candidates[:, :n]
            size = np.count_nonzero(physical, axis=1)
            better = result.converged & (size < weight)
            candidate[better], winner[better], weight[better] = physical[better], index, size[better]
        return candidate, winner, weight


class CudaScan:
    """Reuse the qualified CUDA BP4 and selection kernels on affine targets."""

    def __init__(self, graphs, cap, original, branches=1):
        from device_ensemble import _csr
        from replay import BatchGpu

        self.base = BatchGpu(graphs, cap, CAPACITY, 64)
        self.n = original.shape[1] // 2
        self.branches = branches
        x, z = np.split(original, 2, axis=1)
        labels = x + 3 * z - 2 * (x & z)
        self.original = tuple(map(cuda.to_device, (*_csr(labels), labels[labels != 0])))
        m = len(original)
        self.maps = []
        for _, mapping in graphs:
            shifts = (AFFINE_BITS @ mapping[:, m:].T) & 1 if branches > 1 else np.zeros((1, len(mapping)), np.uint8)
            self.maps.append(tuple(map(cuda.to_device, (*_csr(mapping[:, :m]), shifts))))

    def __call__(self, syndrome, begin, end, *, diagnostics=False):
        from device_ensemble import _map_syndromes, _record_paths
        from replay import flooding

        n, width = len(syndrome), end - begin
        device_syndrome = cuda.to_device(np.ascontiguousarray(syndrome))
        outputs = (*tuple(cuda.to_device(array) for array in (
            np.zeros((n, self.n), np.uint8), np.full(n, self.n + 1, np.int16),
            np.full(n, -1, np.int16))),
            cuda.device_array((n, width), np.uint16),
            cuda.device_array((n, width), np.uint8),
            cuda.device_array((n, width), np.bool_),
            cuda.to_device(np.zeros(1, np.int32)))
        branches = self.branches
        per_call = CAPACITY // n
        for group in range(begin // branches, (end - 1) // branches + 1):
            offset = group * branches
            graph, mapping, parameters = self.base.graphs[group]
            start, stop = max(0, begin-offset), min(branches, end-offset)
            for assignment in range(start, stop, per_call):
                count = min(per_call, stop-assignment)
                slots = n * count
                size = slots * mapping.shape[0]
                _map_syndromes[(size + 127) // 128, 128](
                    device_syndrome, *self.maps[group], assignment, count, self.base.input)
                flooding[slots, self.base.threads](
                    *graph, self.base.input, self.base.cap, *parameters, *self.base.buffers)
                _record_paths[(n + 127) // 128, 128](
                    *self.base.buffers[4:], device_syndrome, *self.original,
                    assignment, count, offset-begin, *outputs)
        if outputs[-1].copy_to_host()[0]:
            raise ValueError("GPU returned nonfinite BP state or a detector-inconsistent candidate")
        selected, weight, winner = (value.copy_to_host() for value in outputs[:3])
        winner[winner >= 0] += begin
        if diagnostics:
            return selected, winner, weight, *(value.copy_to_host() for value in outputs[3:6])
        return selected, winner, weight


def auxiliary_graph(matrix, virtual_columns, prior, bias):
    """Represent one binary variable by duplicate states in each commutation class."""
    if not np.isfinite(bias) or not 0 <= bias <= 24.:
        raise ValueError("auxiliary zero log odds must be finite and in [0, 24]")
    one = 1. / (1. + np.exp(bias))
    # Y-labelled edges distinguish the {I,Y} and {X,Z} classes.
    probabilities = np.tile([.5*(1.-one), .5*one, .5*(1.-one), .5*one], (virtual_columns.shape[1], 1))
    augmented = np.column_stack((matrix, 2 * virtual_columns))
    return CompiledBp4Graph.from_working_checks(augmented, np.vstack((prior, probabilities)))


class Ensemble:
    def __init__(self, root, code, backend, mode="zero", bias=None):
        if mode not in ("zero", "regular", "bias") or (mode == "bias") != (bias is not None):
            raise ValueError("invalid affine mode or missing finite bias")
        mats, maps, self.splitters, self.original, self.logical, self.meta = recipe(root, code)
        self.n = mats.shape[-1]
        self.width = WIDTH[code]
        branches = 4 if mode == "regular" else 1
        _, _, _, p0, cap = CODES[code]
        priors = np.broadcast_to([1 - p0, p0 / 3, p0 / 3, p0 / 3], (self.n, 4))
        graph_count = self.width // branches
        self.splitters = self.splitters[:graph_count]
        m = len(self.original)
        if mode == "bias":
            graphs = [(auxiliary_graph(h, mapping[:, m:], priors, bias), mapping[:, :m])
                      for h, mapping in zip(mats, maps, strict=True)]
        else:
            graphs = [(CompiledBp4Graph.from_working_checks(h, priors), mapping if branches > 1 else mapping[:, :m])
                      for h, mapping in zip(mats[:graph_count], maps[:graph_count], strict=True)]
        self.cpu = CpuScan(graphs, cap, self.n, branches)
        self.scan = self.cpu if backend == "cpu" else CudaScan(graphs, cap, self.original, branches)
        self.lower = WeightBound(self.original)
        self.cache = OrderedDict()

    def exact(self, syndrome, lower):
        nshots = len(syndrome)
        selected = np.zeros((nshots, self.n), np.uint8)
        winner = np.full(nshots, -1, np.int16)
        weight = np.full(nshots, self.n + 1, np.int16)
        examined = np.zeros(nshots, np.uint16)
        active = np.arange(nshots)
        begin = 0
        for end in (1, 4, 16, 32, 64, 128, 256):
            if begin == self.width or not len(active):
                break
            c, w, size = self.scan(syndrome[active], begin, end)
            better = size < weight[active]
            update = active[better]
            selected[update], winner[update], weight[update] = c[better], w[better], size[better]
            examined[active] = end
            if np.any(weight[active] < lower[active]):
                raise ValueError("certified lower bound exceeded by a valid candidate")
            active = active[weight[active] != lower[active]]
            begin = end
        return selected, winner, examined

    def decode(self, truth):
        syndrome = parity(truth, self.original)
        packed = np.packbits(syndrome, axis=1)
        keys, inverse = np.unique(packed, axis=0, return_inverse=True)
        outputs, missing = [], []
        for index, row in enumerate(keys):
            key = row.tobytes()
            known = self.cache.get(key)
            if known is None:
                known = (key, self.lower.get(key))
                missing.append(index)
            else:
                self.cache.move_to_end(key)
            outputs.append(known)
        actual = 0
        if missing:
            missing = np.asarray(missing)
            det = np.unpackbits(keys[missing], axis=1, count=syndrome.shape[1])
            lo = np.array([outputs[i][1] for i in missing], np.uint8)
            cand, win, checked = self.exact(det, lo)
            actual = int(checked.sum())
            for i, c, w, nr, bound in zip(missing, cand, win, checked, lo, strict=True):
                key = outputs[i][0]
                outputs[i] = self.cache[key] = (c.copy(), w, nr, bound)
            while len(self.cache) > CACHE_LIMIT:
                self.cache.popitem(last=False)
        inverse = inverse.reshape(-1)
        selected = np.stack([v[0] for v in outputs])[inverse]
        winner, examined, lower = (np.asarray([v[i] for v in outputs], dtype=kind)[inverse]
                                   for i, kind in ((1, np.int16), (2, np.uint16), (3, np.uint8)))
        logical = np.any(parity(selected, self.logical) != parity(truth, self.logical), axis=1)
        outcome = np.where(winner < 0, 1, 2 * logical).astype(np.uint8)
        return dict(truth=truth, selected=selected, syndrome=syndrome, winner=winner,
                    examined=examined, lower=lower, outcome=outcome), actual


def qualify(engine, rate):
    rng = np.random.default_rng(80252)
    n = engine.n
    truth = np.zeros((11, n), np.uint8)
    for i in range(1, 7):
        truth[i, rng.choice(n, size=(i + 1) // 2, replace=False)] = 1 + i % 3
    truth[7:] = rng.integers(1, 4, (4, n), np.uint8) * (rng.random((4, n)) < rate)
    records, _ = engine.decode(truth)
    syndrome = records["syndrome"]
    selected, winner, _ = engine.scan(syndrome, 0, engine.width)
    if not np.array_equal(winner, records["winner"]) or not np.array_equal(selected, records["selected"]):
        raise ValueError("pruning disagreed with a complete scan of the bank")
    cpu_selected, cpu_winner, _ = engine.cpu(syndrome, 0, engine.width)
    cpu_changed = (cpu_winner != winner) | np.any(cpu_selected != selected, axis=1)
    return {"qualification_shots": len(syndrome), "cpu_candidate_or_winner_differences": int(cpu_changed.sum())}


def block_sample(code, rate, n, block, count):
    seed = np.random.SeedSequence([261125873, tuple(CODES).index(code), round(rate * 1000), block])
    rng = np.random.default_rng(seed)
    return rng.integers(1, 4, (count, n), np.uint8) * (rng.random((count, n)) < rate)


def block_size(block):
    return min(CAPACITY, 128 * (2 ** min(block, 5)))


def write_block(path, record):
    temp = path.with_suffix(".tmp.npz")
    np.savez_compressed(temp, **record)
    os.replace(temp, path)
    return digest(path)


def point_records(folder):
    files = sorted(folder.glob("block-*.json"))
    receipts = [read(path) for path in files]
    if [r["block"] for r in receipts] != list(range(len(receipts))):
        raise ValueError("checkpoint has noncontiguous blocks")
    return receipts


def run(root, index, backend, seconds, mode="zero", bias=None):
    code, rate = points()[index]
    folder = root / "points" / point_id(code, rate)
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        implementation = Ensemble(root, code, backend, mode, bias)
        manifest = dict(code=code, rate=rate, K=WIDTH[code], delta=2, target=TARGET,
                        backend=backend, bank_sha256=implementation.meta["sha256"])
        if mode != "zero":
            manifest.update(mode=mode, bias=bias)
        manifest_path = folder / "manifest.json"
        if manifest_path.exists():
            if read(manifest_path) != manifest:
                raise ValueError("cannot change a checkpoint's decoder or stopping rule")
        else:
            atomic_json(manifest_path, manifest)
        if not (folder / "qualification.json").exists():
            atomic_json(folder / "qualification.json", qualify(implementation, rate))
        else:
            implementation.decode(block_sample(code, rate, implementation.n, 0, 1))
        receipts = point_records(folder)
        failures = sum(r["type_i"] + r["type_ii"] for r in receipts)
        launched = perf_counter()
        for block in itertools.count(len(receipts)):
            if failures >= TARGET or perf_counter() - launched > seconds:
                return
            requested = block_size(block)
            truth = block_sample(code, rate, implementation.n, block, requested)
            start = perf_counter()
            data, actual = implementation.decode(truth)
            elapsed = perf_counter() - start
            hitting = np.flatnonzero(data["outcome"] != 0)
            retained = hitting[TARGET - failures - 1] + 1 if len(hitting) >= TARGET - failures else requested
            data = {key: value[:retained] for key, value in data.items()}
            counts = np.bincount(data["outcome"], minlength=3)
            stem = folder / f"block-{block:07d}"
            checksum = write_block(stem.with_suffix(".npz"), data)
            receipt = dict(block=block, requested=requested, retained=int(retained),
                           type_i=int(counts[1]), type_ii=int(counts[2]),
                           sha256=checksum, seconds=elapsed, actual_paths=actual)
            atomic_json(stem.with_suffix(".json"), receipt)
            receipts.append(receipt)
            failures += int(counts[1] + counts[2])
            print(point_id(code, rate), sum(r["retained"] for r in receipts), failures, round(elapsed, 3), flush=True)


@lru_cache(maxsize=3)
def audit_material(root, code):
    mats, mapping, splitters, original, logical, meta = recipe(root, code)
    width = WIDTH[code]
    inputs = np.concatenate((np.broadcast_to(original, (width, *original.shape)), bits(splitters)), axis=1)
    if not np.array_equal((mapping @ inputs) & 1, bits(mats)):
        raise ValueError("working checks do not equal the certified transformation")
    return (mats.shape[-1], ParityTable(original), ParityTable(logical),
            tuple(ParityTable(bits(a)) for a in splitters), WeightBound(original), meta["sha256"])


def audit_point(root, code, rate):
    variables, detectors, observables, affine, bound, bank_sha = audit_material(root, code)
    width = WIDTH[code]
    folder = root / "points" / point_id(code, rate)
    manifest = read(folder / "manifest.json")
    if manifest["bank_sha256"] != bank_sha or manifest["K"] != width or manifest["target"] != TARGET:
        raise ValueError("run manifest differs from the experiment")
    counts = np.zeros(3, np.int64)
    mode = manifest.get("mode", "zero")
    nonzero_affine = 0
    receipts = point_records(folder)
    for receipt in receipts:
        block = receipt["block"]
        path = folder / f"block-{block:07d}.npz"
        n = receipt["retained"]
        if digest(path) != receipt["sha256"] or receipt["requested"] != block_size(block):
            raise ValueError("sample block is corrupt or differs from the protocol")
        truth = block_sample(code, rate, variables, block, receipt["requested"])[:n]
        syndrome = detectors(truth)
        with np.load(path, allow_pickle=False) as saved:
            if not np.array_equal(truth, saved["truth"]) or not np.array_equal(syndrome, saved["syndrome"]):
                raise ValueError("retained shots differ from the prespecified sampler")
            candidate, winner = saved["selected"], saved["winner"]
            ok = winner >= 0
            logical_fail = np.any(observables(candidate) != observables(truth), axis=1)
            result = np.where(ok, 2 * logical_fail, 1).astype(np.uint8)
            packed = np.packbits(syndrome, axis=1)
            lower = np.array([bound.get(row.tobytes()) for row in packed], np.uint8)
            examined = saved["examined"]
            if (not np.array_equal(detectors(candidate[ok]), syndrome[ok])
                    or not np.array_equal(result, saved["outcome"])
                    or not np.array_equal(lower, saved["lower"])
                    or np.any(examined > width) or np.any(winner >= examined)
                    or np.any((examined < width) & (~ok | (np.count_nonzero(candidate, axis=1) != lower)))):
                raise ValueError("candidate, outcome, or minimum-weight pruning certificate is invalid")
            for i in np.unique(winner[ok]):
                same = winner == i
                group = i // 4 if mode == "regular" else i
                assigned = affine[group](candidate[same])
                if (mode == "zero" and np.any(assigned)) or (
                        mode == "regular" and not np.all(assigned == AFFINE_BITS[i % 4])):
                    raise ValueError("selected path violates its affine constraints")
                nonzero_affine += int(np.any(assigned != 0, axis=1).sum())
        tally = np.bincount(result, minlength=3)
        if (tally[1], tally[2]) != (receipt["type_i"], receipt["type_ii"]):
            raise ValueError("receipt has incorrect error counts")
        counts += tally
        total_failures = int(counts[1] + counts[2])
        if (total_failures > TARGET or ((n < receipt["requested"] or total_failures == TARGET)
                and (receipt is not receipts[-1] or total_failures != TARGET or result[-1] == 0))):
            raise ValueError("point does not stop on the tenth error")
    n, i, ii = int(counts.sum()), int(counts[1]), int(counts[2])
    if n != sum(receipt["retained"] for receipt in receipts):
        raise ValueError("shot denominator differs from the retained prefix")
    error = i + ii
    if error != TARGET:
        raise ValueError(f"{code} {rate} incomplete with {n} shots and {error} failures")
    low, high = interval(error, n, stopped_at_target=True)
    reference = next((item["reported"] for item in paper_points()
                      if (item["code"], item["p"], item["arm"], item["metric"])
                      == (code, rate, f"OBP4-aSCED{width}", "ler")), None)
    return dict(**manifest, shots=n, errors=error, type_i=i, type_ii=ii, ler=error/n,
                ci95_low=low, ci95_high=high, paper_ler=reference,
                ratio_to_paper=error/n/reference if reference else None,
                warm_seconds=sum(row["seconds"] for row in receipts),
                actual_paths=sum(row["actual_paths"] for row in receipts),
                nonzero_affine_winners=nonzero_affine,
                cpu_replay_differences=read(folder/"qualification.json")["cpu_candidate_or_winner_differences"])


def collect(root):
    results = [audit_point(root, code, rate) for code, rate in points()]
    with (root / "comparison.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(results[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    print(f"Audited {len(results)} points with {TARGET} logical failures each", flush=True)


def plot(root):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    with (root / "comparison.csv").open(newline="") as handle:
        data = list(csv.DictReader(handle))
    names = {"gb46": "GB46", "toric128": "Toric128", "gb126": "GB126"}
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.3))
    for ax, (code, name) in zip(axes, names.items(), strict=True):
        rows = [row for row in data if row["code"] == code]
        rate = np.array([100 * float(row["rate"]) for row in rows])
        error, low, high = (np.array([float(row[key]) for row in rows])
                            for key in ("ler", "ci95_low", "ci95_high"))
        reference = [row for row in rows if row["paper_ler"]]
        ax.plot([100 * float(row["rate"]) for row in reference],
                [float(row["paper_ler"]) for row in reference], "--s", color="#626875",
                linewidth=1.25, markersize=3.5, label="Published exhaustive")
        ax.errorbar(rate, error, yerr=(error-low, high-error), color="#007F7B", marker="o",
                    markersize=4, linewidth=1.5, capsize=2.2, label="All-zero, 10 failures")
        ax.set_yscale("log")
        ax.set_title(f"{name} · K={WIDTH[code]}", loc="left", fontweight="bold")
        ax.set_xlabel("Physical depolarizing rate (%)")
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", color="#E2E6EC")
        ax.legend(frameon=False, fontsize=8)
    axes[0].set_ylabel("Logical block error rate")
    fig.tight_layout()
    for ext in ("pdf", "png"):
        fig.savefig(root / f"all-zero-paper-grid.{ext}", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("stage", choices=("run", "collect", "plot"))
    parser.add_argument("--task", type=int, choices=range(len(points())), default=0)
    parser.add_argument("--backend", choices=("cpu", "cuda"), default="cuda")
    parser.add_argument("--seconds", type=float, default=12_000.)
    parser.add_argument("--mode", choices=("zero", "regular", "bias"), default="zero")
    parser.add_argument("--bias", type=float)
    args = parser.parse_args()
    if args.stage == "run":
        run(args.root, args.task, args.backend, args.seconds, args.mode, args.bias)
    elif args.stage == "collect":
        collect(args.root)
    else:
        plot(args.root)
