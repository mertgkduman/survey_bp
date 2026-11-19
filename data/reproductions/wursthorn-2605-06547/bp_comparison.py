"""Tune standalone BP comparators and confirm on the aSCED rate grid."""

import argparse
import csv
from hashlib import sha256
from itertools import product
import json
import math
import os
from pathlib import Path
import sys

import numpy as np

import report
import run

HERE = Path(__file__).resolve().parent
ANCHORS = {"gb46": (.06, 25), "toric128": (.075, 25), "gb126": (.06, 200)}
ARMS = (("BP", "binary"), ("Tuned BP", "binary"), ("Tuned Q-BP", "joint"))
NEUTRAL = dict(check_rule="sum_product", damping=0., alpha=1., beta=0.)
DAMPING = (0., .1, .25, .5, .7)


def comparison_point(code, p, arm, family, cap):
    return dict(code=code, p=p, arm=arm, bp_family=family,
                iteration_limit=cap, paths=1, delta=0, overcomplete=False)


def design():
    original = json.loads((HERE / "grid.json").read_text())
    tasks, groups, seeds = [], [], {}
    for arm, family in ARMS:
        for code, (anchor, cap) in ANCHORS.items():
            rates = sorted({p["p"] for p in original if p["code"] == code})
            if anchor not in rates:
                raise ValueError(f"Training anchor is absent from the published grid: {code}")
            group = None
            if arm != "BP":
                group = len(groups)
                groups.append(comparison_point(code, anchor, arm, family, cap))
            for p in rates:
                seed = seeds.setdefault((code, p), 1000 + len(seeds))
                tasks.append(dict(**comparison_point(code, p, arm, family, cap),
                                  seed_point_id=seed, selection_group=group))
    candidates = [dict(NEUTRAL, damping=d) for d in DAMPING]
    candidates.extend(dict(check_rule="min_sum", damping=d, alpha=a, beta=b)
                      for d, a, b in product(DAMPING, (.65, .8, 1.), (0., .2, .5)))
    paths = ("bp_comparison.py", "run.py", "baselines.py", "report.py", "grid.json")
    return dict(schema="asced-bp-comparison-v1", points=tasks, groups=groups, candidates=candidates,
                screen_shots=8192, held_out_shots=16384, shortlist=6,
                held_out_relative_error_tolerance=.02, target_failures=400, max_shots=1_000_000,
                inputs={path: digest(HERE / path) for path in paths})


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load_plan(root):
    path = root / "plan.json"
    plan = json.loads(path.read_text())
    if plan["schema"] != "asced-bp-comparison-v1":
        raise ValueError("Unsupported BP comparison plan")
    for name, expected in plan["inputs"].items():
        if digest(HERE / name) != expected:
            raise ValueError(f"BP comparison input changed: {name}")
    return plan, digest(path)


