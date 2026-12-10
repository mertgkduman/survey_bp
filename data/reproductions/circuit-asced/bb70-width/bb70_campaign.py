"""Paired binary and mixed-alphabet aSCED on PriorTilt's BB70 circuits."""

import argparse
from dataclasses import asdict, replace
from pathlib import Path
import shutil
import subprocess
import sys
import time

import numpy as np
import stim

from bp_registry.canonical.nonbinary import CompiledNonbinaryBP
from bp_registry.circuit.nonbinary_dem import NonbinaryDem

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tinelli-2611-26395/standalone"))

from bb144_mixed import affine_forms, proposal_grid, read, score, seal
from bb144_native import LogicalCertificate
from bb144_support import physical_inventory
from bb72_continuation import claim, load_if_present
from bb72_faults import fixed_count
from run import atomic, block_seed, digest
from width50 import CAP, WIDTHS, Decoder, decode_batch

RATES = (0.0005, 0.0008, 0.001, 0.002)
CASES = tuple((basis, p) for p in RATES for basis in ("X", "Z"))
MODELS = ("binary", "mixed")
METRICS = ("logical", "detector", "block")
TARGET, SHOTS, MAX_BLOCKS = 50, 512, 250_000
SEEDS = {"screen": 261210701, "train": 261210702, "select": 261210703,
         "qualify": 261210704, "sample": 261210705}
EXACT_LANES = 8
AUDIT_LANES = 32


def folder(root, case):
    return root / "cases" / f"{case:02d}"


def init(root, repo):
    root.mkdir(parents=True, exist_ok=True)
    binaries = root / "bin"
    binaries.mkdir(exist_ok=True)
    producer = binaries / "nonbinary-dem"
    proof = binaries / "likelihood.so"
    standalone = HERE.parents[1] / "tinelli-2611-26395/standalone"
    if not producer.exists():
        subprocess.run(["c++", "-std=c++20", "-O3", "-DNDEBUG",
                        str(repo / "src/bp_registry/circuit/native/nonbinary_dem.cc"),
                        "-o", str(producer)], check=True)
    if not proof.exists():
        subprocess.run(["g++", "-std=c++17", "-O3", "-shared", "-fPIC",
                        "-DBB72_CERTIFICATE_MAX_COST_FACTOR=12.", "-DCERTIFICATE_DETECTORS=350",
                        str(standalone / "bb72_continuation_native.cc"), "-o", str(proof)], check=True)
    for case, (basis, p) in enumerate(CASES):
        dest = folder(root, case)
        dest.mkdir(parents=True, exist_ok=True)
        name = f"BB[[70,6,9]],memory_{basis},error_rate={p:g},syndrome_rounds=9.stim"
        relative = Path("data/reproductions/priortilt-2611-13373/circuits") / name
        circuit_path, manifest = dest / "circuit.stim", dest / "manifest.json"
        if manifest.exists():
            saved = read(manifest)
            bound = {"circuit.stim": digest(repo / relative)}
            if saved["files"] | bound != saved["files"]:
                raise ValueError("the released circuit differs from this run")
            inputs(root, case)
            continue
        shutil.copyfile(repo / relative, circuit_path)
        circuit = stim.Circuit.from_file(circuit_path)
        if (circuit.num_detectors, circuit.num_observables) != (350, 6):
            raise ValueError("unexpected BB70 detector or logical dimensions")
        dem = circuit.detector_error_model()
        binary = NonbinaryDem.from_binary_dem(dem)
        mixed = NonbinaryDem.from_circuit(circuit_path, producer=producer)
        if not all(group.rank == 1 for group in binary.columns) or not any(group.rank > 1 for group in mixed.columns):
            raise ValueError("wrong detector model alphabet")
        saved = {}
        for label, model in zip(MODELS, (binary, mixed), strict=True):
            atomic(dest / f"{label}.json", asdict(model))
            atomic(dest / f"{label}-affine.json", affine_forms(model))
            saved[label] = model.graph_statistics()
        signatures, sizes, _, probabilities = physical_inventory(circuit)
        seal(dest / "faults.npz", signatures=signatures, sizes=sizes, probabilities=probabilities)
        files = {path.name: digest(path) for path in dest.iterdir() if path.is_file()}
        atomic(manifest, dict(case=case, basis=basis, p=p, rounds=9, source=relative.as_posix(),
            files=files, graphs=saved, stim_version=stim.__version__, seeds=SEEDS,
            target=TARGET, block_shots=SHOTS, maximum_draws=MAX_BLOCKS * SHOTS,
            widths=WIDTHS, cap=CAP, weight=4, depth=2, proof_sha256=digest(proof),
            producer_sha256=digest(producer), physical_sites=len(sizes),
            site_probabilities=np.unique(probabilities).tolist()))
        print(case, basis, p, saved, flush=True)


