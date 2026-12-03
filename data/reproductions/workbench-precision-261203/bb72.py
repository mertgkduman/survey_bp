#!/usr/bin/env python3
"""Extend the selected BeamSearch/RelayBP profiles and the full BP-SF factorial."""

import argparse
import fcntl
from copy import deepcopy
from collections import defaultdict
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from code_capacity import module, read, seed_for, sha, write


DIRECTORIES = {"fair": "fair-beam-relay-css-v2", "bpsf": "bb72-bpsf-factorial-v2"}
RATES = {"p050": 2048, "p080": 5120}
SHARD_SIZE = 256


def study_root(root, study):
    return root / f"{study}-frozen"


def original_runner(root, study):
    base = study_root(root, study)
    sys.path.insert(0, str(base / "src"))
    sys.path.insert(0, str(base / "scripts"))
    script = "run_fair_beam_relay_campaign.py" if study == "fair" else "run_bb72_bpsf_factorial_v2.py"
    return module(f"_{study}_precision", base / "scripts" / script)


def check_source(root, study):
    reference = study_root(root, study) / "reference"
    seal_path = reference / "seal.json"
    seal = read(seal_path)
    fields = seal.get("source_sha256", seal.get("implementation_sha256"))
    for relative, expected in fields.items():
        if sha(study_root(root, study) / relative) != expected:
            raise ValueError(f"historical source differs: {relative}")
    design_path = study_root(root, study) / "data" / "studies" / f"{DIRECTORIES[study]}.json"
    if sha(design_path) != seal["design_sha256"]:
        raise ValueError("historical design differs")
    report = reference / "result.json"
    publication = read(reference / "publication-manifest.json")
    expected_report = (publication["files"]["result.json"]["sha256"] if study == "fair"
                       else publication["result_sha256"])
    if sha(report) != expected_report:
        raise ValueError("historical result differs from publication manifest")
    if study == "fair":
        lock = read(reference / "selection-lock.json")
        if lock["seal_sha256"] != sha(seal_path) or lock["design_sha256"] != sha(design_path):
            raise ValueError("historical selection lock differs")
    return design_path, report


