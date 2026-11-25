"""Screen affine supports and fixation scores on binary Stim DEMs."""

from argparse import ArgumentParser
from dataclasses import asdict, replace
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
from statistics import median
from time import perf_counter

import numpy as np

from campaign import atomic, circuit_model, cohort, digest, read, save
from bp_registry.circuit.asced_soft import SoftAffineSpec, SoftCircuitAsced


SOURCE = Path("data/reproductions/priortilt-2611-13373").resolve()
ARCHIVE = Path("/work/mg551/asced-circuit-recovery-261123")
CASES = ((0, "x"), (0, "z"), (1, "x"), (1, "z"))
RULES = ("zero", "posterior", "history", "history-least", "tilted")
TUNE_N = 24
HARD_N = 64
FRESH_N = 256
FAMILIES = ("original", "xor", "duplicate", "mixed")


def configs():
    for rule in RULES:
        for weights in ((1, 1), (2, 2), (4, 4), (1, 2, 4)):
            yield "xor", SoftAffineSpec(weights=weights, groups=4, rule=rule,
                       first_sweep=1 if rule == "posterior" else 3, iterations=48)
        if rule == "zero":
            for profile in ("uncertain", "positive"):
                yield "xor", SoftAffineSpec(weights=(1, 2, 4), groups=8, rule=rule,
                           iterations=48, support_order=profile)
        else:
            yield "xor", SoftAffineSpec(weights=(2, 2, 2, 2), groups=4, rule=rule,
                       first_sweep=1, interval=1, iterations=48)
            yield "xor", SoftAffineSpec(weights=(2, 2), groups=8, rule=rule,
                       first_sweep=2, interval=0, iterations=48)
        for family in ("original", "duplicate", "mixed"):
            yield family, SoftAffineSpec(weights=(2, 2), groups=4, rule=rule,
                         first_sweep=1 if rule == "posterior" else 3, iterations=48)


