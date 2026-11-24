"""Freeze, screen and confirm circuit aSCED on the released memory circuits."""

import argparse
import csv
from dataclasses import asdict, replace
import fcntl
from hashlib import sha256
import itertools
import json
import os
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.sparse import csr_matrix
from scipy.stats import beta
import stim

from bp_registry.circuit.asced import AscedSpec, CircuitAsced
from bp_registry.circuit.dem import DemBinaryModel
from bp_registry.circuit.memory_benchmark import audit_candidates, source_masks

PARENT = Path("data/reproductions/priortilt-2611-13373")
ADVANCED = PARENT.with_name(PARENT.name + "-advanced-tuning")
BASES = ("x", "z")
BLOCK = 2048
TRIAL_TARGET = 20
TRIAL_CAP = 100_000_000
REFINE_SLOTS = 13
FINAL_SLOTS = 4


def digest(path):
    with path.open("rb") as stream:
        h = sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
        return h.hexdigest()


def read(path):
    return json.loads(path.read_text())


def atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    with tmp.open("wb") as f:
        np.savez_compressed(f, **data)
    tmp.replace(path)
    return digest(path)


def unique(values):
    return list(dict.fromkeys(values))


def configurations():
    values = [AscedSpec(groups=0)]
    for family, density in [("original", 0.0), ("duplicate", 0.5), ("xor", 0.5), ("mixed", 0.5)]:
        for groups, delta, iterations in [(4, 1, 60), (4, 2, 60), (8, 2, 80), (16, 2, 120), (16, 3, 120)]:
            values.append(AscedSpec(family, density, groups, delta, iterations))
        for d, a, b in [(0., 1., 0.), (.25, 1., 0.), (.4, 1., 0.), (.2, .9, .25),
                        (.35, .8, .5), (.2, .9, 0.)]:
            values.append(AscedSpec(family, density, 4, 2, 80, d, a, b))
        values.append(AscedSpec(family, density, 4, 2, 80, selection="weight"))
        values.append(AscedSpec(family, density, 4, 2, 80, split_order="posterior"))
        if family != "original":
            values.append(AscedSpec(family, density, 1, 0, 80))
            values.append(AscedSpec(family, 1.0, 8, 2, 80, .2, .9, .25))
    return unique(values)


