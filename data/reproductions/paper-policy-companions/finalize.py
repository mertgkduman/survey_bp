"""Continue missing results once the main arrays drain, then publish the merged audit."""
import argparse
from pathlib import Path
import shlex
import subprocess
import sys

from campaign import bundles, freeze, launch, write
from design import REPO, digest, merge_cases, read
from report import generate


def plan_remaining(roots, output, samples):
    base, *more = roots
    cases = {c["id"]: c for c in read(base / "plan.json")["cases"]}
    for origin in more:
        merge_cases(cases, read(origin / "plan.json")["cases"])
    combined = list(cases.values())
    serial = next((p for p in more if "serial-261125" in p.name), None)
    freeze(output)
    code = read(output / "plan.json")
    pending = {"cpu": [], "gpu": []}
    for index, case in enumerate(combined):
        missing = []
        for method, lane in case["routes"]:
            devices = ("cpu", "gpu") if lane == "gpu" else ("cpu",)
            origins = roots[roots.index(serial):] if method == "mbbp" and serial else roots
            # Require one internally paired run when both hardware routes apply.
            for origin in origins:
                prefix = origin / "results" / case["id"] / method
                files = [prefix / f"{device}-complete.json" for device in devices]
                if all(f.exists() and read(f)["controls"]["cap"] <= case["budget"] for f in files):
                    break
            else:
                pending[lane].append([index, method])
                missing.append([method, lane])
        case["routes"] = missing
        case["proposal_ceiling"] = min(32, case["budget"])
    for name in ("cpu", "gpu"):
        pending[name] = bundles(pending[name], 6)
    pending["paired"] = pending["gpu"]
    write(output / "plan.json", code | {"cases": combined, "work": pending, "parent_sha256": digest(base / "plan.json")})
    (output / "samples").symlink_to(samples, target_is_directory=True)
    write(output / "parent.json", {"roots": list(map(str, roots)),
                                  "bundles": {k: len(v) for k, v in pending.items()}})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, action="append", required=True)
    parser.add_argument("--remaining", type=Path, required=True)
    parser.add_argument("--samples", type=Path, required=True)
    parser.add_argument("--publish", type=Path, required=True)
    args = parser.parse_args()
    roots = [p.resolve() for p in args.root]
    output = args.remaining.resolve()
    if not (output / "parent.json").exists():
        plan_remaining(roots, output, args.samples.resolve())
    if not any(read(output / "parent.json")["bundles"].values()):
        generate(roots[0], args.publish, roots[1:])
        return
    launch(output)
    marker = output / "publish-job.json"
    if marker.exists():
        return
    dep = read(output / "dispatch.json")["collect"]["id"]
    driver = Path(__file__).with_name("report.py")
    command = [sys.executable, str(driver), "--root", str(roots[0]), "--publish", str(args.publish)]
    for root in (*roots[1:], output):
        command.extend(("--supplement", str(root)))
    argv = ["sbatch", "--parsable", "-A", "pfisterlab", "-p", "common,scavenger", "-c", "4",
            "--mem=24G", "-t", "05:00:00", "-J", "paper-policy-final-report", "--chdir", str(REPO),
            f"--dependency=afterany:{dep}", f"--output={output}/logs/report-%j.log", "--wrap", shlex.join(command)]
    result = subprocess.check_output(argv, text=True).strip()
    write(marker, {"id": result.split(";")[0], "argv": argv})
    print("Final report", result, flush=True)


if __name__ == "__main__":
    main()
