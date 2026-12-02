"""Paired IID extensions to ten wrong logical predictions per decoder."""

import argparse
import csv
import errno
from functools import lru_cache
from pathlib import Path
import time

import numpy as np

from campaign import (Decoder, NonbinaryBpControls, atomic, cases, digest, make_decoders,
                      matrix_states, run_batch, seal, setup)
from audit import adjudicate
from deep import load, lock
from run import NonbinaryDem, block_seed, interval

SHOTS = 256
TARGET = 10
SEEDS = {"grid": 26120261, "tuned": 26120262, "asced": 26120263}
FIELDS = ("logical_errors", "detector_failures", "block_failures", "controller_failures",
          "iterations", "basic_operations", "osd_calls", "osd_candidates")


def inputs(root, stage, case):
    point, circuit, model, identity = setup(root, case)
    target_dir = point / stage
    target_dir.mkdir(exist_ok=True)
    path = target_dir / "manifest.json"
    with (root / "selection.csv").open(newline="") as stream:
        selection, = (r for r in csv.DictReader(stream) if int(r["case"]) == case)
    if selection["circuit_sha256"] != identity["circuit_sha256"]:
        raise ValueError("frozen selection targets a different circuit")
    controls = {k: float(selection[k]) for k in ("alpha", "beta", "damping")} | {"rule": selection["rule"]}
    prior = {}
    if stage == "grid":
        with (root / "source.csv").open(newline="") as stream:
            prior = {r["method"]: r for r in csv.DictReader(stream)
                     if (r["code"], float(r["p"])) == cases()[case]}
        families = ("mixed",) if case in (0, 1) else ("binary", "mixed")
        arms = tuple(f"{f}_{kind}" for f in families for kind in (("osd",) if case in (0, 1) else ("bp", "osd")))
        models = {"mixed": model}
        if "binary" in families:
            models["binary"] = NonbinaryDem.from_binary_dem(circuit.detector_error_model())
        previous = [int(prior[a]["observable_failures"]) for a in arms]
        graphs = {}
        jobs = None
    else:
        arms, jobs, osd = make_decoders(stage, model, NonbinaryBpControls(**controls))
        graphs = {arm: d.graph for arm, (d, _) in zip(arms, jobs, strict=True) if hasattr(d, "graph")}
        previous = [0] * len(arms)
        models = {"mixed": model}
    expected = identity | {"stage": stage, "seed": SEEDS[stage], "block_size": SHOTS, "target": TARGET,
                           "arms": list(arms), "previous_errors": previous, "controls": controls,
                           "selection_sha256": digest(root / "selection.csv"),
                           "source_sha256_of_table": digest(root / "source.csv") if prior else None,
                           "graphs": {k: {"rows": [list(r) for r in g.rows], "forms": [list(r) for r in g.forms]}
                                      for k, g in graphs.items()}}
    if not path.exists():
        atomic(path, expected)
    if load(path) != expected:
        raise ValueError("manifest changed")
    return target_dir, circuit, models, expected, digest(path), jobs, (osd if jobs is not None else None), graphs


def sample(circuit, stage, case, index):
    seed = block_seed(block_seed(SEEDS[stage], case), index)
    return circuit.compile_detector_sampler(seed=seed).sample(SHOTS, separate_observables=True)


def unique_shots(detectors):
    keys, first, inverse = np.unique(np.packbits(detectors, axis=1), axis=0, return_index=True, return_inverse=True)
    return keys, first, inverse.reshape(-1)


def tuned_prediction(model, detectors, arms, jobs, osd):
    """Share identical BP trajectories across the plain and OSD arms."""
    source, replay, tuned = 3, 4, 5
    paired = run_batch(model, detectors, (arms[source], arms[tuned]),
                       (jobs[source], jobs[tuned]), osd)
    baseline = {key: value[:1] for key, value in paired.items()}
    selected = paired["selected"][0, 0]
    sweeps = paired["path_work"][0, 0, 0, 0]
    earlier = (baseline if selected == 0 and sweeps < 99 else
               run_batch(model, detectors, (arms[replay],), (jobs[replay],), osd))
    result = {key: np.concatenate([baseline[key], earlier[key], value[1:],
                                   baseline[key], earlier[key], value[1:]], axis=0)
              for key, value in paired.items()}
    result["osd_states"][:3] = 255
    result["performance"][:3, :, 1:] = 0
    return result


