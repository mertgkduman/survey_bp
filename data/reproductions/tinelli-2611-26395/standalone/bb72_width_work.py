"""Recover executed BP sweeps from the BB72 ledgers already bound to the audits."""

import argparse
import io
import re
import subprocess
import tarfile
from hashlib import sha256
from pathlib import Path

import numpy as np
from scipy.stats import binom

from bb72_continuation import SHOTS, phase
from bb72_precision import CAP, CASES, WIDTHS
from bb72_width_mixture import audit_inventory, demand
from bb72_precision_report import SINGLE_N
from factorial import read_json
from run import atomic, digest
from select_arms import write_csv

EVENT = re.compile(r"continuation/(\d{2})/events/\d{5}/(\d{8})\.npz")


def weighted_sweeps(sweeps, inverse, multiplicity=None):
    if sweeps.ndim != 2 or sweeps.shape[1] != WIDTHS[-1] + 1 or np.any(
            (sweeps < -1) | (sweeps > CAP)) or np.any(sweeps[:, 0] < 0):
        raise ValueError("missing or invalid retained BP sweep trace")
    weights = np.zeros(len(sweeps), np.int64)
    np.add.at(weights, inverse, 1 if multiplicity is None else multiplicity)
    counts = weights @ sweeps.clip(min=0)
    return np.r_[counts[0], counts[1:].cumsum()[np.asarray(WIDTHS[1:]) - 1]]


def earlier_work(root, case):
    inventory = audit_inventory(root, case)
    requested, _ = demand(case)
    totals = {}
    for stratum in (0, 1, *np.flatnonzero(requested)):
        exact = stratum < 2
        remaining = (1 if stratum == 0 else SINGLE_N) if exact else int(requested[stratum])
        work = np.zeros(len(WIDTHS), np.int64)
        for _, marker, audit in inventory[stratum]:
            if remaining == 0:
                break
            path = root / "events" / marker.with_suffix(".npz").name
            if digest(path) != audit["event_sha256"]:
                raise ValueError(f"earlier ledger changed after its independent audit: {path}")
            with np.load(path, allow_pickle=False) as event:
                sweep, inverse = event["trace"]["sweeps"], event["inverse"]
                multiplicity = event["multiplicity"]
                if multiplicity.sum() != audit["shots"]:
                    raise ValueError(f"earlier pulse multiplicities differ from their audit: {path}")
                if exact:
                    if multiplicity.sum() > remaining:
                        raise ValueError("earlier exact stratum exceeds its complete inventory")
                    work += weighted_sweeps(sweep, inverse, multiplicity)
                    remaining -= int(multiplicity.sum())
                else:
                    take = min(remaining, len(inverse))
                    if not np.all(multiplicity == 1):
                        raise ValueError("a representative sample has non-unit weight")
                    work += weighted_sweeps(sweep, inverse[:take])
                    remaining -= take
        if remaining:
            raise ValueError(f"earlier width work incomplete for case {case}, fault count {stratum}")
        totals[stratum] = work
    return totals[0], totals[1], sum((w for f, w in totals.items() if f >= 2),
                                    start=np.zeros(len(WIDTHS), np.int64))


def continuation_work(root, archive, receipt):
    stops = {}
    chain = {}
    counts = {case: np.zeros(len(WIDTHS), np.int64) for case in CASES}
    for case in CASES:
        directory = phase(root, case)
        end = directory / "complete.json"
        if digest(end) != receipt["stopping_receipts"][str(case)]:
            raise ValueError("continuation stopping prefix changed")
        stops[case] = read_json(end)
        for index, expected in enumerate(receipt["audit_receipts"][str(case)]):
            lane = directory / "audits" / f"{index:02d}.json"
            if digest(lane) != expected:
                raise ValueError("continuation audit receipt changed")
            for block, ledger_hash in read_json(lane)["events"]:
                if (case, block) in chain:
                    raise ValueError("duplicate audited continuation block")
                chain[case, block] = ledger_hash
        if sum(c == case for c, _ in chain) != stops[case]["blocks"]:
            raise ValueError("incomplete ledger coverage for continuation")
    with subprocess.Popen(["zstd", "-dc", str(archive)], stdout=subprocess.PIPE) as decoder:
        with tarfile.open(fileobj=decoder.stdout, mode="r|") as package:
            for member in package:
                match = EVENT.fullmatch(member.name)
                if match is None:
                    continue
                case, block = map(int, match.groups())
                expected = chain.pop((case, block), None)
                if expected is None:
                    continue
                payload = package.extractfile(member).read()
                if sha256(payload).hexdigest() != expected:
                    raise ValueError(f"archive event no longer matches the audited ledger: {member.name}")
                stop = stops[case]
                take = stop["last_shots"] if block == stop["blocks"] - 1 else SHOTS
                with np.load(io.BytesIO(payload), allow_pickle=False) as event:
                    if len(event["inverse"]) != SHOTS:
                        raise ValueError("continuation ledger batch size changed")
                    counts[case] += weighted_sweeps(event["sweeps"], event["inverse"][:take])
        if decoder.wait() != 0:
            raise ValueError("cannot decode the complete continuation archive")
    if chain:
        raise ValueError("audited continuation blocks are missing from the archive")
    return stops, counts


def recover(prior, root, archive, output):
    audited_result = root / "bb72-ten-errors.csv"
    audit_path = root / "bb72-ten-receipt.json"
    audit = read_json(audit_path)
    if audit["status"] != "passed" or digest(audited_result) != audit["csv_sha256"]:
        raise ValueError("BB72 rate table changed")
    stops, continued = continuation_work(root, archive, audit)
    rows = []
    for case in CASES:
        manifest = phase(root, case) / "manifest.json"
        if (digest(manifest) != audit["manifests"][str(case)]
                or digest(prior / "bb72-width-iid-receipt.json") != read_json(manifest)["previous_receipt_sha256"]):
            raise ValueError("earlier cohorts do not match their frozen audit")
        config = read_json(manifest)
        zero, one, original = earlier_work(prior, case)
        w0, w1 = binom.pmf((0, 1), config["physical_sites"], config["p"])
        known = w0 * zero + w1 * one / SINGLE_N
        n = stops[case]["shots"]
        sums = original + continued[case]
        for index, width in enumerate(WIDTHS):
            rows.append(dict(case=case, p=config["p"], k=width, conditional_shots=n,
                             conditional_sweeps=int(sums[index]), mean_conditional_sweeps=float(sums[index] / n),
                             exact_weighted_sweeps=float(known[index]),
                             mean_sweeps=float(known[index] + config["remaining_mass"] * sums[index] / n)))
        print("sweep trace audited", case, n, sums.tolist(), flush=True)
    path = output / "bb72-ten-work.csv"
    write_csv(path, list(rows[0]), rows)
    atomic(output / "bb72-ten-work.json", dict(source_table_sha256=audit["csv_sha256"],
        source_audit_sha256=digest(audit_path), status="passed", points=len(rows), work_table_sha256=digest(path)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("prior", "root", "archive", "output"):
        parser.add_argument(name, type=Path)
    recover(**vars(parser.parse_args()))
