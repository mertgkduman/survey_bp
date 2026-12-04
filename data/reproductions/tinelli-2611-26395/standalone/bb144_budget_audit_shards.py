"""Audit paired-budget BB144 events in four independent shards per lane."""
import argparse
from pathlib import Path

import numpy as np

import bb144_budget_extended_dispatch as extended
from run import atomic, digest

base, experiment = extended.base, extended.original
SOURCE = Path(__file__).resolve()
SHARDS = 4


def identity(root, lane, piece):
    directory = experiment.phase(root, 0)
    manifest, complete_path = directory / "manifest.json", directory / "complete.json"
    done = extended.read_checkpoint(complete_path)
    if (done is None or done["case"] != 0 or done["manifest_sha256"] != digest(manifest)
            or not 1 <= done["last_shots"] <= experiment.SHOTS):
        raise ValueError("invalid completion or manifest")
    indices = list(range(lane, done["blocks"], base.AUDIT_LANES))[piece::SHARDS]
    binding = dict(case=0, lane=lane, shard=piece, shard_count=SHARDS,
        manifest_sha256=digest(manifest), complete_sha256=digest(complete_path),
        auditor_sha256=digest(SOURCE), extended_auditor_sha256=digest(extended.SOURCE),
        certificate_variant_sha256=digest(root / "extended" / "variant.json"))
    return directory, done, indices, binding


def shard(root, task):
    lane, piece = divmod(task, SHARDS)
    directory, done, indices, binding = identity(root, lane, piece)
    path = directory / "audit-shards" / f"{lane:02d}-{piece}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = extended.read_checkpoint(path)
    if existing is not None:
        if (any(existing.get(key) != value for key, value in binding.items())
                or [item[0] for item in existing["events"]] != indices):
            raise ValueError("stored shard has different ancestry or coverage")
        return
    counts = np.zeros((len(experiment.ARMS), 3), dtype=np.int64)
    entries = []
    shots = 0
    last = None
    pool = extended.DecoderPool(root, 0) if indices else None
    for block in indices:
        event = experiment.event_path(root, 0, block)
        marker = extended.read_checkpoint(event.with_suffix(".json"))
        outcomes = extended.audit(root, 0, block, replay=(block % 401 == 0), decoder=pool)
        if (outcomes.shape != (experiment.SHOTS, len(experiment.ARMS), 3)
                or not np.array_equal(outcomes.sum(axis=0), marker["counts"])):
            raise ValueError("audited outcomes differ from event ledger")
        take = done["last_shots"] if block == done["blocks"] - 1 else experiment.SHOTS
        chosen = outcomes[:take]
        counts += chosen.sum(axis=0)
        shots += take
        if block == done["blocks"] - 1:
            last = chosen[-1, :, 0].astype(int).tolist()
        entries.append([block, marker["event_sha256"]])
        if len(entries) % 64 == 0:
            print("budget audit", lane, piece, len(entries), shots, flush=True)
    atomic(path, binding | dict(counts=counts.tolist(), shots=shots, events=entries, last_logical=last))


def reduce(root, lane):
    directory, done, _, _ = identity(root, lane, 0)
    manifest, complete_path = directory / "manifest.json", directory / "complete.json"
    destination = directory / "audits" / f"{lane:02d}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    existing = extended.read_checkpoint(destination)
    if existing is not None:
        if (existing["complete_sha256"] != digest(complete_path)
                or existing["auditor_sha256"] != digest(Path(base.__file__))
                or existing.get("extended_auditor_sha256") != digest(extended.SOURCE)
                or existing.get("certificate_variant_sha256") != digest(root / "extended" / "variant.json")):
            raise ValueError("existing lane receipt has different ancestry")
        return
    counts = np.zeros((len(experiment.ARMS), 3), dtype=np.int64)
    shots = 0
    last = None
    entries, hashes = [], []
    for piece in range(SHARDS):
        _, _, indices, binding = identity(root, lane, piece)
        path = directory / "audit-shards" / f"{lane:02d}-{piece}.json"
        receipt = extended.read_checkpoint(path)
        if receipt is None or any(receipt.get(key) != value for key, value in binding.items()):
            raise ValueError("missing or stale audit shard")
        if [item[0] for item in receipt["events"]] != indices:
            raise ValueError("shard coverage differs")
        contains_last = done["blocks"] - 1 in indices
        expected_shots = len(indices) * experiment.SHOTS
        if contains_last:
            expected_shots -= experiment.SHOTS - done["last_shots"]
        if receipt["shots"] != expected_shots or (receipt["last_logical"] is not None) != contains_last:
            raise ValueError("shard denominator or terminal shot differs")
        for block, sha in receipt["events"]:
            marker = extended.read_checkpoint(experiment.event_path(root, 0, block).with_suffix(".json"))
            if marker["event_sha256"] != sha:
                raise ValueError("audited event marker changed")
        if contains_last:
            last = receipt["last_logical"]
        shots += receipt["shots"]
        counts += np.asarray(receipt["counts"], dtype=np.int64)
        entries.extend(receipt["events"])
        hashes.append(digest(path))
    entries.sort(key=lambda item: item[0])
    if [entry[0] for entry in entries] != list(range(lane, done["blocks"], base.AUDIT_LANES)):
        raise ValueError("lane audit coverage is incomplete")
    atomic(destination, dict(case=0, lane=lane, manifest_sha256=digest(manifest),
        complete_sha256=digest(complete_path), auditor_sha256=digest(Path(base.__file__)),
        extended_auditor_sha256=digest(extended.SOURCE),
        certificate_variant_sha256=digest(root / "extended" / "variant.json"),
        audit_shards_sha256=hashes, audit_shard_source_sha256=digest(SOURCE),
        shots=shots, counts=counts.tolist(), events=entries, last_logical=last))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    s = commands.add_parser("shard")
    s.add_argument("root", type=Path)
    s.add_argument("task", type=int, choices=range(base.AUDIT_LANES * SHARDS))
    r = commands.add_parser("reduce")
    r.add_argument("root", type=Path)
    r.add_argument("lane", type=int, choices=range(base.AUDIT_LANES))
    args = parser.parse_args()
    if args.mode == "shard":
        shard(args.root, args.task)
    else:
        reduce(args.root, args.lane)


if __name__ == "__main__":
    main()
