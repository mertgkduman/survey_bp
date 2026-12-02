"""Replay fresh Stim streams, then score sealed choices on original maps."""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path

import numpy as np
from scipy.stats import binomtest

from campaign import (ASCED_ARMS, BATCH, BLOCKS, MAX_SWEEPS, SEEDS, SHARDS, TUNED_ARMS,
                      affine_bank, atomic, cases, digest, matrix_states, read_selection, samples, setup,
                      tuned_audit)
from run import interval


def classify(h, logical, states, model, detectors, truth):
    bits = matrix_states(model, states)
    valid = np.all(((h @ bits.T).T & 1) == detectors, axis=1)
    errors = np.any(((logical @ bits.T).T & 1) != truth, axis=1)
    return valid, errors


def training_audit(root, index, model, circuit, case, fast):
    record = json.loads((root / "selection.json").read_text())
    h, obs = model.binary_image()
    with np.load(root / "training.npz", allow_pickle=False) as event:
        search_s, search_l = samples(circuit, "training", case, 0, 0, 64 if fast else 1024)
        iid_s, iid_l = samples(circuit, "training", case, 0, 1, 8 if fast else 96)
        selection_s, selection_l = samples(circuit, "selection", case, 0, 0, 16 if fast else 512)
        screen = event["screen_iterations"]
        hard = np.argsort(-screen, kind="stable")[:8 if fast else 96]
        stage = {"training": (np.concatenate((iid_s, search_s[hard])), np.concatenate((iid_l, search_l[hard]))),
                 "selection": (selection_s, selection_l)}
        if (not np.array_equal(event["hard_indices"], hard) or np.any(screen < 0)
                or np.any(screen > MAX_SWEEPS)):
            raise ValueError(f"training screen at {index} changed")
        for name, (s, l) in stage.items():
            if not (np.array_equal(event[f"{name}_detectors"], s) and np.array_equal(event[f"{name}_truth"], l)):
                raise ValueError("training stimuli differ")
        for i, row in enumerate(record["rows"]):
            valid, wrong = classify(h, obs, event[f"candidate_{i}"], model, *stage[row["cohort"]])
            work = event[f"work_{i}"]
            wrong |= ~valid
            if (not np.array_equal(valid, work[:, 3]) or not np.array_equal(wrong, event[f"failure_{i}"])
                    or row["failures"] != wrong.sum() or row["updates"] != work[:, 1:3].sum()
                    or row["iterations"] != work[:, 0].sum() or np.any(work < 0)
                    or np.any(work[:, 0] > MAX_SWEEPS)):
                raise ValueError(f"training evidence differs at {index}:{i}")
    finalists = [row for row in record["rows"] if row["cohort"] == "selection"]
    if record["selected"] != min(finalists, key=lambda r: (r["failures"], r["updates"]))["controls"]:
        raise ValueError(f"selection differs at {index}")