def trial_scores(root, source, group, point, plan, plan_sha, phase, active, workers):
    folder = root / "training" / str(group) / phase
    folder.mkdir(parents=True, exist_ok=True)
    shots = plan[phase + "_shots"]
    prepared = run.prepare(source, dict(point, controls=NEUTRAL))
    # The two decoder families get the same anchor errors in each phase.
    code_index = list(ANCHORS).index(point["code"])
    stream = np.random.default_rng(np.random.SeedSequence([0xA5CED397, code_index, int(phase == "held_out")]))
    p = point["p"]
    truth = np.searchsorted((1-p) + np.arange(3)*p/3, stream.random((shots, prepared[0].shape[1]//2)),
                            side="right").astype(np.uint8)
    sample_sha = sha256(truth.tobytes()).hexdigest()
    for candidate in active:
        ledger = folder / f"{candidate:02d}.npz"
        receipt = ledger.with_suffix(".json")
        controls = plan["candidates"][candidate]
        identity = dict(candidate=candidate, controls=controls, plan_sha256=plan_sha,
                        sample_sha256=sample_sha, input_sha256=prepared[-1], shots=shots)
        if receipt.exists():
            previous = json.loads(receipt.read_text())
            if any(previous[k] != v for k, v in identity.items()) or previous["ledger_sha256"] != digest(ledger):
                raise ValueError(f"Tuning receipt changed: {receipt}")
            yield previous
            continue
        candidate_point = dict(point, controls=controls)
        prepared = run.prepare(source, candidate_point)
        data = run.decode(truth, prepared, candidate_point, workers)
        temp = ledger.with_suffix(".tmp")
        with temp.open("wb") as handle:
            np.savez_compressed(handle, **data)
        temp.replace(ledger)
        _, type_i, type_ii = map(int, np.bincount(data["outcome"], minlength=3))
        summary = dict(**identity, ledger_sha256=digest(ledger), type_i=type_i, type_ii=type_ii,
                       failures=type_i+type_ii, sweeps=int(data["path_iterations"].sum()))
        run.atomic_json(receipt, summary)
        yield summary


def winner(rows, tolerance):
    best = min(row["failures"] for row in rows)
    ceiling = best + max(1, math.ceil(tolerance*best))
    return min((r for r in rows if r["failures"] <= ceiling),
               key=lambda r: (r["sweeps"], r["failures"], r["candidate"]))


def tune(root, source, group, plan, plan_sha, workers):
    point = plan["groups"][group]
    screen = list(trial_scores(root, source, group, point, plan, plan_sha, "screen",
                               range(len(plan["candidates"])), workers))
    ranks = sorted(screen, key=lambda r: (r["failures"], r["sweeps"], r["candidate"]))
    shortlisted = sorted({0, *(r["candidate"] for r in ranks[:plan["shortlist"]])})
    held_out = list(trial_scores(root, source, group, point, plan, plan_sha, "held_out", shortlisted, workers))
    selected = winner(held_out, plan["held_out_relative_error_tolerance"])
    result = dict(group=group, anchor=point, plan_sha256=plan_sha, selected=selected, screen=screen, held_out=held_out)
    run.atomic_json(root / "training" / str(group) / "selection.json", result)
    print(json.dumps(dict(group=group, point=point, selected=selected)), flush=True)


def resolved_point(root, plan, plan_sha, index):
    point = plan["points"][index]
    group = point["selection_group"]
    controls, selection_sha = NEUTRAL, None
    if group is not None:
        path = root / "training" / str(group) / "selection.json"
        if not path.exists():
            return None
        selection = json.loads(path.read_text())
        if (selection["group"] != group or selection["plan_sha256"] != plan_sha
                or selection["anchor"] != plan["groups"][group]
                or selection["selected"] != winner(selection["held_out"], plan["held_out_relative_error_tolerance"])):
            raise ValueError(f"Invalid selection: {path}")
        controls = selection["selected"]["controls"]
        if controls != plan["candidates"][selection["selected"]["candidate"]]:
            raise ValueError(f"Selection policy changed: {path}")
        selection_sha = digest(path)
    return dict(point, controls=controls, selection_sha256=selection_sha, comparison_plan_sha256=plan_sha)


def collect(root, plan, plan_sha, audit):
    rows = []
    for index, point in enumerate(plan["points"]):
        directory = root / "points" / f"{index:03d}"
        summary_file = directory / "summary.json"
        resolved = resolved_point(root, plan, plan_sha, index)
        row = dict(point_id=index, **point,
                   status="awaiting_tuning" if resolved is None else "awaiting_results")
        if summary_file.exists():
            summary = json.loads(summary_file.read_text())
            manifest = json.loads((directory / "manifest.json").read_text())
            if resolved is None or any(summary[k] != v or manifest[k] != v for k, v in resolved.items()):
                raise ValueError(f"Confirmation identity changed: {directory}")
            if audit and summary["status"] == "complete":
                report.verify_point(directory, summary)
            row.update({k: v for k, v in summary.items() if k not in {"controls", "ledger_chunks"}})
            row.update(summary["controls"])
            shots, failures = row["shots"], row["logical_failures"]
            row["mean_sweeps"] = row["iterations"]/shots
            row["mean_directed_edge_updates"] = row["directed_edge_updates"]/shots
            if summary["status"] == "complete":
                row["ci95_low"], row["ci95_high"] = report.interval(
                    failures, shots, stopped_at_target=failures == manifest["target"])
        rows.append(row)
    writer = csv.DictWriter(sys.stdout, fieldnames=list(dict.fromkeys(k for r in rows for k in r)), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan", "tune", "point", "collect"))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--index", type=int)
    parser.add_argument("--workers", type=int, default=int(os.environ.get("SLURM_CPUS_PER_TASK", "1")))
    parser.add_argument("--audit", action="store_true")
    args = parser.parse_args()
    if args.command == "plan":
        args.root.mkdir(parents=True, exist_ok=True)
        destination = args.root / "plan.json"
        plan = design()
        if destination.exists() and json.loads(destination.read_text()) != plan:
            raise ValueError("BP comparison plan is already frozen")
        run.atomic_json(destination, plan)
        return
    plan, plan_sha = load_plan(args.root)
    if args.command == "collect":
        collect(args.root, plan, plan_sha, args.audit)
        return
    if args.source is None or args.index is None or args.index < 0:
        parser.error("tune/point require --source and a nonnegative --index")
    if args.command == "tune":
        tune(args.root, args.source, args.index, plan, plan_sha, args.workers)
        return
    point = resolved_point(args.root, plan, plan_sha, args.index)
    if point is None:
        raise ValueError("A tuned confirmation requires its completed selection receipt")
    output = args.root / "points" / f"{args.index:03d}"
    summary = run.run(args.source, output, args.index, point, args.workers, plan["max_shots"], plan["target_failures"])
    print(json.dumps({k: v for k, v in summary.items() if k != "ledger_chunks"}), flush=True)


if __name__ == "__main__":
    main()
