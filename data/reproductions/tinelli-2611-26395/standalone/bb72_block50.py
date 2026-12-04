"""Audit the first 50 block failures of each BB72 K=256 measurement."""

import argparse
from pathlib import Path
import subprocess
import time

import numpy as np
from scipy.stats import binom

from bb72_continuation import claim, load_if_present
from run import atomic, cases, digest, interval
from select_arms import write_csv
from width50 import HERE, METRICS, SHOTS, TARGET, WIDTHS, event_path, phase, read_json, weighted_sweeps
from width50_audit import LANES, legacy
from width50_supervise import submit


ARM = WIDTHS.index(256)
BLOCK = METRICS.index("block")
CASES = tuple(i for i, (code, _) in enumerate(cases()) if code == "bb72")
TABLE = "bb72-block50.csv"


def bind_link(link, source):
    if not link.is_symlink():
        link.symlink_to(source.resolve(strict=True))
    if link.resolve(strict=True) != source.resolve(strict=True):
        raise ValueError(f"incorrect BB72 evidence source for {link.name}")


def prepare(root, review, case):
    source = phase(root, case)
    destination = phase(review, case)
    stop_path = destination / "complete.json"
    if stop_path.exists():
        return True
    checkpoint = load_if_present(source / "complete.json", None) or load_if_present(source / "progress.json", None)
    if not checkpoint or checkpoint["counts"][ARM][BLOCK] < TARGET:
        return False
    manifest_file = source / "manifest.json"
    manifest = read_json(manifest_file)
    binding = digest(manifest_file)
    if checkpoint["manifest_sha256"] != binding or manifest["prior_counts"][ARM][BLOCK] >= TARGET:
        raise ValueError("the BB72 stopping prefix requires the frozen incremental sample")
    counts = np.asarray(manifest["prior_counts"], np.int64)
    work = np.zeros(len(WIDTHS), np.int64)
    for block in range(checkpoint["blocks"]):
        path = event_path(source, block)
        marker = read_json(path.with_suffix(".json"))
        if marker["manifest_sha256"] != binding or marker["block"] != block:
            raise ValueError("the BB72 stop crossed into an unrelated sample")
        increments = np.asarray(marker["counts"], np.int64)
        if counts[ARM, BLOCK] + increments[ARM, BLOCK] < TARGET:
            counts += increments
            work += marker["sweeps"]
            continue
        if digest(path) != marker["sha256"]:
            raise ValueError("the last block changed before stopping")
        with np.load(path, allow_pickle=False) as event:
            prefixes = counts + event["outcomes"].cumsum(axis=0)
            stop = int(np.flatnonzero(prefixes[:, ARM, BLOCK] == TARGET)[0])
            counts = prefixes[stop]
            work += weighted_sweeps(event["sweeps"], event["inverse"][:stop + 1])
        destination.mkdir(parents=True, exist_ok=True)
        for name in ("manifest.json", "qualification.json", "faults.npz", "blocks"):
            bind_link(destination / name, source / name)
        bind_link(review / f"bank-{case}.json", root / f"bank-{case}.json")
        atomic(stop_path, dict(manifest_sha256=binding, metric="block", width=256, target=TARGET,
            blocks=block + 1, new_shots=block * SHOTS + stop + 1, last_shots=stop + 1,
            counts=counts.tolist(), sweeps=work.tolist(), status="reached"))
        print(f"BB72 p={manifest['p']:g} reached {TARGET} block failures after {block * SHOTS + stop + 1:,} new shots", flush=True)
        return True
    raise ValueError("the sealed BB72 blocks disagree with the reported progress")


def collect(review, case):
    directory = phase(review, case)
    path = directory / "complete.json"
    stop = read_json(path)
    stop_hash = digest(path)
    manifest = read_json(directory / "manifest.json")
    gate = read_json(directory / "qualification.json")
    auditor_hash = digest(HERE / "width50_audit.py")
    binding = digest(directory / "manifest.json")
    if (stop["manifest_sha256"] != binding or gate["manifest_sha256"] != binding or gate["status"] != "passed"
            or (stop["metric"], stop["width"], stop["target"]) != ("block", 256, TARGET)):
        raise ValueError("the prefix belongs to another BB72 measurement")
    audits, receipt = [], []
    for lane in range(LANES):
        audit = directory / "audits" / f"{lane:02}.json"
        result = read_json(audit)
        expected_blocks = len(range(lane, stop["blocks"], LANES))
        if (result["case"] != case or result["lane"] != lane or result["auditor_sha256"] != auditor_hash
                or result["stop_sha256"] != stop_hash or len(result["chain"]) != expected_blocks):
            raise ValueError("the BB72 prefix lacks the matching independent audit")
        audits.append(result)
        receipt.append(digest(audit))
    n = sum(audit["shots"] for audit in audits)
    counts = np.asarray([a["counts"] for a in audits]).sum(axis=0)
    sweeps = np.asarray([a["sweeps"] for a in audits]).sum(axis=0)
    total = counts + manifest["prior_counts"]
    last_block = stop["blocks"] - 1
    tail = event_path(directory, last_block)
    if digest(tail) != audits[last_block % LANES]["chain"][-1]:
        raise ValueError("the last audited BB72 block changed")
    with np.load(tail, allow_pickle=False) as event:
        failed_at_stop = bool(event["outcomes"][stop["last_shots"] - 1, ARM, BLOCK])
    if (n != stop["new_shots"] or total.tolist() != stop["counts"] or sweeps.tolist() != stop["sweeps"]
            or total[ARM, BLOCK] != TARGET or not failed_at_stop):
        raise ValueError("the independent audit did not recover the fiftieth block failure")

    ancestor, work = legacy(review, case)
    prior_n, original_n = manifest["prior_n"], ancestor["previous_shots"]
    earlier = np.asarray(ancestor["previous_counts"])[ARM]
    cohorts = [(n, counts[ARM]), (original_n, earlier)]
    if prior_n > original_n:
        cohorts.append((prior_n - original_n, np.asarray(manifest["prior_counts"])[ARM] - earlier))
    denominator, p = n + prior_n, manifest["p"]
    mass = binom.sf(1, manifest["sites"], p)
    sweep_count = int(sweeps[ARM]) + int(work[256]["conditional_sweeps"])
    row = dict(case=case, code="bb72", p=p, k=256, conditional_shots=denominator, new_representative_shots=n,
        target=TARGET, status="audited", conditional_sweeps=sweep_count,
        mean_sweeps=float(gate["exact_weighted_sweeps"][ARM] + mass * sweep_count / denominator))
    for j, metric in enumerate(METRICS):
        lo, hi = sum((size * np.asarray(interval(int(values[j]), size, .05 / len(cohorts)))
                      for size, values in cohorts), start=np.zeros(2)) / denominator
        exact = gate["exact_weighted_errors"][ARM][j]
        row.update({f"{metric}_errors": int(total[ARM, j]),
                    f"{metric}_rate": float(exact + mass * total[ARM, j] / denominator),
                    f"{metric}_lo95": float(exact + mass * lo), f"{metric}_hi95": float(exact + mass * hi)})
    return row, dict(stop_sha256=stop_hash, audits=receipt)


