"""Adaptive mixed-DEM tuning and independent, budget-matched aSCED."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import itertools
import json
import os
from pathlib import Path
import sys
import time

import numpy as np
from scipy.stats import qmc
import stim

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run import BATCH, NAME, Decoder, atomic, block_seed, cases, digest, with_rate
from bp_registry.canonical.nonbinary import CompiledNonbinaryBP, NonbinaryBpControls
from bp_registry.circuit.asced_nonbinary import MixedDemAsced, affine_bank
from bp_registry.circuit.nonbinary_dem import NonbinaryDem

MAX_SWEEPS = 100
SHARDS = 4
BLOCKS = 16
SEEDS = {"training": 26112931, "selection": 26112932, "tuned": 26112941, "asced": 26112951}
PATH_METER = ("iterations", "check_messages", "variable_messages", "admitted")
METERS = ("bp_ns", "osd_ns", "osd_candidates", "fallback_used")
TUNED_ARMS = ("source_100", "source_99", "tuned", "source_100_osd", "source_99_osd", "tuned_osd")
ASCED_ARMS = ("tuned", "overcomplete", "asced_2x50", "asced_4x25")


def samples(circuit, stage, case, shard, block, count=BATCH):
    identity = block_seed(SEEDS[stage], case * 4096 + shard)
    sampler = circuit.compile_detector_sampler(seed=block_seed(identity, block))
    return sampler.sample(count, separate_observables=True)


def setup(root, case):
    code, p = cases()[case]
    dest = root / f"{case:02d}-{code}-p{p:.7f}"
    source = root / "circuits" / f"{NAME[code]}.stim"
    circuit = with_rate(stim.Circuit.from_file(source), p)
    path = dest / "circuit.stim"
    dest.mkdir(parents=True, exist_ok=True)
    expected = str(circuit) + "\n"
    if not path.exists():
        temporary = path.with_name(f".circuit.{os.getpid()}")
        temporary.write_text(expected)
        temporary.replace(path)
    if path.read_text() != expected:
        raise ValueError("circuit identity changed")
    producer = root / "bin/nonbinary-dem"
    model = NonbinaryDem.from_circuit(path, producer=producer)
    identity = {"case": case, "code": code, "p": p, "source_sha256": digest(source),
                "circuit_sha256": digest(path), "producer_sha256": digest(producer),
                "stim_version": stim.__version__, "inputs_sha256": digest(root / "inputs.sha256")}
    return dest, circuit, model, identity


def prng_design(seed):
    points = qmc.Sobol(3, scramble=True, seed=seed).random_base2(3)
    yield NonbinaryBpControls()
    yield NonbinaryBpControls("min-sum", 0., 1., 0.)
    for point in points:
        damping = round(float(point[0] * .7), 6)
        yield NonbinaryBpControls("min-sum", damping, round(float(.55 + .7 * point[1]), 6),
                                  round(float(.8 * point[2]), 6))
    for point in points[::2]:
        yield NonbinaryBpControls(damping=round(float(.7 * point[0]), 6))


def neighborhood(controls, width):
    for delta_d in (-1, 1):
        new = np.clip(controls.damping + delta_d * width, 0., .85)
        yield NonbinaryBpControls(controls.rule, float(round(new, 7)), controls.alpha, controls.beta)
    if controls.rule == "min-sum":
        for da, db in ((-1,-1), (-1,1), (1,-1), (1,1)):
            alpha = float(round(np.clip(controls.alpha + da * width * .8, .45, 1.45), 7))
            beta = float(round(np.clip(controls.beta + db * width, 0., 1.25), 7))
            yield NonbinaryBpControls("min-sum", controls.damping, alpha, beta)


def score(basis_decoder, model, controls, syndromes, truth):
    decoder = CompiledNonbinaryBP(model, controls=controls)
    errors = np.empty(len(syndromes), dtype=np.uint8)
    candidates = np.empty((len(syndromes), len(model.columns)), dtype=np.uint8)
    work = np.empty((len(syndromes), 4), dtype=np.int64)
    for i, s in enumerate(syndromes):
        result = decoder.decode(s)
        candidates[i] = result.candidate
        work[i] = (result.iterations, result.check_messages, result.variable_messages, int(result.converged))
        parity = (basis_decoder.h @ decoder.expand(result.candidate)) & 1
        if bool(np.array_equal(parity, s)) != result.converged:
            raise ValueError("training output changed original syndrome")
        errors[i] = not result.converged or np.any(decoder.predict(result.candidate) != truth[i])
    return errors, candidates, work


def train(root, case, fast):
    dest, circuit, model, identity = setup(root, case)
    result = dest / "selection.json"
    evidence = dest / "training.npz"
    binding = identity | {"fast": fast, "seeds": SEEDS, "max_sweeps": MAX_SWEEPS}
    if result.exists():
        saved = json.loads(result.read_text())
        if saved["identity"] != binding or saved["training_sha256"] != digest(evidence):
            raise ValueError("stale tuning checkpoint")
        return
    base = CompiledNonbinaryBP(model)
    search_s, search_l = samples(circuit, "training", case, 0, 0, 64 if fast else 1024)
    iid_s, iid_l = samples(circuit, "training", case, 0, 1, 8 if fast else 96)
    hard_n = 8 if fast else 96
    difficulty = np.asarray([base.decode(s).iterations for s in search_s])
    hard = np.argsort(-difficulty, kind="stable")[:hard_n]
    training_s = np.concatenate((iid_s, search_s[hard]))
    training_l = np.concatenate((iid_l, search_l[hard]))
    fresh_s, fresh_l = samples(circuit, "selection", case, 0, 0, 16 if fast else 512)
    trained = {}
    rows, outputs, outcomes, work = [], [], [], []

    def evaluate_many(proposals, cohort, pool):
        pending = [c for c in dict.fromkeys(proposals) if cohort != "training" or c not in trained]
        syndromes, truth = (training_s, training_l) if cohort == "training" else (fresh_s, fresh_l)
        results = pool.map(lambda controls: score(base, model, controls, syndromes, truth), pending)
        ranked = {}
        for controls, (failure, candidates, metrics) in zip(pending, results, strict=True):
            row = {"cohort": cohort, "controls": asdict(controls), "failures": int(failure.sum()),
                   "iterations": int(metrics[:, 0].sum()), "updates": int(metrics[:, 1:3].sum())}
            rows.append(row)
            outputs.append(candidates)
            outcomes.append(failure)
            work.append(metrics)
            ranked[controls] = (row["failures"], row["updates"])
        if cohort == "training":
            trained.update(ranked)
        return ranked

    seed = block_seed(SEEDS["training"], case)
    design = prng_design(seed)
    workers = min(4, int(os.environ.get("SLURM_CPUS_PER_TASK", 1)))
    with ThreadPoolExecutor(max_workers=1 if fast else workers) as pool:
        evaluate_many(itertools.islice(design, 3) if fast else design, "training", pool)
        if not fast:
            for width in (.12, .055):
                leaders = [min((v for v in trained if v.rule == rule), key=trained.get)
                           for rule in ("sum-product", "min-sum")]
                evaluate_many(itertools.chain.from_iterable(neighborhood(lead, width) for lead in leaders),
                              "training", pool)
        finalists = list(dict.fromkeys([NonbinaryBpControls(), *sorted(trained, key=trained.get)[:5]]))
        validation = evaluate_many(finalists, "selection", pool)
        winner = min(finalists, key=validation.get)
    payload = {"training_detectors": training_s, "training_truth": training_l,
               "selection_detectors": fresh_s, "selection_truth": fresh_l,
               "hard_indices": hard, "screen_iterations": difficulty}
    for i, (candidates, failure, counters) in enumerate(zip(outputs, outcomes, work, strict=True)):
        payload[f"candidate_{i}"] = candidates
        payload[f"failure_{i}"] = failure
        payload[f"work_{i}"] = counters
    seal(evidence, payload)
    atomic(result, {"identity": binding, "selected": asdict(winner), "rows": rows, "training_sha256": digest(evidence)})
    print(case, "selected", asdict(winner), validation[winner], flush=True)


def seal(path, data):
    temp = path.with_name(f".{path.name}.{os.getpid()}")
    with temp.open("wb") as file:
        np.savez_compressed(file, **data)
    temp.replace(path)


def from_basis(bits, offsets, weights):
    return np.add.reduceat(bits * weights, offsets).astype(np.uint8)


def make_decoders(stage, dem, controls):
    tuned = CompiledNonbinaryBP(dem, controls=controls)
    if stage == "tuned":
        osd = Decoder(dem).osd
        neutral = CompiledNonbinaryBP(dem)
        jobs = ((neutral, 100), (neutral, 99), (tuned, 100)) * 2
        return TUNED_ARMS, jobs, osd
    graphs = affine_bank(dem)
    jobs = ((tuned, 100), *((MixedDemAsced(graph, controls), 100) for graph in graphs))
    return ASCED_ARMS, jobs, None


def run_batch(dem, syndromes, arms, jobs, osd):
    n, width = len(syndromes), len(dem.columns)
    candidates = np.full((len(arms), n, 4, width), 255, np.uint8)
    selected = np.full((len(arms), n), -1, np.int8)
    counts = np.zeros((len(arms), n), np.uint8)
    paths = np.zeros((len(arms), n, 4, len(PATH_METER)), np.int64)
    perf = np.zeros((len(arms), n, len(METERS)), np.int64)
    osd_states = np.full((len(arms), n, width), 255, np.uint8)
    ranks = [g.rank for g in dem.columns]
    offsets = np.r_[0, np.cumsum(ranks[:-1])]
    weights = np.asarray([1 << b for rank in ranks for b in range(rank)], np.uint8)
    for i, s in enumerate(syndromes):
        for j, (decoder, cap) in enumerate(jobs):
            start = time.perf_counter_ns()
            if isinstance(decoder, MixedDemAsced):
                _, observations, winner = decoder.decode(s)
            else:
                result = decoder.decode(s, max_iterations=cap, posterior_on_failure=arms[j].endswith("_osd"))
                observations, winner = (result,), 0 if result.converged else -1
            perf[j, i, 0] = time.perf_counter_ns() - start
            if arms[j].endswith("_osd") and winner < 0:
                start = time.perf_counter_ns()
                fallback = osd.decode(s.astype(np.uint8), observations[0].posterior_bit_llr)
                perf[j, i, 1:] = time.perf_counter_ns() - start, fallback.work["candidate_evaluations"], 1
                osd_states[j, i] = from_basis(fallback.candidate, offsets, weights)
            counts[j, i] = len(observations)
            selected[j, i] = winner
            for k, path in enumerate(observations):
                candidates[j, i, k] = path.candidate
                paths[j, i, k] = path.iterations, path.check_messages, path.variable_messages, int(path.converged)
    return {"candidates": candidates, "selected": selected, "path_counts": counts, "path_work": paths,
            "performance": perf, "osd_states": osd_states}


def matrix_states(model, states):
    ranks = np.asarray([g.rank for g in model.columns])
    if np.any(states >= (1 << ranks)):
        raise ValueError("state exceeds its categorical alphabet")
    return ((states[..., None] >> np.arange(4)) & 1)[..., np.arange(4) < ranks[:, None]].astype(np.uint8)


def read_selection(dest, identity, fast):
    file = dest / "selection.json"
    result = json.loads(file.read_text())
    expected = identity | {"fast": fast, "seeds": SEEDS, "max_sweeps": MAX_SWEEPS}
    if result["identity"] != expected:
        raise ValueError("tuning and confirmation model identities differ")
    if result["training_sha256"] != digest(dest / "training.npz"):
        raise ValueError("unchecked training ledger")
    return NonbinaryBpControls(**result["selected"]), digest(file)


def tuned_audit(root, case, fast):
    file = root / "tuned-audit.json"
    gate = json.loads(file.read_text())
    if (gate["stage"] != "tuned" or gate["fast"] != fast or case not in gate["cases"]
            or (not fast and gate["cases"] != list(range(len(cases()))))
            or gate["inputs_sha256"] != digest(root / "inputs.sha256")
            or gate["table_sha256"] != digest(root / "tuned-audit.csv")):
        raise ValueError("aSCED requires the matching completed tuned-BP audit")
    return digest(file)


def confirm(root, stage, case, shard, fast):
    dest, circuit, dem, identity = setup(root, case)
    controls, selection_sha = read_selection(dest, identity, fast)
    gate_sha = tuned_audit(root, case, fast) if stage == "asced" else None
    arms, jobs, osd = make_decoders(stage, dem, controls)
    directory = dest / stage / f"{shard:02d}"
    directory.mkdir(parents=True, exist_ok=True)
    cpu = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
               if line.startswith("model name"))
    graphs = {arm: {"rows": d.graph.rows, "forms": d.graph.forms, "caps": d.path_budgets}
              for arm, (d, _) in zip(arms, jobs, strict=True) if isinstance(d, MixedDemAsced)}
    bound = dict(identity, stage=stage, shard=shard, controls=asdict(controls), selection_sha256=selection_sha,
                 blocks=1 if fast else BLOCKS, seeds=SEEDS, arms=arms, graphs=graphs, fast=fast,
                 tuned_audit_sha256=gate_sha)
    manifest = directory / "manifest.json"
    if not manifest.exists():
        atomic(manifest, bound)
    if json.loads(json.dumps(bound)) != json.loads(manifest.read_text()):
        raise ValueError("confirmation manifest changed")
    warm_s, _ = samples(circuit, stage, case, shard, -1)
    probe = next((s for s in warm_s if np.any(s)), None)
    if probe is None:
        checks, _ = dem.binary_image()
        probe = checks[:, checks.indices[0]].toarray().ravel()
    run_batch(dem, probe[None], arms, jobs, osd)
    receipts = []
    for i in range(bound["blocks"]):
        path = directory / f"block-{i:03d}.npz"
        marker = path.with_suffix(".json")
        if not marker.exists():
            syndromes, truth = samples(circuit, stage, case, shard, i)
            data = run_batch(dem, syndromes, arms, jobs, osd)
            seal(path, {"syndromes": syndromes, "truth": truth, **data})
            atomic(marker, {"ledger_sha256": digest(path), "manifest_sha256": digest(manifest), "cpu": cpu})
        receipt = json.loads(marker.read_text())
        if receipt["ledger_sha256"] != digest(path) or receipt["manifest_sha256"] != digest(manifest):
            raise ValueError("invalid sealed block")
        receipts.append(digest(marker))
    atomic(directory / "complete.json", {"receipts": receipts, "manifest_sha256": digest(manifest)})
    print(stage, case, shard, len(receipts) * BATCH, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("train", "tuned", "asced"))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--task", type=int, required=True)
    parser.add_argument("--fast", action="store_true")
    args = parser.parse_args()
    if args.stage == "train":
        train(args.root, args.task, args.fast)
    else:
        case, shard = divmod(args.task, SHARDS)
        confirm(args.root, args.stage, case, shard, args.fast)


if __name__ == "__main__":
    main()