def inputs(root, case):
    dest = folder(root, case)
    path = dest / "manifest.json"
    manifest = read(path)
    basis, p = CASES[case]
    if (manifest["case"] != case or (manifest["basis"], manifest["p"]) != (basis, p)
            or manifest["stim_version"] != stim.__version__
            or manifest["proof_sha256"] != digest(root / "bin/likelihood.so")
            or any(digest(dest / name) != expected for name, expected in manifest["files"].items())):
        raise ValueError("BB70 frozen inputs changed")
    return manifest, digest(path)


def iids(circuit, seed, case, size):
    return circuit.compile_detector_sampler(seed=block_seed(seed, case)).sample(size, separate_observables=True)


class Sampler:
    """Exact BB70 fault-count strata with heterogeneous independent site rates."""

    def __init__(self, root, case):
        with np.load(folder(root, case) / "faults.npz", allow_pickle=False) as data:
            self.signatures = data["signatures"]
            self.sizes = data["sizes"]
            self.probabilities = data["probabilities"]
        self.case = case
        self.groups = tuple((p, self.signatures[indices], self.sizes[indices])
                            for p in np.unique(self.probabilities)
                            if (indices := np.flatnonzero(self.probabilities == p)).size)
        self.group_sizes = np.array([len(sizes) for _, _, sizes in self.groups])
        self.group_probabilities = np.array([p for p, _, _ in self.groups])
        self.zero_mass = float(np.exp(np.log1p(-self.probabilities).sum()))
        self.one_mass = self.zero_mass * float(np.sum(self.probabilities / (1 - self.probabilities)))
        self.multi_mass = 1 - self.zero_mass - self.one_mass

    def draw(self, block, size=SHOTS, *, qualify=False):
        stream = "qualify" if qualify else "sample"
        rng = np.random.default_rng(block_seed(block_seed(SEEDS[stream], self.case), block))
        shape = (size, len(self.groups))
        counts = rng.binomial(self.group_sizes, self.group_probabilities, size=shape)
        bad = counts.sum(axis=1) < 2
        while bad.any():
            counts[bad] = rng.binomial(self.group_sizes, self.group_probabilities,
                                       size=(int(bad.sum()), shape[1]))
            bad = counts.sum(axis=1) < 2
        raw = np.zeros((size, self.signatures.shape[-1]), np.uint8)
        for index, (_, signatures, sizes) in enumerate(self.groups):
            for k in np.unique(counts[:, index]):
                if k:
                    selected = counts[:, index] == k
                    raw[selected] ^= fixed_count(signatures, sizes, int(k), int(selected.sum()), rng)
        return raw, counts.sum(axis=1)

    def exact(self):
        sites, states = np.nonzero(np.arange(1, 16)[None, :] <= self.sizes[:, None])
        p = self.probabilities[sites]
        weights = self.zero_mass * p / ((1 - p) * self.sizes[sites])
        raw = np.vstack((np.zeros_like(self.signatures[:1, 0]), self.signatures[sites, states + 1]))
        words, inverse = np.unique(raw, axis=0, return_inverse=True)
        mass = np.bincount(inverse.reshape(-1), weights=np.r_[self.zero_mass, weights])
        if not np.isclose(mass.sum(), self.zero_mass + self.one_mass, rtol=1e-10, atol=1e-13):
            raise ValueError("the exact physical strata have incomplete probability")
        return words, mass