def decoder(stage, models, jobs, osd, length, arms):
    if stage == "grid":
        decoders = {k: Decoder(model) for k, model in models.items()}
        from source_kernel import CompiledNonbinaryBP as Figure3BP
        for dec in decoders.values():
            dec.bp = Figure3BP(dec.bp.model)
    else:
        model = models["mixed"]

    @lru_cache(maxsize=8192)
    def predict(key):
        detectors = np.unpackbits(np.frombuffer(key, dtype=np.uint8), count=length)[None, :].astype(bool)
        if stage == "grid":
            row = {}
            for family, dec in decoders.items():
                bp, fallback, meters = dec.decode(detectors)
                meters[:, [0, 5]] = 0
                row.update({f"{family}_bp": bp, f"{family}_osd": fallback, f"{family}_work": meters})
            return row
        row = (tuned_prediction(model, detectors, arms, jobs, osd) if stage == "tuned" else
               run_batch(model, detectors, arms, jobs, osd))
        row["performance"][..., :2] = 0
        return row

    return predict


def evaluate(event, models, maps, detectors, truth, first, inverse, arms, graphs, edges=None):
    """Audit unique decoder paths and evaluate every original sampled shot."""
    freq = np.bincount(inverse)
    meters = {}
    if set(models) == {"mixed"} and "candidates" in event:
        model = models["mixed"]
        h, logical = maps["mixed"]
        outcomes = (adjudicate(event, model, detectors[first], truth[first], arms, graphs, edges, check_model=False)
                    if edges is not None else None)
        for j, arm in enumerate(arms):
            states = event["candidates"][j, np.arange(len(first)), event["selected"][j].clip(0)].copy()
            perf = event["performance"][j]
            fallback = perf[:, 3].astype(bool)
            states[fallback] = event["osd_states"][j, fallback]
            bits = matrix_states(model, states)
            prediction = ((logical @ bits.T).T & 1)
            matched = np.all(((h @ bits.T).T & 1) == detectors[first], axis=1)
            controller = (event["selected"][j] < 0) & ~fallback
            work = event["path_work"][j].sum(axis=1)
            counters = (work[:, 0], work[:, 1:3].sum(axis=1), perf[:, 3], perf[:, 2])
            wrong = np.any(prediction[inverse] != truth, axis=1)
            if outcomes is not None and not np.array_equal(outcomes[j][0], controller | np.any(prediction != truth[first], axis=1)):
                raise ValueError("follow-up scoring modes disagree")
            meters[arm] = (wrong, ~matched[inverse], controller[inverse], counters)
    else:
        from report import verify_outcomes
        for arm in arms:
            family, kind = arm.split("_")
            h, logical = maps[family]
            work = event[f"{family}_work"]
            bits = event[arm]
            detector, _ = verify_outcomes((h, logical), bits, detectors[first], truth[first])
            prediction = ((logical @ np.unpackbits(bits, axis=1, count=h.shape[1],
                                                 bitorder="little").T).T & 1)
            if (np.any(work < 0) or np.any(work[:, 1] > 100)
                    or (kind == "osd" and detector.any())
                    or (kind == "bp" and not np.array_equal(detector, work[:, 4] != 0))):
                raise ValueError("source parity or work mismatch")
            idle = np.zeros(len(first), dtype=np.int64)
            counters = (work[:, 1], work[:, 2:4].sum(axis=1),
                        work[:, 4] if kind == "osd" else idle, work[:, 6] if kind == "osd" else idle)
            wrong = np.any(prediction[inverse] != truth, axis=1)
            meters[arm] = (wrong, detector[inverse], detector[inverse], counters)
    return {arm: dict(zip(FIELDS, map(int, (wrong.sum(), invalid.sum(), (wrong | invalid).sum(),
                                            controller.sum(), *(v @ freq for v in work))), strict=True))
            for arm, (wrong, invalid, controller, work) in meters.items()}


