"""Paired 32-sweep width measurements stopped at a common 50-error prefix."""

import argparse
import csv
import shutil
import subprocess
import time
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.stats import binom

from bb144_mixed import Decoder as GraphDecoder, packed, seal
from bb144_native import LogicalCertificate
from bb144_support import physical_inventory, qualify as qualify_physical
from bb72_continuation import claim, load_if_present
from bb72_continuation_certificate import ExtendedLogicalCertificate
from bb72_continuation_native import NativeLogicalCertificate
from bb72_faults import fixed_count
from bb72_precision import CAP, TRACE_DTYPE, WIDTHS, Decoder as BB72Decoder
from bb72_width_work import weighted_sweeps
from bp_registry.canonical.nonbinary import CompiledNonbinaryBP, NonbinaryBpControls
from campaign import setup
from factorial import graph_at, read_json
from run import atomic, block_seed, cases, digest
from width import ANCHORS

HERE = Path(__file__).resolve().parent
TARGET = 50
SHOTS = 512
MAX_BLOCKS = 250_000
SEED = 2612045037
METRICS = ("logical", "detector", "block")


def phase(root, case):
    return root / "width50" / f"{case:02}"


def event_path(directory, block):
    return directory / "blocks" / f"{block // 2048:04}" / f"{block:08}.npz"