def dispatch(root, review, python):
    (review / "logs").mkdir(parents=True, exist_ok=True)
    for name in ("frozen", "circuits", "bin", "inputs.sha256", "legacy.json", "bb72-ten-work.csv", "bb72-ten-work.json"):
        bind_link(review / name, root / name)
    jobs_file = review / "audit-jobs.json"
    jobs = load_if_present(jobs_file, {})
    active = set(subprocess.check_output(["squeue", "-h", "--me", "-o", "%F"], text=True).split())
    rows, receipts = [], {}
    for case in CASES:
        if not prepare(root, review, case):
            if (phase(root, case) / "capped.json").is_file():
                raise RuntimeError(f"BB72 case {case} stopped at its shot cap before reaching 50 block failures")
            continue
        missing = [str(i) for i in range(LANES) if not (phase(review, case) / "audits" / f"{i:02}.json").exists()]
        if not missing:
            row, receipt = collect(review, case)
            rows.append(row)
            receipts[str(case)] = receipt
            continue
        attempts = jobs.setdefault(str(case), [])
        if attempts and attempts[-1] in active:
            continue
        if len(attempts) >= 3:
            raise RuntimeError(f"BB72 case {case} exhausted the audit retries")
        attempts.append(submit(review, python, "audit", case, ",".join(missing) + "%12"))
        atomic(jobs_file, jobs)
        print(f"BB72 case {case} block audit {attempts[-1]}", flush=True)
    if rows:
        table = review / TABLE
        temporary = table.with_suffix(".tmp")
        write_csv(temporary, list(rows[0]), rows)
        temporary.replace(table)
        atomic(table.with_suffix(".json"), dict(status="passed", metric="block", target=TARGET,
            cases=receipts, rows=len(rows), csv_sha256=digest(table)))
    write_progress(root, review, receipts)
    return len(rows) == len(CASES)


def write_progress(root, review, receipts):
    lines = ["# Figure 3 BB72 K=256 block-failure progress", "",
             "| Physical p | Block failures through the reported prefix | New shared shots | Status |",
             "|---:|---:|---:|---|"]
    for case in CASES:
        directory = phase(root, case)
        manifest = read_json(directory / "manifest.json")
        cutoff = phase(review, case) / "complete.json"
        if cutoff.is_file():
            totals = read_json(cutoff)
            lanes = len(list((cutoff.parent / "audits").glob("*.json")))
            status = "audited" if str(case) in receipts else f"target reached, {lanes}/{LANES} audit lanes complete"
        else:
            totals = load_if_present(directory / "progress.json", {"counts": manifest["prior_counts"], "new_shots": 0})
            status = "sampling"
        lines.append(f"| {manifest['p']:g} | {totals['counts'][ARM][BLOCK]} | {totals['new_shots']:,} | {status} |")
    destination = review / "BB72-K256-PROGRESS.md"
    pending = destination.with_suffix(".tmp")
    pending.write_text("\n".join(lines) + "\n")
    pending.replace(destination)


def run(root, python, repository):
    review = root / "bb72-block50"
    review.mkdir(exist_ok=True)
    lock = claim(review / "review.lock")
    if lock is None:
        raise RuntimeError("the BB72 block-failure reviewer is already running")
    with lock:
        while True:
            if dispatch(root, review, python):
                if repository:
                    subprocess.run(["bash", str(HERE / "width50_release.sh"), str(review), str(repository),
                                    str(python), "block"], check=True)
                return
            if repository is None:
                return
            time.sleep(45)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("python", type=Path)
    parser.add_argument("--repository", type=Path)
    run(**vars(parser.parse_args()))
