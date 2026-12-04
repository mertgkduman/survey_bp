"""Paired 60- and 80-sweep extensions of the BB144 mixed-DEM experiment."""

import argparse
from pathlib import Path
import shutil
from time import perf_counter

import numpy as np

import bb144_mixed as original
from bb144_mixed import RATES, SHOTS, TRACE, WIDTHS, outcomes, packed, read, seal
from run import atomic, block_seed, digest

CAPS = (60, 80)
ARMS = tuple(f"s{cap}-{arm}" for cap in CAPS for arm in original.ARMS)
SEEDS = {"qualification": 2612049301, "confirmation": 2612049302}
PARENT_FILES = ("manifest.json", "circuit.stim", "model.json", "selection.json", "training.npz",
                "affine.json", "qualification.json")


def phase(root, case):
    return original.phase(root, case)


def event_path(root, case, block):
    return original.event_path(root, case, block)


def init(root, parent):
    frozen = root / "parent"
    (frozen / "bin").mkdir(parents=True, exist_ok=True)
    library = parent / "bin/bb144-certificate.so"
    shutil.copyfile(library, frozen / "bin" / library.name)
    for case, p in enumerate(RATES):
        source = phase(parent, case)
        target = phase(frozen, case)
        dest = phase(root, case)
        target.mkdir(parents=True, exist_ok=True)
        dest.mkdir(parents=True, exist_ok=True)
        parent_hashes = {name: digest(source / name) for name in PARENT_FILES}
        physical = read(source / "qualification.json")
        if (physical["status"] != "passed" or physical["manifest_sha256"] != parent_hashes["manifest.json"]
                or physical["inputs"]["bank_sha256"] != parent_hashes["affine.json"]
                or physical["inputs"]["selection_sha256"] != parent_hashes["selection.json"]
                or physical["inputs"]["library_sha256"] != digest(library)):
            raise ValueError("the 32-sweep physical model or affinity bank is unqualified")
        for name in PARENT_FILES:
            if not (target / name).exists():
                shutil.copyfile(source / name, target / name)
            if digest(target / name) != parent_hashes[name]:
                raise ValueError("the inherited 32-sweep input changed")
        manifest = dict(case=case, p=p, basis="Z", rounds=12, caps=list(CAPS),
                        widths=list(WIDTHS), arms=list(ARMS), shots_per_block=SHOTS, target=10,
                        seeds=SEEDS, parent_files_sha256=parent_hashes, certificate_sha256=digest(library))
        output = dest / "manifest.json"
        if output.exists():
            if read(output) != manifest:
                raise ValueError("the BB144 budget comparison manifest changed")
        else:
            atomic(output, manifest)
    print("froze five paired BB144 budget cases", flush=True)


def sample(circuit, stream, case, block, shots):
    seed = block_seed(block_seed(SEEDS[stream], case), block)
    return circuit.compile_detector_sampler(seed=seed).sample(shots, separate_observables=True)


