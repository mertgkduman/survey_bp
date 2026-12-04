"""Extend an independently audited BB144 prefix with an immutable later prefix."""
import argparse
from pathlib import Path
import time

import numpy as np

import bb144_32_preaudit as first
from run import atomic, digest

extended, base, experiment = first.extended, first.base, first.experiment
SOURCE = Path(__file__).resolve()


def load_prefix(root, lane):
    directory = experiment.phase(root, 0)
    path = directory / "preaudits" / "snapshot.json"
    snapshot = first.snapshot_identity(root, path)
    receipt_path = directory / "preaudits" / f"{lane:02d}.json"
    receipt = extended.read_checkpoint(receipt_path)
    if (receipt is None or receipt["case"] != 0 or receipt["lane"] != lane
            or receipt["manifest_sha256"] != digest(directory / "manifest.json")
            or receipt["snapshot_sha256"] != digest(path)
            or receipt["preauditor_sha256"] != digest(first.SOURCE)
            or receipt["extended_auditor_sha256"] != digest(extended.AUDITOR)
            or receipt["certificate_variant_sha256"] != digest(root / "extended" / "variant.json")
            or receipt["shots"] != len(receipt["events"]) * experiment.SHOTS
            or [entry[0] for entry in receipt["events"]] != list(range(lane, snapshot["blocks"], base.AUDIT_LANES))):
        raise ValueError("initial prefix audit is missing or has different ancestry")
    return snapshot, receipt, receipt_path


def load_extended(root, lane):
    directory = experiment.phase(root, 0)
    snapshot, original, original_path = load_prefix(root, lane)
    later_path = directory / "preaudits-next" / "snapshot.json"
    later = first.snapshot_identity(root, later_path)
    receipt_path = directory / "preaudits-next" / f"{lane:02d}.json"
    receipt = extended.read_checkpoint(receipt_path)
    if (later["blocks"] <= snapshot["blocks"] or receipt is None
            or receipt["case"] != 0 or receipt["lane"] != lane
            or receipt["source_sha256"] != digest(original_path)
            or receipt["source_snapshot_sha256"] != digest(directory / "preaudits" / "snapshot.json")
            or receipt["target_snapshot_sha256"] != digest(later_path)
            or receipt["auditor_sha256"] != digest(SOURCE)
            or receipt["extended_auditor_sha256"] != digest(extended.AUDITOR)
            or receipt["certificate_variant_sha256"] != digest(root / "extended" / "variant.json")
            or receipt["shots"] != len(receipt["events"]) * experiment.SHOTS
            or [x[0] for x in receipt["events"]] != list(range(lane, later["blocks"], base.AUDIT_LANES))):
        raise ValueError("extended audit does not match both pinned prefixes")
    if receipt["events"][:len(original["events"])] != original["events"]:
        raise ValueError("extended audit changes the first audited prefix")
    return later, receipt, receipt_path


def extend(root, task, source, target):
    case, lane = divmod(task, base.AUDIT_LANES)
    if case != 0:
        raise ValueError("only case zero has an extended prefix")
    directory = experiment.phase(root, case)
    original, old, old_path = load_prefix(root, lane)
    if digest(source) != old["snapshot_sha256"]:
        raise ValueError("source differs from the previously audited snapshot")
    newer = first.snapshot_identity(root, target)
    if newer["blocks"] <= original["blocks"]:
        raise ValueError("target must extend the first prefix")
    cache = directory / "preaudits-next"
    cache.mkdir(parents=True, exist_ok=True)
    pinned = cache / "snapshot.json"
    gate = base.lock(cache / "snapshot.lock")
    while gate is None:
        time.sleep(.05)
        gate = base.lock(cache / "snapshot.lock")
    with gate:
        previous = extended.read_checkpoint(pinned)
        if previous is None:
            atomic(pinned, newer)
        elif previous != newer:
            raise ValueError("another target prefix has already been pinned")
    receipt_path = cache / f"{lane:02d}.json"
    if receipt_path.exists():
        load_extended(root, lane)
        return
    entries = list(old["events"])
    counts = np.asarray(old["counts"], dtype=np.int64)
    pending = range(lane, newer["blocks"], base.AUDIT_LANES)[len(entries):]
    pool = extended.DecoderPool(root, case) if pending else None
    for block in pending:
        path = experiment.event_path(root, case, block)
        marker = extended.read_checkpoint(path.with_suffix(".json"))
        outcomes = extended.audit(root, case, block, replay=(block % 401 == 0), decoder=pool)
        if (outcomes.shape != (experiment.SHOTS, len(experiment.ARMS), 3)
                or not np.array_equal(outcomes.sum(axis=0), marker["counts"])):
            raise ValueError("extended audit event differs from its marker")
        counts += outcomes.sum(axis=0)
        entries.append([block, marker["event_sha256"]])
        if len(entries) % 64 == 0:
            print("extended prefix", case, lane, len(entries), flush=True)
    atomic(receipt_path, dict(case=case, lane=lane, source_sha256=digest(old_path),
        source_snapshot_sha256=digest(source), target_snapshot_sha256=digest(pinned),
        auditor_sha256=digest(SOURCE), extended_auditor_sha256=digest(extended.AUDITOR),
        certificate_variant_sha256=digest(root / "extended" / "variant.json"),
        shots=len(entries) * experiment.SHOTS, counts=counts.tolist(), events=entries))