def train(root, case, binding):
    dest = folder(root, case)
    marker, ledger = dest / "selection.json", dest / "training.npz"
    if marker.exists():
        old = read(marker)
        if old["manifest_sha256"] != binding or old["training_sha256"] != digest(ledger):
            raise ValueError("the frozen BP selections changed")
        return old
    circuit = stim.Circuit.from_file(dest / "circuit.stim")
    models = {label: NonbinaryDem.from_file(dest / f"{label}.json") for label in MODELS}
    screen = iids(circuit, SEEDS["screen"], case, 512)
    ordinary = iids(circuit, SEEDS["train"], case, 96)
    selection = iids(circuit, SEEDS["select"], case, 512)
    difficulty = []
    for model in models.values():
        neutral = CompiledNonbinaryBP(model)
        difficulty.append([neutral.decode(s, max_iterations=CAP).iterations for s in screen[0]])
    hard = np.argsort(-np.max(difficulty, axis=0), kind="stable")[:96]
    training = tuple(np.concatenate((a, b[hard])) for a, b in zip(ordinary, screen, strict=True))
    data = dict(training_detectors=training[0], training_truth=training[1], hard_indices=hard,
                screen_iterations=np.asarray(difficulty), selection_detectors=selection[0],
                selection_truth=selection[1])
    histories, winners = {}, {}
    for label, model in models.items():
        records = histories[label] = []

        def evaluate(settings, samples, stage):
            ranks = {}
            for setting in settings:
                states, work, errors = score(model, setting, *samples)
                rank = (int(errors[:, 2].sum()), int(work[:, 1:].sum()))
                key = f"{label}_{len(records)}"
                records.append(dict(stage=stage, controls=asdict(setting), block_failures=rank[0],
                                    directed_messages=rank[1], logical_errors=int(errors[:, 0].sum())))
                data.update({f"{key}_states": states, f"{key}_work": work, f"{key}_errors": errors})
                ranks[setting] = rank
            return ranks

        ranks = evaluate(list(proposal_grid(case)), training, "train")
        refinements = []
        for rule in ("min-sum", "sum-product"):
            leader = min((x for x in ranks if x.rule == rule), key=ranks.get)
            for delta in (-.09, .09):
                new = replace(leader, damping=round(float(np.clip(leader.damping + delta, 0, .85)), 6))
                if new not in ranks:
                    refinements.append(new)
        ranks.update(evaluate(dict.fromkeys(refinements), training, "refine"))
        finalists = list(dict.fromkeys([next(iter(ranks)), *sorted(ranks, key=ranks.get)[:4]]))
        measured = evaluate(finalists, selection, "select")
        winners[label] = asdict(min(measured, key=measured.get))
    seal(ledger, **data)
    result = dict(manifest_sha256=binding, training_sha256=digest(ledger),
                  controls=winners, histories=histories)
    atomic(marker, result)
    return result


class WidthDecoder(Decoder):
    """The qualified width50 search on a new original graph and frozen bank."""

    def __init__(self, root, case, label, selection):
        from bp_registry.canonical.nonbinary import NonbinaryBpControls

        dest = folder(root, case)
        self.model = NonbinaryDem.from_file(dest / f"{label}.json")
        self.controls = NonbinaryBpControls(**selection["controls"][label])
        self.h, self.logical = self.model.binary_image()
        self.nd, self.no = self.model.detector_count, self.model.observable_count
        self.mask = (1 << self.nd) - 1
        self.bb72 = None
        self.base = CompiledNonbinaryBP(self.model, controls=self.controls)
        self.forms = read(dest / f"{label}-affine.json")
        self.weights = np.full((len(self.model.columns), 16), np.inf)
        self.signatures = []
        for i, group in enumerate(self.model.columns):
            with np.errstate(divide="ignore"):
                self.weights[i, :len(group.probabilities)] = (
                    np.log(group.probabilities[0]) - np.log(group.probabilities))
            states = [0]
            for axis in group.basis:
                mask = sum(1 << bit for bit in axis)
                states += [state ^ mask for state in states]
            self.signatures.append(states)
        if np.any(self.weights[:, 1:] <= 0):
            raise ValueError("the original priors need a unique zero mode for certification")
        self.certificate = LogicalCertificate(self.model, root / "bin/likelihood.so",
                                              self.weights, self.signatures)


def sweep_work(decoder, sweeps, inverse, multiplicity=None):
    """Recover typed C2V and V2C counts from complete sweeps on the frozen graphs."""
    weights = np.zeros(len(sweeps), dtype=np.float64 if multiplicity is not None else np.int64)
    np.add.at(weights, inverse, 1 if multiplicity is None else multiplicity)
    visited = sweeps.clip(min=0)
    sweeps_by_path = weights @ visited
    variable_updates = weights @ ((visited > 0) + np.minimum(visited, CAP - 1))
    edges = np.full(WIDTHS[-1] + 1, decoder.base.edge_count + 8, np.int64)
    edges[0] = decoder.base.edge_count

    def at_widths(paths):
        return np.r_[paths[0], paths[1:].cumsum()[np.asarray(WIDTHS[1:]) - 1]]

    return np.stack((at_widths(sweeps_by_path), at_widths(edges * sweeps_by_path),
                     at_widths(edges * variable_updates)), axis=-1)