def adjudicate(event, model, detectors, truth, arms, graphs, edge_counts, *, check_model=True):
    h, logical = model.binary_image()
    outcomes = []
    for j, arm in enumerate(arms):
        candidates = event["candidates"][j]
        counts = event["path_counts"][j]
        costs = event["path_work"][j]
        winner = event["selected"][j]
        meter = event["performance"][j]
        graph = graphs.get(arm)
        n_paths = 1 if graph is None else 1 << len(graph.forms)
        limit = 99 if arm.startswith("source_99") else MAX_SWEEPS // n_paths
        nonzero = detectors.any(axis=1)
        expected_count = np.where(nonzero, n_paths, 1)
        if not np.array_equal(counts, expected_count) or np.any(meter < 0) or np.any(costs < 0):
            raise ValueError(f"invalid path or work record for {arm}")
        if np.any(costs.sum(axis=1)[:, 0] > MAX_SWEEPS) or np.any(costs[~nonzero, :, :3]):
            raise ValueError(f"budget or zero syndrome violated for {arm}")
        live = np.arange(costs.shape[1])[None] < counts[:, None]
        sweeps = costs[..., 0]
        edge_count = edge_counts[arm]
        if (np.any(sweeps > limit) or np.any(costs[~live])
                or not np.array_equal(costs[..., 1], edge_count * sweeps)
                or not np.array_equal(costs[..., 2],
                                      edge_count * ((sweeps > 0) + np.minimum(sweeps, limit - 1)))):
            raise ValueError(f"directed message accounting differs for {arm}")
        if np.any(meter[~nonzero, 3]) or np.any(meter[:, 3] > 1):
            raise ValueError(f"invalid fallback at zero syndrome for {arm}")
        if graph is not None:
            augmented, unchanged_l = graph.model.binary_image()
            if check_model and ((augmented[:h.shape[0]] != h).nnz or (unchanged_l != logical).nnz):
                raise ValueError("aSCED changed an original projection")
            if check_model and any(a.probabilities != b.probabilities
                   for a, b in zip(graph.model.columns, model.columns, strict=True)):
                raise ValueError("aSCED changed a joint prior")
            targets = np.stack([np.asarray([graph.target(s, k) for s in detectors]) for k in range(n_paths)])
        else:
            augmented = h
            targets = detectors[None]
        valid_paths = np.zeros((len(detectors), n_paths), dtype=bool)
        wrong_paths = np.zeros_like(valid_paths)
        weight = np.full_like(valid_paths, np.inf, dtype=float)
        for k in range(n_paths):
            included = counts > k
            states = candidates[included, k]
            valid, wrong = classify(augmented, logical, states, model, targets[k, included], truth[included])
            valid_paths[included, k] = valid
            wrong_paths[included, k] = wrong
            if not np.array_equal(costs[:, k, 3], valid_paths[:, k]):
                raise ValueError("path convergence flag differs from parity")
            if graph is not None:
                with np.errstate(divide="ignore"):
                    joint = [-np.log(c.probabilities)[states[:, i]] for i, c in enumerate(model.columns)]
                weight[included, k] = np.where(valid, sum(joint), np.inf)
        admitted = valid_paths.any(axis=1)
        chosen = winner.clip(0)
        ix = np.arange(len(detectors))
        if (np.any(winner < -1) or np.any(chosen >= n_paths) or not np.array_equal(winner >= 0, admitted)
                or np.any(~valid_paths[ix[admitted], chosen[admitted]])):
            raise ValueError(f"selected path is inconsistent for {arm}")
        if graph is not None:
            low = weight.min(axis=1)
            if np.any(weight[ix[admitted], chosen[admitted]] > low[admitted] + 1e-12):
                raise ValueError("aSCED selected a lower-likelihood candidate")
        fallback = meter[:, 3] != 0
        if not np.array_equal(fallback, ~admitted if arm.endswith("_osd") else np.zeros_like(admitted)):
            raise ValueError("fallback violated the tuned policy")
        final_valid = admitted.copy()
        wrong = wrong_paths[ix, chosen].copy()
        if fallback.any():
            valid, decoded = classify(h, logical, event["osd_states"][j, fallback], model,
                                      detectors[fallback], truth[fallback])
            if not valid.all():
                raise ValueError("OSD changed the original syndrome")
            final_valid[fallback] = valid
            wrong[fallback] = decoded
        failure = ~final_valid | wrong
        outcomes.append((failure, ~final_valid, wrong & final_valid))
    return outcomes


def verified_block(path, manifest_sha, expected_sha, circuit, stage, case, shard, index):
    r = path.with_suffix(".json")
    if digest(r) != expected_sha:
        raise ValueError("shot block receipt differs")
    receipt = json.loads(r.read_text())
    if receipt["manifest_sha256"] != manifest_sha or receipt["ledger_sha256"] != digest(path):
        raise ValueError("shot block identity differs")
    detectors, truth = samples(circuit, stage, case, shard, index)
    with np.load(path, allow_pickle=False) as file:
        event = dict(file)
    if not (np.array_equal(event["syndromes"], detectors) and np.array_equal(event["truth"], truth)):
        raise ValueError("Stim replay differs")
    return receipt["cpu"], event, detectors, truth


