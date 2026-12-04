"""Resumable paired BB144 width sampling, stopping and independent reduction."""
import argparse
import csv
import fcntl
import json
import os
from pathlib import Path
import time

import numpy as np

import bb144_mixed as experiment
from run import atomic, digest, interval

TARGET = 10
AUDIT_LANES = 80


def event_path(root, case, block):
    return root / "events" / f"{case:02d}" / f"{block // 4096:05d}" / f"{block:08d}.npz"


def load(path, default=None):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default


def lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    file = path.open("a+")
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        file.close()
        return None
    return file


def advance(root, case):
    directory = experiment.phase(root, case)
    gate = lock(directory / "progress.lock")
    if gate is None:
        return
    with gate:
        if (directory / "complete.json").exists():
            return
        manifest = directory / "manifest.json"
        binding = digest(manifest)
        progress = load(directory / "progress.json", {"blocks": 0, "counts": np.zeros((len(experiment.ARMS), 3), int).tolist()})
        counts = np.asarray(progress["counts"], dtype=np.int64)
        index = progress["blocks"]
        start = index
        while True:
            target = event_path(root, case, index)
            marker = load(target.with_suffix(".json"))
            if marker is None:
                break
            if (marker["case"] != case or marker["block"] != index or marker["shots"] != experiment.SHOTS
                    or marker["manifest_sha256"] != binding):
                raise ValueError("block identity differs from the registered campaign")
            batch = np.asarray(marker["counts"], dtype=np.int64)
            if batch.shape != counts.shape or np.any(batch < 0) or np.any(batch > experiment.SHOTS):
                raise ValueError("invalid per-block counts")
            if np.all((counts + batch)[:, 0] >= TARGET):
                if digest(target) != marker["event_sha256"]:
                    raise ValueError("last block digest differs")
                with np.load(target, allow_pickle=False) as data:
                    outcomes = data["outcomes"]
                if outcomes.shape != (experiment.SHOTS, len(experiment.ARMS), 3) or not np.array_equal(outcomes.sum(axis=0), batch):
                    raise ValueError("last block outcomes differ")
                cumulative = np.cumsum(outcomes, axis=0) + counts
                final = int(np.flatnonzero(np.all(cumulative[:, :, 0] >= TARGET, axis=1))[0])
                atomic(directory / "complete.json", dict(case=case, manifest_sha256=binding,
                    blocks=index + 1, last_shots=final + 1, shots=index * experiment.SHOTS + final + 1,
                    counts=cumulative[final].tolist(), status="reached"))
                print("reached", case, index * experiment.SHOTS + final + 1, flush=True)
                return
            counts += batch
            index += 1
        if index != start:
            atomic(directory / "progress.json", dict(case=case, manifest_sha256=binding,
                blocks=index, shots=index * experiment.SHOTS, counts=counts.tolist()))


def worker(root, case, lane, lanes, max_blocks=None):
    directory = experiment.phase(root, case)
    decoder = experiment.Decoder(root, case)
    completed = 0
    while not (directory / "complete.json").exists():
        head = load(directory / "progress.json", {"blocks": 0})["blocks"]
        chosen = head + (lane - head) % lanes
        for index in dict.fromkeys((chosen, *range(head, head + 2 * lanes))):
            path = event_path(root, case, index)
            if path.with_suffix(".json").exists() or (directory / "complete.json").exists():
                continue
            gate = lock(path.with_suffix(".lock"))
            if gate is None:
                continue
            with gate:
                if path.with_suffix(".json").exists() or (directory / "complete.json").exists():
                    continue
                experiment.work(root, case, index, decoder=decoder)
                completed += 1
            break
        else:
            time.sleep(.5)
        advance(root, case)
        if max_blocks is not None and completed >= max_blocks:
            return


def audit_lane(root, case, lane):
    directory = experiment.phase(root, case)
    manifest = directory / "manifest.json"
    done_path = directory / "complete.json"
    done = load(done_path)
    if done is None or done["manifest_sha256"] != digest(manifest):
        raise ValueError("missing or mismatched completion")
    audit_dir = directory / "audits"
    audit_dir.mkdir(parents=True, exist_ok=True)
    receipt = audit_dir / f"{lane:02d}.json"
    source = digest(Path(__file__))
    old = load(receipt)
    if old is not None:
        if old["complete_sha256"] != digest(done_path) or old["auditor_sha256"] != source:
            raise ValueError("stale audit")
        return
    counts = np.zeros((len(experiment.ARMS), 3), dtype=np.int64)
    shots = 0
    entries = []
    last = None
    decoder = experiment.Decoder(root, case) if lane < done["blocks"] else None
    for block in range(lane, done["blocks"], AUDIT_LANES):
        path = event_path(root, case, block)
        marker = load(path.with_suffix(".json"))
        outcomes = experiment.audit(root, case, block, replay=(block % 401 == 0), decoder=decoder)
        if outcomes.shape != (experiment.SHOTS, len(experiment.ARMS), 3):
            raise ValueError("audit returned invalid outcome shape")
        if not np.array_equal(outcomes.sum(axis=0), marker["counts"]):
            raise ValueError("audited outcomes disagree with marker")
        take = done["last_shots"] if block == done["blocks"] - 1 else experiment.SHOTS
        chosen = outcomes[:take]
        counts += chosen.sum(axis=0)
        shots += take
        if block == done["blocks"] - 1:
            last = chosen[-1, :, 0].astype(int).tolist()
        entries.append([block, marker["event_sha256"]])
        if len(entries) % 64 == 0:
            print(case, lane, len(entries), shots, flush=True)
    atomic(receipt, dict(case=case, lane=lane, manifest_sha256=digest(manifest),
                         complete_sha256=digest(done_path), auditor_sha256=source,
                         counts=counts.tolist(), shots=shots, last_logical=last, events=entries))


