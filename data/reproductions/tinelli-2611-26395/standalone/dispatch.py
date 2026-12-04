"""Materialize and execute fixed-size paired screen or confirmation jobs."""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys

BLOCK = 64
SAMPLE_COUNTS = {"screen": 256, "confirm": 1024}
ANCHORS = {"bb72": 3, "color": 8, "surface": 13}
VIEWS = ("aggregate128", "depth32")
FAMILIES = ("bp", "obp")


def arm_id(family, paths, weight, view):
    depth = 128 // paths if view == "aggregate128" else 32
    return f"{family}-k{paths}-w{weight}-t{depth}"


def seal(path, content):
    if path.exists():
        if path.read_text() != content:
            raise ValueError(f"dispatch identity changed: {path}")
    else:
        path.write_text(content)


def prepare(root, phase):
    choices = {}
    if phase == "confirm":
        with (root / "choices.csv").open(newline="") as stream:
            for row in csv.DictReader(stream):
                key = row["code"], row["view"], row["family"]
                if key in choices:
                    raise ValueError(f"duplicate selection: {key}")
                choices[key] = row["arm"]
        if set(choices) != {(c, v, f) for c in ANCHORS for v in VIEWS for f in FAMILIES}:
            raise ValueError("one frozen affine choice per circuit, view and family required")
    with (root / "selection.csv").open(newline="") as stream:
        inputs = list(csv.DictReader(stream))
    if len(inputs) != 14 or {int(row["case"]) for row in inputs} != set(range(14)):
        raise ValueError("incomplete Tinelli source grid")
    table = io.StringIO()
    writer = csv.writer(table, lineterminator="\n")
    writer.writerow(("case", "arm", "first_block", "stop_block"))
    design = []
    for row in inputs:
        case, code = int(row["case"]), row["code"]
        if phase == "screen" and ANCHORS[code] != case:
            continue
        jobs = set()
        for view in VIEWS:
            for family in FAMILIES:
                baseline = arm_id(family, 1, 0, view)
                affine = [arm_id(family, k, w, view) for k in (4, 16) for w in (2, 4, 6)]
                if phase == "confirm":
                    selected = choices[code, view, family]
                    if selected not in affine:
                        raise ValueError(f"invalid selection for {code}/{view}/{family}: {selected}")
                    affine = [selected]
                for arm in [baseline, *affine]:
                    jobs.add(arm)
                    design.append(dict(case=case, code=code, p=float(row["p"]), view=view,
                                       family=family, arm=arm, baseline=baseline, control=arm == baseline))
        blocks = SAMPLE_COUNTS[phase] // BLOCK
        for arm in sorted(jobs):
            for start in range(0, blocks, 2):
                writer.writerow((case, arm, start, min(start + 2, blocks)))
    seal(root / f"{phase}-design.json", json.dumps(design, indent=2) + "\n")
    if phase == "screen":
        expected = [{k: r[k] for k in ("code", "view", "family", "arm")} for r in design if not r["control"]]
        seal(root / "expected-candidates.json", json.dumps(expected, indent=2) + "\n")
    seal(root / f"{phase}-tasks.csv", table.getvalue())


def work(root, phase, task):
    with (root / f"{phase}-tasks.csv").open(newline="") as stream:
        tasks = list(csv.DictReader(stream))
    if task < 0 or task >= len(tasks):
        raise ValueError("task outside frozen grid")
    row = tasks[task]
    for block in range(int(row["first_block"]), int(row["stop_block"])):
        subprocess.run([sys.executable, str(Path(__file__).with_name("runner.py")), str(root),
                        row["case"], phase, row["arm"], str(block), "--shots", str(BLOCK)], check=True)


def submit(root, phase, interpreter, worker):
    import fcntl

    with (root / "dispatch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        subprocess.run(["sha256sum", "--quiet", "-c", "inputs.sha256"], cwd=root, check=True)
        prepare(root, phase)
        receipt = root / f"{phase}-job.json"
        table = root / f"{phase}-tasks.csv"
        identity = hashlib.sha256(table.read_bytes()).hexdigest()
        choices_hash = hashlib.sha256((root / "choices.csv").read_bytes()).hexdigest() if phase == "confirm" else None
        worker_hash = hashlib.sha256(worker.read_bytes()).hexdigest()
        if receipt.exists():
            saved = json.loads(receipt.read_text())
            if (saved["tasks_sha256"] != identity or saved["choices_sha256"] != choices_hash or
                    saved.get("worker_sha256", worker_hash) != worker_hash):
                raise ValueError("existing job used a different task table")
            print(receipt.read_text())
            return
        count = len(table.read_text().splitlines()) - 1
        args = ["sbatch", "--parsable", "--account=pfisterlab", "--partition=common,scavenger",
                f"--array=0-{count - 1}%96", "--cpus-per-task=1", "--mem=3G", "--time=01:00:00",
                "--requeue", f"--job-name=nb-aSCED-{phase}", f"--chdir={root}",
                f"--output={root}/logs/{phase}-%A_%a.log", str(worker),
                str(root), phase, str(interpreter)]
        job = subprocess.check_output(args, text=True).strip().split(";")[0]
        seal(receipt, json.dumps(dict(job=job, tasks=count, tasks_sha256=identity,
                                      choices_sha256=choices_hash, worker_sha256=worker_hash), indent=2) + "\n")
        print(receipt.read_text())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "work", "submit"))
    parser.add_argument("root", type=Path)
    parser.add_argument("phase", choices=("screen", "confirm"))
    parser.add_argument("task", nargs="?", type=int)
    parser.add_argument("--worker", type=Path, default=Path(__file__).resolve().with_name("worker.sh"))
    args = parser.parse_args()
    root = args.root.resolve()
    if args.command == "work":
        work(root, args.phase, args.task)
    elif args.command == "submit":
        submit(root, args.phase, sys.executable, args.worker.resolve())
    else:
        prepare(root, args.phase)
