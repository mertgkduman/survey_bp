"""Replay the variable-first interpretation on frozen paper shots."""

import argparse
import csv
import fcntl
import json
from pathlib import Path
from time import perf_counter_ns

import numpy as np
from scipy.stats import binomtest

from bp_registry.circuit.nonbinary_dem import NonbinaryDem
from run import Decoder, digest

ARMS = ("baseline", "last_posterior_before_final_check")


def earlier(decoder, syndrome):
    r = decoder.bp.decode(syndrome, max_iterations=99, posterior_on_failure=True)
    return r.candidate, r.iterations, r.converged, r.posterior_bit_llr


def audited_input(campaign, name):
    lane = campaign / "grid" / name
    manifest = lane / "manifest.json"
    identity = json.loads(manifest.read_text())
    completion = json.loads((lane / "complete.json").read_text())
    if completion["identity"] != identity:
        raise ValueError(f"mismatched input identity {name}")
    model = NonbinaryDem.from_circuit(lane / "circuit.stim", producer=campaign / "bin/nonbinary-dem")
    if (digest(lane / "circuit.stim") != identity["circuit_sha256"]
            or digest(campaign / "bin/nonbinary-dem") != identity["producer_sha256"]):
        raise ValueError(f"changed qualified input {name}")
    return lane, model, identity, completion["receipts"]


def evaluate(campaign, output, name, max_blocks):
    lane, model, identity, receipts = audited_input(campaign, name)
    decoder = Decoder(model)
    if max_blocks:
        receipts = receipts[:max_blocks]
    arrays = []
    delta = []
    published = []
    binary_work = []
    for block, receipt in enumerate(receipts):
        marker = lane / receipt["path"]
        if digest(marker) != receipt["sha256"]:
            raise ValueError(f"changed receipt {marker}")
        block_path = marker.with_suffix(".npz")
        header = json.loads(marker.read_text())
        if digest(block_path) != header["sha256"]:
            raise ValueError(f"changed ledger {block_path}")
        with np.load(block_path, allow_pickle=False) as event:
            detectors = event["detectors"].astype(np.uint8)
            truth = event["truth"].astype(np.uint8)
            bits = event["mixed_osd"]
            original_work = event["mixed_metrics"]
            source_binary = event["binary_metrics"]
        published.append(np.asarray([header["counts"]["binary_osd"]["failures"], len(detectors)]))
        binary_work.append(np.asarray([source_binary[:, 1].sum(), source_binary[:, 4].sum(),
                                       source_binary[:, 0].sum() + source_binary[:, 5].sum()]))
        n = len(detectors)
        candidates = np.empty((2, *bits.shape), dtype=np.uint8)
        work = np.zeros((2, n, 3), dtype=np.int64)
        candidates[0] = bits
        work[0, :, 0] = original_work[:, 1]
        work[0, :, 1] = original_work[:, 4]
        work[0, :, 2] = original_work[:, 0] + original_work[:, 5]
        for k, (syndrome, original) in enumerate(zip(detectors, bits, strict=True)):
            started = perf_counter_ns()
            x, sweeps, converged, post = earlier(decoder, syndrome)
            expanded = decoder.bp.expand(x) if converged else decoder.osd.decode(syndrome, post).candidate
            spent = perf_counter_ns() - started
            candidates[1, k] = np.packbits(expanded, bitorder="little")
            work[1, k] = sweeps, int(not converged), spent
            if block == 0 and k < 8:
                bp = decoder.bp.decode(syndrome, max_iterations=100, posterior_on_failure=True)
                replay = decoder.bp.expand(bp.candidate) if bp.converged else decoder.osd.decode(syndrome, bp.posterior_bit_llr).candidate
                if not np.array_equal(np.packbits(replay, bitorder="little"), original):
                    raise ValueError(f"baseline replay changed {name}:{k}")
        outcomes = np.stack([decoder.score(detectors, truth, row) for row in candidates])
        if np.any(outcomes[:, 1]):
            raise ValueError(f"syndrome-inconsistent OSD candidate {name}:{block}")
        if int(outcomes[0, 0].sum()) != header["counts"]["mixed_osd"]["failures"]:
            raise ValueError(f"baseline outcome recount differs {name}:{block}")
        arrays.append(candidates)
        delta.append((outcomes[:, 0], work))
        if (block + 1) % 64 == 0:
            print(name, block + 1, [int(outcomes[i, 0].sum()) for i in range(len(ARMS))], flush=True)
    with (output / f"{name}.tmp").open("wb") as file:
        np.savez_compressed(file, candidates=np.concatenate(arrays, axis=1),
                            failures=np.concatenate([a[0] for a in delta], axis=1),
                            work=np.concatenate([a[1] for a in delta], axis=1),
                            binary_counts=np.sum(published, axis=0),
                            binary_work=np.sum(binary_work, axis=0))
    ledger = output / f"{name}.npz"
    ledger.with_suffix(".tmp").replace(ledger)
    (output / f"{name}.json").write_text(json.dumps(dict(
        name=name, code=identity["code"], p=identity["p"], arms=ARMS, source_manifest=digest(lane / "manifest.json"),
        source_receipts=receipts, sha256=digest(ledger), script_sha256=digest(Path(__file__)),
    ), indent=2) + "\n")