def ready(root, case):
    manifest, binding = inputs(root, case)
    dest = folder(root, case)
    selection_path = dest / "selection.json"
    gate, selection = read(dest / "qualification.json"), read(selection_path)
    if (gate["status"] != "passed" or gate["manifest_sha256"] != binding
            or gate["selection_sha256"] != digest(selection_path)):
        raise ValueError("production requires the matching qualified inputs and selections")
    return manifest, binding, selection


def event(dest, block, label):
    return dest / "blocks" / f"{block // 2048:04d}" / f"{block:08d}-{label}.npz"


def save_result(path, decoder, raw, faults, binding, block):
    result = decode_batch(raw, decoder)
    seal(path, raw=raw, faults=faults, **result)
    work = sweep_work(decoder, result["sweeps"], result["inverse"])
    atomic(path.with_suffix(".json"), dict(block=block, manifest_sha256=binding,
           sha256=digest(path), counts=result["outcomes"].sum(axis=0).tolist(),
           sweeps=work[:, 0].tolist(), work=work.tolist()))


def advance(dest, binding):
    lock = claim(dest / "progress.lock")
    if lock is None:
        return
    with lock:
        stop = dest / "stop.json"
        if stop.exists():
            return
        progress = dest / "progress.json"
        saved = load_if_present(progress, dict(blocks=0, counts=np.zeros((2, len(WIDTHS), 3), int).tolist()))
        counts = np.asarray(saved["counts"], dtype=np.int64)
        block = saved["blocks"]
        while block < MAX_BLOCKS:
            paths = [event(dest, block, label) for label in MODELS]
            markers = [load_if_present(path.with_suffix(".json"), None) for path in paths]
            if any(marker is None for marker in markers):
                break
            if any(marker["manifest_sha256"] != binding or marker["block"] != block for marker in markers):
                raise ValueError("foreign conditional block")
            new = np.asarray([record["counts"] for record in markers], np.int64)
            take = SHOTS
            reached = bool(np.all((counts + new)[..., 0] >= TARGET))
            if reached:
                outcomes = []
                for path, marker in zip(paths, markers, strict=True):
                    if digest(path) != marker["sha256"]:
                        raise ValueError("stopping block digest changed")
                    with np.load(path, allow_pickle=False) as data:
                        outcomes.append(data["outcomes"])
                flags = np.stack(outcomes, axis=1)
                if not np.array_equal(flags.sum(axis=0), new):
                    raise ValueError("stopping block outcome counts changed")
                prefixes = counts + flags.cumsum(axis=0)
                take = int(np.flatnonzero(np.all(prefixes[..., 0] >= TARGET, axis=(1, 2)))[0]) + 1
                counts = prefixes[take - 1]
            else:
                counts += new
            block += 1
            summary = dict(manifest_sha256=binding, blocks=block, shots=(block - 1) * SHOTS + take,
                           last_shots=take, counts=counts.tolist(), status="sampling")
            if reached or block == MAX_BLOCKS:
                atomic(stop, summary | {"status": "target_reached" if reached else "shot_cap"})
                return
        if block != saved["blocks"]:
            atomic(progress, summary)


def work(root, case):
    _, binding, selection = ready(root, case)
    dest = folder(root, case)
    sampler = Sampler(root, case)
    decoders = {label: WidthDecoder(root, case, label, selection) for label in MODELS}
    while not (dest / "stop.json").exists():
        advance(dest, binding)
        if (dest / "stop.json").exists():
            return
        head = load_if_present(dest / "progress.json", {"blocks": 0})["blocks"]
        for block in range(head, min(MAX_BLOCKS, head + 96)):
            paths = {label: event(dest, block, label) for label in MODELS}
            markers = [path.with_suffix(".json") for path in paths.values()]
            if all(path.exists() for path in markers):
                continue
            directory = next(iter(paths.values())).parent
            directory.mkdir(parents=True, exist_ok=True)
            lock = claim(directory / f"{block:08d}.lock")
            if lock is None:
                continue
            with lock:
                if all(path.exists() for path in markers) or (dest / "stop.json").exists():
                    continue
                raw, faults = sampler.draw(block)
                for label, path in paths.items():
                    if not path.with_suffix(".json").exists():
                        save_result(path, decoders[label], raw, faults, binding, block)
            break
        else:
            time.sleep(.5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    prepare = commands.add_parser("init")
    prepare.add_argument("root", type=Path)
    prepare.add_argument("repo", type=Path)
    runner = commands.add_parser("work")
    runner.add_argument("root", type=Path)
    runner.add_argument("case", type=int, choices=range(len(CASES)))
    args = vars(parser.parse_args())
    {"init": init, "work": work}[args.pop("action")](**args)


if __name__ == "__main__":
    main()