def freeze(root, repo):
    source_plan = repo / ADVANCED / "plan.json"
    groups = read(source_plan)["groups"]
    cohorts = {}
    for group, point in groups.items():
        original = repo / ADVANCED / "results" / "screen" / group
        receipt = read(original / "screen.json")
        assert receipt["plan_sha256"] == digest(source_plan) and receipt["p"] == point["p"]
        cohorts[group] = {"lengths": receipt["shots_per_stage"]}
        for basis in BASES:
            old = original / f"{basis}-cohort.npz"
            new = root / "cohort" / group / old.name
            new.parent.mkdir(parents=True, exist_ok=True)
            new.write_bytes(old.read_bytes())
            assert digest(new) == receipt["bases"][basis]["sha256"]
            cohorts[group][basis] = digest(new)
    points = {}
    references = []
    for mode in ("xz", "xyz"):
        folder = repo / (PARENT if mode == "xz" else PARENT.with_name(PARENT.name + "-xyz"))
        for job in read(folder / "plan.json")["jobs"]:
            ident = (mode, job["code"], job["p"])
            points.setdefault(ident, {k: job[k] for k in ("code", "p", "cycles", "bases")} | {"mode": mode})
        with (folder / "comparison.csv").open() as f:
            references.extend(dict(r, mode=mode) for r in csv.DictReader(f))
    for point in list(points.values()) + list(groups.values()):
        parent = PARENT if point["mode"] == "xz" else PARENT.with_name(PARENT.name + "-xyz")
        for side in point["bases"].values():
            if "path" not in side:
                side["path"] = str(parent / "circuits" / side["file"])
            source = repo / side["path"]
            target = root / "input" / side["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read_bytes())
            if digest(target) != side["sha256"]:
                raise ValueError(f"released Stim circuit hash differs: {source}")
    specs = configurations()
    screen = {"cpu": [], "cuda": []}
    for group in sorted(groups):
        for i, spec in enumerate(specs):
            backend = "cpu" if group.startswith("xz") and spec.paths <= 16 else "cuda"
            screen[backend].append([group, i])
    inputs = {str(path.relative_to(root / "frozen")): digest(path) for path in (root / "frozen").rglob("*.py")}
    plan = {"schema": "circuit-dem-asced-v1", "stim_version": stim.__version__, "implementation": inputs,
            "groups": groups, "cohorts": cohorts, "points": list(points.values()), "references": references,
            "configurations": [asdict(s) for s in specs], "screen": screen,
            "seed": 202611231427, "batch": BLOCK, "target_errors": TRIAL_TARGET, "max_shots": TRIAL_CAP}
    return plan


def recovery_specs(original):
    specs = [AscedSpec(groups=0), original]
    for f, r in (("original", 0.), ("duplicate", .5), ("xor", .5), ("mixed", .5)):
        base = AscedSpec(f, r, 8, 1, 120, .35, .8, .5, quotient_splits=True, retry=True)
        for cap, groups, delta in ((120, 4, 1), (120, 8, 1), (160, 4, 2),
                                   (200, 8, 2), (240, 16, 2), (320, 16, 3)):
            specs.append(replace(base, iterations=cap, groups=groups, delta=delta))
        specs.extend([replace(base, damping=d, alpha=a, beta=b)
                      for d, a, b in ((.55, 1., 0.), (.2, .9, .15), (.65, .9, .25))])
        specs.append(replace(base, quotient_splits=False))
        specs.append(replace(base, retry=False))
    return unique(specs)


def extract_recovery_shots(parent, index):
    directory = parent / "points" / f"{index:03d}"
    summary = directory / "summary.json"
    assert read(summary)["complete"] and read(directory / "audit.json")["summary_sha"] == digest(summary)
    retained = []
    for marker in sorted(directory.glob("[0-9]*.json")):
        path = marker.with_suffix(".npz")
        if read(marker)["sha256"] != digest(path):
            raise ValueError("source trial chunk changed")
        with np.load(path, allow_pickle=False) as z:
            hard = np.any(z["path_stats"][:, :, 1] > 0, axis=1)
            ids = int(marker.stem) + np.flatnonzero(hard)
            retained.append((z["detectors"][hard], z["observables"][hard], ids))
    return tuple(np.concatenate(x) for x in zip(*retained, strict=True))


def recovery(root, repo, parent):
    plan = freeze(root, repo)
    original_plan = read(parent / "plan.json")
    plan["recovery"] = {"parent_plan_sha256": digest(parent / "plan.json")}
    groups, cohorts, points = {}, {}, []
    screen = dict(cpu=[], cuda=[])
    original_specs = [read(parent / "selection" / f"xz-{code.lower()}.json")["winner"]["configuration"]
                      for code in ("BB144", "BB70")]
    if original_specs[0] != original_specs[1]:
        raise ValueError("expected the two identical first-wave configurations")
    specs = recovery_specs(AscedSpec(**original_specs[0]))
    for code, rate in (("BB144", .003), ("BB70", .002)):
        group = f"xz-{code.lower()}"
        index, point = next((i, p) for i, p in enumerate(original_plan["points"])
                            if (p["mode"], p["code"], p["p"]) == ("xz", code, rate))
        tape = {basis: extract_recovery_shots(parent, 2 * index + i) for i, basis in enumerate(BASES)}
        count = min(640, *(len(v[0]) for v in tape.values()))
        if count < 12:
            raise ValueError("insufficient recovery examples")
        split = count // 4
        cohorts[group] = {"lengths": [split, split, count - 2 * split]}
        for b, (det, obs, ids) in tape.items():
            values = np.random.default_rng(plan["seed"] + index * 2 + BASES.index(b)).permutation(len(ids))[:count]
            path = root / "cohort" / group / f"{b}-cohort.npz"
            cohorts[group][b] = save(path, dict(detectors=det[values], observables=obs[values], indices=ids[values]))
        groups[group] = point
        points.append(point)
        for i, spec in enumerate(specs):
            k = "cpu" if spec.paths <= 18 and spec.iterations <= 160 else "cuda"
            screen[k].append([group, i])
    plan.update(groups=groups, cohorts=cohorts, points=points, screen=screen, seed=202611231846,
                configurations=[asdict(s) for s in specs])
    return plan


def circuit_model(root, point, basis):
    case = point["bases"][basis]
    filename = root / "input" / case["path"]
    if digest(filename) != case["sha256"]:
        raise ValueError("Stim input differs from the frozen plan")
    circuit = stim.Circuit.from_file(str(filename))
    dem = circuit.detector_error_model(decompose_errors=False)
    model = DemBinaryModel.from_dem(dem)
    return circuit, model, source_masks(dem)


def evaluate(decoder, detectors, observables, masks):
    model = decoder.model
    packets = {}
    matrix = csr_matrix(model.observable_matrix)
    for i in range(0, len(detectors), decoder.capacity):
        stop = i + decoder.capacity
        syn = np.unpackbits(detectors[i:stop], count=model.table.check_count, axis=1, bitorder="little")
        chosen, meter, path, paths, splits, costs = decoder.decode(syn)
        obs = np.packbits(((matrix @ chosen.T).T & 1) ^ model.observable_bias, axis=1, bitorder="little")
        data = dict(candidate=np.packbits(chosen, axis=1, bitorder="little"), prediction=obs,
                    stats=meter[:, [1, 2, 0, 3]], winner=path, path_stats=paths, splitters=splits, path_costs=costs)
        for k, v in data.items():
            packets.setdefault(k, []).append(v)
    data = {key: np.concatenate(parts) for key, parts in packets.items()}
    # Parse original DEM rows independently of the controller's working graph.
    summary = audit_candidates(data["candidate"], detectors, observables, data["prediction"], data["stats"], *masks)
    return dict(**data, detectors=detectors, observables=observables), summary


def cohort(root, plan, group, basis, phase):
    path = root / "cohort" / group / f"{basis}-cohort.npz"
    if digest(path) != plan["cohorts"][group][basis]:
        raise ValueError("screening cohort hash differs")
    lengths = plan["cohorts"][group]["lengths"]
    start = sum(lengths[:phase])
    with np.load(path, allow_pickle=False) as data:
        return tuple(data[key][start:start + lengths[phase]] for key in ("detectors", "observables", "indices"))


def trial(root, plan, sha, group, spec, phase, index, backend):
    dest = root / ("coarse", "refine", "holdout")[phase] / group / f"{index:03d}"
    dest.mkdir(parents=True, exist_ok=True)
    expected = dict(plan_sha=sha, group=group, configuration=asdict(spec), phase=phase, backend=backend, index=index)
    if (dest / "result.json").exists():
        record = read(dest / "result.json")
        if any(record[k] != v for k, v in expected.items()):
            raise ValueError("existing trial identity differs")
        return
    bases = {}
    for basis in BASES:
        _, model, masks = circuit_model(root, plan["groups"][group], basis)
        det, obs, ids = cohort(root, plan, group, basis, phase)
        decoder = CircuitAsced(model, spec, backend)
        start = perf_counter()
        data, counts = evaluate(decoder, det, obs, masks)
        bases[basis] = dict(counts=counts.tolist(), sweeps=int(data["stats"][:, 0].sum()),
                            edge_updates=int(data["stats"][:, 1].sum()), seconds=perf_counter() - start,
                            graph=decoder.working.sha256, extra_checks=len(decoder.working.pairs),
                            ledger_sha256=save(dest / f"{basis}.npz", dict(data, cohort_indices=ids)))
    atomic(dest / "result.json", dict(expected, bases=bases))


def rankings(root, sha, stage, group):
    candidates = []
    for file in (root / stage / group).glob("*/result.json"):
        record = read(file)
        if record["plan_sha"] != sha:
            raise ValueError("result plan hash differs")
        for b, result in record["bases"].items():
            if result["ledger_sha256"] != digest(file.parent / f"{b}.npz"):
                raise ValueError("result ledger hash differs")
        candidates.append(record)
    if not candidates:
        raise ValueError(f"no {stage} results for {group}")
    return sorted(candidates, key=lambda r: (
        sum(x["counts"][1] for x in r["bases"].values()),
        sum(x["edge_updates"] for x in r["bases"].values()), r["index"],
    ))


def refine_spec(s):
    if s.groups == 0:
        return [s, AscedSpec(), AscedSpec("mixed", .5)]
    variants = [s, replace(s, damping=min(.8, s.damping + .15)),
                replace(s, damping=max(0., s.damping - .15)),
                replace(s, alpha=max(.65, s.alpha - .1), beta=s.beta + .15),
                replace(s, iterations=min(640, s.iterations + 60))]
    if s.delta:
        variants.append(replace(s, groups=min(32, s.groups * 2)))
    else:
        variants.append(replace(s, groups=8, delta=2))
    return variants


def pick(root, plan, sha, stage):
    for group in plan["groups"]:
        result = rankings(root, sha, stage, group)
        ensembles = [r for r in result if r["configuration"]["groups"] > 0]
        if stage == "coarse":
            best = [AscedSpec(**r["configuration"]) for r in ensembles[:2]]
            values = unique([AscedSpec(groups=0)] + list(itertools.chain.from_iterable(map(refine_spec, best))))
            if len(values) > REFINE_SLOTS:
                raise ValueError("refinement task range is insufficient")
            atomic(root / "lists" / f"{group}-refine.json", [asdict(v) for v in values])
        elif stage == "refine":
            values = [AscedSpec(groups=0)] + [AscedSpec(**r["configuration"]) for r in ensembles[:FINAL_SLOTS - 1]]
            atomic(root / "lists" / f"{group}-holdout.json", [asdict(v) for v in values])
        else:
            atomic(root / "selection" / f"{group}.json", {"plan_sha": sha, "winner": ensembles[0], "holdout": result})


def tally(data, keep):
    a = data["stats"][:keep]
    fail = np.any(data["prediction"][:keep] != data["observables"][:keep], axis=1)
    categories = np.bincount(2 * (a[:, 2] == 0) + fail, minlength=4)
    return np.array([keep, np.count_nonzero(fail), *categories, a[:, 0].sum(), a[:, 1].sum(), a[:, 3].sum()], dtype=np.int64)


def verify_ledger(data, model, masks, spec):
    counts = audit_candidates(data["candidate"], data["detectors"], data["observables"],
                              data["prediction"], data["stats"], *masks)
    stats, paths, costs, winner = (data[k] for k in ("stats", "path_stats", "path_costs", "winner"))
    if paths.shape != (len(stats), spec.paths, 4) or costs.shape != paths.shape[:2]:
        raise ValueError("invalid path ledger dimensions")
    probe = stats[:, [0, 1, 3]] - paths[:, :, 1:].sum(axis=1)
    if np.any(probe < 0) or np.any(probe[:, 0] > 40) or np.any(probe[:, 1] != 2 * len(model.variables) * probe[:, 0]):
        raise ValueError("invalid probe work")
    if spec.paths:
        if not np.array_equal(paths[:, :, 0].astype(bool), np.isfinite(costs)) or np.any(paths[:, :, 1] > spec.iterations):
            raise ValueError("invalid path status or work")
        expected = np.where(np.isfinite(costs).any(axis=1), np.argmin(costs, axis=1), -1)
        if not np.array_equal(winner, expected):
            raise ValueError("winner disagrees with first-minimum path choice")
        selected = np.flatnonzero(winner >= 0)
        if len(selected):
            chosen = np.unpackbits(data["candidate"][selected], axis=1, bitorder="little",
                                   count=model.table.variable_count)
            branches = winner[selected]
            affine = branches < spec.affine_paths
            pins = data["splitters"][selected[affine], branches[affine] >> spec.delta]
            bits = ((branches[affine, None] >> np.arange(spec.delta)) & 1)
            if np.any(chosen[affine][np.arange(len(pins))[:, None], pins] != bits):
                raise ValueError("winner violates its affine assignment")
            selected_cost = ((chosen * model.prior_llrs).sum(axis=1) if spec.selection == "prior" else chosen.sum(axis=1))
            if not np.array_equal(selected_cost, costs[selected, branches]):
                raise ValueError("winner's cost differs from path score")
    elif np.any(winner != -1):
        raise ValueError("plain control has an ensemble winner")
    totals = tally(data, len(stats))
    if not np.array_equal(totals[:6], counts):
        raise ValueError("independent evaluator totals differ")
    return totals


def audit(root, plan, sha, index):
    point, basis = plan["points"][index // 2], BASES[index % 2]
    dest = root / "points" / f"{index:03d}"
    summary = read(dest / "summary.json")
    if not summary["complete"] or summary["plan_sha"] != sha:
        raise ValueError("audit requires the terminal point")
    _, model, masks = circuit_model(root, point, basis)
    spec = AscedSpec(**summary["configuration"])
    counters = np.zeros(9, np.int64)
    markers = sorted(dest.glob("[0-9]*.json"))
    for marker in markers:
        record = read(marker)
        if int(marker.stem) != counters[0]:
            raise ValueError("noncontiguous retained shot prefix")
        path = marker.with_suffix(".npz")
        if record["sha256"] != digest(path):
            raise ValueError("audit detected a changed chunk")
        with np.load(path, allow_pickle=False) as data:
            delta = verify_ledger(data, model, masks, spec)
        if record["counts"] != delta.tolist():
            raise ValueError("chunk counters differ from retained rows")
        counters += delta
    if counters.tolist() != summary["counts"] or not (counters[0] == plan["max_shots"] or counters[1] == plan["target_errors"]):
        raise ValueError("summary or terminal stopping counts differ")
    atomic(dest / "audit.json", {"plan_sha": sha, "summary_sha": digest(dest / "summary.json"), "chunks": len(markers)})


def confirm(root, plan, sha, index, backend):
    point = plan["points"][index // 2]
    basis = BASES[index % 2]
    group = f"{point['mode']}-{point['code'].lower()}"
    selection = root / "selection" / f"{group}.json"
    chosen = read(selection)
    assert chosen["plan_sha"] == sha
    spec = AscedSpec(**chosen["winner"]["configuration"])
    circuit, model, masks = circuit_model(root, point, basis)
    decoder = CircuitAsced(model, spec, backend)
    dest = root / "points" / f"{index:03d}"
    dest.mkdir(parents=True, exist_ok=True)
    with (dest / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        configuration = dict(plan_sha=sha, selection_sha=digest(selection), mode=point["mode"], code=point["code"],
                             p=point["p"], cycles=point["cycles"], basis=basis, configuration=asdict(spec), backend=backend,
                             circuit_sha=point["bases"][basis]["sha256"], dem_sha=model.dem_sha256, graph_sha=decoder.working.sha256)
        manifest = dest / "manifest.json"
        if manifest.is_file() and read(manifest) != configuration:
            raise ValueError("point manifest changed")
        atomic(manifest, configuration)
        counters = np.zeros(9, dtype=np.int64)
        for start in range(0, plan["max_shots"], plan["batch"]):
            path = dest / f"{start:09d}.npz"
            marker = path.with_suffix(".json")
            if marker.is_file():
                record = read(marker)
                if record["sha256"] != digest(path):
                    raise ValueError("committed ledger hash differs")
                delta = np.asarray(record["counts"], dtype=np.int64)
            else:
                material = f"{plan['seed']}:{index}:{start}".encode()
                seed = int.from_bytes(sha256(material).digest()[:8], "little")
                size = min(plan["batch"], plan["max_shots"] - start)
                det, obs = circuit.compile_detector_sampler(seed=seed).sample(size, separate_observables=True, bit_packed=True)
                data, _ = evaluate(decoder, det, obs, masks)
                errors = np.flatnonzero(np.any(data["prediction"] != obs, axis=1))
                remaining = plan["target_errors"] - counters[1]
                keep = int(errors[remaining - 1]) + 1 if len(errors) >= remaining else size
                delta = tally(data, keep)
                record = dict(sha256=save(path, {k: v[:keep] for k, v in data.items()}), counts=delta.tolist(), seed=seed)
                atomic(marker, record)
            counters += delta
            stop = counters[1] == plan["target_errors"] or counters[0] == plan["max_shots"]
            if stop or start % (plan["batch"] * 16) == 0:
                atomic(dest / "summary.json", dict(configuration, complete=bool(stop), counts=counters.tolist()))
            if stop:
                return


def qualified(root, plan, sha, index):
    group = sorted(plan["groups"])[index]
    records = []
    for b in BASES:
        _, model, masks = circuit_model(root, plan["groups"][group], b)
        det, obs, _ = cohort(root, plan, group, b, 0)
        for spec in (AscedSpec(groups=0), AscedSpec(groups=2, delta=1, iterations=20),
                     AscedSpec("mixed", .25, 2, 1, 20, .3, .9, .2,
                               quotient_splits=bool(plan.get("recovery")), retry=bool(plan.get("recovery")))):
            outputs = [evaluate(CircuitAsced(model, spec, backend), det[:4], obs[:4], masks) for backend in ("cpu", "cuda")]
            left, right = outputs
            if any(not np.array_equal(left[0][k], right[0][k]) for k in left[0]):
                raise ValueError(f"CPU/CUDA disagreement on the matched qualification cohort {group}/{b}/{spec}")
            records.append(dict(basis=b, configuration=asdict(spec), counts=left[1].tolist()))
    atomic(root / "qualified" / f"{group}.json", dict(plan_sha=sha, group=group, trials=records))


def interval(errors, shots, completed, target):
    if not completed:
        return None, None
    lower = beta.ppf(.0125, errors, shots - errors + 1) if errors else 0.
    upper = beta.ppf(.9875, errors if errors == target else errors + 1,
                     shots - errors + int(errors != target)) if errors < shots else 1.
    return lower, upper


def collect(root, plan, sha):
    records = []
    for index, point in enumerate(plan["points"]):
        paths = [root / "points" / f"{2 * index + i:03d}" / "summary.json" for i in range(2)]
        row = {k: point[k] for k in ("mode", "code", "p", "cycles")}
        measurements = []
        for basis, path in zip(BASES, paths, strict=True):
            if path.is_file():
                result = read(path)
                if result["plan_sha"] != sha:
                    raise ValueError("point plan hash differs")
                n, k, valid_good, valid_bad, invalid_good, invalid_bad, sweeps, edges, guards = result["counts"]
                low, high = interval(k, n, result["complete"], plan["target_errors"])
                measurements.append((k/n, low, high))
                row.update({f"{basis}_{key}": value for key, value in
                            dict(shots=n, errors=k, type_i=invalid_bad, type_ii=valid_bad, nonconverged=invalid_good+invalid_bad,
                                 mean_sweeps=sweeps/n, mean_directed_edge_updates=edges/n, complete=result["complete"]).items()})
                proof = path.with_name("audit.json")
                row[f"{basis}_audited"] = proof.is_file() and read(proof)["summary_sha"] == digest(path)
        if len(measurements) == 2:
            row["ler_per_cycle"] = sum(t[0] for t in measurements) / point["cycles"]
            if all(t[1] is not None for t in measurements):
                row["ci95_low"] = sum(t[1] for t in measurements) / point["cycles"]
                row["ci95_high"] = sum(t[2] for t in measurements) / point["cycles"]
        for ref in plan["references"]:
            if (ref["mode"], ref["code"], float(ref["p"])) == (point["mode"], point["code"], point["p"]):
                row[f"{ref['method']}_reference_ler"] = ref["ler_per_cycle"]
                row[f"{ref['method']}_paper_ler"] = ref["paper_ler_per_cycle"]
        records.append(row)
    path = root / "comparison.csv"
    tmp = path.with_suffix(".tmp")
    with tmp.open("w") as f:
        w = csv.DictWriter(f, list(dict.fromkeys(k for r in records for k in r)), lineterminator="\n")
        w.writeheader()
        w.writerows(records)
    tmp.replace(path)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=("freeze", "qualify", "coarse", "refine", "holdout",
                                    "pick-refine", "pick-holdout", "pick-final", "confirm", "audit", "collect"))
    p.add_argument("root", type=Path)
    p.add_argument("--repo", type=Path)
    p.add_argument("--parent", type=Path)
    p.add_argument("--index", type=int, default=0)
    p.add_argument("--backend", choices=("cpu", "cuda"), default="cpu")
    args = p.parse_args()
    root = args.root
    if args.mode == "freeze":
        plan = recovery(root, args.repo, args.parent) if args.parent else freeze(root, args.repo)
        atomic(root / "plan.json", plan)
        print(json.dumps({k: len(v) for k, v in plan["screen"].items()} |
                         {"basis_points": 2 * len(plan["points"]), "groups": len(plan["groups"])}))
        return
    path = root / "plan.json"
    plan, sha = read(path), digest(path)
    if stim.__version__ != plan["stim_version"] or any(
            digest(root / "frozen" / file) != v for file, v in plan["implementation"].items()):
        raise ValueError("frozen execution differs from the plan")
    if args.mode == "qualify":
        qualified(root, plan, sha, args.index)
    elif args.mode == "coarse":
        group, i = plan["screen"][args.backend][args.index]
        trial(root, plan, sha, group, AscedSpec(**plan["configurations"][i]), 0, i, args.backend)
    elif args.mode in ("refine", "holdout"):
        limit = REFINE_SLOTS if args.mode == "refine" else FINAL_SLOTS
        group = sorted(plan["groups"])[args.index // limit]
        i = args.index % limit
        spec = read(root / "lists" / f"{group}-{args.mode}.json")
        if i < len(spec):
            trial(root, plan, sha, group, AscedSpec(**spec[i]), 1 if args.mode == "refine" else 2, i, args.backend)
    elif args.mode.startswith("pick-"):
        pick(root, plan, sha, {"pick-refine": "coarse", "pick-holdout": "refine", "pick-final": "holdout"}[args.mode])
    elif args.mode == "confirm":
        confirm(root, plan, sha, args.index, args.backend)
    elif args.mode == "audit":
        audit(root, plan, sha, args.index)
    else:
        collect(root, plan, sha)


if __name__ == "__main__":
    main()
