"""Run paired 60/80-sweep BB144 cohorts with the shared chronological stop."""
import argparse
import csv
import json
import os
from pathlib import Path

import numpy as np

import bb144_budgets as experiment
import bb144_dispatch as base
from run import atomic, digest, interval

base.experiment = experiment


def paired_report(root):
    rows = []
    for case, p in enumerate(experiment.RATES):
        directory = experiment.phase(root, case)
        complete = json.loads((directory / "complete.json").read_text())
        manifest_hash = digest(directory / "manifest.json")
        gains = np.zeros(9, dtype=np.int64)
        losses = np.zeros(9, dtype=np.int64)
        covered = set()
        for lane in range(base.AUDIT_LANES):
            receipt = json.loads((directory / "audits" / f"{lane:02d}.json").read_text())
            if (receipt["manifest_sha256"] != manifest_hash
                    or receipt["complete_sha256"] != digest(directory / "complete.json")
                    or receipt["auditor_sha256"] != digest(Path(base.__file__))):
                raise ValueError("audit receipt identity changed")
            for index, expected in receipt["events"]:
                if index in covered or index % base.AUDIT_LANES != lane:
                    raise ValueError("duplicate audit block")
                covered.add(index)
                path = base.event_path(root, case, index)
                if digest(path) != expected:
                    raise ValueError("audited paired event changed")
                with np.load(path, allow_pickle=False) as file:
                    selected = file["outcomes"][:complete["last_shots"] if index == complete["blocks"] - 1 else experiment.SHOTS, :, 0]
                    lower, higher = selected[:, :9], selected[:, 9:]
                    gains += np.sum(lower & ~higher, axis=0)
                    losses += np.sum(~lower & higher, axis=0)
        if covered != set(range(complete["blocks"])):
            raise ValueError("paired report lacks audited samples")
        for i in range(9):
            arm60, arm80 = experiment.ARMS[i], experiment.ARMS[9 + i]
            if arm60.removeprefix("s60-") != arm80.removeprefix("s80-"):
                raise ValueError("paired decoder identities do not align")
            n = complete["shots"]
            gain_lo, gain_hi = interval(int(gains[i]), n, .025)
            loss_lo, loss_hi = interval(int(losses[i]), n, .025)
            rows.append(dict(case=case, p=p, arm=arm60.removeprefix("s60-"), shots=n,
                errors_60=complete["counts"][i][0], errors_80=complete["counts"][9+i][0],
                repairs=int(gains[i]), new_failures=int(losses[i]),
                difference=(losses[i]-gains[i])/n, difference_lo95=loss_lo-gain_hi,
                difference_hi95=loss_hi-gain_lo))
            if complete["counts"][9+i][0] - complete["counts"][i][0] != losses[i]-gains[i]:
                raise ValueError("paired outcomes differ from marginal totals")
    path = root / "bb144-budget-paired.csv"
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    os.replace(temporary, path)
    atomic(root / "bb144-budget-paired-receipt.json",
           dict(status="passed", points=len(rows), table_sha256=digest(path),
                source_sha256=digest(Path(__file__)),
                results_receipt_sha256=digest(root/"bb144-results-receipt.json")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    sub = parser.add_subparsers(dest="mode", required=True)
    worker = sub.add_parser("worker")
    worker.add_argument("case", type=int)
    worker.add_argument("lane", type=int)
    worker.add_argument("lanes", type=int)
    worker.add_argument("--max-blocks", type=int)
    audit = sub.add_parser("audit")
    audit.add_argument("task", type=int)
    report = sub.add_parser("report")
    report.add_argument("--final", action="store_true")
    sub.add_parser("monitor")
    args = parser.parse_args()
    if args.mode == "worker":
        base.worker(args.root, args.case, args.lane, args.lanes, args.max_blocks)
    elif args.mode == "audit":
        base.audit_lane(args.root, *divmod(args.task, base.AUDIT_LANES))
    elif args.mode == "monitor":
        import time
        while not base.report(args.root):
            time.sleep(60)
    else:
        done = base.report(args.root, final=args.final)
        if args.final:
            paired_report(args.root)
        print("all rates reached target" if done else "sampling", flush=True)


if __name__ == "__main__":
    main()
