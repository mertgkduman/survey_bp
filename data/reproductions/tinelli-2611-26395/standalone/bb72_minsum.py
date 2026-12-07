"""Repeat the low-rate BB72 width sweep with selected min-sum settings."""

import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import numpy as np
from scipy.stats import binom

from bb72_block50 import bind_link
from factorial import read_json
from run import atomic, digest, interval
from select_arms import write_csv
from width50 import CAP, METRICS, SHOTS, TARGET, WIDTHS, Sampler, event_path, phase, read_rows, weighted_sweeps
from width50_audit import LANES


CASES = (0, 1)
BINDING = "bb72-minsum-inputs.json"


def audited_table(root):
    table = root / "width50-audited.csv"
    receipt = read_json(table.with_suffix(".json"))
    if receipt["status"] != "passed" or receipt["target"] != TARGET or digest(table) != receipt["csv_sha256"]:
        raise ValueError(f"the width table does not match its audit receipt at {root}")
    return receipt


def audited_prefix(root, case, hashes):
    directory = phase(root, case)
    stop_file = directory / "complete.json"
    stop = read_json(stop_file)
    stop_hash = digest(stop_file)
    if (stop["manifest_sha256"] != digest(directory / "manifest.json") or stop["status"] != "reached"
            or len(hashes) != LANES):
        raise ValueError(f"the width run does not have a matching complete prefix at case {case}")
    chains = []
    for lane, expected in enumerate(hashes):
        file = directory / "audits" / f"{lane:02}.json"
        audit = read_json(file)
        if (digest(file) != expected or (audit["case"], audit["lane"], audit["stop_sha256"]) != (case, lane, stop_hash)
                or len(audit["chain"]) != len(range(lane, stop["blocks"], LANES))):
            raise ValueError(f"the width audit changed at case {case}, lane {lane}")
        chains.append(audit["chain"])
    return stop, chains


