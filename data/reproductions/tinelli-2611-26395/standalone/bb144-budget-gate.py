"""Launch the longer BB144 campaigns after the 32-sweep result is audited."""

import csv
from getpass import getuser
from pathlib import Path
import shlex
import subprocess
import sys

root, original, python, code = map(Path, sys.argv[1:5])
sys.path.insert(0, str(code))
import bb144_budgets as budgets
from bb144_budget_dispatch import base as dispatch
from bb144_mixed import ARMS, phase, read
from run import atomic, digest

self = Path(__file__).resolve()
study = code.parent.name
cases = range(len(budgets.RATES))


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
           dict(status="passed", case=case, event_sha256=digest(event), auditor_sha256=digest(self),
                manifest_sha256=digest(budgets.phase(root, case) / "manifest.json"),
                logical_errors=counts[:, :, 0].sum(axis=0).tolist()))


def active_jobs(directory, running):
    fields = (line.split() for line in (directory / "jobs.tsv").read_text().splitlines())
    return {entry[0] for entry in fields if len(entry) == 2 and entry[1] in running}


def recover_parent(running):
    names = {"bb144-sample", "bb144-supervisor", "bb144-audit", "bb144-final"}
    if not names.intersection(active_jobs(original, running)):
        sources = original / "frozen" / "data" / "reproductions" / study / "standalone"
        env = f"{original}/frozen/src:{sources}"
        rolling = original / "extended" / "rolling-v3" / "bb144-32-supervisor.sh"
        if rolling.is_file():
            script = shlex.join(map(str, [rolling, original, python, sources, rolling.with_suffix(".py")]))
        else:
            name = "bb144-32-supervisor.sh" if (original / "extended" / "pilot-audit.json").is_file() else "bb144-supervisor.sh"
            script = shlex.join(map(str, [sources / name, original, python, sources]))
        child = submit("bb144-resume-original", ["--time=00:20:00"], ["--wrap", f"PYTHONPATH={env} exec {script}"])
        with (original / "jobs.tsv").open("a") as stream:
            print("bb144-supervisor", child, sep="\t", file=stream)


def audited_pilot(case):
    directory = budgets.phase(root, case)
    path = directory / "pilot-audit.json"
    if not path.is_file():
        return False
    record = read(path)
    event = budgets.event_path(root, case, 0)
    if (record["status"] != "passed" or record["case"] != case or record["auditor_sha256"] != digest(self)
            or record["manifest_sha256"] != digest(directory / "manifest.json")
            or record["event_sha256"] != digest(event) or len(record["logical_errors"]) != len(budgets.ARMS)):
        raise ValueError("the audited pilot differs from its receipt")
    return True


def paired_final():
    path = root / "bb144-budget-paired-receipt.json"
    if not path.is_file():
        return False
    receipt = read(path)
    results_path = root / "bb144-results-receipt.json"
    results = read(results_path)
    if (receipt["status"] != "passed" or receipt["points"] != len(cases) * (len(budgets.ARMS) // 2)
            or receipt["table_sha256"] != digest(root / "bb144-budget-paired.csv")
            or receipt["results_receipt_sha256"] != digest(results_path)
            or results["status"] != "passed" or results["points"] != len(cases) * len(budgets.ARMS)
            or results["table_sha256"] != digest(root / "bb144-results.csv")):
        raise ValueError("the paired result differs from its audit receipt")
    return True


def gate():
    status = root / "launch.json"
    lock = dispatch.lock(root / "budget-launch.lock")
    if lock is None:
        return
    with lock:
        if paired_final():
            return
        prefix = shlex.join(map(str, [python, self, root, original, python, code]))
        queued = subprocess.run(["squeue", "--noheader", "--user", getuser(), "--format", "%i"],
                                check=True, text=True, capture_output=True)
        running = {job.split("_")[0] for job in queued.stdout.split()}
        submit("bb144-budget-gate", ["--begin=now+5minutes", "--time=00:08:00", "--mem=1G"], ["--wrap", prefix])
        if not (original / "bb144-results-receipt.json").is_file():
            recover_parent(running)
            return
        binding = parent_receipt()
        active = active_jobs(root, running)
        missing_audits = [case for case in cases if not audited_pilot(case)]
        if missing_audits:
            if active.intersection({"bb144-budget-pilot", "bb144-budget-pilot-audit"}):
                return
            missing_events = [case for case in missing_audits if not budgets.event_path(root, case, 0).with_suffix(".json").is_file()]
            if missing_events:
                pilot_cmd = shlex.join(map(str, [python, code / "bb144_budgets.py", root, "work"]))
                array = ",".join(map(str, missing_events))
                submit("bb144-budget-pilot", [f"--array={array}", "--time=00:45:00"],
                       ["--wrap", f"{pilot_cmd} $SLURM_ARRAY_TASK_ID 0"])
            else:
                array = ",".join(map(str, missing_audits))
                submit("bb144-budget-pilot-audit", [f"--array={array}", "--time=01:00:00"],
                       ["--wrap", f"{prefix} audit $SLURM_ARRAY_TASK_ID"])
            return
        if "bb144-budget-monitor" not in active and any(not (budgets.phase(root, case) / "complete.json").is_file() for case in cases):
            submit("bb144-budget-monitor", ["--time=08:00:00", "--signal=B:USR1@90", "--requeue"],
                   [code / "bb144-live.sh", python, code / "bb144_budget_dispatch.py", root, "monitor"])
        if not active.intersection({"bb144-budget-launch", "bb144-budget-supervisor", "bb144-budget-sample",
                                    "bb144-budget-audit", "bb144-budget-final"}):
            controller = shlex.join(map(str, [python, self.with_name("bb144-budget-supervisor.py"), root, python, code]))
            launch = submit("bb144-budget-launch", ["--time=00:20:00"], ["--wrap", controller])
            atomic(status, dict(parent_result_sha256=binding, production_controller=launch,
                                pilot_audits={str(case): digest(budgets.phase(root, case) / "pilot-audit.json") for case in cases}))


if __name__ == "__main__":
    if len(sys.argv) > 5 and sys.argv[5] == "audit":
        pilot_audit(int(sys.argv[6]))
    else:
        gate()
