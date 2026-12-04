"""Continue the qualified mixed-worker BB144 32-sweep run or audit it."""

from pathlib import Path
import shlex
import subprocess
import sys

root, python, code = map(Path, sys.argv[1:4])
audit_attempts = int(sys.argv[4]) if len(sys.argv) > 4 else 0
driver = code / "bb144_32_dispatch.py"
controller = Path(__file__).resolve()
coordinator = controller.with_suffix(".sh")

from bb144_32_dispatch import base, original


def submit(name, options, command):
    result = subprocess.run(
        ["sbatch", "--parsable", "-A", "pfisterlab", "-p", "common,scavenger", "--cpus-per-task=1",
         "--mem=3G", f"--job-name={name}", f"--output={root}/logs/{name}-%A-%a.log", *options, *map(str, command)],
        check=True, capture_output=True, text=True,
    )
    job = result.stdout.strip().split(";")[0]
    if not job.isdecimal():
        raise ValueError(result.stdout)
    with (root / "jobs.tsv").open("a") as file:
        print(name, job, sep="\t", file=file)
    print(name, job, flush=True)
    return job


def follow(job, next_attempt=0):
    submit("bb144-supervisor", [f"--dependency=afterany:{job}", "--time=00:20:00"],
           [coordinator, root, python, code, controller, str(next_attempt)])


if not (root / "extended" / "pilot-audit.json").is_file():
    raise ValueError("the extended BB144 pilot must pass before a production submission")

if all((original.phase(root, case) / "complete.json").is_file() for case in range(len(original.RATES))):
    missing = [case * base.AUDIT_LANES + lane for case in range(len(original.RATES))
               for lane in range(base.AUDIT_LANES)
               if not (original.phase(root, case) / "audits" / f"{lane:02d}.json").is_file()]
    if missing:
        if audit_attempts >= 5:
            raise RuntimeError("the 32-sweep audit did not finish in five waves")
        directory = original.phase(root, 0)
        shards = code / "bb144_32_audit_shards.py"
        prefix_auditor = next((code / name for name in ("bb144_32_prefix_extend.py", "bb144_32_preaudit.py")
                               if (code / name).is_file()), None)
        tasks = missing
        if (shards.is_file() and max(missing) < base.AUDIT_LANES and audit_attempts < 4
                and all((directory / "preaudits-next" / f"{lane:02d}.json").is_file() for lane in missing)):
            from bb144_32_audit_shards import SHARDS
            remaining = [lane * SHARDS + piece for lane in missing for piece in range(SHARDS)
                         if not (directory / "audit-shards" / f"{lane:02d}-{piece}.json").is_file()]
            mode, tasks = ("shard", remaining) if remaining else ("reduce", missing)
            command = shlex.join(map(str, [python, shards, mode, root]))
        else:
            command = (shlex.join(map(str, [python, prefix_auditor, "audit", root]))
                       if prefix_auditor else shlex.join(map(str, [python, driver, root, "audit"])))
        task_ids = ",".join(map(str, tasks))
        job = submit("bb144-audit", [f"--array={task_ids}%320", "--time=08:00:00", "--requeue"],
                     ["--wrap", f"exec {command} $SLURM_ARRAY_TASK_ID"])
        follow(job, audit_attempts + 1)
    else:
        command = shlex.join([str(python), str(driver), str(root), "report"])
        submit("bb144-final", ["--time=01:30:00"], ["--wrap", f"exec {command}"])
else:
    job = submit("bb144-sample", ["--array=0-379%376", "--time=08:00:00", "--time-min=00:25:00",
                                 "--signal=B:USR1@90", "--requeue"],
                 [code / "bb144-worker.sh", root, python, driver])
    follow(job)
