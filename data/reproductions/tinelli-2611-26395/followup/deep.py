"""Paired 400-sweep DEM study with an observable-only stopping rule."""

import argparse
from contextlib import contextmanager
import csv
import errno
import fcntl
import json
from pathlib import Path
import time

import numpy as np

from campaign import (
    Decoder, NonbinaryBpControls, CompiledNonbinaryBP, MixedDemAsced, affine_bank,
    atomic, block_seed, cases, digest, matrix_states, seal, setup,
)

SEED = 26113071
SHOTS = 128
TARGET = 10
BUDGET = 400
ARMS = ("untuned_bp", "tuned_bp", "asced_2x200", "asced_4x100")
PATHS = (1, 1, 2, 4)
NAMES = tuple(name + suffix for name in ARMS for suffix in ("", "_osd"))


def sample(circuit, case, block, count):
    seed = block_seed(block_seed(SEED, case), block)
    return circuit.compile_detector_sampler(seed=seed).sample(count, separate_observables=True)


@contextmanager
def lock(path):
    with path.open("a") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            try:
                yield True
            finally:
                fcntl.flock(stream, fcntl.LOCK_UN)


def load(path):
    # Network filesystems can briefly return ESTALE during an atomic replacement.
    for _ in range(20):
        try:
            return json.loads(path.read_text())
        except OSError as error:
            if error.errno not in (errno.ESTALE, errno.ENOENT):
                raise
            time.sleep(0.025)
    return json.loads(path.read_text())