def read_progress(path, empty):
    try:
        return load(path)
    except OSError as error:
        if error.errno not in (errno.ESTALE, errno.ENOENT):
            raise
        return empty


def results(directory, identity, bound):
    counts = np.zeros((len(identity["arms"]), len(FIELDS)), dtype=np.int64)
    current = directory / "progress.json"
    checkpoint = read_progress(current, {"blocks": 0, "counts": counts.tolist()})
    counts = np.array(checkpoint["counts"])
    index = checkpoint["blocks"]
    while True:
        marker = directory / f"{index:08d}.json"
        if not marker.exists():
            break
        receipt = load(marker)
        if receipt["manifest"] != bound or receipt["block"] != index:
            raise ValueError("wrong block receipt")
        for k, arm in enumerate(identity["arms"]):
            counts[k] += [receipt["counts"][arm][f] for f in FIELDS]
        index += 1
        if np.all(counts[:, 0] + identity["previous_errors"] >= TARGET):
            return index, counts, True
    return index, counts, False


def work(root, stage, case, lane, lanes, max_blocks=None):
    directory, circuit, models, identity, bound, jobs, osd, graphs = inputs(root, stage, case)
    maps = {k: m.binary_image() for k, m in models.items()}
    predict = decoder(stage, models, jobs, osd, circuit.num_detectors, identity["arms"])
    done, progress = directory / "complete.json", directory / "progress.json"
    while not done.exists():
        head = read_progress(progress, {"blocks": 0})["blocks"]
        assigned = head + (lane - head) % lanes
        indices = dict.fromkeys((assigned, *range(head, head + lanes)))
        for index in indices:
            if max_blocks is not None and index >= max_blocks:
                continue
            path = directory / f"{index:08d}.npz"
            marker = path.with_suffix(".json")
            if marker.exists():
                continue
            with lock(path.with_suffix(".lock")) as held:
                if not held or marker.exists() or done.exists():
                    continue
                s, l = sample(circuit, stage, case, index)
                keys, first, inverse = unique_shots(s)
                rows = [predict(key.tobytes()) for key in keys]
                axis = 1 if jobs is not None else 0
                event = {k: np.concatenate([r[k] for r in rows], axis=axis) for k in rows[0]}
                counts = evaluate(event, models, maps, s, l, first, inverse, identity["arms"], graphs)
                seal(path, dict(event, detectors=s, truth=l, first=first, inverse=inverse))
                atomic(marker, {"manifest": bound, "block": index, "ledger": digest(path), "counts": counts})
                break
        else:
            if max_blocks is not None and head >= max_blocks:
                return
            time.sleep(.25)
        with lock(directory / "progress.lock") as held:
            if held and not done.exists():
                end, counts, complete = results(directory, identity, bound)
                update = {"blocks": end, "counts": counts.tolist(), "manifest": bound}
                if complete or end > read_progress(progress, {"blocks": 0})["blocks"]:
                    atomic(done if complete else progress, update)
                if complete:
                    print(stage, case, end * SHOTS, counts[:, 0].tolist(), flush=True)


