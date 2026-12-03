#!/usr/bin/env python3
"""Run fixed-shot X and Z circuit memories with the archived PriorTilt controls."""

import argparse
import csv
import math
from pathlib import Path
import sys

from code_capacity import module, read, sha, write


SOURCE = "data/reproductions/priortilt-2611-13373"
PLAN = "prior-plan.json"
NOISE_SEED = 2612032026
BASES = ("x", "z")


def original_runner(root):
    frozen = root / "prior-frozen"
    directory = frozen / SOURCE
    sys.path.insert(0, str(frozen / "src"))
    run = module("run", directory / "run.py")
    original = run.load()
    parallel = module("_prior_precision_parallel", directory / "parallel.py")
    return run, parallel, original


def freeze(root):
    run, _, original = original_runner(root)
    reference = run.ROOT / "comparison.csv"
    with reference.open(newline="") as stream:
        rows = {row["point"]: row for row in csv.DictReader(stream)}
    highest_rates = {
        code: sorted({job["p"] for job in original["jobs"] if job["code"] == code})[-limit:]
        for code, limit in (("BB144", 2), ("BB70", 1), ("GB102", 1))
    }
    cohorts, tasks, models = [], [], {}
    for job in original["jobs"]:
        if job["p"] not in highest_rates[job["code"]]:
            continue
        row = rows[job["id"]]
        budgets = {basis: 4 * int(row[f"{basis}_shots"]) for basis in BASES}
        if sum(budgets[b] * float(row[f"{b}_mean_decode_ms"]) / 1000 for b in BASES) > 20_000:
            continue
        identifier = f"{job['code']}/{job['p']}"
        if identifier not in models:
            models[identifier] = {basis: run.case_model(job, basis)[1].execution_sha256 for basis in BASES}
        cohorts.append({"job": job, "shots": budgets, "models": models[identifier], "original": row})
    # Shared start/seed and chunk extent preserve physical pairing where the bases overlap.
    for cohort_index, cohort in enumerate(cohorts):
        for basis, count in cohort["shots"].items():
            job = cohort["job"]
            related = [other for other in cohorts if (other["job"]["code"], other["job"]["p"]) ==
                       (job["code"], job["p"])]
            maximum_ms = max(float(other["original"][f"{basis}_mean_decode_ms"]) for other in related)
            chunk = min(8192, max(128, 2 ** int(math.floor(math.log2(150_000 / maximum_ms)))))
            for start in range(0, count, chunk):
                tasks.append({"cohort": cohort_index, "basis": basis, "start": start, "batch": chunk,
                              "shots": min(chunk, count - start)})
    write(root / PLAN, {
        "schema": "workbench-priortilt-fixed-basis-v1",
        "source_plan_sha256": sha(run.ROOT / "plan.json"),
        "source_comparison_sha256": sha(reference),
        "selection": "Highest two rates of BB144, highest rates of BB70 and GB102, each at four times "
                     "its original X and Z denominator with a 20,000 estimated CPU-second point cap.",
        "noise_seed": NOISE_SEED, "cohorts": cohorts, "tasks": tasks,
    })
    print("PriorTilt", len(cohorts), len(tasks), sum(task["shots"] for task in tasks))


def run_task(root, index):
    plan_path = root / PLAN
    design = read(plan_path)
    task = design["tasks"][index]
    cohort = design["cohorts"][task["cohort"]]
    receipt = root / "prior-audits" / f"{index:05d}.json"
    if receipt.exists():
        saved = read(receipt)
        if (saved["task"] != task or saved["plan_sha256"] != sha(plan_path)
                or saved["marker_sha256"] != sha(root / saved["marker_path"])):
            raise ValueError("previous audit differs")
        return
    runner, parallel, original = original_runner(root)
    if sha(runner.ROOT / "plan.json") != design["source_plan_sha256"]:
        raise ValueError("frozen source plan differs")
    folder = root / "prior-ledgers" / f"{index:05d}"
    folder.mkdir(parents=True, exist_ok=True)
    for name, path in (("plan.json", plan_path), *[(name, runner.ROOT / name) for name in (
        "circuits", "source.json", "phase-schedules.json"
    )]):
        target = folder / name
        if not target.is_symlink():
            target.symlink_to(path)
        elif target.resolve() != path:
            raise ValueError(f"incorrect source link for {target}")
    start, shots, basis = task["start"], task["shots"], task["basis"]
    amended = {**original, "protocol": {**original["protocol"], "batch": task["batch"],
               "noise_seed": design["noise_seed"], "max_shots": start + shots, "target_errors": shots + 1}}
    parallel.initialize(amended, cohort["job"], cohort["models"], str(folder))
    _, _, marker = parallel.unit(basis, start)
    verified = parallel.checked_unit(basis, marker)
    meta = verified["meta"]
    if meta["start"] != start or meta["summary"]["shots"] != shots:
        raise ValueError("wrong fixed sample extent")
    write(receipt, {"point_id": cohort["job"]["id"], "task": task, "plan_sha256": sha(plan_path),
                    "marker_path": str(Path(marker).relative_to(root)), "marker_sha256": verified["marker_sha256"],
                    "ledger_sha256": meta["sha256"], "noise_sha256": meta["noise_sha256"],
                    "summary": meta["summary"]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    commands = parser.add_mutually_exclusive_group(required=True)
    commands.add_argument("--freeze", action="store_true")
    commands.add_argument("--index", type=int)
    args = parser.parse_args()
    if args.freeze:
        freeze(args.root.resolve())
    else:
        run_task(args.root.resolve(), args.index)


if __name__ == "__main__":
    main()
