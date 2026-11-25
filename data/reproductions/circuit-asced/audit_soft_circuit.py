"""Check stored affine schedules, candidates and timing-study inputs."""

from argparse import ArgumentParser
import csv
from pathlib import Path
from statistics import median

import numpy as np

from bp_registry.circuit.asced import original_matrix
from bp_registry.circuit.asced_soft import SoftAffineSpec, joint_free_coordinates
from campaign import circuit_model, digest, read
from soft_circuit_study import ARCHIVE, CASES, FRESH_N, HARD_N, TUNE_N, archive_inputs, identity, score


def audit_affine(ledger, prefix, result, model, free):
    candidate, work, winner, stalled, path, support, bits, times = (
        ledger[f"{prefix}_{key}"] for key in
        ("candidate", "work", "winner", "stalled", "path_work", "support", "assignment", "fix_sweep"))
    spec = SoftAffineSpec(**{**result["spec"], "weights": tuple(result["spec"]["weights"])})
    delta = len(spec.weights)
    if (path.shape != (len(stalled), spec.path_count, 3) or bits.shape != path.shape[:2] + (delta,)
            or times.shape != bits.shape or support.shape != (len(stalled), spec.groups, sum(spec.weights))
            or not np.isin(support, free).all()
            or np.any(np.diff(np.sort(support.reshape(len(stalled), spec.groups * sum(spec.weights)), axis=1)) == 0)):
        raise ValueError("invalid affine ledger dimensions or dependent splitters")
    actual_paths = len(stalled) * spec.path_count
    if len(stalled) != result["stalled"] or actual_paths != result["paths"] or int(bits.sum()) != result["assignment_ones"]:
        raise ValueError("invalid affine work denominator")
    if np.any(path[:, :, 1] < 1) or np.any(path[:, :, 1] > spec.iterations) or np.any((bits < 0) | (bits > 1)):
        raise ValueError("invalid path budget or assignment")
    if spec.rule in ("zero", "enumerate"):
        branch_count = spec.path_count // spec.groups
        expected = ((np.arange(spec.path_count)[:, None] % branch_count) >> np.arange(delta)) & 1
        if np.any(times != 0) or np.any(bits != expected):
            raise ValueError("invalid hard assignment or enumeration")
    else:
        expected_times = spec.first_sweep + spec.interval * np.arange(delta)
        if np.any(np.sort(times, axis=2) != expected_times):
            raise ValueError("staged decision violated its freeze schedule")
    if not np.all(path[:, :, 1:].sum(axis=1) + (40, 80 * len(model.variables)) == work[stalled, 1:]):
        raise ValueError("path and root work do not reconcile")
    valid = winner[stalled] >= 0
    if not np.array_equal(valid, path[:, :, 0].any(axis=1)):
        raise ValueError("shot winner is missing or exists for a failed ensemble")
    selected = winner[stalled[valid]]
    group = selected // (spec.path_count // spec.groups)
    path_ids = np.flatnonzero(valid)
    if np.any(path[path_ids, selected, 0] != 1):
        raise ValueError("selected affine path is invalid")
    chosen = candidate[stalled[valid, None], support[path_ids, group]]
    starts = np.r_[0, np.cumsum(spec.weights[:-1])]
    if len(chosen) and np.any((np.add.reduceat(chosen, starts, axis=1) & 1) != bits[path_ids, selected]):
        raise ValueError("selected candidate violates its affine row")