def audit(root, task):
    case, lane = divmod(task, base.AUDIT_LANES)
    if case != 0:
        first.audit(root, task)
        return
    directory = experiment.phase(root, case)
    receipt_path = directory / "preaudits-next" / f"{lane:02d}.json"
    if not receipt_path.is_file():
        first.audit(root, task)
        return
    later, cached, cached_path = load_extended(root, lane)
    manifest, done_path = directory / "manifest.json", directory / "complete.json"
    done = extended.read_checkpoint(done_path)
    if done is None or done["manifest_sha256"] != digest(manifest) or later["blocks"] >= done["blocks"]:
        raise ValueError("extended prefix is not strictly before the final stopping block")
    destination = directory / "audits" / f"{lane:02d}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    previous = extended.read_checkpoint(destination)
    if previous is not None:
        if previous["complete_sha256"] != digest(done_path) or previous["auditor_sha256"] != digest(Path(base.__file__)):
            raise ValueError("existing final audit changed")
        return
    entries, shots = list(cached["events"]), cached["shots"]
    counts = np.asarray(cached["counts"], dtype=np.int64)
    pending = range(lane, done["blocks"], base.AUDIT_LANES)[len(entries):]
    pool = extended.DecoderPool(root, case) if pending else None
    last = None
    for block in pending:
        path = experiment.event_path(root, case, block)
        marker = extended.read_checkpoint(path.with_suffix(".json"))
        outcomes = extended.audit(root, case, block, replay=(block % 401 == 0), decoder=pool)
        if (outcomes.shape != (experiment.SHOTS, len(experiment.ARMS), 3)
                or not np.array_equal(outcomes.sum(axis=0), marker["counts"])):
            raise ValueError("final block outcome differs from its marker")
        take = done["last_shots"] if block == done["blocks"] - 1 else experiment.SHOTS
        selected = outcomes[:take]
        counts += selected.sum(axis=0)
        shots += take
        if block == done["blocks"] - 1:
            last = selected[-1, :, 0].astype(int).tolist()
        entries.append([block, marker["event_sha256"]])
    atomic(destination, dict(case=case, lane=lane, manifest_sha256=digest(manifest),
        complete_sha256=digest(done_path), auditor_sha256=digest(Path(base.__file__)),
        extended_auditor_sha256=digest(extended.AUDITOR), preauditor_sha256=digest(first.SOURCE),
        prefix_extension_sha256=digest(SOURCE), prefix_extension_receipt_sha256=digest(cached_path),
        certificate_variant_sha256=digest(root / "extended" / "variant.json"),
        shots=shots, counts=counts.tolist(), last_logical=last, events=entries))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    change = commands.add_parser("extend")
    change.add_argument("root", type=Path)
    change.add_argument("task", type=int, choices=range(base.AUDIT_LANES))
    change.add_argument("source", type=Path)
    change.add_argument("target", type=Path)
    final = commands.add_parser("audit")
    final.add_argument("root", type=Path)
    final.add_argument("task", type=int, choices=range(base.AUDIT_LANES * len(experiment.RATES)))
    args = parser.parse_args()
    if args.mode == "extend":
        extend(args.root, args.task, args.source, args.target)
    else:
        audit(args.root, args.task)


if __name__ == "__main__":
    main()
