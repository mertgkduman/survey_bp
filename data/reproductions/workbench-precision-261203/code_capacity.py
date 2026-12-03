#!/usr/bin/env python3
"""Freeze and run independent fixed-shot repeats of code-capacity results."""

import argparse
from collections import defaultdict
import gzip
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import sys


STUDIES = {
    "roffe": "roffe-2005-07016-bp",
    "mackay": "mackay-0304161-paper-rates",
    "yao": "yao-2312-10950-bpgd-completion",
    "panteleev": "panteleev-2012-04068-lifted-product",
}
PLAN = "code-capacity-plan.json"
HISTORICAL_KERNEL = "c57bd32de10b2c586671b50bdc454338def8dc51"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    if path.suffix == ".gz":
        with gzip.open(path, "rt") as stream:
            return json.load(stream)
    return json.loads(path.read_text())


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as stream:
        json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[name] = loaded
    spec.loader.exec_module(loaded)
    return loaded


def study_files(root, study):
    return root / "frozen" / "data" / "reproductions" / STUDIES[study]


def verify_implementation(root, source):
    for path, digest in source["implementation_sha256"].items():
        if sha(root / "frozen" / path) != digest:
            raise ValueError(f"historical implementation differs: {path}")
    if "software" in source:
        import numba
        import numpy
        import platform
        import scipy

        versions = {"numba": numba.__version__, "numpy": numpy.__version__,
                    "python": platform.python_version(), "scipy": scipy.__version__}
        if versions != source["software"]:
            raise ValueError(f"historical software differs: {versions}")


def seed_for(study, point_id, part):
    key = f"workbench-precision-261203/code-capacity/{study}/{point_id}/{part}"
    return int.from_bytes(hashlib.sha256(key.encode()).digest()[:4], "big")


def freeze(root):
    cohorts, tasks, sources = [], [], {}
    for study in STUDIES:
        directory = study_files(root, study)
        historical = directory / "plan.json"
        receipt = directory / ("verified.json.gz" if study == "panteleev" else "verified.json")
        original = read(historical)
        verify_implementation(root, original)
        verified = read(receipt)
        verify_digest = verified["plan_sha256"]
        if verify_digest != sha(historical):
            raise ValueError(f"original receipt does not bind {historical}")
        if study == "roffe":
            jobs = original["jobs"]
        elif study == "panteleev":
            jobs = [row["job"] for row in verified["points"]]
        else:
            jobs = module(f"_original_{study}", directory / "run.py").jobs(original)
        jobs_by_id = {job["id"]: job for job in jobs}
        candidates = defaultdict(list)
        for row in verified["points"]:
            job = jobs_by_id[row.get("id", row.get("job", {}).get("id"))]
            if not (1 <= row["failures"] <= 35 and .001 <= row["rate"] <= .93):
                continue
            n = min(20_000, max(768, 6 * row["shots"]))
            seconds = n * row["decode_ns"] / row["shots"] / 1e9
            # Cap individual point cost and require at least four times its old sample size.
            if n < 4 * row["shots"] or seconds > 1_800:
                continue
            candidates[(job.get("code", "lp1054"), job["arm"])].append((row, job, n, seconds))
        sources[study] = {"plan_sha256": sha(historical), "verification_sha256": sha(receipt)}
        for (code, _arm), group in sorted(candidates.items()):
            # Spread selected points across the transition while keeping original arms.
            chosen = []
            for band in (.005, .045, .25):
                best = min(group, key=lambda item: abs(math.log(item[0]["rate"] / band)))
                if best not in chosen:
                    chosen.append(best)
            for row, job, n, seconds in sorted(chosen, key=lambda item: item[1]["physical_p"]):
                point_id = job["id"]
                original_summary = row.get("directory", f"data/reproductions/{STUDIES[study]}/results/{point_id}")
                selected = {
                    "study": study, "point_id": point_id, "code": code, "original_job": job,
                    "original": {key: row[key] for key in (
                        "shots", "failures", "rate", "ci95_low", "ci95_high", "manifest_sha256"
                    )},
                    "original_summary": f"{original_summary}/summary.json",
                    "old_seconds_per_shot": row["decode_ns"] / row["shots"] / 1e9,
                    "shots": n,
                }
                if "controls" in row:
                    selected["controls"] = row["controls"]
                if "classical_block_errors" in row:
                    selected["original"]["classical_block_errors"] = row["classical_block_errors"]
                divisions = min(16, max(1, math.ceil(seconds / 120), math.ceil(n / 5000)))
                for part in range(divisions):
                    shots = n // divisions + (part < n % divisions)
                    seed = seed_for(study, point_id, part)
                    tasks.append({"cohort": len(cohorts), "part": part, "shots": shots, "seed": seed})
                cohorts.append(selected)
    if len({task["seed"] for task in tasks}) != len(tasks):
        raise ValueError("duplicate campaign seeds")
    write(root / PLAN, {"schema": "workbench-fixed-shot-code-capacity-v1",
                        "historical_kernel_revision": HISTORICAL_KERNEL,
                        "selection": (
                            "At most three original rates per code and arm, nearest measured rates "
                            "to .005, .045 and .25 on a log scale. Eligible old rates [.001,.93], "
                            "1 to 35 failures, at least 4× original shots under a 20,000-shot cap "
                            "and estimated 1,800 CPU seconds per point. "
                            "Budget is 6× original shots with a 768-shot floor and 20,000-shot cap."
                        ),
                        "sources": sources, "cohorts": cohorts, "tasks": tasks})
    for study in STUDIES:
        rows = [row for row in cohorts if row["study"] == study]
        print(study, len(rows), sum(row["shots"] for row in rows),
              round(sum(row["shots"] * row["old_seconds_per_shot"] for row in rows)))
    print("tasks", len(tasks))