def read_and_check(root, stage, index, model, graph, free, expected, selection_sha):
    path = root / f"{stage}-{index}.json"
    entry = read(path)
    if (entry["dem_sha256"] != model.dem_sha256 or entry["sample_sha256"] != identity(expected)
            or entry["evidence_sha256"] != digest(path.with_suffix(".npz"))
            or (stage != "tune" and entry["selection_sha256"] != selection_sha)):
        raise ValueError(f"unaudited sample, selection or model in {path}")
    with np.load(path.with_suffix(".npz"), allow_pickle=False) as ledger:
        for key, value in zip(("detectors", "truth", "ids"), expected, strict=True):
            if not np.array_equal(value, ledger[key]):
                raise ValueError(f"sample {key} differs in {path}")
        results = ({f"config{row['index']}": row for row in entry["results"]} if stage == "tune"
                   else entry["results"])
        for arm, observed in results.items():
            actual, prediction, parity = score(model, graph, ledger[f"{arm}_candidate"], ledger[f"{arm}_work"],
                                              expected[0], expected[1])
            if (any(observed[key] != value for key, value in actual.items())
                    or not np.array_equal(prediction, ledger[f"{arm}_prediction"])
                    or not np.array_equal(parity, ledger[f"{arm}_parity"])
                    or median(observed["elapsed_seconds"]) != observed["seconds"]):
                raise ValueError(f"reported count or timer differs for {stage}/{arm}")
            if "spec" in observed:
                audit_affine(ledger, arm, observed, model, free)
        if "matched-zero" in results:
            branches = 1 << len(results["matched-zero"]["spec"]["weights"])
            if (not np.array_equal(ledger["matched-zero_support"], ledger["matched-enumerate_support"])
                    or not np.array_equal(ledger["matched-zero_path_work"],
                                          ledger["matched-enumerate_path_work"][:, ::branches])):
                raise ValueError("zero and enumeration's zero path differ on the same bank")
    return entry


def main(root):
    plan = read(ARCHIVE / "plan.json")
    selection_sha = digest(root / "selection.json")
    rows = []
    for index, (point_index, basis) in enumerate(CASES):
        point = plan["points"][point_index]
        code = point["code"]
        group = f"xz-{code.lower()}"
        circuit, model, _ = circuit_model(ARCHIVE, point, basis)
        graph = original_matrix(model)
        free = joint_free_coordinates(model)
        tune = archive_inputs(index, basis, 0, TUNE_N, model, plan, group)
        hard = archive_inputs(index, basis, 2, HARD_N, model, plan, group)
        seed = 261125731 + index
        det, obs = circuit.compile_detector_sampler(seed=seed).sample(FRESH_N, separate_observables=True)
        fresh = (det.astype(np.uint8), obs.astype(np.uint8), np.arange(FRESH_N, dtype=np.int64))
        read_and_check(root, "tune", index, model, graph, free, tune, selection_sha)
        for stage, inputs in (("hard", hard), ("fresh", fresh),
                              ("hard-wider-zero", hard), ("fresh-wider-zero", fresh)):
            entry = read_and_check(root, stage, index, model, graph, free, inputs, selection_sha)
            for arm, row in entry["results"].items():
                spec = row.get("spec", {})
                rows.append(dict(code=code, rate=point["p"], basis=basis, cohort=stage.removesuffix("-wider-zero"), arm=arm,
                                 family=row.get("family"), weights=spec.get("weights"), groups=spec.get("groups"),
                                 first_sweep=spec.get("first_sweep"), interval=spec.get("interval"),
                                 support_order=spec.get("support_order"), assignment_ones=row.get("assignment_ones"),
                                 paths=row.get("paths"), shots=row["shots"], errors=row["errors"],
                                 invalid=row["invalid"], invalid_errors=row["invalid_errors"], sweeps=row["sweeps"],
                                 updates=row["updates"], seconds=row["seconds"],
                                 ms_per_shot=1000*row["seconds"]/row["shots"]))
        for stage in ("hard", "fresh"):
            with np.load(root / f"{stage}-{index}.npz", allow_pickle=False) as narrow, \
                    np.load(root / f"{stage}-wider-zero-{index}.npz", allow_pickle=False) as wide:
                for label in ("support", "path_work"):
                    base = narrow[f"matched-zero_{label}"]
                    if not np.array_equal(base, wide[f"wider-zero_{label}"][:, :base.shape[1]]):
                        raise ValueError("the wider all-zero bank changes the original prefix")
    with (root / "comparison.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Independently audited {len(rows)} comparisons and all tuning ledgers", flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    main(parser.parse_args().root)
