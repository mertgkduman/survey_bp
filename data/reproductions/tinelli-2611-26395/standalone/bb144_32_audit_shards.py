"""Audit four disjoint tails per BB144 lane and reduce to ordinary receipts."""
import argparse
from pathlib import Path

import numpy as np

import bb144_32_prefix_extend as prior
from run import atomic, digest

first, extended, base, experiment = prior.first, prior.extended, prior.base, prior.experiment
SOURCE = Path(__file__).resolve()
SHARDS = 4


def inputs(root, lane):
    directory = experiment.phase(root, 0)
    manifest, done_path = directory / "manifest.json", directory / "complete.json"
    done = extended.read_checkpoint(done_path)
    snapshot, cached, cached_path = prior.load_extended(root, lane)
    if (done is None or done["case"] != 0 or done["manifest_sha256"] != digest(manifest)
            or snapshot["blocks"] >= done["blocks"]
            or not 1 <= done["last_shots"] <= experiment.SHOTS):
        raise ValueError("invalid stop or cached prefix")
    return directory, manifest, done_path, done, snapshot, cached, cached_path


def identity(root, lane, shard):
    directory, manifest, done_path, done, snapshot, cached, cached_path = inputs(root, lane)
    first_block = snapshot["blocks"]
    indices = [i for i in range(lane, done["blocks"], base.AUDIT_LANES) if i >= first_block][shard::SHARDS]
    binding = dict(case=0, lane=lane, shard=shard, shard_count=SHARDS,
        manifest_sha256=digest(manifest), complete_sha256=digest(done_path),
        prefix_receipt_sha256=digest(cached_path), source_sha256=digest(SOURCE),
        prefix_source_sha256=digest(prior.SOURCE), extended_auditor_sha256=digest(extended.AUDITOR),
        certificate_variant_sha256=digest(root / "extended" / "variant.json"))
    return directory, done, cached, indices, binding


def shard(root, task):
    lane, piece = divmod(task, SHARDS)
    directory, done, cached, indices, binding = identity(root, lane, piece)
    dest = directory / "audit-shards" / f"{lane:02d}-{piece}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    old = extended.read_checkpoint(dest)
    if old is not None:
        if any(old.get(key) != value for key, value in binding.items()):
            raise ValueError("existing audit shard has changed ancestry")
        if [row[0] for row in old["events"]] != indices:
            raise ValueError("existing audit shard has incomplete coverage")
        return
    counts = np.zeros((len(experiment.ARMS), 3), dtype=np.int64)
    entries = []
    shots = 0
    last = None
    pool = extended.DecoderPool(root, 0) if indices else None
    for index in indices:
        path = experiment.event_path(root, 0, index)
        marker = extended.read_checkpoint(path.with_suffix(".json"))
        outcomes = extended.audit(root, 0, index, replay=(index % 401 == 0), decoder=pool)
        if (outcomes.shape != (experiment.SHOTS, len(experiment.ARMS), 3)
                or not np.array_equal(outcomes.sum(axis=0), marker["counts"])):
            raise ValueError("tail audit outcomes differ from marker")
        take = done["last_shots"] if index == done["blocks"] - 1 else experiment.SHOTS
        kept = outcomes[:take]
        counts += kept.sum(axis=0)
        shots += take
        if index == done["blocks"] - 1:
            last = kept[-1, :, 0].astype(int).tolist()
        entries.append([index, marker["event_sha256"]])
        if len(entries) % 64 == 0:
            print("tail", lane, piece, len(entries), shots, flush=True)
    atomic(dest, binding | dict(counts=counts.tolist(), shots=shots, events=entries, last_logical=last))


def reduce(root, lane):
    directory, manifest, done_path, done, snapshot, cached, cached_path = inputs(root, lane)
    destination = directory / "audits" / f"{lane:02d}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    previous = extended.read_checkpoint(destination)
    if previous is not None:
        if (previous["complete_sha256"] != digest(done_path)
                or previous["auditor_sha256"] != digest(Path(base.__file__))
                or previous.get("extended_auditor_sha256") != digest(extended.AUDITOR)):
            raise ValueError("existing final receipt has different identity")
        return
    counts = np.asarray(cached["counts"], dtype=np.int64)
    shots = cached["shots"]
    events = list(cached["events"])
    last = None
    shard_hashes = []
    for piece in range(SHARDS):
        _, _, _, expected, binding = identity(root, lane, piece)
        path = directory / "audit-shards" / f"{lane:02d}-{piece}.json"
        receipt = extended.read_checkpoint(path)
        if receipt is None or any(receipt.get(key) != value for key, value in binding.items()):
            raise ValueError("tail shard is missing or has different ancestry")
        if [row[0] for row in receipt["events"]] != expected:
            raise ValueError("tail shard has changed block order or coverage")
        expected_shots = len(expected) * experiment.SHOTS
        contains_last = done["blocks"] - 1 in expected
        if contains_last:
            expected_shots -= experiment.SHOTS - done["last_shots"]
        if receipt["shots"] != expected_shots or (receipt["last_logical"] is not None) != contains_last:
            raise ValueError("tail shard did not clip the stopping shot")
        for index, sha in receipt["events"]:
            marker = extended.read_checkpoint(experiment.event_path(root, 0, index).with_suffix(".json"))
            if marker["event_sha256"] != sha:
                raise ValueError("audited event marker has changed")
        if contains_last:
            last = receipt["last_logical"]
        counts += np.asarray(receipt["counts"], dtype=np.int64)
        shots += receipt["shots"]
        events.extend(receipt["events"])
        shard_hashes.append(digest(path))
    events.sort(key=lambda item: item[0])
    expected_indices = list(range(lane, done["blocks"], base.AUDIT_LANES))
    if [item[0] for item in events] != expected_indices:
        raise ValueError("combined audit does not cover this complete lane")
    atomic(destination, dict(case=0, lane=lane, manifest_sha256=digest(manifest),
        complete_sha256=digest(done_path), auditor_sha256=digest(Path(base.__file__)),
        extended_auditor_sha256=digest(extended.AUDITOR), preauditor_sha256=digest(first.SOURCE),
        prefix_extension_sha256=digest(prior.SOURCE), prefix_extension_receipt_sha256=digest(cached_path),
        audit_shards_sha256=shard_hashes, audit_shard_source_sha256=digest(SOURCE),
        certificate_variant_sha256=digest(root / "extended" / "variant.json"),
        shots=shots, counts=counts.tolist(), last_logical=last, events=events))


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
