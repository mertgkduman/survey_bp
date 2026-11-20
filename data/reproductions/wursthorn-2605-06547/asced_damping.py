"""Tune only V2C damping on the existing canonical OBP4-aSCED ensembles."""

from __future__ import annotations

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np

from report import interval, verify_point
from run import MAX_SHOTS, TARGET, atomic_json, run

HERE = Path(__file__).resolve().parent
ANCHORS = {"gb46": (64, .06), "toric128": (256, .075), "gb126": (256, .06)}
DAMPING = (0., .1, .2, .35, .5, .65, .8)
CONTROL = .1


def read(path):
    return json.loads(path.read_text())


def design():
    paper = read(HERE / "grid.json")
    codes = {}
    for code_index, (code, (paths, rate)) in enumerate(ANCHORS.items()):
        points = [
            {**point, "seed_point_id": index}
            for index, point in enumerate(paper)
            if point["code"] == code and point["arm"] == f"OBP4-aSCED{paths}"
        ]
        anchor, = (point for point in points if point["p"] == rate)
        codes[code] = {
            "points": points, "anchor": anchor,
            "screen_seed": 10_000 + 2 * code_index, "validate_seed": 10_001 + 2 * code_index,
        }
    return {"schema": "asced-spa-damping-v1", "codes": codes, "damping": list(DAMPING),
            "control": CONTROL, "screen_shots": 8192, "validate_shots": 16384,
            "confirmation_cap": MAX_SHOTS, "confirmation_target": TARGET}


def trial_point(plan, plan_sha, code, stage, damping):
    group = plan["codes"][code]
    return {**group["anchor"], "seed_point_id": group[f"{stage}_seed"],
            "asced_damping": damping, "tuning_stage": stage, "plan_sha256": plan_sha}


def trial_dir(root, code, stage, index):
    return root / "tuning" / code / stage / str(index)


def trial_scores(root, plan, plan_sha, code, stage, candidates):
    scores = []
    for index, damping in enumerate(candidates):
        directory = trial_dir(root, code, stage, index)
        summary = read(directory / "summary.json")
        expected = trial_point(plan, plan_sha, code, stage, damping)
        if (summary["shots"] != plan[f"{stage}_shots"] or summary["status"] != "complete"
                or any(summary[key] != value for key, value in expected.items())):
            raise ValueError(f"Trial differs from the frozen plan: {directory}")
        verify_point(directory, summary)
        scores.append({key: summary[key] for key in
                       ("asced_damping", "shots", "type_i", "type_ii", "logical_failures", "ler", "iterations")})
    return sorted(scores, key=lambda row: (row["logical_failures"], row["iterations"], row["asced_damping"]))


def control_point(baseline, expected, control):
    directory = baseline / "points" / f"{expected['seed_point_id']:03d}"
    manifest = read(directory / "manifest.json")
    if (manifest.get("seed_point_id", manifest["point_id"]) != expected["seed_point_id"]
            or manifest["kernel"]["v2c_damping"] != control
            or any(manifest[key] != value for key, value in expected.items() if key != "seed_point_id")):
        raise ValueError(f"Original control differs from the frozen plan: {directory}")
    return directory, manifest


def selection(root, code, plan_sha):
    path = root / "tuning" / code / "selection.json"
    result = read(path)
    if result["plan_sha256"] != plan_sha:
        raise ValueError(f"Selection belongs to a different plan: {path}")
    return result


def paired_counts(old_dir, old, new_dir, new):
    """Describe discordant outcomes on the common retained shot prefix."""
    same_shots = improved = worsened = 0
    for a, b in zip(old["ledger_chunks"], new["ledger_chunks"]):
        if a["file"] != b["file"]:
            raise ValueError("Control and confirmation batch order differ")
        kept = min(a["retained"], b["retained"])
        with np.load(old_dir / a["file"], allow_pickle=False) as old_events, \
                np.load(new_dir / b["file"], allow_pickle=False) as new_events:
            if not np.array_equal(old_events["truth"][:kept], new_events["truth"][:kept]):
                raise ValueError(f"Physical samples differ at {new_dir / b['file']}")
            old_failed = old_events["outcome"][:kept] != 0
            new_failed = new_events["outcome"][:kept] != 0
            same_shots += kept
            improved += int(np.count_nonzero(old_failed & ~new_failed))
            worsened += int(np.count_nonzero(~old_failed & new_failed))
    if same_shots != min(old["shots"], new["shots"]):
        raise ValueError(f"Incorrect paired shot denominator: {new_dir}")
    return same_shots, improved, worsened


def result_metrics(summary, manifest, prefix):
    errors, shots = summary["logical_failures"], summary["shots"]
    low, high = (interval(errors, shots, stopped_at_target=errors == manifest["target"])
                 if summary["status"] == "complete" else (None, None))
    return {f"{prefix}_{key}": value for key, value in
            (("status", summary["status"]), ("shots", shots), ("ler", errors / shots),
             ("failures", errors), ("type_i", summary["type_i"]), ("type_ii", summary["type_ii"]),
             ("ci95_low", low), ("ci95_high", high), ("mean_bp_sweeps", summary["iterations"] / shots),
             ("mean_edge_updates", summary["directed_edge_updates"] / shots))}


