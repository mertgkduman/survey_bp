"""Keep qualified rates sampling and independently audit each completed prefix."""

import argparse
from pathlib import Path
import subprocess
import time

from bb72_continuation import claim, load_if_present
from factorial import read_json
from run import atomic, cases
from width50 import HERE, TARGET, phase
from width50_audit import LANES, report

WORKERS = (64, 32, 20, 8, 28, 16, 8, 4, 3, 28, 16, 8, 4, 3)
QUALIFY_ORDER = (13, 8, 12, 7, 3, 11, 6, 2, 10, 5, 1, 9, 4, 0)
MAX_STALLED_WORK_ARRAYS = 3


def submit(root, python, mode, case, array=None):
    time_limits = {"qualify": "03:00:00", "work": "02:00:00", "audit": "08:00:00"}
    log = root / "logs" / f"{mode}-{case:02d}-%A_%a.log"
    args = ["sbatch", "--parsable", "--partition=common", "--cpus-per-task=1", "--mem=3G",
            "--time=" + time_limits[mode], f"--job-name=width50-{mode}", "--output", str(log)]
    if array is not None:
        args.extend(("--array", array))
    args.extend([str(HERE / "width50_worker.sh"), str(root), str(python), mode, str(case)])
    return subprocess.check_output(args, text=True).strip().split(";")[0]


def write_progress(root, menus=(), selected=None):
    receipt = load_if_present(root / "width50-audited.json", {"cases": {}})
    lines = ["# Tinelli width measurements through K=256", "",
             "| Circuit | Physical p | New shared shots | Logical errors by increasing width | Status |",
             "|---|---:|---:|---|---|"]
    for case, (code, p) in enumerate(cases()):
        if selected is not None and case not in selected:
            continue
        directory = phase(root, case)
        manifest = read_json(directory / "manifest.json")
        last = load_if_present(directory / "complete.json", None)
        pending = load_if_present(directory / "progress.json", None)
        measure = last or pending or {"counts": manifest["prior_counts"], "new_shots": 0}
        if str(case) in receipt["cases"]:
            state = "audited"
        elif last:
            checked = sum((directory / "audits" / f"{lane:02}.json").exists() for lane in range(LANES))
            state = f"target reached, {checked}/{LANES} audit lanes complete"
        elif (directory / "capped.json").exists():
            state = "shot cap reached"
        else:
            state = "sampling" if (directory / "qualification.json").exists() else "qualifying"
        lines.append(f"| {code} | {p:g} | {measure['new_shots']:,} | "
                     f"{', '.join(str(x[0]) for x in measure['counts'])} | {state} |")
    lines.extend(["", f"Target is {TARGET} wrong logical predictions per width.", "", *menus])
    dest = root / "WIDTH50-PROGRESS.md"
    pending_file = dest.with_suffix(".tmp")
    pending_file.write_text("\n".join(lines) + "\n")
    pending_file.replace(dest)


def supervise(root, python, selected=None):
    order = tuple(case for case in QUALIFY_ORDER if selected is None or case in selected)
    case_keys = {str(case) for case in order}
    (root / "logs").mkdir(exist_ok=True)
    lock = claim(root / "supervisor.lock")
    if lock is None:
        raise ValueError("a width supervisor already owns the campaign")
    with lock:
        state_file = root / "jobs.json"
        jobs = load_if_present(state_file, {})
        while True:
            active = set(subprocess.check_output(["squeue", "-h", "--me", "-o", "%F"], text=True).split())
            menus, ready, capped = [], 0, 0
            for case in order:
                directory = phase(root, case)
                stamp = f"{case:02}"
                stop = directory / "complete.json"
                if (directory / "capped.json").exists():
                    capped += 1
                    continue
                missing = [i for i in range(LANES) if not (directory / "audits" / f"{i:02}.json").exists()]
                if stop.exists() and not missing:
                    ready += 1
                    continue
                if stop.exists():
                    mode = "audit"
                    array = ",".join(map(str, missing)) + "%16"
                elif (directory / "qualification.json").exists():
                    mode = "work"
                    array = f"0-{WORKERS[case]-1}"
                else:
                    mode, array = "qualify", None
                case_jobs = jobs.setdefault(stamp, {})
                record = case_jobs.setdefault(mode, [])
                if record and record[-1] in active:
                    continue
                if mode == "work":
                    head = load_if_present(directory / "progress.json", {"blocks": 0})["blocks"]
                    stalls = case_jobs.get("work_stalls", 0) + 1 if head == case_jobs.get("work_head") else 0
                    if stalls >= MAX_STALLED_WORK_ARRAYS:
                        menus.append(f"{case} stopped after {stalls} work arrays without checkpoint progress")
                        continue
                    case_jobs.update(work_head=head, work_stalls=stalls)
                elif len(record) >= 2:
                    menus.append(f"{case} exhausted {mode} retries")
                    continue
                job = submit(root, python, mode, case, array)
                record.append(job)
                atomic(state_file, jobs)
                print("dispatched", case, mode, job, flush=True)
            csv_receipt = load_if_present(root / "width50-audited.json", {"cases": {}})
            if len(case_keys.intersection(csv_receipt["cases"])) != ready:
                report(root)
            write_progress(root, menus, selected=order)
            if ready + capped + len(menus) == len(order):
                if ready != len(order):
                    raise SystemExit("one or more points stopped before a completed audit")
                return
            time.sleep(45)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("python", type=Path)
    parser.add_argument("--case", dest="selected", action="append", type=int, choices=range(len(cases())))
    supervise(**vars(parser.parse_args()))
