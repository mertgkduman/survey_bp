"""Launch the longer BB144 campaigns after the 32-sweep result is audited."""

import csv
from getpass import getuser
from pathlib import Path
import shlex
import subprocess
import sys

import bb144_budgets as budgets
from bb144_budget_dispatch import base as dispatch
from bb144_mixed import ARMS, phase, read
from run import atomic, digest

root, original, python, code = map(Path, sys.argv[1:5])
self = Path(__file__).resolve()
study = code.parent.name


def submit(name, options, command):
    result = subprocess.run(["sbatch", "--parsable", "-A", "pfisterlab", "-p", "common,scavenger",
                             "--cpus-per-task=1", "--mem=3G", f"--job-name={name}",
                             f"--output={root}/logs/{name}-%A-%a.log", *options, *map(str, command)],
                            check=True, capture_output=True, text=True)
    job = result.stdout.strip().split(";")[0]
    if not job.isdecimal():
        raise ValueError(result.stdout)
    with (root / "jobs.tsv").open("a") as stream:
        print(name, job, sep="\t", file=stream)
    print(name, job, flush=True)
    return job


def parent_receipt():
    report = original / "bb144-results.csv"
    path = original / "bb144-results-receipt.json"
    receipt = read(path)
    if receipt["status"] != "passed" or receipt["table_sha256"] != digest(report):
        raise ValueError("the 32-sweep result differs from its audit receipt")
    with report.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    ids = {(case, arm) for case in range(len(budgets.RATES)) for arm in ARMS}
    if (len(rows) != len(ids) or {(int(row["case"]), row["arm"]) for row in rows} != ids
            or any(row["status"] != "audited" or int(row["logical_errors"]) < 10 for row in rows)
            or any(receipt["manifests"][str(case)] != digest(phase(original, case) / "manifest.json")
                   for case in range(len(budgets.RATES)))):
        raise ValueError("the 32-sweep report is missing an audited point")
    return digest(path)


def pilot_audit(case):
    counts = budgets.audit(root, case, 0, replay=True)
    dispatch.advance(root, case)
    event = budgets.event_path(root, case, 0)
    atomic(budgets.phase(root, case) / "pilot-audit.json",
           dict(status="passed", case=case, event_sha256=digest(event),
                logical_errors=counts[:, :, 0].sum(axis=0).tolist()))


def recover_parent():
    """Recover an exited controller using its original frozen source."""
    names = {"bb144-sample", "bb144-supervisor", "bb144-audit", "bb144-final"}
    jobs = [fields[1] for line in (original / "jobs.tsv").read_text().splitlines()
            if len(fields := line.split()) == 2 and fields[0] in names and fields[1].isdecimal()]
    running = subprocess.run(["squeue", "--noheader", "--user", getuser(), "--format", "%A"],
                             check=True, text=True, capture_output=True)
    if not set(jobs).intersection(running.stdout.split()):
        sources = original / "frozen" / "data" / "reproductions" / study / "standalone"
        env = f"{original}/frozen/src:{sources}"
        name = "bb144-32-supervisor.sh" if (original / "extended" / "pilot-audit.json").is_file() else "bb144-supervisor.sh"
        script = shlex.join([str(sources / name), str(original), str(python), str(sources)])
        child = submit("bb144-resume-original", ["--time=00:20:00"], ["--wrap", f"PYTHONPATH={env} exec {script}"])
        with (original / "jobs.tsv").open("a") as stream:
            print("bb144-supervisor", child, sep="\t", file=stream)


def gate():
    status = root / "launch.json"
    lock = dispatch.lock(root / "budget-launch.lock")
    if lock is None:
        return
    with lock:
        if status.is_file():
            return
        receiver = original / "bb144-results-receipt.json"
        if not receiver.is_file():
            recover_parent()
            submit("bb144-budget-gate", ["--begin=now+5minutes", "--time=00:08:00", "--mem=1G"],
                   ["--wrap", shlex.join([str(python), str(self), str(root), str(original), str(python), str(code)])])
            return
        binding = parent_receipt()
        for case in range(len(budgets.RATES)):
            decoder = budgets.Decoder(root, case)
            if decoder.binding != digest(budgets.phase(root, case) / "manifest.json"):
                raise ValueError("a longer-cap case differs from qualification")

        selector = "$SLURM_ARRAY_TASK_ID"
        pilot_cmd = shlex.join([str(python), str(code / "bb144_budgets.py"), str(root), "work"])
        pilot = submit("bb144-budget-pilot", ["--array=0-4", "--time=00:45:00"],
                       ["--wrap", f"{pilot_cmd} {selector} 0"])
        prefix = shlex.join([str(python), str(self), str(root), str(original), str(python), str(code)])
        audit = submit("bb144-budget-pilot-audit", ["--array=0-4", "--time=01:00:00", f"--dependency=aftercorr:{pilot}"],
                       ["--wrap", f"{prefix} audit {selector}"])
        launch = submit("bb144-budget-launch", ["--time=00:15:00", f"--dependency=afterok:{audit}"],
                        [code / "bb144-budget-supervisor.sh", root, python, code])
        submit("bb144-budget-monitor", ["--time=08:00:00", "--signal=B:USR1@90", "--requeue"],
               [code / "bb144-live.sh", python, code / "bb144_budget_dispatch.py", root, "monitor"])
        atomic(status, dict(parent_result_sha256=binding, pilot=pilot, audit=audit, production_controller=launch))


if len(sys.argv) > 5 and sys.argv[5] == "audit":
    pilot_audit(int(sys.argv[6]))
else:
    gate()