def read_rows(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def prepare(root, factorial_root, bb72_root):
    registry = read_json(factorial_root / "factorial-banks.json")
    prior_csv = bb72_root / "bb72-ten-errors.csv"
    prior_audit = bb72_root / "bb72-ten-receipt.json"
    receipt = read_json(prior_audit)
    if registry["status"] != "passed" or receipt["status"] != "passed" or digest(prior_csv) != receipt["csv_sha256"]:
        raise ValueError("frozen graph bank or prior holdout did not pass its audit")
    ancestor = root / "legacy.json"
    expected = {"root": str(bb72_root.resolve()), "table_sha256": digest(prior_csv),
                "audit_sha256": digest(prior_audit)}
    if ancestor.exists():
        if read_json(ancestor) != expected:
            raise ValueError("the BB72 ancestor changed")
    else:
        atomic(ancestor, expected)
    previous = {(int(row["case"]), int(row["k"])): row for row in read_rows(prior_csv)}
    selection = HERE.parent / "followup/selection.csv"
    controls = {int(row["case"]): row for row in read_rows(selection)}
    for folder in ("circuits", "bin"):
        (root / folder).mkdir(exist_ok=True)
    for source in (factorial_root / "circuits").glob("*.stim"):
        shutil.copyfile(source, root / "circuits" / source.name)
    shutil.copyfile(factorial_root / "inputs.sha256", root / "inputs.sha256")
    shutil.copy2(factorial_root / "bin/nonbinary-dem", root / "bin/nonbinary-dem")
    native = HERE / "bb72_continuation_native.cc"
    for case, (code, p) in enumerate(cases()):
        directory = phase(root, case)
        directory.mkdir(parents=True, exist_ok=True)
        manifest_path = directory / "manifest.json"
        if manifest_path.is_file():
            existing = read_json(manifest_path)
            if (existing["case"] != case or existing["target"] != TARGET or existing["seed"] != SEED
                    or existing["fault_table_sha256"] != digest(directory / "faults.npz")
                    or existing["bank_sha256"] != digest(root / f"bank-{case}.json")
                    or existing["library_sha256"] != digest(root / "bin" / existing["library"])):
                raise ValueError(f"the frozen campaign point changed: {case}")
            continue
        _, circuit, model, identity = setup(root, case)
        choice = controls[case]
        setting = {"rule": choice["rule"], **{k: float(choice[k]) for k in ("alpha", "beta", "damping")}}
        if choice["circuit_sha256"] != identity["circuit_sha256"]:
            raise ValueError("tuning selection uses a different circuit")
        reference = factorial_root / "banks" / f"{ANCHORS[code]:02}.json"
        local = factorial_root / "banks" / f"{case:02}.json"
        for index, bank in ((ANCHORS[code], reference), (case, local)):
            if digest(bank) != registry["sha256"][str(index)]:
                raise ValueError("a factorial graph bank changed after audit")
        bank, local_bank = read_json(reference), read_json(local)
        forms = [graph_at(bank, 4, 2, i) for i in range(64)]
        retained = len(local_bank["graphs"]["4"])
        if (forms[:retained] != [graph_at(local_bank, 4, 2, i) for i in range(retained)]
                or setting != local_bank["controls"]
                or local_bank["identity"]["producer_sha256"] != identity["producer_sha256"]):
            raise ValueError(f"the frozen graph prefix or original decoder changes at case {case}")
        if code == "bb72":
            old = read_json(bb72_root / f"bank-{case}.json")
            if (old["controls"] != setting or old["forms"] != [[list(r) for r in pair] for pair in forms]
                    or old["identity"]["circuit_sha256"] != identity["circuit_sha256"]):
                raise ValueError("BB72 continuation changes the paired width comparison")
        bank_file = root / f"bank-{case}.json"
        atomic(bank_file, dict(identity=identity, cap=CAP, forms=forms, controls=setting,
                               bank_sha256=digest(reference), selection_sha256=digest(selection)))
        signatures, sizes, _, probabilities = physical_inventory(circuit)
        if not np.all(probabilities == p):
            raise ValueError("the conditional binomial sampler requires equal fault probabilities")
        physical = qualify_physical(circuit, model)
        table = directory / "faults.npz"
        seal(table, signatures=signatures, sizes=sizes)
        library = root / "bin" / f"likelihood-{circuit.num_detectors}.so"
        if not library.exists():
            subprocess.run(["g++", "-O3", "-shared", "-fPIC", "-std=c++17",
                            "-DBB72_CERTIFICATE_MAX_COST_FACTOR=12.",
                            f"-DCERTIFICATE_DETECTORS={circuit.num_detectors}",
                            str(native), "-o", str(library)], check=True)
        prior = [previous[case, k] for k in WIDTHS] if code == "bb72" else []
        prior_counts = [[int(row[f"{metric}_errors"]) for metric in METRICS] for row in prior]
        prior_n = int(prior[0]["conditional_shots"]) if prior else 0
        atomic(manifest_path, dict(identity=identity, case=case, code=code, p=p,
                detectors=circuit.num_detectors, observables=circuit.num_observables,
                widths=WIDTHS, target=TARGET, block_shots=SHOTS, maximum_new_shots=MAX_BLOCKS * SHOTS,
                cap=CAP, seed=SEED, sites=len(sizes), prior_n=prior_n,
                prior_counts=prior_counts or np.zeros((len(WIDTHS), len(METRICS)), int).tolist(),
                prior_table_sha256=digest(prior_csv) if prior else None,
                bank_sha256=digest(bank_file), fault_table_sha256=digest(table), physical_check=physical,
                library=library.name, library_sha256=digest(library)))
        print("prepared", case, code, p, len(sizes), prior_n, flush=True)


class Sampler:
    def __init__(self, directory, manifest):
        table = directory / "faults.npz"
        if digest(table) != manifest["fault_table_sha256"]:
            raise ValueError("physical lookup changed")
        with np.load(table, allow_pickle=False) as file:
            self.signatures, self.sizes = file["signatures"], file["sizes"]
        self.p = manifest["p"]
        self.seed = block_seed(manifest["seed"], manifest["case"])
        self.mass = binom.sf(1, len(self.sizes), self.p)
        self.survival = binom.sf(np.arange(1, 65), len(self.sizes), self.p)

    def draw(self, index, *, check=False):
        rng = np.random.default_rng(block_seed(self.seed if not check else self.seed ^ (1 << 61), index))
        rank = np.minimum(self.mass * (1 - rng.random(SHOTS)), np.nextafter(self.mass, 0.))
        counts = np.searchsorted(-self.survival, -rank, side="right") + 1
        tail = counts >= len(self.survival)
        counts[tail] = binom.isf(rank[tail], len(self.sizes), self.p).astype(int)
        if np.any(counts < 2) or np.any(counts > len(self.sizes)):
            raise ValueError("conditional draw outside its physical support")
        raw = np.empty((SHOTS, self.signatures.shape[-1]), np.uint8)
        for faults in np.unique(counts):
            selected = counts == faults
            raw[selected] = fixed_count(self.signatures, self.sizes, int(faults), int(selected.sum()), rng)
        return raw, counts


class Decoder(GraphDecoder):
    def __init__(self, root, manifest, *, use_certificate=True):
        case = manifest["case"]
        bank_file = root / f"bank-{case}.json"
        library = root / "bin" / manifest["library"]
        if digest(bank_file) != manifest["bank_sha256"] or digest(library) != manifest["library_sha256"]:
            raise ValueError("frozen decoder or likelihood search changed")
        _, _, self.model, identity = setup(root, case)
        if identity != manifest["identity"]:
            raise ValueError("frozen physical problem changed")
        self.h, self.logical = self.model.binary_image()
        self.nd = self.model.detector_count
        self.no = self.model.observable_count
        self.mask = (1 << self.nd) - 1
        self.bb72 = None
        if manifest["code"] == "bb72":
            self.bb72 = BB72Decoder(root, case)
            if use_certificate:
                reference = ExtendedLogicalCertificate(self.bb72.certificate)
                self.bb72.certificate = NativeLogicalCertificate(reference, library)
            return
        bank = read_json(bank_file)
        self.controls = NonbinaryBpControls(**bank["controls"])
        self.base = CompiledNonbinaryBP(self.model, controls=self.controls)
        self.forms = bank["forms"]
        self.signatures = []
        self.weights = np.full((len(self.model.columns), 16), np.inf)
        for index, group in enumerate(self.model.columns):
            with np.errstate(divide="ignore"):
                self.weights[index, :len(group.probabilities)] = -np.log(group.probabilities) + np.log(group.probabilities[0])
            signatures = [0]
            for basis in group.basis:
                mask = sum(1 << bit for bit in basis)
                signatures += [word ^ mask for word in signatures]
            self.signatures.append(signatures)
        if np.any(self.weights[:, 1:] <= 0):
            raise ValueError("likelihood cutoff requires a strictly optimal zero prior")
        self.certificate = LogicalCertificate(self.model, library, self.weights, self.signatures) if use_certificate else None

    @lru_cache(maxsize=2048)
    def decode_key(self, key):
        detectors = np.unpackbits(np.frombuffer(key, np.uint8), count=self.nd, bitorder="little")
        trace, winner, states, proof = self.decode_widths(detectors)
        return trace[winner]["logical"], trace[winner]["valid"], states, trace["sweeps"], winner, proof

    def decode_widths(self, detectors, *, use_certificate=True):
        if self.bb72 is not None:
            return self.bb72.decode(np.packbits(detectors, bitorder="little"), use_certificate=use_certificate)
        syndrome = packed(detectors)
        trace = np.zeros(WIDTHS[-1] + 1, TRACE_DTYPE)
        trace["sweeps"] = -1
        states = np.empty((len(WIDTHS), len(self.model.columns)), np.uint8)
        winner = np.empty(len(WIDTHS), np.int16)

        def record(index, result):
            valid, logical, cost = self.choice(result.candidate, syndrome)
            trace[index] = result.iterations, valid, logical, cost
            return valid, logical, cost

        baseline = self.base.decode(detectors, max_iterations=CAP)
        record(0, baseline)
        states[0], winner[0] = baseline.candidate, 0
        if not syndrome:
            trace[1] = trace[0]
            states[1:], winner[1:] = baseline.candidate, 1
            return trace, winner, states, 1
        positions = {k: i for i, k in enumerate(WIDTHS) if k != 1}
        best = None
        for path in range(1, WIDTHS[-1] + 1):
            graph, kernel = self.graph((path - 1) // 4)
            result = kernel.decode(graph.target(detectors, (path - 1) % 4), max_iterations=CAP)
            valid, logical, cost = record(path, result)
            if best is None or (valid and (not trace[best]["valid"] or cost < trace[best]["nll"])):
                best, candidate = path, result.candidate
                if (valid and use_certificate and self.certificate is not None
                        and self.certificate.same_logical(syndrome, logical, cost)):
                    for width, index in positions.items():
                        if width >= path:
                            states[index], winner[index] = candidate, best
                    return trace, winner, states, path
            if path in positions:
                states[positions[path]], winner[positions[path]] = candidate, best
        return trace, winner, states, 0


def observation_word(bits):
    packed_bits = np.packbits(bits, axis=-1, bitorder="little").astype(np.uint16)
    return packed_bits[..., 0] if packed_bits.shape[-1] == 1 else packed_bits[..., 0] | packed_bits[..., 1] << 8


def decode_batch(raw, decoder):
    samples = np.unpackbits(raw, count=decoder.nd + decoder.no, axis=1, bitorder="little")
    detectors = np.packbits(samples[:, :decoder.nd], axis=1, bitorder="little")
    unique, inverse = np.unique(detectors, axis=0, return_inverse=True)
    inverse = inverse.reshape(-1)
    observations, valid, states, sweeps, winners, proof = map(
        np.asarray, zip(*(decoder.decode_key(key.tobytes()) for key in unique), strict=True))
    truth = observation_word(samples[:, decoder.nd:])
    wrong, missed = observations[inverse] != truth[:, None], ~valid[inverse]
    flags = np.stack((wrong, missed, wrong | missed), axis=-1)
    u, w, group = np.nonzero(states)
    counts = np.bincount(u * len(WIDTHS) + w, minlength=len(unique) * len(WIDTHS))
    return dict(inverse=inverse, observations=observations, valid=valid, sweeps=sweeps,
                winners=winners, proof=proof, outcomes=flags,
                offsets=np.r_[0, counts.cumsum()], groups=group.astype(np.uint16), values=states[u, w, group])


def advance(directory, manifest, binding):
    lock = claim(directory / "progress.lock")
    if lock is None:
        return
    with lock:
        stop = directory / "complete.json"
        if stop.exists():
            return
        path = directory / "progress.json"
        saved = load_if_present(path, {"blocks": 0, "counts": manifest["prior_counts"], "sweeps": [0] * len(WIDTHS)})
        counts = np.asarray(saved["counts"], np.int64)
        work = np.asarray(saved["sweeps"], np.int64)
        block = saved["blocks"]
        while block < MAX_BLOCKS:
            ledger = event_path(directory, block)
            marker = load_if_present(ledger.with_suffix(".json"), None)
            if marker is None:
                break
            if marker["manifest_sha256"] != binding or marker["block"] != block:
                raise ValueError("a sealed block belongs to another campaign")
            additions = np.asarray(marker["counts"])
            reached = bool(np.all(counts[:, 0] + additions[:, 0] >= TARGET))
            take = SHOTS
            if reached:
                if marker["sha256"] != digest(ledger):
                    raise ValueError("the last block changed before stopping")
                with np.load(ledger, allow_pickle=False) as event:
                    prefixes = event["outcomes"].cumsum(axis=0) + counts
                    take = int(np.flatnonzero(np.all(prefixes[:, :, 0] >= TARGET, axis=1))[0]) + 1
                    counts = prefixes[take - 1]
                    work += weighted_sweeps(event["sweeps"], event["inverse"][:take])
            else:
                counts += additions
                work += marker["sweeps"]
            summary = dict(manifest_sha256=binding, blocks=block+1, new_shots=block*SHOTS+take,
                           last_shots=take, counts=counts.tolist(), sweeps=work.tolist(),
                           status="reached" if reached else "sampling")
            if reached:
                atomic(stop, summary)
                return
            block += 1
        if block != saved["blocks"]:
            atomic(path, summary)
            if block == MAX_BLOCKS:
                atomic(directory / "capped.json", summary | {"status":"shot_cap"})


def work(root, case, lane):
    """Resume a Slurm lane against the shared sequence of sealed blocks."""
    directory = phase(root, case)
    source = directory / "manifest.json"
    manifest, binding = read_json(source), digest(source)
    gate = read_json(directory / "qualification.json")
    if gate["status"] != "passed" or gate["manifest_sha256"] != binding:
        raise ValueError("production requires the matching qualification")
    if any((directory / name).exists() for name in ("complete.json", "capped.json")):
        return
    sampler, decoder = Sampler(directory, manifest), Decoder(root, manifest)
    while not any((directory / name).exists() for name in ("complete.json", "capped.json")):
        advance(directory, manifest, binding)
        if any((directory / name).exists() for name in ("complete.json", "capped.json")):
            return
        head = load_if_present(directory / "progress.json", {"blocks": 0})["blocks"]
        end = min(MAX_BLOCKS, head + 384)
        # Fill gaps left by expired workers before sampling farther ahead.
        for block in range(head, end):
            ledger = event_path(directory, block)
            done = ledger.with_suffix(".json")
            if done.exists():
                continue
            ledger.parent.mkdir(parents=True, exist_ok=True)
            lock = claim(ledger.with_suffix(".lock"))
            if lock is None:
                continue
            with lock:
                if done.exists():
                    continue
                raw, faults = sampler.draw(block)
                result = decode_batch(raw, decoder)
                seal(ledger, raw=raw, faults=faults, **result)
                atomic(done, dict(block=block, manifest_sha256=binding, sha256=digest(ledger),
                                  counts=result["outcomes"].sum(axis=0).tolist(),
                                  sweeps=weighted_sweeps(result["sweeps"],result["inverse"]).tolist()))
            break
        else:
            time.sleep(.5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    build = commands.add_parser("prepare")
    for name in ("root", "factorial_root", "bb72_root"):
        build.add_argument(name, type=Path)
    launch = commands.add_parser("work")
    launch.add_argument("root", type=Path)
    launch.add_argument("case", type=int)
    launch.add_argument("lane", type=int)
    options = vars(parser.parse_args())
    {"prepare": prepare, "work": work}[options.pop("action")](**options)