def audit(root, stage, selected_cases, fast=False):
    arms = TUNED_ARMS if stage == "tuned" else ASCED_ARMS
    result = []
    for case in selected_cases:
        dest, circuit, model, identity = setup(root, case)
        controls, selection_sha = read_selection(dest, identity, fast)
        gate_sha = tuned_audit(root, case, fast) if stage == "asced" else None
        if stage == "tuned":
            training_audit(dest, case, model, circuit, case, fast)
        graph_bank = affine_bank(model) if stage == "asced" else ()
        graphs = dict(zip(arms[1:], graph_bank)) if graph_bank else {}
        edges = model.graph_statistics()["edges"]
        edge_counts = {arm: graphs[arm].model.graph_statistics()["edges"] if arm in graphs else edges
                       for arm in arms}
        counters = defaultdict(lambda: defaultdict(int))
        cpus = set()
        for shard in range(1 if fast else SHARDS):
            directory = dest / stage / f"{shard:02d}"
            manifest = directory / "manifest.json"
            m_sha = digest(manifest)
            m = json.loads(manifest.read_text())
            if (m["shard"] != shard or m["stage"] != stage or m["fast"] != fast
                    or tuple(m["arms"]) != arms or m["seeds"] != SEEDS or m["selection_sha256"] != selection_sha
                    or m["tuned_audit_sha256"] != gate_sha
                    or any(m[k] != v for k, v in identity.items())):
                raise ValueError("incompatible holdout shard")
            if any((m["graphs"][name]["rows"] != [list(i) for i in graph.rows]
                    or m["graphs"][name]["forms"] != [list(i) for i in graph.forms])
                   for name, graph in graphs.items()):
                raise ValueError("frozen affine graph identity differs")
            done = json.loads((directory / "complete.json").read_text())
            if done["manifest_sha256"] != m_sha or len(done["receipts"]) != (1 if fast else BLOCKS):
                raise ValueError("missing fixed shots")
            for block, checksum in enumerate(done["receipts"]):
                cpu, event, detectors, truth = verified_block(directory / f"block-{block:03d}.npz",
                                                               m_sha, checksum, circuit, stage, case, shard, block)
                cpus.add(cpu)
                outcomes = adjudicate(event, model, detectors, truth, arms, graphs, edge_counts)
                control = outcomes[0][0]
                for i, (fail, nonconv, logical) in enumerate(outcomes):
                    sweeps, checks, variables = event["path_work"][i, :, :, :3].sum(axis=(0, 1))
                    bp_ns, osd_ns, osd_candidates, calls = event["performance"][i].sum(axis=0)
                    v = counters[arms[i]]
                    additions = dict(shots=len(truth), failures=fail.sum(), nonconvergence=nonconv.sum(),
                                     logical_failures=logical.sum(), iterations=sweeps,
                                     check_messages=checks, variable_messages=variables,
                                     bp_ns=bp_ns, osd_ns=osd_ns, osd_candidates=osd_candidates, osd_calls=calls,
                                     rescued=(control & ~fail).sum(), added=(~control & fail).sum())
                    for field, value in additions.items():
                        v[field] += int(value)
        for arm in arms:
            v = counters[arm]
            n, k = v["shots"], v["failures"]
            if n != BATCH * (1 if fast else SHARDS * BLOCKS):
                raise ValueError("campaign denominator differs")
            lo, hi = interval(k, n)
            total = v["bp_ns"] + v["osd_ns"]
            diff = v["rescued"] + v["added"]
            result.append(dict(code=identity["code"], p=identity["p"], arm=arm,
                backend="cpu", hardware="; ".join(sorted(cpus)), **v,
                ler=k/n, ci95_low=lo, ci95_high=hi,
                paired_pvalue=float(binomtest(v["added"], diff).pvalue) if diff else 1.,
                basic_operations=v["check_messages"]+v["variable_messages"],
                cpu_mean_us=total/(n*1000.),
                cpu_mean_us_per_bp_iteration=(v["bp_ns"]/v["iterations"]/1000. if v["iterations"] else None),
                cpu_total_s=total/1e9, cpu_bp_mean_us=v["bp_ns"]/(n*1000.), cpu_osd_mean_us=v["osd_ns"]/(n*1000.),
                gpu_mean_us=None, gpu_mean_us_per_bp_iteration=None, gpu_total_s=None,
                controls=json.dumps({"rule": controls.rule, "damping": controls.damping, "alpha": controls.alpha,
                                     "beta": controls.beta} if not arm.startswith("source") else
                                    {"rule": "sum-product", "damping": 0, "alpha": 1, "beta": 0,
                                     "cap": 99 if "99" in arm else 100}, sort_keys=True)))
        print(stage, case, "independently audited", n, flush=True)
    output = root / f"{stage}-audit.csv"
    tmp = output.with_suffix(".tmp")
    with tmp.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=result[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(result)
    tmp.replace(output)
    atomic(root / f"{stage}-audit.json", {"stage": stage, "cases": list(selected_cases), "rows": len(result),
                                          "fast": fast, "table_sha256": digest(output),
                                          "inputs_sha256": digest(root / "inputs.sha256")})
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("tuned", "asced"))
    cli.add_argument("--root", required=True, type=Path)
    cli.add_argument("--fast", action="store_true")
    cli.add_argument("--cases", type=int, nargs="+")
    args = cli.parse_args()
    audit(args.root, args.stage, args.cases if args.cases is not None else range(len(cases())), args.fast)
