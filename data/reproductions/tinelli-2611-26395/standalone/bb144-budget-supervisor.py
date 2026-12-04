"""Submit another sample wave or audited reduction for the BB144 campaign."""
import json
from pathlib import Path
import shlex
import subprocess
import sys

root, python, code = map(Path, sys.argv[1:4])
audit_attempts = int(sys.argv[4]) if len(sys.argv) > 4 else 0
driver = code / "bb144_budget_dispatch.py"
worker = code / "bb144-worker.sh"
controller = shlex.join(map(str, [python, Path(__file__).resolve(), root, python, code]))


def submit(name, options, command):
    result = subprocess.run(
        ["sbatch", "--parsable", "-A", "pfisterlab", "-p", "common,scavenger",
         "--cpus-per-task=1", "--mem=2G", f"--job-name={name}",
         f"--output={root}/logs/{name}-%A-%a.log", *options, *map(str, command)],
        check=True, capture_output=True, text=True,
    )
    job = result.stdout.strip().split(";")[0]
    if not job.isdecimal():
        raise ValueError(result.stdout)
    with (root / "jobs.tsv").open("a") as file:
        print(name, job, sep="\t", file=file)
    print(name, job, flush=True)
    return job


(root / "logs").mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(code))
import bb144_budget_dispatch as budgets
from run import digest

dispatch = budgets.base
extended = root / "extended"
enable = extended / "production-enabled.json"
if enable.is_file():
    driver = code / "bb144_budget_extended_dispatch.py"
    expected = dict(status="passed", dispatcher_sha256=digest(driver),
                    variant_sha256=digest(extended / "variant.json"),
                    pilot_sha256=digest(extended / "pilot-audit.json"))
    if json.loads(enable.read_text()) != expected:
        raise ValueError("the production certificate differs from its audited pilot")

directories = [dispatch.experiment.phase(root, case) for case in range(len(dispatch.experiment.RATES))]
if all((directory / "complete.json").is_file() for directory in directories):
    missing = []
    for case, directory in enumerate(directories):
        for lane in range(dispatch.AUDIT_LANES):
            if not (directory / "audits" / f"{lane:02d}.json").exists():
                missing.append(case * dispatch.AUDIT_LANES + lane)
    if missing:
        if audit_attempts >= 5:
            raise RuntimeError("audit incomplete after five waves")
        command = shlex.join(map(str, [python, driver, root, "audit"]))
        tasks = missing
        shards = code / "bb144_budget_audit_shards.py"
        if enable.is_file() and shards.is_file() and min(missing) < dispatch.AUDIT_LANES and audit_attempts < 4:
            other_cases = [task for task in missing if task >= dispatch.AUDIT_LANES]
            if other_cases:
                tasks = other_cases
            else:
                from bb144_budget_audit_shards import SHARDS
                remaining = [lane * SHARDS + piece for lane in missing for piece in range(SHARDS)
                             if not (directories[0] / "audit-shards" / f"{lane:02d}-{piece}.json").is_file()]
                mode, tasks = ("shard", remaining) if remaining else ("reduce", missing)
                command = shlex.join(map(str, [python, shards, mode, root]))
        task_ids = ",".join(map(str, tasks))
        audit = submit("bb144-budget-audit", [f"--array={task_ids}%320", "--time=08:00:00", "--requeue"],
                       ["--wrap", f"exec {command} $SLURM_ARRAY_TASK_ID"])
        submit("bb144-budget-supervisor", [f"--dependency=afterany:{audit}", "--time=00:20:00"],
               ["--wrap", f"{controller} {audit_attempts + 1}"])
    else:
        submit("bb144-budget-final", ["--time=08:00:00", "--requeue"],
               ["--wrap", f'exec "{python}" "{driver}" "{root}" report --final'])
else:
    sample = submit("bb144-budget-sample", ["--array=0-379%376", "--time=08:00:00", "--time-min=00:25:00",
                                     "--signal=B:USR1@90", "--requeue"],
                    [worker, root, python, driver])
    submit("bb144-budget-supervisor", [f"--dependency=afterany:{sample}", "--time=00:20:00"],
           ["--wrap", controller])