class Decoder(original.Decoder):
    def __init__(self, root, case, *, qualified=True):
        super().__init__(root / "parent", case, qualified=False)
        manifest_path = phase(root, case) / "manifest.json"
        manifest = read(manifest_path)
        parent = phase(root / "parent", case)
        if (any(digest(parent / name) != sha for name, sha in manifest["parent_files_sha256"].items())
                or self.provenance["library_sha256"] != manifest["certificate_sha256"]):
            raise ValueError("the frozen parent evidence changed")
        self.binding = digest(manifest_path)
        from bp_registry.canonical import nonbinary
        self.provenance.update(worker_sha256=digest(Path(__file__)),
                               kernel_sha256=digest(Path(nonbinary.__file__)))
        if qualified:
            path = phase(root, case) / "qualification.json"
            record = read(path)
            if (record["status"] != "passed" or record["manifest_sha256"] != self.binding
                    or record["inputs"] != self.provenance):
                raise ValueError("the paired budget worker has not qualified")
            self.provenance["qualification_sha256"] = digest(path)

    def decode(self, detectors, *, use_certificate=True, shared=True):
        syndrome = packed(detectors)
        trace = np.zeros((len(CAPS), WIDTHS[-1] + 2), TRACE)
        trace["sweeps"] = -1
        n_arms = len(original.ARMS)
        states = np.empty((len(CAPS), n_arms, len(self.model.columns)), np.uint8)
        winners = np.empty((len(CAPS), n_arms), np.int16)
        proof = np.zeros(len(CAPS), np.int16)
        active = list(range(len(CAPS)))
        best = [None] * len(CAPS)
        candidates = [None] * len(CAPS)
        positions = {width: i + 2 for i, width in enumerate(WIDTHS)}
        certificates = {}

        def evaluate(kernel, target, budgets):
            if shared and len(budgets) > 1:
                return kernel.decode_at_caps(target, tuple(CAPS[i] for i in budgets))
            return tuple(kernel.decode(target, max_iterations=CAPS[i]) for i in budgets)

        def record(budget, index, result):
            valid, logical, cost = self.choice(result.candidate, syndrome)
            trace[budget, index] = (result.iterations, result.check_messages, result.variable_messages,
                                    valid, logical, cost)
            return valid, logical, cost

        for control, kernel in enumerate((self.base, self.tuned)):
            for i, result in zip(active, evaluate(kernel, detectors, active), strict=True):
                record(i, control, result)
                states[i, control], winners[i, control] = result.candidate, control

        for path in range(1, WIDTHS[-1] + 1):
            graph, kernel = self.graph((path - 1) // 4)
            target = graph.target(detectors, (path - 1) % 4)
            for i, result in zip(active.copy(), evaluate(kernel, target, active), strict=True):
                index = path + 1
                valid, logical, cost = record(i, index, result)
                if best[i] is None or (valid and (not trace[i, best[i]]["valid"] or cost < trace[i, best[i]]["cost"])):
                    best[i], candidates[i] = index, result.candidate
                    if use_certificate and self.certificate is not None and valid:
                        key = (logical, cost)
                        if key not in certificates:
                            certificates[key] = self.certificate.same_logical(syndrome, logical, cost)
                        if certificates[key]:
                            proof[i] = path
                            for width, column in positions.items():
                                if width >= path:
                                    states[i, column], winners[i, column] = candidates[i], best[i]
                            active.remove(i)
                if path in positions:
                    column = positions[path]
                    states[i, column], winners[i, column] = candidates[i], best[i]
            if not active:
                break
        return states.reshape(len(ARMS), -1), winners, trace, proof


def selected(trace, winners):
    """Select terminal records for one shot, retaining budget and arm axes."""
    return trace[np.arange(len(CAPS))[:, None], winners]


def qualify(root, case):
    decoder = Decoder(root, case, qualified=False)
    detectors, truth = sample(decoder.circuit, "qualification", case, 0, 6)
    records = []
    for syndrome, observed in zip(detectors, truth, strict=True):
        t = perf_counter()
        canonical = decoder.decode(syndrome, use_certificate=False, shared=False)
        independent_seconds = perf_counter() - t
        t = perf_counter()
        shared = decoder.decode(syndrome, use_certificate=False)
        shared_seconds = perf_counter() - t
        if not all(np.array_equal(a, b) for a, b in zip(canonical, shared, strict=True)):
            raise ValueError("a shared BP trajectory differs from independently capped decoding")
        choices, winners, trace, proof = decoder.decode(syndrome)
        measured = outcomes(decoder.model, choices[None], syndrome[None], observed[None])[0]
        score = selected(trace, winners)
        if (not np.array_equal(score[["valid", "logical"]],
                               selected(canonical[2], canonical[1])[["valid", "logical"]])
                or not np.array_equal(score["valid"].ravel(), ~measured[:, 1])):
            raise ValueError("a certified budget changes an original detector or logical outcome")
        records.append(dict(independent_seconds=independent_seconds, shared_seconds=shared_seconds,
                            proof=proof.tolist(), logical_errors=measured[:, 0].astype(int).tolist()))
    atomic(phase(root, case) / "qualification.json", dict(status="passed", manifest_sha256=decoder.binding,
                                                          inputs=decoder.provenance, checks=records))
    print("qualified", case, "on", len(records), "full paired trajectories", flush=True)


def work(root, case, block, decoder=None):
    decoder = Decoder(root, case) if decoder is None else decoder
    path = event_path(root, case, block)
    marker = path.with_suffix(".json")
    if marker.exists():
        old = read(marker)
        if (old["event_sha256"] != digest(path) or old["manifest_sha256"] != decoder.binding
                or old["inputs"] != decoder.provenance):
            raise ValueError("the existing paired budget ledger has changed")
        return
    detectors, truth = sample(decoder.circuit, "confirmation", case, block, SHOTS)
    states, winners, trace, proof = map(np.asarray, zip(*(decoder.decode(s) for s in detectors), strict=True))
    error = outcomes(decoder.model, states, detectors, truth)
    chosen = trace[np.arange(SHOTS)[:, None, None], np.arange(len(CAPS))[None, :, None], winners]
    if not np.array_equal(chosen["valid"].reshape(SHOTS, len(ARMS)), ~error[:, :, 1]):
        raise ValueError("the original detector parity differs from the selected path")
    work = np.stack([np.maximum(trace[field], 0) for field in ("sweeps", "checks", "variables")], axis=-1)
    work = np.stack((work[:, :, 0], work[:, :, 1],
                     *(work[:, :, 2:k+2].sum(axis=2) for k in WIDTHS)), axis=2)
    path.parent.mkdir(parents=True, exist_ok=True)
    seal(path, detectors=detectors, truth=truth, states=states, winners=winners, trace=trace,
         proof=proof, outcomes=error, work=work.reshape(SHOTS, len(ARMS), 3))
    atomic(marker, dict(case=case, block=block, shots=SHOTS, counts=error.sum(axis=0).tolist(),
                        event_sha256=digest(path), manifest_sha256=decoder.binding, inputs=decoder.provenance))


def audit(root, case, block, *, replay=False, decoder=None):
    decoder = Decoder(root, case) if decoder is None else decoder
    path = event_path(root, case, block)
    marker = read(path.with_suffix(".json"))
    identity = (marker["case"], marker["block"], marker["event_sha256"], marker["manifest_sha256"], marker["inputs"])
    if identity != (case, block, digest(path), decoder.binding, decoder.provenance):
        raise ValueError("the paired budget audit received a different event")
    detectors, truth = sample(decoder.circuit, "confirmation", case, block, SHOTS)
    with np.load(path, allow_pickle=False) as event:
        if not np.array_equal(detectors, event["detectors"]) or not np.array_equal(truth, event["truth"]):
            raise ValueError("the shared BB144 shot stream changed")
        states = event["states"]
        error = outcomes(decoder.model, states, detectors, truth)
        if not np.array_equal(error, event["outcomes"]) or error.sum(axis=0).tolist() != marker["counts"]:
            raise ValueError("the paired budget counts differ under independent projection")
        widest = np.arange(1, len(CAPS) + 1) * len(original.ARMS) - 1
        for s, syndrome in enumerate(detectors):
            word = packed(syndrome)
            trace, winners = event["trace"][s], event["winners"][s]
            for i, cap in enumerate(CAPS):
                proof = int(event["proof"][s, i])
                n = (proof or WIDTHS[-1]) + 2
                evaluated = trace[i, :n]["sweeps"]
                if (not 0 <= proof <= WIDTHS[-1] or np.any(evaluated < 0) or np.any(evaluated > cap)
                        or np.any(trace[i, n:]["sweeps"] != -1) or winners[i, :2].tolist() != [0, 1]):
                    raise ValueError("invalid per-cap path lineage")
                for w, width in enumerate(WIDTHS, 2):
                    window = np.arange(2, min(width + 2, n))
                    valid = window[trace[i, window]["valid"]]
                    winner = valid[np.argmin(trace[i, valid]["cost"])] if len(valid) else window[0]
                    if winners[i, w] != winner:
                        raise ValueError("the paired BB144 path selection differs")
                for j, winner in enumerate(winners[i]):
                    score = decoder.choice(states[s, i * len(original.ARMS) + j], word)
                    if score != tuple(trace[i, winner][["valid", "logical", "cost"]]):
                        raise ValueError("a budget candidate differs from its archived path")
                if proof:
                    score = trace[i, winners[i, -1]]
                    if (not score["valid"] or not decoder.certificate.same_logical(
                            word, int(score["logical"]), float(score["cost"]))):
                        raise ValueError("a budget shortcut could not be re-established")
            if (replay and s == 0) or np.any(error[s, widest, 0]):
                _, reference, full, _ = decoder.decode(syndrome, use_certificate=False, shared=False)
                if not np.array_equal(selected(trace, winners)[["valid", "logical"]],
                                      selected(full, reference)[["valid", "logical"]]):
                    raise ValueError("full independent trajectories change a recorded budget outcome")
    return error


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("init").add_argument("parent", type=Path)
    for mode in ("qualify", "work", "audit"):
        sub = commands.add_parser(mode)
        sub.add_argument("case", type=int, choices=range(len(RATES)))
        if mode != "qualify":
            sub.add_argument("block", type=int)
    args = parser.parse_args()
    if args.mode == "init":
        init(args.root, args.parent)
    elif args.mode == "qualify":
        qualify(args.root, args.case)
    else:
        output = globals()[args.mode](args.root, args.case, args.block)
        if args.mode == "audit":
            print("audited", args.case, args.block, output.sum(axis=0)[:, 0].tolist(), flush=True)