def freeze(root, study):
    design, report = check_source(root, study)
    original = read(report)
    tasks = []
    if study == "fair":
        lock = read(report.with_name("selection-lock.json"))
        profiles = lock["selected_profiles"]
        for rate in RATES:
            for gamma, modes in profiles[rate].items():
                for method, profile in modes.items():
                    if original["selected_summaries"][rate][gamma][method]["selected_profile"] != profile:
                        raise ValueError("selected profile differs from original report")
        configurations = {rate: sorted({profile for modes in profiles[rate].values() for profile in modes.values()})
                          for rate in RATES}
    else:
        configurations = {rate: sorted(original["summaries"][rate]) for rate in RATES}
    for rate, count in RATES.items():
        for part in range(count // SHARD_SIZE):
            for config in configurations[rate]:
                tasks.append({"rate": rate, "part": part, "configuration": config, "shots": SHARD_SIZE,
                              "seed": seed_for("bb72-" + study, rate, part)})
    write(root / f"{study}-plan.json", {"schema": "workbench-bb72-fixed-shots-v1", "study": study,
          "shots_per_rate": RATES, "source_seal_sha256": sha(report.with_name("seal.json")),
          "source_design_sha256": sha(design), "source_result_sha256": sha(report),
          "selection_lock_sha256": sha(report.with_name("selection-lock.json")) if study == "fair" else None,
          "selection": "Repeat all original published arms with fixed independent paired physical samples.",
          "tasks": tasks})
    print(study, len(tasks))


def fair_run(runner, design, reference, directory, task):
    rate, part = task["rate"], task["part"]
    design["rates"][rate]["evaluation_shots"] = task["shots"]
    design["cohorts"]["evaluation"]["sample_seed"] = task["seed"]
    design["cohorts"]["evaluation"]["physical_identity_prefix"] = f"bb72-fair-precision-261203-{part:03d}"
    amended = directory / "precision-design.json"
    runner._write_once(amended, (json.dumps(design, indent=2, sort_keys=True) + "\n").encode())
    runner.prepare(amended, directory)
    runner._write_once(directory / "selection-lock.json", (reference / "selection-lock.json").read_bytes())
    profile = task["configuration"]
    runner.run_shard(amended, directory, "evaluation", rate, profile)
    summary = runner.run_shard(amended, directory, "evaluation", rate, profile, verify=True)
    path = directory / "evaluation" / rate / profile
    events = runner._rows(path / "events.jsonl")
    # Physical identities and sampled syndromes must match across profiles.
    identity_rows = [[row["shot_id"], row["sample_identity"], row["syndrome"]] for row in events]
    return path, {
        **summary,
        "physical_samples_sha256": runner.sha256(runner._bytes(identity_rows)).hexdigest(),
        "total_c2v": {gamma: {mode: runner._c2v(events, gamma, mode) for mode in runner.MODES}
                      for gamma in runner.GAMMAS},
        "verification": "full deterministic decode replay",
    }


def run_bpsf_shard(manifest_path, directory, shots):
    from bp_registry.cli import _canonical_result_from_terminal_events
    from bp_registry.ledger import read_canonical_events_bytes
    from bp_registry.runner import canonical_terminal_rows, run_canonical_one

    target = directory / "events.jsonl"
    result = directory / "result.json"
    if result.exists():
        return

    # The historical writer verifies the entire journal before each append.
    # Use its same entry point per shot, then verify the assembled journal.
    manifest = read(manifest_path)
    if manifest["trace_plan"]["level"] != "off":
        raise ValueError("isolated BB72 shards require inline structural evidence")
    finished, retained = set(), defaultdict(list)
    if target.exists():
        previous = target.read_bytes()
        complete_lines = previous[:previous.rfind(b"\n") + 1]
        events = read_canonical_events_bytes(complete_lines)
        if any(e["run_id"] != manifest["run_id"] or not 0 <= e["shot_id"] < shots for e in events):
            raise ValueError("existing BB72 journal belongs to a different manifest")
        finished = {e["shot_id"] for e in events if e["kind"] == "termination"
                    and e["data"].get("payload", e["data"]).get("outcome") is not None}
        for line in complete_lines.splitlines(keepends=True):
            event = json.loads(line)
            if event["shot_id"] in finished:
                retained[event["shot_id"]].append(line)
        if len(finished) < shots:
            runner_copy = directory / "legacy-events.jsonl"
            if runner_copy.exists() and runner_copy.read_bytes() != previous:
                raise ValueError("existing BB72 resume copy differs")
            if not runner_copy.exists():
                with runner_copy.open("xb") as stream:
                    stream.write(previous)
    with TemporaryDirectory(prefix="precision-bpsf-") as scratch:
        staged = directory / "events.pending.jsonl"
        with staged.open("wb") as stream:
            for shot_id in range(shots):
                if shot_id in finished:
                    stream.writelines(retained[shot_id])
                    continue
                path = Path(scratch) / f"{shot_id:05d}.jsonl"
                run_canonical_one(manifest_path, shot_id=shot_id, ledger_path=path)
                with path.open("rb") as source:
                    shutil.copyfileobj(source, stream)
            stream.flush()
        staged.replace(target)
    rows = canonical_terminal_rows(target, manifest["run_id"])
    if [row["shot_id"] for row in rows] != list(range(shots)):
        raise ValueError("assembled BB72 shard does not contain every planned terminal")
    write(result, _canonical_result_from_terminal_events(manifest_path, directory, rows))


def bpsf_run(runner, design, directory, task):
    from bp_registry.ledger import read_canonical_events

    spec = deepcopy(design)
    rate, part = task["rate"], task["part"]
    spec["cohort"].update({
        "shots_per_rate": {**spec["cohort"]["shots_per_rate"], rate: task["shots"]},
        "sample_seed": task["seed"],
        "physical_sample_identity_prefix": f"bb72-bpsf-precision-261203-{part:03d}",
    })
    config = next(c for c in runner.configurations(spec) if c["id"] == task["configuration"])
    manifest = runner.make_manifest(spec, config, int(rate[1:]) / 1000)
    manifest_path = directory / "manifest.json"
    runner._write_once(manifest_path, runner._bytes(manifest))
    with (directory / "dispatch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        run_bpsf_shard(manifest_path, directory, task["shots"])
        rows = runner._terminals(directory)
    result = runner._summary(rows)
    # The canonical ledger validator binds a shot identity and the generated physical error.
    physical = [
        [event["shot_id"], event["sample_seed_identity"]]
        for event in read_canonical_events(directory / "events.jsonl") if event["kind"] == "shot_begin"
    ]
    return directory, {**result, "manifest_sha256": sha(manifest_path),
                       "physical_samples_sha256": runner.sha256(runner._bytes(physical)).hexdigest(),
                       "ledger_sha256": sha(directory / "events.jsonl"),
                       "verification": "canonical full-ledger verification and terminal audit"}


def run(root, study, index):
    plan_path = root / f"{study}-plan.json"
    plan = read(plan_path)
    task = plan["tasks"][index]
    receipt = root / f"{study}-audits" / f"{index:04d}.json"
    if receipt.exists():
        saved = read(receipt)
        if (saved["plan_sha256"] != sha(plan_path) or saved["task"] != task
                or saved["summary_sha256"] != sha(root / saved["summary_path"])):
            raise ValueError("existing audit differs")
        return
    design, reference = check_source(root, study)
    if sha(design) != plan["source_design_sha256"] or sha(reference) != plan["source_result_sha256"]:
        raise ValueError("source evidence differs from repeat plan")
    runner = original_runner(root, study)
    directory = root / f"{study}-ledgers" / task["rate"] / f"{task['part']:03d}" / task["configuration"]
    if study == "fair":
        directory, summary = fair_run(runner, runner._design(design), reference.parent, directory, task)
    else:
        directory, summary = bpsf_run(runner, runner.design(), directory, task)
    if summary["shots"] != task["shots"] or summary["ledger_sha256"] != sha(directory / "events.jsonl"):
        raise ValueError("incomplete BB72 sample")
    write(receipt, {"task": task, "plan_sha256": sha(plan_path), "summary": summary,
                    "summary_path": str((directory / "result.json").relative_to(root)),
                    "summary_sha256": sha(directory / "result.json")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("study", choices=DIRECTORIES)
    commands = parser.add_mutually_exclusive_group(required=True)
    commands.add_argument("--freeze", action="store_true")
    commands.add_argument("--index", type=int)
    args = parser.parse_args()
    if args.freeze:
        freeze(args.root.resolve(), args.study)
    else:
        run(args.root.resolve(), args.study, args.index)


if __name__ == "__main__":
    main()