def paper_module():
    spec = importlib.util.spec_from_file_location("paper", SOURCE / "run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def archive_inputs(index, basis, phase, count, model, plan, group):
    detectors, observables, ids = cohort(ARCHIVE, plan, group, basis, phase)
    return (
        np.unpackbits(detectors[:count], count=model.table.check_count, axis=1, bitorder="little"),
        np.unpackbits(observables[:count], count=len(model.observable_bias), axis=1, bitorder="little"),
        np.ascontiguousarray(ids[:count], np.int64),
    )


def identity(data):
    h = sha256()
    for x in data:
        h.update(x.tobytes())
    return h.hexdigest()


def score(model, graph, candidates, work, detectors, truth):
    physical = ((graph @ candidates.T).T & 1) ^ model.syndrome_bias
    parity = np.all(physical == detectors, axis=1)
    if np.any(work[:, 0].astype(bool) & ~parity):
        raise ValueError("converged result violated measured detectors")
    predicted = ((candidates @ model.observable_matrix.T) & 1) ^ model.observable_bias
    failed = np.any(predicted != truth, axis=1)
    row = {"shots": len(detectors), "errors": int(failed.sum()), "invalid": int((~parity).sum()),
           "invalid_errors": int((failed & ~parity).sum()), "sweeps": int(work[:, 1].sum()),
           "updates": int(work[:, 2].sum())}
    return row, predicted, parity


def soft_trial(decoder, recipe, data, repetitions):
    det, truth, ids = data
    times = []
    result = None
    for _ in range(repetitions):
        start = perf_counter()
        observed = decoder.decode(det, recipe, shot_ids=ids)
        times.append(perf_counter() - start)
        if result is not None and not np.array_equal(result.candidate, observed.candidate):
            raise ValueError("same samples gave different selected candidates")
        result = observed
    row, prediction, parity = score(decoder.model, decoder.original, result.candidate, result.work, det, truth)
    stalled = result.stalled
    if not np.array_equal(result.path_work[:, :, 1:].sum(axis=(0, 1)),
                          result.work[stalled, 1:].sum(axis=0) - [40 * len(stalled),
                          80 * len(stalled) * len(decoder.model.variables)]):
        raise ValueError("path accounting differs from total minus the 40-sweep probe")
    row.update(elapsed_seconds=times, seconds=median(times), stalled=len(stalled),
               paths=int(np.prod(result.path_work.shape[:2])),
               assignment_ones=int(result.assignments.sum()),
               rows=len(decoder.working.row_ptr) - 1)
    return row, dict(candidate=result.candidate, work=result.work, winner=result.winner, stalled=stalled,
                     support=result.supports, assignment=result.assignments, fix_sweep=result.fix_times,
                     path_work=result.path_work, prediction=prediction, parity=parity)


def references(model, graph, point, basis, data):
    paper = paper_module()
    source_plan = read(SOURCE / "plan.json")
    selected = {job["method"]: job for job in source_plan["jobs"]
                if job["code"] == point["code"] and job["p"] == point["p"]}
    det, truth, ids = data
    for name in ("priortilt", "relay", "beam"):
        runner = paper.prepared(source_plan, selected[name], basis, model)
        targets = det ^ model.syndrome_bias if name == "priortilt" else det

        def run():
            rows = [runner.decode(row, shot=int(i)) for row, i in zip(targets, ids, strict=True)]
            return (np.array([r.candidate for r in rows]),
                    np.array([(r.converged, r.iterations, r.directed_edge_updates) for r in rows], np.int64))

        runner.decode(targets[0], shot=int(ids[0]))
        timings = []
        for _ in range(2):
            begin = perf_counter()
            candidate, work = run()
            timings.append(perf_counter() - begin)
        row, prediction, parity = score(model, graph, candidate, work, det, truth)
        row.update(elapsed_seconds=timings, seconds=median(timings))
        yield name, row, dict(candidate=candidate, work=work, prediction=prediction, parity=parity)


def task(root, index, stage):
    number, basis = CASES[index]
    plan = read(ARCHIVE / "plan.json")
    point = plan["points"][number]
    code = point["code"]
    group = f"xz-{code.lower()}"
    circuit, model, _ = circuit_model(ARCHIVE, point, basis)
    graphs = {name: SoftCircuitAsced(model, family=name) for name in FAMILIES}
    designs = list(configs())
    sample_meta = dict(code=code, p=point["p"], basis=basis, dem_sha256=model.dem_sha256,
                       plan_sha256=digest(ARCHIVE / "plan.json"), job=os.environ.get("SLURM_JOB_ID"))
    if stage == "tune":
        data = archive_inputs(index, basis, 0, TUNE_N, model, plan, group)
        # Trigger the compiled paths before recording any timing.
        soft_trial(graphs["xor"], designs[1][1], data, 1)
        rows = []
        evidence = {"detectors": data[0], "truth": data[1], "ids": data[2]}
        for i, (family, recipe) in enumerate(designs):
            row, ledger = soft_trial(graphs[family], recipe, data, 1)
            rows.append(dict(index=i, family=family, spec=asdict(recipe), **row))
            bound = f"config{i}"
            evidence.update({f"{bound}_{key}": value for key, value in ledger.items()})
            print(code, basis, stage, i, row["errors"], row["invalid"], row["seconds"], flush=True)
        dst = root / f"tune-{index}"
        atomic(dst.with_suffix(".json"), dict(**sample_meta, sample_sha256=identity(data), results=rows,
                    evidence_sha256=save(dst.with_suffix(".npz"), evidence)))
        return
    selection = read(root / "selection.json")
    chosen = {}
    for label, i in selection[code]["rules"].items():
        chosen[label] = designs[i]
    # Exact enumeration and zero on the supports of the best inferred policy.
    family, winner = chosen[selection[code]["best_inferred_rule"]]
    chosen["matched-enumerate"] = (family, replace(winner, rule="enumerate"))
    chosen["matched-zero"] = (family, replace(winner, rule="zero"))
    chosen["wider-inferred"] = (family, replace(winner, groups=winner.groups * 2))
    if stage == "wider-zero":
        branches = chosen["matched-enumerate"][1].path_count
        chosen = {"wider-zero": (family, replace(winner, rule="zero", groups=branches))}
    hard = archive_inputs(index, basis, 2, HARD_N, model, plan, group)
    seed = 261125731 + index
    det, obs = circuit.compile_detector_sampler(seed=seed).sample(FRESH_N, separate_observables=True)
    fresh = (det.astype(np.uint8), obs.astype(np.uint8), np.arange(FRESH_N, dtype=np.int64))
    soft_trial(graphs[family], winner, hard, 1)
    for label, data in (("hard", hard), ("fresh", fresh)):
        rows = {}
        evidence = {"detectors": data[0], "truth": data[1], "ids": data[2]}
        for arm, (family, spec) in chosen.items():
            row, ledger = soft_trial(graphs[family], spec, data, 2)
            rows[arm] = dict(family=family, spec=asdict(spec), **row)
            evidence.update({f"{arm}_{key}": value for key, value in ledger.items()})
            print(code, basis, label, arm, row["errors"], row["invalid"], row["seconds"], flush=True)
        if stage == "holdout":
            for arm, row, ledger in references(model, graphs["original"].original, point, basis, data):
                rows[arm] = row
                evidence.update({f"{arm}_{key}": value for key, value in ledger.items()})
        suffix = label if stage == "holdout" else f"{label}-wider-zero"
        dst = root / f"{suffix}-{index}"
        atomic(dst.with_suffix(".json"), dict(**sample_meta, sample_sha256=identity(data), seed=seed if label=="fresh" else None,
                 selection_sha256=digest(root/"selection.json"), results=rows,
                 evidence_sha256=save(dst.with_suffix(".npz"), evidence)))


def select(root):
    data = [read(root / f"tune-{i}.json") for i in range(len(CASES))]
    for index, trial in enumerate(data):
        if trial["evidence_sha256"] != digest(root / f"tune-{index}.npz"):
            raise ValueError("tuning ledger differs")
    chosen = {}
    for index in (0, 2):
        rows = list(zip(data[index]["results"], data[index+1]["results"], strict=True))

        def score_grid(pair):
            x, z = pair
            return tuple(x[k]+z[k] for k in ("errors", "invalid", "updates")) + (x["index"],)

        picked = {rule: min((r for r in rows if r[0]["spec"]["rule"]==rule), key=score_grid)
                  for rule in RULES}
        best = min((rule for rule in RULES if rule!="zero"), key=lambda rule: score_grid(picked[rule]))
        chosen[data[index]["code"]] = dict(rules={rule: r[0]["index"] for rule,r in picked.items()},
                                          best_inferred_rule=best)
    atomic(root/"selection.json", chosen)
    print(json.dumps(chosen), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("tune", "select", "holdout", "wider-zero"))
    parser.add_argument("root", type=Path)
    parser.add_argument("--task", type=int, choices=range(len(CASES)), default=0)
    args = parser.parse_args()
    select(args.root) if args.stage == "select" else task(args.root, args.task, args.stage)
