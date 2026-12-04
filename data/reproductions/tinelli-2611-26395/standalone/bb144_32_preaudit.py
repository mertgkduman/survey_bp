"""Audit a sealed BB144 prefix while sampling continues."""
import argparse
from pathlib import Path
import time

import numpy as np

import bb144_32_dispatch as extended
from run import atomic, digest

base = extended.base
experiment = extended.original
SOURCE = Path(__file__).resolve()


def snapshot_identity(root, snapshot):
    directory = experiment.phase(root, 0)
    value = extended.read_checkpoint(snapshot)
    if (value is None or value["case"] != 0
            or value["manifest_sha256"] != digest(directory / "manifest.json")
            or value["shots"] != value["blocks"] * experiment.SHOTS
            or np.asarray(value["counts"]).shape != (len(experiment.ARMS), 3)
            or min(row[0] for row in value["counts"]) >= base.TARGET):
        raise ValueError("the snapshot must be a full uncompleted common prefix")
    return value


def prefix(root, task, snapshot):
    case, lane = divmod(task, base.AUDIT_LANES)
    if case != 0:
        raise ValueError("prefix audit is registered for case zero")
    directory = experiment.phase(root, case)
    value = snapshot_identity(root, snapshot)
    audit_dir = directory / "preaudits"
    audit_dir.mkdir(parents=True, exist_ok=True)
    pinned = audit_dir / "snapshot.json"
    gate = base.lock(audit_dir / "snapshot.lock")
    while gate is None:
        time.sleep(.05)
        gate = base.lock(audit_dir / "snapshot.lock")
    with gate:
        existing = extended.read_checkpoint(pinned)
        if existing is None:
            atomic(pinned, value)
        elif existing != value:
            raise ValueError("a different common prefix is already pinned")
    receipt = audit_dir / f"{lane:02d}.json"
    old = extended.read_checkpoint(receipt)
    if old is not None:
        if (old["snapshot_sha256"] != digest(pinned) or old["preauditor_sha256"] != digest(SOURCE)
                or old["extended_auditor_sha256"] != digest(extended.AUDITOR)):
            raise ValueError("prefix receipt identity changed")
        return
    counts = np.zeros((len(experiment.ARMS), 3), dtype=np.int64)
    entries = []
    pool = extended.DecoderPool(root, case)
    for block in range(lane, value["blocks"], base.AUDIT_LANES):
        path = experiment.event_path(root, case, block)
        marker = extended.read_checkpoint(path.with_suffix(".json"))
        outcomes = extended.audit(root, case, block, replay=(block % 401 == 0), decoder=pool)
        if (outcomes.shape != (experiment.SHOTS, len(experiment.ARMS), 3)
                or not np.array_equal(outcomes.sum(axis=0), marker["counts"])):
            raise ValueError("audited prefix outcome changed")
        counts += outcomes.sum(axis=0)
        entries.append([block, marker["event_sha256"]])
        if len(entries) % 64 == 0:
            print("prefix", case, lane, len(entries), flush=True)
    atomic(receipt, dict(case=case, lane=lane, manifest_sha256=value["manifest_sha256"],
        snapshot_sha256=digest(pinned), preauditor_sha256=digest(SOURCE),
        extended_auditor_sha256=digest(extended.AUDITOR),
        certificate_variant_sha256=digest(root / "extended" / "variant.json"),
        shots=len(entries) * experiment.SHOTS, counts=counts.tolist(), events=entries))


def audit(root, task):
    case, lane = divmod(task, base.AUDIT_LANES)
    if case != 0:
        extended.configure(root, "audit")
        base.audit_lane(root, case, lane)
        return
    directory = experiment.phase(root, case)
    manifest = directory / "manifest.json"
    done_path = directory / "complete.json"
    done = extended.read_checkpoint(done_path)
    if done is None or done["manifest_sha256"] != digest(manifest):
        raise ValueError("completion does not match its manifest")
    destination = directory / "audits" / f"{lane:02d}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    old = extended.read_checkpoint(destination)
    if old is not None:
        if old["complete_sha256"] != digest(done_path) or old["auditor_sha256"] != digest(Path(base.__file__)):
            raise ValueError("existing audit has different ancestry")
        return
    preaudit = directory / "preaudits"
    pinned = preaudit / "snapshot.json"
    old = extended.read_checkpoint(preaudit / f"{lane:02d}.json")
    counts = np.zeros((len(experiment.ARMS), 3), dtype=np.int64)
    entries = []
    shots = 0
    if old is not None:
        saved = snapshot_identity(root, pinned)
        if (saved["blocks"] >= done["blocks"] or old["case"] != case or old["lane"] != lane
                or old["manifest_sha256"] != digest(manifest) or old["snapshot_sha256"] != digest(pinned)
                or old["preauditor_sha256"] != digest(SOURCE)
                or old["extended_auditor_sha256"] != digest(extended.AUDITOR)
                or old["certificate_variant_sha256"] != digest(root / "extended" / "variant.json")
                or [row[0] for row in old["events"]] != list(range(lane, saved["blocks"], base.AUDIT_LANES))
                or old["shots"] != len(old["events"]) * experiment.SHOTS):
            raise ValueError("cached audit is not the pinned full prefix")
        entries = old["events"]
        counts += np.asarray(old["counts"], dtype=np.int64)
        shots = old["shots"]
    pending = range(lane, done["blocks"], base.AUDIT_LANES)[len(entries):]
    pool = extended.DecoderPool(root, case) if pending else None
    last = None
    for block in pending:
        path = experiment.event_path(root, case, block)
        marker = extended.read_checkpoint(path.with_suffix(".json"))
        outcomes = extended.audit(root, case, block, replay=(block % 401 == 0), decoder=pool)
        if (outcomes.shape != (experiment.SHOTS, len(experiment.ARMS), 3)
                or not np.array_equal(outcomes.sum(axis=0), marker["counts"])):
            raise ValueError("audited block outcome changed")
        take = done["last_shots"] if block == done["blocks"] - 1 else experiment.SHOTS
        selected = outcomes[:take]
        counts += selected.sum(axis=0)
        shots += take
        if block == done["blocks"] - 1:
            last = selected[-1, :, 0].astype(int).tolist()
        entries.append([block, marker["event_sha256"]])
    atomic(destination, dict(case=case, lane=lane, manifest_sha256=digest(manifest),
        complete_sha256=digest(done_path), auditor_sha256=digest(Path(base.__file__)),
        extended_auditor_sha256=digest(extended.AUDITOR), preauditor_sha256=digest(SOURCE),
        certificate_variant_sha256=digest(root / "extended" / "variant.json"),
        shots=shots, counts=counts.tolist(), last_logical=last, events=entries))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    before = commands.add_parser("prefix")
    before.add_argument("root", type=Path)
    before.add_argument("task", type=int, choices=range(base.AUDIT_LANES))
    before.add_argument("snapshot", type=Path)
    final = commands.add_parser("audit")
    final.add_argument("root", type=Path)
    final.add_argument("task", type=int, choices=range(base.AUDIT_LANES * len(experiment.RATES)))
    args = parser.parse_args()
    if args.mode == "prefix":
        prefix(args.root, args.task, args.snapshot)
    else:
        audit(args.root, args.task)


if __name__ == "__main__":
    main()