def open_point(root, case, smoke=False):
    point, circuit, dem, binding = setup(root, case)
    selection = root / "selection.csv"
    with selection.open(newline="") as stream:
        row, = (r for r in csv.DictReader(stream) if int(r["case"]) == case)
    if row["code"] != binding["code"] or float(row["p"]) != binding["p"] or row["circuit_sha256"] != binding["circuit_sha256"]:
        raise ValueError("frozen tuned settings do not match the source circuit")
    controls = {key: float(row[key]) for key in ("damping", "alpha", "beta")} | {"rule": row["rule"]}
    graphs = affine_bank(dem)[1:]
    manifest = binding | dict(seed=SEED, shots_per_block=16 if smoke else SHOTS,
                              target=1 if smoke else TARGET, arms=list(NAMES), aggregate_budget=BUDGET,
                              path_caps=[BUDGET // p for p in PATHS], controls=controls,
                              selection_csv_sha256=digest(selection),
                              osd="CS7 on original DEM, terminal assignment zero if no admitted path",
                              graphs=[{"redundant_rows": [list(r) for r in g.rows],
                                       "forms": [list(r) for r in g.forms]} for g in graphs])
    blocks = point / "blocks"
    blocks.mkdir(exist_ok=True)
    return point, circuit, dem, controls, graphs, manifest


def make_decoders(dem, controls, graphs):
    tuned = NonbinaryBpControls(**controls)
    return (
        CompiledNonbinaryBP(dem), CompiledNonbinaryBP(dem, controls=tuned),
        *(MixedDemAsced(graph, tuned, budget=BUDGET) for graph in graphs),
    )


def run_block(dem, decoder_bank, osd, syndromes, truth):
    n, width = len(syndromes), len(dem.columns)
    candidates = np.full((4, n, 4, width), 255, np.uint8)
    selected = np.full((4, n), -1, np.int8)
    path_work = np.zeros((4, n, 4, 4), np.int64)
    osd_candidates = np.zeros((4, n, (sum(c.rank for c in dem.columns) + 7) // 8), np.uint8)
    meters = np.zeros((4, n, 4), np.int64)
    for arm, decoder in enumerate(decoder_bank):
        for shot, syndrome in enumerate(syndromes):
            start = time.perf_counter_ns()
            if isinstance(decoder, MixedDemAsced):
                _, results, winner = decoder.decode(syndrome, posterior_on_failure=True)
            else:
                result = decoder.decode(syndrome, max_iterations=BUDGET, posterior_on_failure=True)
                results = (result,)
                winner = 0 if result.converged else -1
            meters[arm, shot, 0] = time.perf_counter_ns() - start
            selected[arm, shot] = winner
            for path, result in enumerate(results):
                candidates[arm, shot, path] = result.candidate
                path_work[arm, shot, path] = (result.iterations, result.check_messages,
                                             result.variable_messages, result.converged)
            if winner < 0:
                start = time.perf_counter_ns()
                fallback = osd.decode(syndrome.astype(np.uint8), results[0].posterior_bit_llr)
                meters[arm, shot, 1:] = (time.perf_counter_ns() - start,
                                          fallback.work["candidate_evaluations"],
                                          fallback.work.get("group_candidate_evaluations", 0))
                osd_candidates[arm, shot] = np.packbits(fallback.candidate, bitorder="little")
    evidence = dict(syndromes=syndromes, truth=truth, candidates=candidates, selected=selected,
                    path_work=path_work, osd_candidates=osd_candidates, meters=meters)
    evidence["logical_wrong"], _, _ = score(dem, evidence)
    return evidence


def score(dem, evidence, maps=None):
    """Score the emitted candidate even when the controller did not converge."""
    h, logical = dem.binary_image() if maps is None else maps
    n = len(evidence["truth"])
    wrong = np.empty((n, len(NAMES)), bool)
    invalid = np.empty_like(wrong)
    controller_miss = evidence["selected"].T < 0
    for arm in range(len(ARMS)):
        selected = evidence["selected"][arm].clip(0)
        bits = matrix_states(dem, evidence["candidates"][arm, np.arange(n), selected])
        fallback = controller_miss[:, arm]
        replacement = bits.copy()
        replacement[fallback] = np.unpackbits(evidence["osd_candidates"][arm, fallback],
                                               count=h.shape[1], axis=1, bitorder="little")
        for column, correction in enumerate((bits, replacement), start=2 * arm):
            wrong[:, column] = np.any(((logical @ correction.T).T & 1) != evidence["truth"], axis=1)
            invalid[:, column] = np.any(((h @ correction.T).T & 1) != evidence["syndromes"], axis=1)
        if invalid[:, 2 * arm + 1].any() or np.any(invalid[:, 2 * arm] & ~fallback):
            raise ValueError("reported convergence does not match original detector parity")
    return wrong, invalid, controller_miss


def block_path(point, index):
    return point / "blocks" / f"{index:08d}.npz"


def advance(point, manifest, manifest_sha):
    """Commit contiguous receipts until every arm reaches the logical-error target."""
    progress = point / "progress.json"
    done = point / "complete.json"
    with lock(point / "progress.lock") as acquired:
        if not acquired or done.exists():
            return
        previous = load(progress) if progress.exists() else {"next": 0, "logical_wrong": [0] * len(NAMES)}
        index = previous["next"]
        counts = np.asarray(previous["logical_wrong"], dtype=np.int64)
        while (marker := block_path(point, index).with_suffix(".json")).exists():
            receipt = load(marker)
            if receipt["block"] != index or receipt["manifest_sha256"] != manifest_sha:
                raise ValueError("block receipt has a different identity")
            added = np.asarray(receipt["logical_wrong"], dtype=np.int64)
            if np.all(counts + added >= manifest["target"]):
                path = block_path(point, index)
                if digest(path) != receipt["ledger_sha256"]:
                    raise ValueError("terminal block hash differs")
                with np.load(path, allow_pickle=False) as event:
                    prefix = counts + event["logical_wrong"].cumsum(axis=0)
                stop = int(np.flatnonzero(np.all(prefix >= manifest["target"], axis=1))[0]) + 1
                atomic(done, {"blocks": index + 1, "final_block_shots": stop,
                              "logical_wrong": prefix[stop - 1].tolist(), "manifest_sha256": manifest_sha})
                print(f"complete {point.name} at {index * manifest['shots_per_block'] + stop} shots", flush=True)
                return
            counts += added
            index += 1
        if index != previous["next"]:
            atomic(progress, {"next": index, "logical_wrong": counts.tolist()})
            if index & (index - 1) == 0 or index % 256 == 0:
                print(f"{point.name} after {index * manifest['shots_per_block']} shots "
                      f"{counts.tolist()}", flush=True)


def worker(root, case, slot, lanes, smoke_blocks=None):
    point, circuit, dem, controls, graphs, manifest = open_point(root, case, smoke_blocks is not None)
    identity = point / "manifest.json"
    if not identity.exists():
        atomic(identity, manifest)
    if load(identity) != manifest:
        raise ValueError("point manifest differs")
    manifest_sha = digest(identity)
    if (point / "complete.json").exists():
        return
    decoders = make_decoders(dem, controls, graphs)
    fallback = Decoder(dem)
    warm, _ = sample(circuit, case, -1, 128)
    probe = next((row for row in warm if row.any()), None)
    if probe is None:
        probe = fallback.bp.h[:, fallback.bp.h.indices[0]].toarray().ravel()
    fallback.warm(probe[None])
    for decoder in decoders:
        kernel = decoder.bp if isinstance(decoder, MixedDemAsced) else decoder
        s = decoder.graph.target(probe, 0) if isinstance(decoder, MixedDemAsced) else probe
        kernel.decode(s, max_iterations=1, posterior_on_failure=True)
    cpu = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
               if line.startswith("model name"))
    progress = point / "progress.json"
    window = max(lanes * 2, 4)
    while not (point / "complete.json").exists():
        first = load(progress)["next"] if progress.exists() else 0
        if smoke_blocks is not None and first >= smoke_blocks:
            return
        for offset in range(window):
            index = first + (slot + offset) % window
            if smoke_blocks is not None and index >= smoke_blocks:
                continue
            path = block_path(point, index)
            marker = path.with_suffix(".json")
            if marker.exists():
                continue
            with lock(path.with_suffix(".lock")) as acquired:
                if not acquired or marker.exists() or (point / "complete.json").exists():
                    continue
                syndromes, truth = sample(circuit, case, index, manifest["shots_per_block"])
                data = run_block(dem, decoders, fallback.osd, syndromes, truth)
                seal(path, data)
                atomic(marker, dict(block=index, ledger_sha256=digest(path), manifest_sha256=manifest_sha,
                                    cpu=cpu, logical_wrong=data["logical_wrong"].sum(axis=0).tolist()))
            break
        else:
            time.sleep(1)
        advance(point, manifest, manifest_sha)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("case", type=int, choices=range(len(cases())))
    parser.add_argument("slot", type=int)
    parser.add_argument("lanes", type=int)
    parser.add_argument("--smoke-blocks", type=int)
    args = parser.parse_args()
    worker(args.root, args.case, args.slot, args.lanes, args.smoke_blocks)