def rows(root, baseline, plan, plan_sha, audit):
    for code, group in plan["codes"].items():
        selected = root / "tuning" / code / "selection.json"
        damping = selection(root, code, plan_sha)["winner"]["asced_damping"] if selected.exists() else None
        for index, point in enumerate(group["points"]):
            old_dir, old_manifest = control_point(baseline, point, plan["control"])
            old = read(old_dir / "summary.json")
            row = {**point, "control_damping": plan["control"], "selected_damping": damping,
                   **result_metrics(old, old_manifest, "control")}
            if damping is None:
                yield {**row, "selected_status": "awaiting_tuning"}
                continue
            reuse = damping == plan["control"]
            new_dir = old_dir if reuse else root / "points" / code / f"{index:03d}"
            if not (new_dir / "summary.json").exists():
                yield {**row, "selected_status": "awaiting_results"}
                continue
            new = old if reuse else read(new_dir / "summary.json")
            new_manifest = old_manifest if reuse else read(new_dir / "manifest.json")
            expected = {**point, "asced_damping": damping, "plan_sha256": plan_sha}
            if not reuse and (any(new_manifest[key] != value for key, value in expected.items())
                    or new_manifest["input_sha256"] != old_manifest["input_sha256"]
                    or any(new_manifest[key] != old_manifest[key] for key in ("iterations", "batch_size"))
                    or new_manifest["kernel"] != {**old_manifest["kernel"], "v2c_damping": damping}):
                raise ValueError(f"Confirmation changed controls besides damping: {new_dir}")
            row.update(result_metrics(new, new_manifest, "selected"), reused_control=reuse)
            if audit and new["status"] == "complete" and old["status"] == "complete":
                verify_point(old_dir, old)
                if not reuse:
                    verify_point(new_dir, new)
                paired, improved, worsened = ((old["shots"], 0, 0) if reuse else
                                               paired_counts(old_dir, old, new_dir, new))
                row.update(paired_shots=paired, failures_avoided=improved, failures_added=worsened)
            yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "screen", "shortlist", "validate", "select", "point", "collect"))
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--code", choices=ANCHORS)
    parser.add_argument("--index", type=int)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--audit", action="store_true")
    args = parser.parse_args()
    root, code, mode, index = args.root, args.code, args.mode, args.index
    plan_file = root / "plan.json"
    if mode == "plan":
        plan = design()
        for group in plan["codes"].values():
            for point in group["points"]:
                control_point(args.baseline, point, plan["control"])
        if plan_file.exists() and read(plan_file) != plan:
            raise ValueError(f"Existing plan changed: {plan_file}")
        atomic_json(plan_file, plan)
        return

    plan, plan_sha = read(plan_file), sha256(plan_file.read_bytes()).hexdigest()
    if mode == "collect":
        results = list(rows(root, args.baseline, plan, plan_sha, args.audit))
        fields = list(dict.fromkeys(key for row in results for key in row))
        writer = csv.DictWriter(sys.stdout, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
        return

    if code is None:
        parser.error(f"{mode} requires --code")
    group = plan["codes"][code]
    tuning = root / "tuning" / code
    if mode == "shortlist":
        scores = trial_scores(root, plan, plan_sha, code, "screen", plan["damping"])
        finalists = [row["asced_damping"] for row in scores if row["asced_damping"] != plan["control"]][:2]
        atomic_json(tuning / "shortlist.json",
                    {"plan_sha256": plan_sha, "screen": scores, "finalists": [plan["control"], *finalists]})
        return

    if mode == "point":
        selected = selection(root, code, plan_sha)
        damping = selected["winner"]["asced_damping"]
        if damping == plan["control"]:
            print(f"{code}: reuse the matching control at d={damping}")
            return
        point = {**group["points"][index], "asced_damping": damping, "plan_sha256": plan_sha}
        run(args.baseline / "source", root / "points" / code / f"{index:03d}", index, point,
            args.workers, plan["confirmation_cap"], plan["confirmation_target"])
        return

    candidates = plan["damping"]
    if mode in ("validate", "select"):
        shortlist = read(tuning / "shortlist.json")
        if shortlist["plan_sha256"] != plan_sha:
            raise ValueError(f"Shortlist belongs to a different plan: {tuning}")
        candidates = shortlist["finalists"]
        if mode == "select":
            scores = trial_scores(root, plan, plan_sha, code, "validate", candidates)
            atomic_json(tuning / "selection.json",
                        {**shortlist, "validate": scores, "winner": scores[0]})
            return

    shots = plan[f"{mode}_shots"]
    point = trial_point(plan, plan_sha, code, mode, candidates[index])
    run(args.baseline / "source", trial_dir(root, code, mode, index), index, point, args.workers, shots, shots + 1)


if __name__ == "__main__":
    main()
