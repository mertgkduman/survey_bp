"""Discover, tune, confirm and audit paper companions using immutable Slurm receipts."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
import csv
import fcntl
from functools import lru_cache
import json
import os
from pathlib import Path
import socket
import subprocess
from time import perf_counter_ns
import traceback
from uuid import uuid4

import numpy as np

from design import REPO, SHARED, VERSION, digest, key, make_plan, read
from engine import Point, seed
from optimizer import Search, score

SOURCES = Path(__file__).resolve().parent
DEFAULT_ROOT = REPO.parent / "paper-policy-companions-261125"


def write(path, value, *, compact=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + "." + uuid4().hex)
    options = {"separators": (",", ":")} if compact else {"indent": 2}
    tmp.write_text(json.dumps(value, sort_keys=True, allow_nan=False, **options) + "\n")
    os.replace(tmp, path)


def save(path, arrays):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + "." + uuid4().hex)
    with tmp.open("wb") as f:
        np.savez_compressed(f, **arrays)
    os.replace(tmp, path)


@contextmanager
def lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def bundles(tasks, size):
    return [tasks[i:i+size] for i in range(0, len(tasks), size)]


def freeze(root):
    root.mkdir(parents=True, exist_ok=True)
    with lock(root / "dispatch.lock"):
        if (root / "plan.json").exists():
            return
        plan = make_plan()
        snapshot = root / "frozen"
        snapshot.mkdir(exist_ok=True)
        source = subprocess.check_output(["git", "ls-files", "-z", "src/bp_registry"], cwd=REPO)
        files = [REPO / os.fsdecode(x) for x in source.split(b"\0") if x]
        import shutil
        for path in files:
            target = snapshot / path.relative_to(REPO)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        for path in SOURCES.glob("*.py"):
            shutil.copyfile(path, snapshot / path.name)
        from importlib.metadata import version
        plan["software"] = {k: version(k) for k in ("numpy", "numba", "scipy", "stim")}
        from design import CATALOG
        shutil.copyfile(REPO / CATALOG, snapshot / "catalog.json")
        prior = REPO / ".planning/spikes/065-circuit-controller-cuda"
        shutil.copyfile(prior / "kernels.py", snapshot / "kernels.py")
        shutil.copyfile(prior / "benchmark.py", snapshot / "controller_replay.py")
        shutil.copyfile(SOURCES / "worker.sh", snapshot / "worker.sh")
        snapshot_files = sorted(p for p in snapshot.rglob("*") if p.is_file())
        plan["code_sha256"] = {str(p.relative_to(snapshot)): digest(p) for p in snapshot_files}
        plan["repository"] = str(REPO)
        priority = {"bpgd": 0, "qbpgd": 1, "tuned-bpgd": 2, "tuned-qbpgd": 3, "priortilt": 4,
                    "tuned-priortilt": 5, "relay": 6, "tuned-relay": 7, "joint-min-sum": 8}
        cpu, gpu = [], []
        for i, case in enumerate(plan["cases"]):
            for arm, backend in case["routes"]:
                (gpu if backend == "gpu" else cpu).append([i, arm])
        for pool in (cpu, gpu):
            pool.sort(key=lambda item: (priority.get(item[1], 9),
                        plan["cases"][item[0]]["channel"] != "embedded_circuit", item[0], item[1]))
        plan["work"] = {"cpu": bundles(cpu, 8), "gpu": bundles(gpu, 8)}
        plan["work"]["paired"] = plan["work"]["gpu"]
        write(root / "plan.json", plan)


def verify_worker(root, plan, full=False):
    if plan["schema"] != VERSION:
        raise ValueError("Unknown campaign protocol")
    files = plan["code_sha256"].items() if full else [
        (name, plan["code_sha256"][name]) for name in
        ("campaign.py", "engine.py", "optimizer.py", "controller_replay.py", "kernels.py")]
    for name, sha in files:
        if digest(root / "frozen" / name) != sha:
            raise ValueError(f"Frozen implementation changed {name}")


def subset(samples, take):
    return {basis: (det[take], obs[take]) for basis, (det, obs) in samples.items()}


def sample_record(point, root, stage, chunk, count):
    path = root / "samples" / point.case["id"] / f"{stage}-{chunk:04d}.npz"
    receipt = path.with_suffix(".json")
    with lock(path.with_suffix(".lock")):
        if receipt.exists():
            binding = read(receipt)
            if binding["n"] != count or digest(path) != binding["sha256"]:
                raise ValueError("Sealed shot sample changed")
            with np.load(path, allow_pickle=False) as data:
                sample = {b: (data[f"{b}_syndrome"], data[f"{b}_truth"]) for b in binding["bases"]}
                ids = data["ids"]
            return sample, ids, binding["sha256"]
        draw = point.samples(stage, chunk, 8 * count if stage != "confirmation" else count)
        if stage != "confirmation":
            ids = np.arange(len(next(iter(draw.values()))[0]), dtype=np.int64)
            controls = {"cap": min(12, point.case["budget"]), "sweeps": 4., "damping": 0., "alpha": 1., "beta": 0.}
            _, work = point.decode(draw, ids, "min-sum", controls, controls["cap"], False, seed(point.case["id"], "screen"))
            half = count // 2
            rest = np.arange(half, len(ids))
            hard = rest[np.argsort(-work[rest, 0], kind="stable")[:count-half]]
            take = np.r_[np.arange(half), np.sort(hard)]
            ids = 8192 * chunk + take
            sample = subset(draw, take)
        else:
            sample = draw
            ids = np.arange(count, dtype=np.int64) + chunk * count
        arrays = {"ids": ids}
        for basis, (det, obs) in sample.items():
            arrays[f"{basis}_syndrome"], arrays[f"{basis}_truth"] = det, obs
        save(path, arrays)
        sha = digest(path)
        write(receipt, {"case": point.case["id"], "stage": stage, "chunk": chunk, "n": count,
                        "bases": list(sample), "sha256": sha})
        return sample, ids, sha


def metrics(path, point, method, controls, plan_sha, sample, ids, binding, device, policy_seed, warm=False):
    evidence = {"case": point.case["id"], "method": method, "controls": controls, "plan_sha256": plan_sha,
                "sample_sha256": binding, "policy_seed": policy_seed, "backend": "gpu" if device else "cpu"}
    receipt = path.with_suffix(".json")
    if receipt.exists():
        value = read(receipt)
        if value["configuration"] != evidence or digest(path) != value["ledger_sha256"]:
            raise ValueError("Sealed policy trial changed")
        return value["summary"]
    if warm:
        # Prime route construction, native JIT and device context before measuring.
        point.decode(subset(sample, slice(0, 1)), ids[:1], method, controls, controls["cap"], device, policy_seed)
    start = perf_counter_ns()
    result, work = point.decode(sample, ids, method, controls, controls["cap"], device, policy_seed)
    elapsed = perf_counter_ns() - start
    outcomes = point.score(sample, result)
    groups = len(point.model) if point.code is None else 1
    if np.any(work < 0) or np.any(work[:, 0] > groups * controls["cap"]) or controls["cap"] > point.case["budget"]:
        raise ValueError("Per-shot paper sweep limit exceeded")
    per_basis = {b: {"misses": int(v[0].sum()), "inconsistent": int(v[1].sum())} for b, v in outcomes.items()}
    global_bad = np.logical_or.reduce([v[0] for v in outcomes.values()])
    global_invalid = np.logical_or.reduce([v[1] for v in outcomes.values()])
    # Circuit X/Z memories have independent denominators.
    summed = lambda field: sum(item[field] for item in per_basis.values())
    e = {"shots": len(ids) * groups, "misses": summed("misses") if groups > 1 else int(global_bad.sum()),
         "inconsistent": summed("inconsistent") if groups > 1 else int(global_invalid.sum()),
         "iterations": int(work[:, 0].sum()), "operations": int(work[:, 1].sum()),
         "auxiliary_count": int(work[:, 2].sum()), "range_guard_events": int(work[:, 3].sum()),
         "decode_ns": elapsed, "bases": per_basis}
    arrays = {"ids": ids, "work": work}
    for b, word in result.items():
        arrays[f"{b}_candidate"] = np.packbits(word, axis=1, bitorder="little")
        arrays[f"{b}_failure"], arrays[f"{b}_inconsistent"] = outcomes[b]
    save(path, arrays)
    write(receipt, {"configuration": evidence, "ledger_sha256": digest(path), "summary": e,
                    "host": socket.gethostname(), "hardware": hardware(device)})
    return e


@lru_cache(maxsize=2)
def hardware(device):
    if device:
        from numba import cuda
        result = cuda.get_current_device().name
        return result.decode() if isinstance(result, bytes) else str(result)
    return next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                if line.startswith("model name"))


def candidate_trial(path, point, method, config, plan_sha, sample, ids, sha, device, policy_seed):
    try:
        return metrics(path, point, method, config, plan_sha, sample, ids, sha, device, policy_seed, warm=True)
    except (ValueError, FloatingPointError) as error:
        if "nonfinite" not in str(error).lower():
            raise
        write(path.with_name(path.stem + "-rejected.json"), {
            "status": "infeasible_numeric", "reason": str(error), "controls": config,
            "plan_sha256": plan_sha, "sample_sha256": sha, "policy_seed": policy_seed,
        })
        return None


def choose(root, plan, point, method, device):
    dest = root / "results" / point.case["id"] / method
    plan_sha = digest(root / "plan.json")
    selection = dest / "selection.json"
    if selection.exists():
        value = read(selection)
        if value["plan_sha256"] != plan_sha:
            raise ValueError("Selection frozen to different manifest")
        return value
    ceiling = min(point.case["budget"], point.case.get("proposal_ceiling", point.case["budget"]))
    search = Search(method, ceiling, seed(point.case["id"], method, "search"))
    stages, result = [], []
    study = plan["study"]
    for stage, count in enumerate(study["training_stages"]):
        sample, ids, sha = sample_record(point, root, "training", stage, count)
        controls = search.propose(stage, result)
        result = []
        for index, (u, config) in enumerate(controls):
            row = candidate_trial(dest / "training" / f"{stage}-{index}.npz", point, method, config, plan_sha,
                                  sample, ids, sha, device, seed(point.case["id"], method, "training", stage))
            if row is not None:
                result.append({"point": u, "controls": config, **row})
        if not result:
            for index, (u, original) in enumerate(controls[:2]):
                config = original | {"cap": min(8, original["cap"])}
                row = candidate_trial(dest / "training" / f"{stage}-backoff-{index}.npz", point, method,
                                      config, plan_sha, sample, ids, sha, device,
                                      seed(point.case["id"], method, "training", stage))
                if row is not None:
                    # Keep the accepted backoff at its actual search coordinate.
                    u[0] = 0.0
                    result.append({"point": u, "controls": config, **row})
        if not result:
            raise ValueError("All adaptive proposals were numerically infeasible")
        stages.append(result)
    sample, ids, sha = sample_record(point, root, "selection", 0, study["selection_shots"])
    candidates = sorted(result, key=score)[:3]
    selected = []
    for i, r in enumerate(candidates):
        row = candidate_trial(dest / "finalists" / f"{i}.npz", point, method, r["controls"],
                              plan_sha, sample, ids, sha, device, seed(point.case["id"], method, "selection"))
        if row is not None:
            selected.append(row | {"controls": r["controls"]})
    if not selected:
        control = candidates[0]["controls"] | {"cap": min(8, candidates[0]["controls"]["cap"])}
        row = candidate_trial(dest / "finalists" / "backoff.npz", point, method, control, plan_sha,
                              sample, ids, sha, device, seed(point.case["id"], method, "selection"))
        if row is None:
            raise ValueError("All held-out proposals were numerically infeasible")
        selected.append(row | {"controls": control})
    winner = min(selected, key=score)
    value = {"plan_sha256": plan_sha, "winner": winner["controls"], "training": stages,
             "finalists": selected, "selection_backend": "gpu" if device else "cpu"}
    write(selection, value)
    return value


def confirm(root, plan, point, method, device, paired):
    dest = root / "results" / point.case["id"] / method
    plan_sha = digest(root / "plan.json")
    label = "gpu" if device else "cpu"
    receipt = dest / f"{label}-complete.json"
    if receipt.exists():
        return
    value = read(dest / "selection.json") if paired else choose(root, plan, point, method, device)
    control = value["winner"]
    study = plan["study"]
    block = study["confirmation_block"]
    minimum, maximum = study["confirmation_minimum"], study["confirmation_maximum"]
    if paired:
        gpu = read(dest / "gpu-complete.json")
        maximum = gpu["blocks"] * block
    totals = {k: 0 for k in ("misses", "inconsistent", "shots", "iterations", "operations", "auxiliary_count",
                            "range_guard_events", "decode_ns")}
    bases = {}
    ledger_receipts = []
    for chunk in range(maximum // block):
        sample, ids, sha = sample_record(point, root, "confirmation", chunk, block)
        path = dest / label / f"{chunk:04d}.npz"
        observed = metrics(path, point, method, control, plan_sha, sample, ids, sha, device,
                           seed(point.case["id"], method, "confirmation"), warm=chunk == 0)
        for k in totals:
            totals[k] += observed[k]
        for b, counts in observed["bases"].items():
            accum = bases.setdefault(b, {"misses": 0, "inconsistent": 0, "shots": 0})
            accum["shots"] += block
            for k in counts:
                accum[k] += counts[k]
        ledger_receipts.append({"path": str(path.with_suffix(".json").relative_to(root)),
                                "sha256": digest(path.with_suffix(".json"))})
        if (not paired and (chunk + 1) * block >= minimum and
                all(s["misses"] >= study["confirmation_error_target"] for s in bases.values())):
            break
    write(receipt, totals | {"bases": bases, "blocks": len(ledger_receipts), "case": point.case["id"],
                             "policy": method, "backend": label, "hardware": hardware(device), "controls": control,
                             "plan_sha256": plan_sha, "selection_sha256": digest(dest / "selection.json"),
                             "ledgers": ledger_receipts, "job_id": os.getenv("SLURM_JOB_ID"),
                             "cpu_affinity": sorted(os.sched_getaffinity(0)),
                             "uncertainty": "all draws are IID; target or fixed cap checked at equal block boundaries"})


def run_one(root, point, method, queue):
    plan = read(root / "plan.json")
    case = plan["cases"][point]
    dest = root / "results" / case["id"] / method
    with lock(dest / f"{queue}.lock"):
        try:
            confirm(root, plan, Point(case), method, queue == "gpu", queue == "paired")
            print(queue, case["code"], case["p"], method, "complete", flush=True)
        except Exception as exc:
            write(dest / f"{queue}-failure.json", {"error": str(exc), "traceback": traceback.format_exc(),
                "job": os.getenv("SLURM_JOB_ID")})
            print(queue, case["code"], case["p"], method, type(exc).__name__, exc, flush=True)
            return False
    return True


def launch(root):
    plan = read(root / "plan.json")
    verify_worker(root, plan, full=True)
    with lock(root / "dispatch.lock"):
        path = root / "dispatch.json"
        dispatched = read(path) if path.exists() else {}
        (root / "logs").mkdir(exist_ok=True)
        for lane in ("cpu", "gpu", "paired", "collect"):
            if lane in dispatched or (lane != "collect" and not plan["work"][lane]):
                continue
            is_gpu = lane == "gpu"
            is_array = lane != "collect"
            cmd = ["sbatch", "--parsable", "-A", "pfisterlab", "--requeue", "--chdir", str(REPO),
                   "-J", f"paper-policy-{lane}", "-p", "gpu-common,scavenger-gpu,scavenger-h200" if is_gpu else
                   "common,scavenger", "--cpus-per-task", str(2 if is_gpu else 4), "--mem", "12G",
                   "-t", "04:00:00" if is_array else "00:45:00"]
            if is_gpu:
                cmd += ["--gres=gpu:h200:1"]
            if is_array:
                cap = {"gpu": 80, "cpu": 130, "paired": 100}[lane]
                cmd += [f"--array=0-{len(plan['work'][lane])-1}%{cap}"]
                if lane == "paired":
                    cmd += ["--dependency=aftercorr:" + dispatched["gpu"]["id"]]
            else:
                refs = [dispatched[k]["id"] for k in ("cpu", "gpu", "paired") if k in dispatched]
                if not refs:
                    continue
                cmd += ["--dependency=afterany:" + ":".join(refs)]
            cmd += [f"--output={root}/logs/{lane}-%A_%a.log",
                    str(root / "frozen" / "worker.sh"), str(root), lane]
            run = subprocess.run(cmd, check=True, capture_output=True, text=True)
            jid = run.stdout.strip().split(";")[0]
            if not jid.isdecimal():
                raise ValueError(f"Unexpected Slurm receipt {run.stdout}")
            dispatched[lane] = {"id": jid, "argv": cmd, "plan_sha256": digest(root / "plan.json")}
            write(path, dispatched)
            print(lane, jid, flush=True)


def collect(root, verify_ledgers=True):
    plan = read(root / "plan.json")
    rows = []
    plan_sha = digest(root / "plan.json")
    for case in plan["cases"]:
        for method, expected in case["routes"]:
            dest = root / "results" / case["id"] / method
            base = {"case": case["id"], "code": case["code"], "channel": case["channel"], "p": case["p"],
                    "paper_ids": "|".join(case["papers"]), "dataset_ids": "|".join(case["datasets"]),
                    "figure_ids": "|".join(case["figures"]), "policy": method, "paper_budget": case["budget"],
                    "budget_status": case["budget_status"]}
            any_result = False
            for label in ("cpu", "gpu"):
                path = dest / f"{label}-complete.json"
                if not path.exists():
                    continue
                result = read(path)
                if (result["plan_sha256"] != plan_sha or result["case"] != case["id"] or
                        digest(dest / "selection.json") != result["selection_sha256"]):
                    raise ValueError("Terminal policy receipt points at different evidence")
                if verify_ledgers:
                    reconstructed = {key: 0 for key in ("shots", "decode_ns", "iterations", "operations",
                                                         "misses", "inconsistent")}
                    for ref in result["ledgers"]:
                        marker = root / ref["path"]
                        if digest(marker) != ref["sha256"]:
                            raise ValueError("Confirmation receipt changed")
                        m = read(marker)
                        if digest(marker.with_suffix(".npz")) != m["ledger_sha256"]:
                            raise ValueError("Confirmation event ledger changed")
                        for key in reconstructed:
                            reconstructed[key] += m["summary"][key]
                    if any(result[k] != measured for k, measured in reconstructed.items()):
                        raise ValueError("Terminal work or measurement totals fail replay")
                rows.append(base | {"status": "audited", "backend": label, "hardware": result["hardware"],
                     "shots": result["shots"], "failures": result["misses"], "nonconverged": result["inconsistent"],
                     "total_iterations": result["iterations"], "total_basic_operations": result["operations"],
                     "total_time_s": result["decode_ns"] / 1e9,
                     "mean_time_s": result["decode_ns"] / 1e9 / result["shots"],
                     "mean_time_per_iteration_s": result["decode_ns"] / 1e9 / result["iterations"] if result["iterations"] else None,
                     "mean_time_scope": "batch-amortized decode wall", "controls": json.dumps(result["controls"]),
                     "bases": json.dumps(result["bases"]), "receipt": str(path)})
                any_result = True
            if not any_result:
                rows.append(base | {"status": "failed" if any(dest.glob("*-failure.json")) else "queued",
                                    "backend": expected})
    status = root / ("comparison.csv" if verify_ledgers else "terminal-inventory.csv")
    fields = list(dict.fromkeys(k for row in rows for k in row))
    temporary = status.with_name(status.name + "." + uuid4().hex)
    with temporary.open("w") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(temporary, status)
    scope = "validated" if verify_ledgers else "complete"
    print(f"{sum(row['status'] == 'audited' for row in rows)} {scope} backend receipts of {len(rows)} listed rows.",
          flush=True)
    return status


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("freeze", "submit", "run", "collect", "probe"))
    p.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    p.add_argument("--lane", choices=("cpu","gpu","paired"))
    p.add_argument("--index", type=int, default=0)
    p.add_argument("--case", type=int)
    p.add_argument("--policy")
    a = p.parse_args()
    root = a.root.resolve()
    if a.action == "freeze":
        freeze(root)
    elif a.action == "submit":
        launch(root)
    elif a.action == "collect":
        collect(root)
    else:
        plan = read(root / "plan.json")
        verify_worker(root, plan)
        if a.action == "probe":
            if not run_one(root, a.case, a.policy, a.lane):
                raise RuntimeError("Pilot failed")
            return
        tasks = plan["work"][a.lane][a.index]
        if a.lane == "gpu":
            passed = [run_one(root, i, m, a.lane) for i, m in tasks]
        else:
            with ProcessPoolExecutor(max_workers=4) as pool:
                futures = [pool.submit(run_one, root, i, m, a.lane) for i, m in tasks]
                passed = [f.result() for f in futures]
        if not all(passed):
            print("Some policies in this bundle need repair. Individual receipts record the failures.", flush=True)


if __name__ == "__main__":
    main()