def audit_standard(runner, directory, job, expected_manifest):
    summary_path = directory / "summary.json"
    manifest = directory / "manifest.json"
    summary = read(summary_path)
    ledger = runner.Ledger(directory, job)
    if (read(manifest) != expected_manifest
            or summary != {**ledger.summary(), "manifest_sha256": sha(manifest)}):
        raise ValueError(f"full ledger verification failed: {directory}")
    prepare = getattr(runner, "decoder_state", None) or runner.state
    state = prepare(job)
    for row in (ledger.first, ledger.last):
        actual = runner.event(state, row["shot"])
        fields = {key: value for key, value in row.items() if key != "decode_ns"}
        if {key: value for key, value in actual.items() if key != "decode_ns"} != fields:
            raise ValueError(f"deterministic shot replay failed: {directory}")
    return summary_path, summary


def run(root, index):
    campaign = read(root / PLAN)
    task = campaign["tasks"][index]
    cohort = campaign["cohorts"][task["cohort"]]
    study, shots = cohort["study"], task["shots"]
    original_path = study_files(root, study) / "plan.json"
    source = read(original_path)
    if sha(original_path) != campaign["sources"][study]["plan_sha256"]:
        raise ValueError("original plan changed")
    verify_implementation(root, source)
    identifier = f"{cohort['point_id']}-precision-{task['part']:03d}"
    job = {**cohort["original_job"], "id": identifier, "seed": task["seed"],
           "workers": 1, "max_shots": shots, "target_block_failures": shots + 1}
    receipt = root / "code-capacity-audits" / f"{index:05d}.json"
    if receipt.exists():
        saved = read(receipt)
        if (saved["task"] != task or saved["campaign_plan_sha256"] != sha(root / PLAN)
                or saved["summary_sha256"] != sha(root / saved["summary_path"])):
            raise ValueError(f"saved audit does not match frozen task: {receipt}")
        return
    if study == "panteleev":
        runner = module("_lp1054_precision", original_path.with_name("run.py"))
        runner.SEEDS["confirmation"] = task["seed"]
        plan = {**source, "protocol": {**source["protocol"], "max_shots": shots, "target_failures": shots + 1}}
        point = {**cohort["original_job"], "id": identifier}
        runner.evaluate(plan, point, "confirmation", cohort["controls"])
        summary = runner.evaluate(plan, point, "confirmation", cohort["controls"], audit=True)
        path = root / "frozen" / summary["directory"] / "summary.json"
        replay_checks = "validation of every row and deterministic replay of each chunk's endpoints"
    else:
        results = root / "code-capacity-ledgers" / study
        if study == "roffe":
            runner = module("_roffe_precision", original_path.parent.parent / "bp_study_runtime.py")
            directory = results / identifier
            directory.mkdir(parents=True, exist_ok=True)
            manifest = {"schema": "workbench-code-capacity-run-v1",
                        "campaign_plan_sha256": sha(root / PLAN), "job": job}
            manifest_path = directory / "manifest.json"
            if not manifest_path.exists():
                write(manifest_path, manifest)
            elif read(manifest_path) != manifest:
                raise ValueError(f"checkpoint manifest differs: {directory}")
            ledger = runner.Ledger(directory, job)
            stream = runner.batches(job, ledger.shots)
            try:
                for rows in stream:
                    ledger.commit(rows)
                    if ledger.complete:
                        break
            finally:
                stream.close()
            summary_path = directory / "summary.json"
            calculated = {**ledger.summary(), "manifest_sha256": sha(manifest_path)}
            if not summary_path.exists():
                write(summary_path, calculated)
            elif read(summary_path) != calculated:
                raise ValueError(f"terminal ledger differs: {directory}")
        else:
            runner = module(f"_{study}_precision", original_path.with_name("run.py"))
            runner.PLAN = root / PLAN
            runner.run(job, results)
            manifest = runner.manifest_for(job)
        path, summary = audit_standard(runner, results / identifier, job, manifest)
        replay_checks = "validation of full ledger and deterministic replay of first and last shots"
    if summary["shots"] != shots or summary["failures"] > shots:
        raise ValueError("incomplete fixed-shot sample")
    fields = ("shots", "failures", "counts", "iterations", "decode_ns", "directed_edge_updates",
              "graph_edges", "classical_block_errors", "manifest_sha256", "ledger_sha256")
    write(receipt, {"study": study, "point_id": cohort["point_id"], "task": task,
                    "campaign_plan_sha256": sha(root / PLAN),
                    "summary_path": str(path.relative_to(root)), "summary_sha256": sha(path),
                    "verification": replay_checks,
                    "summary": {key: summary[key] for key in fields if key in summary}})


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
        run(args.root.resolve(), args.index)


if __name__ == "__main__":
    main()
