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
         "--cpus-per-task=1", "--mem=4G", f"--job-name={name}",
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
                missing.append(str(case * dispatch.AUDIT_LANES + lane))
    if missing:
        if audit_attempts >= 3:
            raise RuntimeError("audit incomplete after three waves")
        audit = submit("bb144-budget-audit", [f"--array={','.join(missing)}%320", "--time=08:00:00", "--requeue"],
                       ["--wrap", f'exec "{python}" "{driver}" "{root}" audit $SLURM_ARRAY_TASK_ID'])
        submit("bb144-budget-supervisor", [f"--dependency=afterany:{audit}", "--time=00:20:00"],
               ["--wrap", f"{controller} {audit_attempts + 1}"])
    else:
        submit("bb144-budget-final", ["--time=01:00:00"], ["--wrap", f'exec "{python}" "{driver}" "{root}" report --final'])
else:
    sample = submit("bb144-budget-sample", ["--array=0-379%376", "--time=08:00:00", "--time-min=00:25:00",
                                     "--signal=B:USR1@90", "--requeue"],
                    [worker, root, python, driver])
    submit("bb144-budget-supervisor", [f"--dependency=afterany:{sample}", "--time=00:20:00"],
           ["--wrap", controller])
