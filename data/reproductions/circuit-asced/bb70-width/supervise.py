"""Submit, resume and collect the qualified BB70 width campaign."""

import argparse
from os import environ
from pathlib import Path
import subprocess
import time

from bb70_audit import report
from bb144_mixed import read
from bb72_continuation import claim, load_if_present
from bb70_campaign import AUDIT_LANES, CASES, EXACT_LANES, HERE, MODELS, TARGET, WIDTHS, folder
from run import atomic

WORKERS = (16, 16, 12, 12, 10, 10, 8, 8)
ORDER = (6, 7, 4, 5, 2, 3, 0, 1)
STALLED_RETRIES = 3


def submit(root, python, case, mode, tasks=None):
    duration = {"qualify": "00:30:00", "work": "02:00:00", "exact": "03:00:00", "audit": "12:00:00"}
    args = ["sbatch", "--parsable", "--account=pfisterlab", "--partition=common,scavenger",
            "--cpus-per-task=1", "--mem=5G", f"--time={duration[mode]}",
            f"--job-name=bb70-width-{mode}", "--output", str(root / "logs" / f"{mode}-{case:02d}-%A_%a.log")]
    if tasks:
        args.append(f"--array={tasks}")
    worker = environ.get("BB70_WIDTH_WORKER", str(HERE / "worker.sh"))
    args.extend((worker, str(root), str(python), mode, str(case)))
    return subprocess.check_output(args, text=True).strip().split(";")[0]


def progress(root, failures=()):
    verified = load_if_present(root / "results-receipt.json", {"cases": {}})["cases"]
    lines = ["# BB70 circuit aSCED through K=256", "",
             "| Basis | Physical p | Shared conditional draws | Binary logical errors by width | "
             "Mixed logical errors by width | Run status |",
             "| --- | ---: | ---: | --- | --- | --- |"]
    for case, (basis, p) in enumerate(CASES):
        dest = folder(root, case)
        stop = load_if_present(dest / "stop.json", None)
        summary = stop or load_if_present(dest / "progress.json", None)
        gate = (dest / "qualification.json").is_file()
        exact = len(list((dest / "exact").glob("[0-9][0-9].json")))
        audits = len(list((dest / "audit").glob("[0-9][0-9].json")))
        state = "qualifying"
        if gate:
            state = f"sampling, exact {exact}/{EXACT_LANES}"
        if stop:
            state = f"{stop['status']}, audit {audits}/{AUDIT_LANES}, exact {exact}/{EXACT_LANES}"
        if str(case) in verified:
            state = "audited " + stop["status"]
        counts = summary["counts"] if summary else [["—"] * len(WIDTHS) for _ in MODELS]
        if summary:
            counts = [[cell[0] for cell in row] for row in counts]
        strings = [" / ".join(map(str, m)) for m in counts]
        draws = summary["shots"] if summary else 0
        lines.append(f"| {basis} | {p:g} | {draws:,} | {strings[0]} | {strings[1]} | {state} |")
    lines.extend(("", f"Widths {', '.join(map(str, WIDTHS))}. Target {TARGET} logical errors per arm.",
                  "", *failures))
    output = root / "PROGRESS.md"
    temporary = output.with_suffix(".tmp")
    temporary.write_text("\n".join(lines) + "\n")
    temporary.replace(output)


def supervise(root, python, dispatch_only=False):
    (root / "logs").mkdir(exist_ok=True)
    lock = claim(root / "supervisor.lock")
    if lock is None:
        raise ValueError("another supervisor is already running")
    with lock:
        jobfile = root / "jobs.json"
        jobs = load_if_present(jobfile, {})
        while True:
            active = set(subprocess.check_output(["squeue", "--me", "-h", "-o", "%F"], text=True).split())
            failures = []
            complete = 0
            for case in ORDER:
                dest = folder(root, case)
                stamp = f"{case:02d}"
                record = jobs.setdefault(stamp, {})
                gate = (dest / "qualification.json").exists()
                stopped = (dest / "stop.json").exists()
                exact = [i for i in range(EXACT_LANES) if not (dest / "exact" / f"{i:02d}.json").exists()]
                audits = [i for i in range(AUDIT_LANES) if not (dest / "audit" / f"{i:02d}.json").exists()]
                if stopped and not exact and not audits:
                    complete += 1
                    continue
                pending = []
                if not gate:
                    pending.append(("qualify", None, 0))
                else:
                    if exact:
                        pending.append(("exact", ",".join(map(str, exact)) + "%3", EXACT_LANES - len(exact)))
                    if stopped and audits:
                        pending.append(("audit", ",".join(map(str, audits)) + "%16", AUDIT_LANES - len(audits)))
                    if not stopped:
                        head = load_if_present(dest / "progress.json", {"blocks": 0})["blocks"]
                        pending.append(("work", f"0-{WORKERS[case]-1}", head))
                case_fail = []
                for mode, tasks, head in pending:
                    history = record.setdefault(mode, [])
                    if history and history[-1]["job"] in active:
                        continue
                    last = history[-1] if history else {}
                    stalls = last.get("stalls", -1) + 1 if last.get("head", 0) == head else 0
                    if stalls >= STALLED_RETRIES:
                        case_fail.append(mode)
                        continue
                    job = submit(root, python, case, mode, tasks)
                    history.append(dict(job=job, head=head, stalls=stalls))
                    atomic(jobfile, jobs)
                    print("dispatched", case, mode, job, flush=True)
                if case_fail:
                    failures.append(f"Case {stamp} needs a scheduler retry review for {' and '.join(case_fail)}.")
            previous = load_if_present(root / "results-receipt.json", {"cases": {}})
            if complete != len(previous["cases"]):
                report(root)
                subprocess.run([str(python), str(HERE / "plot.py"), str(root)], check=True)
            progress(root, failures)
            if dispatch_only:
                return
            if complete == len(CASES):
                print("All eight cases independently audited.", flush=True)
                return
            if failures and not any(item["job"] in active for case in jobs.values()
                                    for history in case.values() for item in history):
                # A job submitted in this pass is absent from the preceding snapshot.
                current = set(subprocess.check_output(["squeue", "--me", "-h", "-o", "%F"],
                                                      text=True).split())
                if not any(history[-1]["job"] in current for case in jobs.values()
                           for history in case.values() if history):
                    raise SystemExit("Some cases require a retry review. See PROGRESS.md and jobs.json.")
            time.sleep(45)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("python", type=Path)
    parser.add_argument("--dispatch-only", action="store_true")
    args = parser.parse_args()
    supervise(args.root, args.python, dispatch_only=args.dispatch_only)