def audit_range(root, stage, case, first_block, stop_block):
    directory, circuit, models, identity, bound, _, _, graphs = inputs(root, stage, case)
    maps = {k: m.binary_image() for k, m in models.items()}
    h, logical = maps["mixed"]
    edges = {}
    if stage != "grid":
        for arm in identity["arms"]:
            model = models["mixed"]
            if arm in graphs:
                model = graphs[arm].model
                augmented, projected = model.binary_image()
                if ((augmented[:h.shape[0]] != h).nnz or (projected != logical).nnz or
                        any(a.probabilities != b.probabilities for a, b in zip(model.columns,
                            models["mixed"].columns, strict=True))):
                    raise ValueError("extension changed the original model")
            edges[arm] = model.graph_statistics()["edges"]
    expected = load(directory / "complete.json")
    if expected["manifest"] != bound or not 0 <= first_block < stop_block <= expected["blocks"]:
        raise ValueError("audit range falls outside the completed cohort")
    totals = np.zeros((len(identity["arms"]), len(FIELDS)), dtype=np.int64)
    final_block = None
    for block in range(first_block, stop_block):
        path = directory / f"{block:08d}.npz"
        marker = path.with_suffix(".json")
        receipt = load(marker)
        if receipt["manifest"] != bound or receipt["ledger"] != digest(path) or receipt["block"] != block:
            raise ValueError("ledger receipt mismatch")
        with np.load(path, allow_pickle=False) as ledger:
            event = dict(ledger)
        s, l = sample(circuit, stage, case, block)
        _, first, inverse = unique_shots(s)
        for key, value in (("detectors", s), ("truth", l), ("first", first), ("inverse", inverse)):
            if not np.array_equal(event.pop(key), value):
                raise ValueError(f"Stim sample or index map mismatch: {key}")
        counts = evaluate(event, models, maps, s, l, first, inverse, identity["arms"], graphs, edges)
        if receipt["counts"] != counts:
            raise ValueError("independent score disagrees")
        totals += [[counts[arm][f] for f in FIELDS] for arm in identity["arms"]]
        final_block = [[counts[arm][f] for f in FIELDS] for arm in identity["arms"]]
    return {"manifest": bound, "first": first_block, "stop": stop_block,
            "counts": totals.tolist(), "last": final_block}


def finish(root, stage, case, reports):
    directory, _, _, identity, bound, _, _, _ = inputs(root, stage, case)
    expected = load(directory / "complete.json")
    index = 0
    totals = np.zeros((len(identity["arms"]), len(FIELDS)), dtype=np.int64)
    for report in reports:
        if report["first"] != index or report["manifest"] != bound or report["stop"] <= index:
            raise ValueError("missing or incompatible audit range")
        index = report["stop"]
        totals += report["counts"]
    if expected != {"blocks": index, "counts": totals.tolist(), "manifest": bound}:
        raise ValueError("terminal counts differ from checked ledgers")
    previous = np.array(identity["previous_errors"])
    if (not np.all(totals[:, 0] + previous >= TARGET)
            or np.all(totals[:, 0] - np.array(report["last"])[:, 0] + previous >= TARGET)):
        raise ValueError("stopping block differs from logical-error rule")
    n = index * SHOTS
    rows = []
    for arm, counts in zip(identity["arms"], totals, strict=True):
        row = dict(dict(zip(FIELDS, map(int, counts), strict=True)), code=identity["code"], p=identity["p"],
                   arm=arm, shots=n, status="complete", stage=stage)
        for field in ("logical_errors", "block_failures"):
            row[field+"_low"], row[field+"_high"] = interval(row[field], n)
        rows.append(row)
    atomic(root / "audits" / f"{stage}-{case:02d}.json", {"manifest": bound, "rows": rows})
    print("audited", stage, case, n, totals[:, 0].tolist(), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("work", "audit", "slice", "merge"))
    parser.add_argument("root", type=Path)
    parser.add_argument("stage", choices=SEEDS)
    parser.add_argument("case", type=int)
    parser.add_argument("--lane", type=int, default=0)
    parser.add_argument("--lanes", type=int, default=1)
    parser.add_argument("--max-blocks", type=int)
    parser.add_argument("--first", type=int)
    parser.add_argument("--stop", type=int)
    a = parser.parse_args()
    if a.mode == "work":
        work(a.root, a.stage, a.case, a.lane, a.lanes, a.max_blocks)
    elif a.mode == "slice":
        report = audit_range(a.root, a.stage, a.case, a.first, a.stop)
        path = a.root / "audits" / f"{a.stage}-{a.case:02d}"
        path.mkdir(exist_ok=True, parents=True)
        atomic(path / f"{a.first:08d}.json", report)
    elif a.mode == "merge":
        path = a.root / "audits" / f"{a.stage}-{a.case:02d}"
        finish(a.root, a.stage, a.case, (load(f) for f in sorted(path.glob("*.json"))))
    else:
        directory, *_ = inputs(a.root, a.stage, a.case)
        end = load(directory / "complete.json")["blocks"]
        finish(a.root, a.stage, a.case, [audit_range(a.root, a.stage, a.case, 0, end)])
