"""Fixed baseline parity-update and sweep-boundary checks on audited color shots."""

import argparse
import csv
import json
from pathlib import Path
from time import perf_counter_ns

from numba import njit
import numpy as np
from scipy.stats import binomtest
import stim

from bp_registry.canonical.nonbinary import _matches, _variables
from bp_registry.check_numerics import stable_check_extrinsics
from bp_registry.circuit.nonbinary_dem import NonbinaryDem
from run import Decoder, digest

ARMS = ("baseline", "stable_boxplus", "last_posterior_before_final_check")


@njit(cache=True)
def stable_decode(row_ptr, variables, labels, vptr, vedge, sizes, priors,
                  target, initial, limit, epsilon):
    """Use canonical variable projections with the equivalent log-domain check rule."""
    candidate = np.zeros(len(sizes), np.uint8)
    posterior = np.zeros((len(sizes), 4), np.float64)
    if not np.any(target):
        return candidate, 0, True, posterior
    messages = initial.copy()
    check = np.zeros(len(labels))
    for sweep in range(1, 101):
        stable_check_extrinsics(messages, row_ptr, target, epsilon, check)
        _variables(vptr, vedge, labels, sizes, priors, check, candidate, messages,
                   posterior, limit, sweep < 100, False)
        if _matches(row_ptr, variables, labels, target, candidate):
            return candidate, sweep, True, posterior
    _variables(vptr, vedge, labels, sizes, priors, check, candidate, messages,
               posterior, limit, False, True)
    return candidate, 100, False, posterior


def stable(decoder, syndrome):
    bp = decoder.bp
    limit = np.log1p(1.0 - bp.epsilon) - np.log(bp.epsilon)
    x, sweeps, converged, posterior = stable_decode(
        bp._row_ptr, bp._variables, bp._labels, bp._vptr, bp._vedge,
        bp._sizes, bp._log_mass, syndrome, bp._initial, limit, bp.epsilon,
    )
    return x, sweeps, converged, posterior[bp._active_bits]


def earlier(decoder, syndrome):
    r = decoder.bp.decode(syndrome, max_iterations=99, posterior_on_failure=True)
    return r.candidate, r.iterations, r.converged, r.posterior_bit_llr


def audited_input(campaign, name):
    lane = campaign / "grid" / name
    manifest = lane / "manifest.json"
    identity = json.loads(manifest.read_text())
    completion = json.loads((lane / "complete.json").read_text())
    if completion["identity"] != identity or identity["code"] != "color":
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
        n = len(detectors)
        candidates = np.empty((3, *bits.shape), dtype=np.uint8)
        work = np.zeros((3, n, 3), dtype=np.int64)
        candidates[0] = bits
        work[0, :, 0] = original_work[:, 1]
        work[0, :, 1] = original_work[:, 4]
        work[0, :, 2] = original_work[:, 0] + original_work[:, 5]
        for k, (syndrome, original) in enumerate(zip(detectors, bits, strict=True)):
            for mode, decode in ((1, stable), (2, earlier)):
                started = perf_counter_ns()
                x, sweeps, converged, post = decode(decoder, syndrome)
                if converged:
                    expanded = decoder.bp.expand(x)
                else:
                    expanded = decoder.osd.decode(syndrome, post).candidate
                spent = perf_counter_ns() - started
                candidates[mode, k] = np.packbits(expanded, bitorder="little")
                work[mode, k] = sweeps, int(not converged), spent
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
            print(name, block + 1, [int(outcomes[i, 0].sum()) for i in range(3)], flush=True)
    with (output / f"{name}.tmp").open("wb") as file:
        np.savez_compressed(file, candidates=np.concatenate(arrays, axis=1),
                            failures=np.concatenate([a[0] for a in delta], axis=1),
                            work=np.concatenate([a[1] for a in delta], axis=1))
    ledger = output / f"{name}.npz"
    ledger.with_suffix(".tmp").replace(ledger)
    (output / f"{name}.json").write_text(json.dumps(dict(
        name=name, p=identity["p"], arms=ARMS, source_manifest=digest(lane / "manifest.json"),
        source_receipts=receipts, sha256=digest(ledger), script_sha256=digest(Path(__file__)),
    ), indent=2) + "\n")


def collect(root):
    expected = (root / "lanes.txt").read_text().splitlines()
    reports = {}
    for name in expected:
        path = root / f"{name}.npz"
        manifest = json.loads(path.with_suffix(".json").read_text())
        if tuple(manifest["arms"]) != ARMS or digest(path) != manifest["sha256"]:
            raise ValueError(f"invalid worker artifact {name}")
        with np.load(path, allow_pickle=False) as data:
            reports.setdefault(manifest["p"], []).append(
                (data["failures"], data["work"], data["candidates"]),
            )
    rows = []
    for rate, group in sorted(reports.items()):
        outcomes, work, candidates = (np.concatenate(part, axis=1) for part in zip(*group, strict=True))
        for i, arm in enumerate(ARMS):
            rescued = int((outcomes[0] & ~outcomes[i]).sum())
            added = int((~outcomes[0] & outcomes[i]).sum())
            rows.append(dict(p=rate, arm=arm, shots=outcomes.shape[1], failures=int(outcomes[i].sum()),
                             candidate_differences=int(np.any(candidates[i] != candidates[0], axis=1).sum()),
                             rescued=rescued, added=added, pvalue=binomtest(added, rescued+added).pvalue if added+rescued else 1,
                             iterations=int(work[i, :, 0].sum()), osd_calls=int(work[i, :, 1].sum()),
                             total_decode_ns=int(work[i, :, 2].sum())))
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
        evaluate(a.campaign, a.output, a.lane, a.max_blocks)


if __name__ == "__main__":
    main()