def report(root, final=False):
    rows = []
    for case, p in enumerate(experiment.RATES):
        directory = experiment.phase(root, case)
        manifest = directory / "manifest.json"
        done_path = directory / "complete.json"
        done = load(done_path)
        saved = done or load(directory / "progress.json")
        if saved is None:
            saved = {"shots": 0, "counts": np.zeros((len(experiment.ARMS), 3), int).tolist(), "blocks": 0}
        counts = np.asarray(saved["counts"], dtype=np.int64)
        n = saved["shots"]
        if final:
            if done is None:
                raise ValueError("all rates must finish before final reporting")
            counts = np.zeros_like(counts)
            n = 0
            coverage = set()
            last = np.zeros(len(experiment.ARMS), dtype=int)
            for lane in range(AUDIT_LANES):
                item = load(directory / "audits" / f"{lane:02d}.json")
                if (item is None or item["case"] != case or item["lane"] != lane
                        or item["manifest_sha256"] != digest(manifest)
                        or item["complete_sha256"] != digest(done_path)
                        or item["auditor_sha256"] != digest(Path(__file__))):
                    raise ValueError("missing or mismatched audit receipt")
                for index, event_hash in item["events"]:
                    marker = load(event_path(root, case, index).with_suffix(".json"))
                    if index in coverage or index % AUDIT_LANES != lane or marker["event_sha256"] != event_hash:
                        raise ValueError("audit event ancestry changed")
                    coverage.add(index)
                counts += item["counts"]
                n += item["shots"]
                if item["last_logical"] is not None:
                    last += item["last_logical"]
            if (coverage != set(range(done["blocks"])) or n != done["shots"]
                    or counts.tolist() != done["counts"] or min(counts[:, 0]) < TARGET
                    or min(counts[:, 0] - last) >= TARGET):
                raise ValueError("audit does not reproduce first qualifying prefix")
        for arm, values in zip(experiment.ARMS, counts, strict=True):
            row = {"case": case, "p": p, "arm": arm, "shots": n,
                   "status": "audited" if final else "target_reached" if done else "sampling"}
            for metric, value in zip(("logical", "detector", "block"), values, strict=True):
                lo, hi = interval(int(value), n) if n else (None, None)
                row.update({f"{metric}_errors": int(value), f"{metric}_rate": int(value) / n if n else None,
                            f"{metric}_lo95": lo, f"{metric}_hi95": hi})
            rows.append(row)
    path = root / ("bb144-results.csv" if final else "bb144-progress.csv")
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, path)
    if final:
        atomic(root / "bb144-results-receipt.json", {"status": "passed", "points": len(rows),
            "table_sha256": digest(path), "auditor_sha256": digest(Path(__file__)),
            "manifests": {str(i): digest(experiment.phase(root, i) / "manifest.json") for i in range(len(experiment.RATES))},
            "completions": {str(i): digest(experiment.phase(root, i) / "complete.json") for i in range(len(experiment.RATES))},
            "audit_receipts": {str(i): [digest(experiment.phase(root, i) / "audits" / f"{j:02d}.json")
                                       for j in range(AUDIT_LANES)] for i in range(len(experiment.RATES))}})
    return all((experiment.phase(root, case) / "complete.json").exists() for case in range(len(experiment.RATES)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    sub = parser.add_subparsers(dest="mode", required=True)
    w = sub.add_parser("worker")
    w.add_argument("case", type=int)
    w.add_argument("lane", type=int)
    w.add_argument("lanes", type=int)
    w.add_argument("--max-blocks", type=int)
    a = sub.add_parser("audit")
    a.add_argument("task", type=int)
    r = sub.add_parser("report")
    r.add_argument("--final", action="store_true")
    args = parser.parse_args()
    if args.mode == "worker":
        worker(args.root, args.case, args.lane, args.lanes, args.max_blocks)
    elif args.mode == "audit":
        audit_lane(args.root, *divmod(args.task, AUDIT_LANES))
    else:
        report(args.root, args.final)


if __name__ == "__main__":
    main()
