"""Paired BB144 memory-shot measurements on a mixed-alphabet detector model."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from functools import cached_property
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter_ns

import numpy as np
from scipy.sparse import vstack
from scipy.stats import qmc
import stim

from bp_registry.canonical.nonbinary import CompiledNonbinaryBP, NonbinaryBpControls
from bp_registry.circuit.asced_nonbinary import _lift_rows
from bp_registry.circuit.asced_quaternary import _free_coordinates
from bp_registry.circuit.nonbinary_dem import NonbinaryDem

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run import atomic, block_seed, digest

RATES = (.001, .002, .003, .004, .005)
WIDTHS = (4, 8, 16, 32, 64, 128, 256)
ARMS = ("bp", "tuned", *(f"asced-{k}" for k in WIDTHS))
SHOTS = 32
CAP = 32
WEIGHT = 4
SEEDS = {"training": 2612048301, "selection": 2612048302, "qualification": 2612048303,
         "confirmation": 2612048304, "affine": 2612048305}


def read(path):
    return json.loads(path.read_text())


def seal(path, **data):
    tmp = path.with_name(f".{path.name}.{os.getpid()}")
    with tmp.open("wb") as stream:
        np.savez_compressed(stream, **data)
    tmp.replace(path)


def phase(root, case):
    return root / "cases" / f"{case:02d}"


def init(root, repo):
    source_dir = repo / "data/reproductions/priortilt-2611-13373/circuits"
    producer = root / "bin/nonbinary-dem"
    for case, p in enumerate(RATES):
        name = f"BB[[144,12,12]],memory_Z,error_rate={p:g},syndrome_rounds=12.stim"
        source = source_dir / name
        dest = phase(root, case)
        dest.mkdir(parents=True, exist_ok=True)
        circuit_path, model_path = dest / "circuit.stim", dest / "model.json"
        manifest_path = dest / "manifest.json"
        if not manifest_path.exists():
            shutil.copyfile(source, circuit_path)
            model_path.write_bytes(subprocess.check_output([str(producer), str(circuit_path)]))
        circuit = stim.Circuit.from_file(circuit_path)
        model = NonbinaryDem.from_file(model_path)
        if ((circuit.num_detectors, circuit.num_observables) != (936, 12)
                or (model.detector_count, model.observable_count) != (936, 12)):
            raise ValueError("the BB144 Z-memory circuit and model differ in shape")
        manifest = dict(case=case, p=p, basis="Z", rounds=12, source=str(source.relative_to(repo)),
                        circuit_sha256=digest(circuit_path), model_sha256=digest(model_path),
                        producer_sha256=digest(producer), stim_version=stim.__version__, seeds=SEEDS,
                        widths=list(WIDTHS), arms=list(ARMS), cap=CAP, affine_weight=WEIGHT,
                        shots_per_block=SHOTS, target=10)
        if digest(source) != manifest["circuit_sha256"]:
            raise ValueError("the source circuit differs from the frozen circuit")
        if manifest_path.exists():
            if read(manifest_path) != manifest:
                raise ValueError("the frozen case manifest changed")
        else:
            atomic(manifest_path, manifest)
        print(case, p, model.graph_statistics(), flush=True)


def case_inputs(root, case):
    dest = phase(root, case)
    path = dest / "manifest.json"
    manifest = read(path)
    circuit_path, model_path = dest / "circuit.stim", dest / "model.json"
    if (manifest["circuit_sha256"] != digest(circuit_path)
            or manifest["model_sha256"] != digest(model_path)
            or manifest["stim_version"] != stim.__version__):
        raise ValueError("BB144 measurement inputs differ from the manifest")
    return stim.Circuit.from_file(circuit_path), NonbinaryDem.from_file(model_path), digest(path)


def sample(circuit, stream, case, block, count):
    seed = block_seed(block_seed(SEEDS[stream], case), block)
    return circuit.compile_detector_sampler(seed=seed).sample(count, separate_observables=True)


def projections(model, candidates):
    """Independently project compact categorical states onto the original rows."""
    h, logical = model.binary_image()
    ranks = np.asarray([group.rank for group in model.columns])
    if np.any(candidates >= (1 << ranks)):
        raise ValueError("a candidate falls outside its categorical alphabet")
    bits = ((candidates[..., None] >> np.arange(4)) & 1)[..., np.arange(4) < ranks[:, None]]
    flat = bits.reshape(-1, h.shape[1]).astype(np.uint8)
    return (((h @ flat.T).T & 1).reshape(*candidates.shape[:-1], h.shape[0]),
            ((logical @ flat.T).T & 1).reshape(*candidates.shape[:-1], logical.shape[0]))


def score(model, controls, detectors, truth):
    decoder = CompiledNonbinaryBP(model, controls=controls)
    candidates = np.empty((len(detectors), len(model.columns)), np.uint8)
    work = np.empty((len(detectors), 3), np.int64)
    converged = np.empty(len(detectors), bool)
    for i, syndrome in enumerate(detectors):
        result = decoder.decode(syndrome, max_iterations=CAP)
        candidates[i] = result.candidate
        work[i] = result.iterations, result.check_messages, result.variable_messages
        converged[i] = result.converged
    repaired, predicted = projections(model, candidates)
    logical = np.any(predicted != truth, axis=1)
    detector = np.any(repaired != detectors, axis=1)
    if np.any(converged == detector):
        raise ValueError("canonical convergence differs from the original parity")
    errors = np.stack((logical, detector, logical | detector), axis=1)
    return candidates, work, errors


def proposal_grid(case):
    points = qmc.Sobol(3, scramble=True, seed=26120490 + case).random_base2(3)
    yield NonbinaryBpControls()
    yield NonbinaryBpControls("min-sum")
    for x, y, z in points:
        yield NonbinaryBpControls("min-sum", round(.7 * float(x), 6),
                                  round(.55 + .7 * float(y), 6), round(.8 * float(z), 6))
    for x, _, _ in points[::2]:
        yield NonbinaryBpControls(damping=round(.7 * float(x), 6))


def ranking(errors, work):
    return (int(errors[:, 0].sum()), int(errors[:, 2].sum()), int(work[:, 1:].sum()))


def train(root, case):
    dest = phase(root, case)
    circuit, model, binding = case_inputs(root, case)
    marker, ledger = dest / "selection.json", dest / "training.npz"
    if marker.exists():
        old = read(marker)
        if old["manifest_sha256"] != binding or old["training_sha256"] != digest(ledger):
            raise ValueError("existing BB144 tuning ledger is stale")
        return
    screen_s, screen_l = sample(circuit, "training", case, 0, 512)
    regular_s, regular_l = sample(circuit, "training", case, 1, 64)
    default = CompiledNonbinaryBP(model)
    difficulty = [default.decode(s, max_iterations=CAP).iterations for s in screen_s]
    hard = np.argsort(-np.array(difficulty), kind="stable")[:64]
    training = (np.concatenate((regular_s, screen_s[hard])), np.concatenate((regular_l, screen_l[hard])))
    selection = sample(circuit, "selection", case, 0, 512)
    payload = dict(training_detectors=training[0], training_truth=training[1],
                   selection_detectors=selection[0], selection_truth=selection[1], hard_indices=hard,
                   screen_iterations=np.asarray(difficulty))
    histories = []
    ranks = {}

    def evaluate(pool, controls, cohort, samples):
        def run(proposal):
            return score(model, proposal, *samples)
        results = {}
        for proposal, (candidates, work, errors) in zip(controls, pool.map(run, controls), strict=True):
            i = len(histories)
            key = ranking(errors, work)
            histories.append(dict(cohort=cohort, controls=asdict(proposal), score=list(key)))
            payload.update({f"candidate_{i}": candidates, f"work_{i}": work, f"errors_{i}": errors})
            results[proposal] = key
        return results

    with ThreadPoolExecutor(max_workers=min(4, int(os.environ.get("SLURM_CPUS_PER_TASK", "1")))) as pool:
        ranks.update(evaluate(pool, list(proposal_grid(case)), "training", training))
        leaders = [min((x for x in ranks if x.rule == rule), key=ranks.get)
                   for rule in ("sum-product", "min-sum")]
        nearby = []
        for leader in leaders:
            for step in (-.09, .09):
                proposal = asdict(leader) | {"damping": round(float(np.clip(leader.damping + step, 0, .85)), 6)}
                nearby.append(NonbinaryBpControls(**proposal))
        refinements = [c for c in dict.fromkeys(nearby) if c not in ranks]
        ranks.update(evaluate(pool, refinements, "training", training))
        finalists = list(dict.fromkeys([NonbinaryBpControls(), *sorted(ranks, key=ranks.get)[:4]]))
        checked = evaluate(pool, finalists, "selection", selection)
    winner = min(checked, key=checked.get)
    seal(ledger, **payload)
    atomic(marker, dict(manifest_sha256=binding, training_sha256=digest(ledger), winner=asdict(winner),
                        selection_score=list(checked[winner]), proposals=histories,
                        worker_sha256=digest(Path(__file__))))
    print("selected", case, asdict(winner), checked[winner], flush=True)


TRACE = np.dtype([("sweeps", "i1"), ("checks", "<i4"), ("variables", "<i4"),
                  ("valid", "?"), ("logical", "<u2"), ("cost", "<f8")])


def affine_forms(model):
    h, logical = model.binary_image()
    free = _free_coordinates(vstack((h, logical), format="csr"))
    owners = np.repeat(np.arange(len(model.columns)), [group.rank for group in model.columns])
    if len(np.unique(owners[free])) < 2 * WEIGHT:
        raise ValueError("too few independent categorical groups for BB144 affine forms")
    rng = np.random.default_rng(SEEDS["affine"])
    result = {}
    for _ in range(4096):
        picks = {}
        for bit in rng.permutation(free):
            picks.setdefault(int(owners[bit]), int(bit))
            if len(picks) == 2 * WEIGHT:
                break
        coords = list(picks.values())
        forms = tuple(sorted(tuple(sorted(coords[i:i + WEIGHT])) for i in (0, WEIGHT)))
        result.setdefault(forms, None)
        if len(result) == WIDTHS[-1] // 4:
            return [[list(row) for row in pair] for pair in result]
    raise ValueError("unable to form the required bank of distinct BB144 affine graphs")


def packed(bits):
    return int.from_bytes(np.packbits(bits, bitorder="little").tobytes(), "little")


def audit_tuning(root, case, circuit, model):
    dest = phase(root, case)
    chosen = read(dest / "selection.json")
    screen = sample(circuit, "training", case, 0, 512)
    ordinary = sample(circuit, "training", case, 1, 64)
    selection = sample(circuit, "selection", case, 0, 512)
    with np.load(dest / "training.npz", allow_pickle=False) as ledger:
        hard = np.argsort(-ledger["screen_iterations"], kind="stable")[:64]
        if not np.array_equal(hard, ledger["hard_indices"]):
            raise ValueError("BB144 tuning used a different screening subset")
        training = tuple(np.concatenate((r, s[hard])) for r, s in zip(ordinary, screen, strict=True))
        for name, expected in (("training", training), ("selection", selection)):
            for field, value in zip(("detectors", "truth"), expected, strict=True):
                if not np.array_equal(ledger[f"{name}_{field}"], value):
                    raise ValueError("BB144 tuning cohort differs from its registered seed")
        finalists = []
        for i, row in enumerate(chosen["proposals"]):
            detectors, truth = training if row["cohort"] == "training" else selection
            repaired, predicted = projections(model, ledger[f"candidate_{i}"])
            logical = np.any(predicted != truth, axis=1)
            detector = np.any(repaired != detectors, axis=1)
            expected = np.stack((logical, detector, logical | detector), axis=1)
            if (not np.array_equal(expected, ledger[f"errors_{i}"])
                    or list(ranking(expected, ledger[f"work_{i}"])) != row["score"]):
                raise ValueError("BB144 tuning score does not match original parity")
            if row["cohort"] == "selection":
                finalists.append(row)
    winner = min(finalists, key=lambda row: row["score"])
    if (winner["controls"], winner["score"]) != (chosen["winner"], chosen["selection_score"]):
        raise ValueError("the retained BB144 selection follows a different ranking")
    return {"training_shots": len(training[0]), "selection_shots": len(selection[0]),
            "proposals": len(chosen["proposals"]), "winner": winner["controls"]}


class Decoder:
    def __init__(self, root, case, *, qualified=True):
        self.circuit, self.model, self.binding = case_inputs(root, case)
        dest = phase(root, case)
        selection = dest / "selection.json"
        tuned = read(selection)
        if tuned["manifest_sha256"] != self.binding or tuned["training_sha256"] != digest(dest / "training.npz"):
            raise ValueError("BB144 tuning selection does not bind its original evidence")
        frozen_training = Path(__file__).with_name("bb144_training.py")
        if frozen_training.is_file() and tuned["worker_sha256"] != digest(frozen_training):
            raise ValueError("BB144 tuning used a different worker")
        self.controls = NonbinaryBpControls(**tuned["winner"])
        self.base = CompiledNonbinaryBP(self.model)
        self.tuned = CompiledNonbinaryBP(self.model, controls=self.controls)
        self.mask = (1 << self.model.detector_count) - 1
        self.forms = read(dest / "affine.json")
        self.weights = np.full((len(self.model.columns), 16), np.inf)
        self.signatures = []
        for i, group in enumerate(self.model.columns):
            with np.errstate(divide="ignore"):
                self.weights[i, :len(group.probabilities)] = -np.log(group.probabilities) + np.log(group.probabilities[0])
            states = [0]
            for basis in group.basis:
                mask = sum(1 << bit for bit in basis)
                states += [state ^ mask for state in states]
            self.signatures.append(states)
        if np.any(self.weights[:, 1:] <= 0):
            raise ValueError("the zero state must have strictly greatest prior probability")
        library = root / "bin/bb144-certificate.so"
        self.provenance = dict(selection_sha256=digest(selection), bank_sha256=digest(dest / "affine.json"),
                               worker_sha256=digest(Path(__file__)),
                               support_sha256=digest(Path(__file__).with_name("bb144_support.py")),
                               library_sha256=digest(library) if library.exists() else None)
        self.certificate = None
        if library.exists():
            from bb144_native import LogicalCertificate
            self.certificate = LogicalCertificate(self.model, library, self.weights, self.signatures)
            self.provenance["native_driver_sha256"] = digest(Path(__file__).with_name("bb144_native.py"))
        if qualified:
            path = dest / "qualification.json"
            record = read(path)
            if record["status"] != "passed" or record["manifest_sha256"] != self.binding or record["inputs"] != self.provenance:
                raise ValueError("BB144 production requires qualification of its specific inputs")
            self.provenance["qualification_sha256"] = digest(path)

    @cached_property
    def graphs(self):
        return {}

    def graph(self, index):
        if index not in self.graphs:
            graph = _lift_rows(self.model, self.base.h, self.base.observables, (),
                               tuple(map(tuple, self.forms[index])))
            self.graphs[index] = graph, CompiledNonbinaryBP(graph.model, controls=self.controls)
        return self.graphs[index]

    def choice(self, candidate, syndrome):
        nonzero = np.flatnonzero(candidate)
        signature = 0
        for i in nonzero:
            signature ^= self.signatures[i][candidate[i]]
        cost = float(np.sum(self.weights[nonzero, candidate[nonzero]]))
        return (signature & self.mask) == syndrome, signature >> self.model.detector_count, cost

    def decode(self, detectors, *, use_certificate=True):
        syndrome = packed(detectors)
        trace = np.zeros(WIDTHS[-1] + 2, TRACE)
        trace["sweeps"] = -1
        choices = np.empty((len(ARMS), len(self.model.columns)), np.uint8)
        winners = np.empty(len(ARMS), np.int16)

        def record(index, result):
            valid, logical, cost = self.choice(result.candidate, syndrome)
            trace[index] = (result.iterations, result.check_messages, result.variable_messages, valid, logical, cost)
            return valid, logical, cost

        for i, decoder in enumerate((self.base, self.tuned)):
            result = decoder.decode(detectors, max_iterations=CAP)
            record(i, result)
            choices[i], winners[i] = result.candidate, i
        best = None
        positions = {k:i+2 for i,k in enumerate(WIDTHS)}
        proof = 0
        for path in range(1, WIDTHS[-1] + 1):
            graph, kernel = self.graph((path - 1) // 4)
            result = kernel.decode(graph.target(detectors, (path - 1) % 4), max_iterations=CAP)
            valid, logical, cost = record(path + 1, result)
            if best is None or (valid and (not trace[best]["valid"] or cost < trace[best]["cost"])):
                best, candidate = path + 1, result.candidate
                if (use_certificate and valid and self.certificate is not None
                        and self.certificate.same_logical(syndrome, logical, cost)):
                    proof = path
                    for width, column in positions.items():
                        if width >= path:
                            choices[column], winners[column] = candidate, best
                    break
            if path in positions:
                column = positions[path]
                choices[column], winners[column] = candidate, best
        return choices, winners, trace, proof


def qualify(root, case):
    from bb144_support import qualify as qualify_physical
    circuit, model, binding = case_inputs(root, case)
    dest = phase(root, case)
    bank = dest / "affine.json"
    forms = affine_forms(model)
    if bank.exists() and read(bank) != forms:
        raise ValueError("BB144 affine bank changed")
    if not bank.exists():
        atomic(bank, forms)
    physical = qualify_physical(circuit, model)
    evaluator = Decoder(root, case, qualified=False)
    tuning = audit_tuning(root, case, circuit, model)
    checks = []
    syndromes, truth = sample(circuit, "qualification", case, 0, 4)
    for detectors, observables in zip(syndromes, truth, strict=True):
        start = perf_counter_ns()
        state, chosen, trace, _ = evaluator.decode(detectors, use_certificate=False)
        full_seconds = (perf_counter_ns() - start) / 1e9
        repaired, predicted = projections(model, state)
        if (not np.array_equal(np.all(repaired == detectors, axis=1), trace[chosen]["valid"])
                or not np.array_equal([packed(x) for x in predicted], trace[chosen]["logical"])):
            raise ValueError("BB144 full-path outcomes differ under independent projection")
        start = perf_counter_ns()
        _, accelerated, other, proof = evaluator.decode(detectors)
        faster_seconds = (perf_counter_ns() - start) / 1e9
        if not np.array_equal(trace[chosen][["valid", "logical"]], other[accelerated][["valid", "logical"]]):
            raise ValueError("the BB144 proof differs from direct full path scores")
        checks.append(dict(proof=proof, full_seconds=full_seconds, proof_seconds=faster_seconds,
                           logical_errors=np.any(predicted != observables, axis=1).astype(int).tolist()))
    atomic(dest / "qualification.json", dict(status="passed", manifest_sha256=binding,
                                             inputs=evaluator.provenance, physical=physical, tuning=tuning, checks=checks))
    print("qualified", case, checks, flush=True)


def event_path(root, case, block):
    return root / "events" / f"{case:02d}" / f"{block//4096:05d}" / f"{block:08d}.npz"


def outcomes(model, candidates, detectors, truth):
    checks, observables = projections(model, candidates)
    detector = np.any(checks != detectors[:, None, :], axis=-1)
    logical = np.any(observables != truth[:, None, :], axis=-1)
    return np.stack((logical, detector, logical | detector), axis=-1)


def work(root, case, block, decoder=None):
    if decoder is None:
        decoder = Decoder(root, case)
    path = event_path(root, case, block)
    marker = path.with_suffix(".json")
    if marker.exists():
        checked = read(marker)
        if (checked["event_sha256"] != digest(path) or checked["manifest_sha256"] != decoder.binding
                or checked["inputs"] != decoder.provenance):
            raise ValueError("an existing BB144 block changed")
        return
    detectors, truth = sample(decoder.circuit, "confirmation", case, block, SHOTS)
    states, winners, trace, proof = map(np.asarray, zip(*(decoder.decode(s) for s in detectors), strict=True))
    error = outcomes(decoder.model, states, detectors, truth)
    if not np.array_equal(trace[np.arange(SHOTS)[:, None], winners]["valid"], ~error[:, :, 1]):
        raise ValueError("the original detector validity differs from the selection trace")
    meters = np.stack([np.maximum(trace[field], 0) for field in ("sweeps", "checks", "variables")], axis=-1)
    work = np.stack((meters[:, 0], meters[:, 1],
                     *(meters[:, 2:k+2].sum(axis=1) for k in WIDTHS)), axis=1)
    path.parent.mkdir(parents=True, exist_ok=True)
    seal(path, detectors=detectors, truth=truth, states=states, winners=winners, trace=trace,
         proof=proof, outcomes=error, work=work)
    atomic(marker, dict(case=case, block=block, shots=SHOTS, counts=error.sum(axis=0).tolist(),
                        event_sha256=digest(path), manifest_sha256=decoder.binding, inputs=decoder.provenance))


def audit(root, case, block, *, replay=False, decoder=None):
    if decoder is None:
        decoder = Decoder(root, case)
    path = event_path(root, case, block)
    marker = read(path.with_suffix(".json"))
    identity = (marker["case"], marker["block"], marker["manifest_sha256"], marker["event_sha256"], marker["inputs"])
    if identity != (case, block, decoder.binding, digest(path), decoder.provenance):
        raise ValueError("BB144 event audit provenance failed")
    detectors, truth = sample(decoder.circuit, "confirmation", case, block, SHOTS)
    with np.load(path, allow_pickle=False) as event:
        if not np.array_equal(detectors, event["detectors"]) or not np.array_equal(truth, event["truth"]):
            raise ValueError("BB144 holdout sample differs from its frozen seed")
        error = outcomes(decoder.model, event["states"], detectors, truth)
        if not np.array_equal(error, event["outcomes"]) or error.sum(axis=0).tolist() != marker["counts"]:
            raise ValueError("BB144 holdout outcome differs under independent projection")
        for shot, syndrome in enumerate(detectors):
            trace, winners, proof = event["trace"][shot], event["winners"][shot], int(event["proof"][shot])
            if np.any(trace["sweeps"][:(proof + 2 if proof else len(trace))] < 0):
                raise ValueError("an evaluated BB144 path is missing")
            if proof and np.any(trace["sweeps"][proof+2:] != -1):
                raise ValueError("an unvisited BB144 path is recorded as evaluated")
            for w, limit in enumerate(WIDTHS, 2):
                window = np.arange(2, min(limit, proof or limit) + 2)
                valid = window[trace[window]["valid"]]
                best = valid[np.argmin(trace[valid]["cost"])] if len(valid) else window[0]
                if winners[w] != best:
                    raise ValueError("wrong nested BB144 path was selected")
            for candidate, winner in zip(event["states"][shot], winners, strict=True):
                score = decoder.choice(candidate, packed(syndrome))
                if score != tuple(trace[winner][["valid", "logical", "cost"]]):
                    raise ValueError("BB144 terminal witness differs from the recorded candidate")
            if proof:
                chosen = trace[winners[-1]]
                if (decoder.certificate is None or not chosen["valid"] or
                        not decoder.certificate.same_logical(packed(syndrome), int(chosen["logical"]), float(chosen["cost"]))):
                    raise ValueError("BB144 path shortcut cannot be independently re-established")
            if (replay and shot == 0) or error[shot, -1, 0]:
                _, reference, canonical, _ = decoder.decode(syndrome, use_certificate=False)
                if not np.array_equal(trace[winners][["valid", "logical"]], canonical[reference][["valid", "logical"]]):
                    raise ValueError("BB144 full canonical replay changes a paired outcome")
    return error


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("init").add_argument("repo", type=Path)
    for mode in ("train", "qualify", "work", "audit"):
        command = commands.add_parser(mode)
        command.add_argument("case", type=int, choices=range(len(RATES)))
        if mode in ("work", "audit"):
            command.add_argument("block", type=int)
    args = parser.parse_args()
    if args.mode == "init":
        init(args.root, args.repo)
    elif args.mode in ("work", "audit"):
        globals()[args.mode](args.root, args.case, args.block)
    else:
        globals()[args.mode](args.root, args.case)