def audited_event(directory, index, chains):
    payload = event_path(directory, index).read_bytes()
    expected = chains[index % LANES][index // LANES]
    if sha256(payload).hexdigest() != expected:
        raise ValueError(f"an audited width block changed at {directory.name}, block {index}")
    return np.load(BytesIO(payload), allow_pickle=False)


def retain(path, data):
    if path.is_file():
        if read_json(path) != data:
            raise ValueError(f"a frozen min-sum input changed at {path}")
    else:
        atomic(path, data)


def prepare(root, reference, selection_root):
    reference = reference.resolve(strict=True)
    root = root.resolve()
    if root.is_relative_to(reference):
        raise ValueError("use a separate run directory for the new decoder settings")
    root.mkdir(parents=True, exist_ok=True)
    for name in ("bin", "circuits", "inputs.sha256"):
        bind_link(root / name, reference / name)
    selection = reference / "frozen/data/reproductions/tinelli-2611-26395/followup/selection.csv"
    controls = {int(row["case"]): row for row in read_rows(selection)}
    cases, audited = {}, audited_table(reference)
    for case in CASES:
        previous = phase(reference, case)
        source_manifest = previous / "manifest.json"
        manifest = read_json(source_manifest)
        p = manifest["p"]
        original = reference / f"bank-{case}.json"
        bank = read_json(original)
        if (manifest["bank_sha256"] != digest(original) or bank["selection_sha256"] != digest(selection)
                or bank["controls"]["rule"] != "sum-product" or manifest["code"] != "bb72"
                or (manifest["cap"], manifest["target"], manifest["block_shots"], tuple(manifest["widths"]))
                != (CAP, TARGET, SHOTS, WIDTHS)):
            raise ValueError(f"the matched reference no longer describes the BB72 sum-product case {case}")
        record = selection_root / f"{case:02}-bb72-p{p:.7f}" / "selection.json"
        choice = read_json(record)
        choice_hash = digest(record)
        if (choice_hash != controls[case]["selection_sha256"] or choice["selected"] != bank["controls"]
                or choice["identity"]["circuit_sha256"] != manifest["identity"]["circuit_sha256"]):
            raise ValueError(f"the min-sum finalists lack their frozen selection evidence at p={p:g}")
        finalists = [r for r in choice["rows"] if r["cohort"] == "selection" and r["controls"]["rule"] == "min-sum"]
        winner = min(finalists, key=lambda r: (r["failures"], r["updates"]))
        directory = phase(root, case)
        directory.mkdir(parents=True, exist_ok=True)
        bind_link(directory / "faults.npz", previous / "faults.npz")
        replacement = root / f"bank-{case}.json"
        retain(replacement, bank | {"controls": winner["controls"], "selection_record_sha256": choice_hash})
        new_manifest = manifest | {
            "bank_sha256": digest(replacement), "prior_n": 0, "prior_table_sha256": None,
            "prior_counts": [[0] * len(METRICS) for _ in WIDTHS], "reference_manifest_sha256": digest(source_manifest),
        }
        retain(directory / "manifest.json", new_manifest)
        hashes = audited["cases"][str(case)]
        stop, chains = audited_prefix(reference, case, hashes)
        raw, faults = Sampler(directory, new_manifest).draw(0)
        with audited_event(previous, 0, chains) as event:
            if not np.array_equal(raw, event["raw"]) or not np.array_equal(faults, event["faults"]):
                raise ValueError(f"the matched physical stream differs at p={p:g}")
        cases[str(case)] = dict(p=p, selected=winner, selection_record_sha256=choice_hash,
            reference_manifest_sha256=digest(source_manifest), reference_stop_sha256=digest(previous / "complete.json"),
            reference_audits=hashes, reference_conditional_shots=stop["new_shots"],
            minsum_manifest_sha256=digest(directory / "manifest.json"))
        print(f"p={p:g} matched the first sealed block. Min-sum controls {winner['controls']}", flush=True)
    retain(root / BINDING, {"schema": 1, "reference": str(reference), "cases": cases})


def exact_contributions(directory):
    gate = read_json(directory / "qualification.json")
    if gate["status"] != "passed" or gate["manifest_sha256"] != digest(directory / "manifest.json"):
        raise ValueError(f"the exact fault contributions lack a matching qualification at {directory}")
    return np.asarray(gate["exact_weighted_errors"]), np.asarray(gate["exact_weighted_sweeps"])


def paired_prefix(reference, minsum, source_chains, minsum_chains, shots):
    shape = (len(WIDTHS), len(METRICS))
    together = np.zeros(shape, np.int64)
    repaired = np.zeros(shape, np.int64)
    added = np.zeros(shape, np.int64)
    source_work = np.zeros(len(WIDTHS), np.int64)
    minsum_work = np.zeros(len(WIDTHS), np.int64)
    for index, offset in enumerate(range(0, shots, SHOTS)):
        take = min(SHOTS, shots - offset)
        with (audited_event(reference, index, source_chains) as left,
              audited_event(minsum, index, minsum_chains) as right):
            if any(not np.array_equal(left[key][:take], right[key][:take]) for key in ("raw", "faults")):
                raise ValueError(f"the comparison has unmatched physical draws at block {index}")
            lhs, rhs = left["outcomes"][:take], right["outcomes"][:take]
            together += (lhs & rhs).sum(axis=0)
            repaired += (lhs & ~rhs).sum(axis=0)
            added += (~lhs & rhs).sum(axis=0)
            source_work += weighted_sweeps(left["sweeps"], left["inverse"][:take])
            minsum_work += weighted_sweeps(right["sweeps"], right["inverse"][:take])
    return together, repaired, added, source_work, minsum_work


def compare(root):
    binding = read_json(root / BINDING)
    reference = Path(binding["reference"])
    minsum_receipt = audited_table(root)
    rows, shared = [], {}
    for case in CASES:
        stamp = str(case)
        spec = binding["cases"][stamp]
        source_area, minsum_area = phase(reference, case), phase(root, case)
        if (digest(source_area / "manifest.json") != spec["reference_manifest_sha256"]
                or digest(source_area / "complete.json") != spec["reference_stop_sha256"]
                or digest(minsum_area / "manifest.json") != spec["minsum_manifest_sha256"]):
            raise ValueError(f"the prepared comparison inputs changed at case {case}")
        source_stop, source_chains = audited_prefix(reference, case, spec["reference_audits"])
        minsum_stop, minsum_chains = audited_prefix(root, case, minsum_receipt["cases"][stamp])
        shots = min(source_stop["new_shots"], minsum_stop["new_shots"])
        together, repaired, added, source_work, minsum_work = paired_prefix(
            source_area, minsum_area, source_chains, minsum_chains, shots)
        source_total, minsum_total = together + repaired, together + added
        manifest = read_json(minsum_area / "manifest.json")
        old = read_json(source_area / "manifest.json")
        if ((shots == source_stop["new_shots"] and not
                np.array_equal(source_total, np.asarray(source_stop["counts"]) - old["prior_counts"]))
                or (shots == minsum_stop["new_shots"] and not np.array_equal(minsum_total, minsum_stop["counts"]))):
            raise ValueError(f"paired counts disagree with an audited endpoint at case {case}")
        source_exact, source_low_work = exact_contributions(source_area)
        minsum_exact, minsum_low_work = exact_contributions(minsum_area)
        mass = binom.sf(1, manifest["sites"], manifest["p"])
        for i, width in enumerate(WIDTHS):
            for metric in ("logical", "block"):
                j = METRICS.index(metric)
                gained, lost = int(repaired[i, j]), int(added[i, j])
                gained_low, gained_high = interval(gained, shots, .025)
                lost_low, lost_high = interval(lost, shots, .025)
                shift = minsum_exact[i, j] - source_exact[i, j]
                rows.append(dict(p=manifest["p"], k=width, metric=metric, shared_conditional_shots=shots,
                    sum_product_errors=int(source_total[i, j]), min_sum_errors=int(minsum_total[i, j]),
                    sum_product_only=gained, min_sum_only=lost,
                    sum_product_rate=float(source_exact[i, j] + mass * source_total[i, j] / shots),
                    min_sum_rate=float(minsum_exact[i, j] + mass * minsum_total[i, j] / shots),
                    min_sum_minus_sum_product=float(shift + mass * (lost - gained) / shots),
                    difference_lo95=float(shift + mass * (lost_low - gained_high)),
                    difference_hi95=float(shift + mass * (lost_high - gained_low)),
                    sum_product_mean_sweeps=float(source_low_work[i] + mass * source_work[i] / shots),
                    min_sum_mean_sweeps=float(minsum_low_work[i] + mass * minsum_work[i] / shots)))
        shared[stamp] = dict(shots=shots, sum_product_available=source_stop["new_shots"],
                             min_sum_available=minsum_stop["new_shots"])
        print(f"Compared {shots:,} independently audited shared shots at p={manifest['p']:g}", flush=True)
    table = root / "bb72-minsum-paired.csv"
    temp = table.with_suffix(".tmp")
    write_csv(temp, list(rows[0]), rows)
    temp.replace(table)
    atomic(table.with_suffix(".json"), dict(status="passed", rows=len(rows), cases=shared,
        csv_sha256=digest(table), inputs_sha256=digest(root / BINDING),
        minsum_audit_sha256=digest(root / "width50-audited.json")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    init = commands.add_parser("prepare")
    for name in ("root", "reference", "selection_root"):
        init.add_argument(name, type=Path)
    paired = commands.add_parser("compare")
    paired.add_argument("root", type=Path)
    options = vars(parser.parse_args())
    {"prepare": prepare, "compare": compare}[options.pop("action")](**options)