def collect(root):
    groups = {}
    for name in (root / "lanes.txt").read_text().splitlines():
        path = root / f"{name}.npz"
        manifest = json.loads(path.with_suffix(".json").read_text())
        if tuple(manifest["arms"]) != ARMS or digest(path) != manifest["sha256"]:
            raise ValueError(f"invalid worker artifact {name}")
        key = manifest["code"], manifest["p"]
        totals, binary_total = groups.setdefault(key, (np.zeros((len(ARMS), 9), np.int64),
                                                        np.zeros(5, np.int64)))
        with np.load(path, allow_pickle=False) as data:
            failure, work, candidates = data["failures"], data["work"], data["candidates"]
            binary_errors, n = data["binary_counts"]
            if n != failure.shape[1]:
                raise ValueError(f"binary and mixed denominators differ at {name}")
            binary_total += [binary_errors, n, *data["binary_work"]]
            for i in range(len(ARMS)):
                totals[i] += [
                    int(failure[i].sum()),
                    int(np.any(candidates[i] != candidates[0], axis=1).sum()),
                    int((failure[0] & ~failure[i]).sum()),
                    int((~failure[0] & failure[i]).sum()),
                    *work[i].sum(axis=0),
                    int((failure[i] | (work[i, :, 1] != 0)).sum()),
                    n,
                ]
    rows = []
    for (code, rate), (totals, binary) in sorted(groups.items()):
        binary_errors, binary_shots, binary_iterations, binary_calls, binary_elapsed = map(int, binary)
        for arm, values in zip(ARMS, totals, strict=True):
            failures, changes, rescued, added, iterations, calls, elapsed, plain_failures, shots = map(int, values)
            if shots != binary_shots:
                raise ValueError(f"unpaired grid result {code} {rate} {arm}")
            rows.append(dict(code=code, p=rate, arm=arm, shots=shots, failures=failures,
                             plain_bp_failures=plain_failures, binary_failures=binary_errors, binary_iterations=binary_iterations,
                             binary_osd_calls=binary_calls, binary_decode_ns=binary_elapsed,
                             candidate_differences=changes, rescued=rescued, added=added,
                             pvalue=binomtest(added, rescued+added).pvalue if rescued+added else 1,
                             iterations=iterations, osd_calls=calls, total_decode_ns=elapsed))
    if not rows:
        raise ValueError("no completed replay lanes")
    with (root / "summary.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for row in rows:
        print(row)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("work", "collect"))
    cli.add_argument("--campaign", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--lane")
    cli.add_argument("--max-blocks", type=int, default=0)
    a = cli.parse_args()
    if a.mode == "collect":
        collect(a.output)
    else:
        with (a.output / f".{a.lane}.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            receipt = a.output / f"{a.lane}.json"
            if not receipt.exists():
                evaluate(a.campaign, a.output, a.lane, a.max_blocks)
                return
            retained = json.loads(receipt.read_text())
            source = a.campaign / "grid" / a.lane
            completed = json.loads((source / "complete.json").read_text())
            bound = completed["receipts"][:a.max_blocks] if a.max_blocks else completed["receipts"]
            if (retained["source_receipts"] != bound or retained["source_manifest"] != digest(source / "manifest.json")
                    or tuple(retained["arms"]) != ARMS or digest(receipt.with_suffix(".npz")) != retained["sha256"]):
                raise ValueError(f"invalid retained replay {a.lane}")
            print(f"Verified existing replay {a.lane}", flush=True)


if __name__ == "__main__":
    main()
