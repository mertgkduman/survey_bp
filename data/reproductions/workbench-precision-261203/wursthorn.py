"""Fixed-shot repetitions of the frozen Wursthorn Figure 3 matching curves."""
import argparse
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys

import numpy as np

SOURCE_ROOT = Path("/hpc/group/pfisterlab/mg551/storage/asced-2605-06547-261119")
SETTINGS = ((146, 20, 500_000), (156, 20, 500_000),
            (147, 12, 250_000), (157, 12, 250_000))


def read(path):
    return json.loads(path.read_text())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def store(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    temporary.replace(path)


def load_driver(frozen):
    sys.path.insert(0, str(frozen / "late"))
    spec = importlib.util.spec_from_file_location("wursthorn_frozen", frozen / "late/run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def prepare(work, original):
    frozen = original / "frozen"
    driver = frozen / "late/run.py"
    grid = read(frozen / "collector/grid.json")
    jobs = []
    for point_id, shards, shots in SETTINGS:
        point = grid[point_id]
        manifest_path = original / "points" / f"{point_id:03d}" / "manifest.json"
        manifest = read(manifest_path)
        if manifest["driver_sha256"] != digest(driver):
            raise ValueError("Frozen historical driver differs from the measured driver")
        if any(manifest[key] != value for key, value in point.items()):
            raise ValueError("Original configuration differs from its grid")
        jobs.extend({
            "point_id": point_id, "point": point, "shard": shard, "shots": shots,
            "sample_identity": 2612030300 + round(point["p"] * 1000) * 100 + shard,
            "historical_inputs": manifest["input_sha256"], "historical_kernel": manifest["kernel"],
            "historical_manifest_sha256": digest(manifest_path),
        } for shard in range(shards))
    plan = {"jobs": jobs, "driver_sha256": digest(driver),
            "baselines_sha256": digest(frozen / "late/baselines.py"),
            "original_root": str(original)}
    work.mkdir(parents=True, exist_ok=True)
    path = work / "wursthorn-plan.json"
    if path.exists() and read(path) != plan:
        raise ValueError("Frozen repeat plan changed")
    if not path.exists():
        store(path, plan)
    print(f"Frozen {len(jobs)} Wursthorn repetitions")


def run(work, index):
    plan_path = work / "wursthorn-plan.json"
    plan = read(plan_path)
    original = Path(plan["original_root"])
    frozen = original / "frozen"
    if digest(frozen / "late/run.py") != plan["driver_sha256"] or digest(
            frozen / "late/baselines.py") != plan["baselines_sha256"]:
        raise ValueError("Historical decoder implementation changed")
    driver = load_driver(frozen)
    job = plan["jobs"][index]
    point, n = job["point"], job["shots"]
    source = original / "source"
    prepared = driver.prepare(source, point)
    if prepared[-1] != job["historical_inputs"] or prepared[2][0][0].effective_numerics != job["historical_kernel"]:
        raise ValueError("Repeat input or software differs from original")
    output = work / "wursthorn" / str(job["point_id"]) / f'{job["shard"]:02d}'
    summary = driver.run(source, output, job["sample_identity"], point, 1, n, n + 1)
    counts = np.zeros(3, dtype=np.int64)
    original_checks, logical = prepared[:2]
    for chunk in summary["ledger_chunks"]:
        path = output / chunk["file"]
        if digest(path) != chunk["sha256"] or chunk["retained"] != chunk["stored"]:
            raise ValueError("Incomplete or altered fixed-shot evidence")
        with np.load(path, allow_pickle=False) as data:
            start = int(path.stem)
            rng = np.random.default_rng(np.random.SeedSequence([20261119, job["sample_identity"], start]))
            p = point["p"]
            draws = rng.random((chunk["stored"], original_checks.shape[1] // 2))
            truth = np.searchsorted((1-p) + np.arange(3)*p/3, draws, side="right").astype(np.uint8)
            seen = driver.parity(truth, original_checks)
            valid = np.all(seen == driver.parity(data["selected"], original_checks), axis=1)
            wrong = np.any(driver.parity(truth, logical) != driver.parity(data["selected"], logical), axis=1)
            observed = np.where(valid, np.where(wrong, 2, 0), 1)
            if (not np.array_equal(truth, data["truth"]) or not np.array_equal(seen, data["syndrome"])
                    or not np.array_equal(observed, data["outcome"])):
                raise ValueError("Independent truth, syndrome, or outcome audit disagrees")
            counts += np.bincount(observed, minlength=3)
    if counts.sum() != n or list(counts[1:]) != [summary["type_i"], summary["type_ii"]]:
        raise ValueError("Shot audit disagrees with summary")
    record = {**job, "plan_sha256": digest(plan_path), "type_i": int(counts[1]), "type_ii": int(counts[2]),
              "ledger_summary_sha256": digest(output / "summary.json"),
              "manifest_sha256": digest(output / "manifest.json")}
    store(output / "audit.json", record)
    print(job["point_id"], job["shard"], n, record["type_i"], record["type_ii"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--original", type=Path, default=SOURCE_ROOT)
    parser.add_argument("--index", type=int)
    args = parser.parse_args()
    if args.index is None:
        prepare(args.work, args.original)
    else:
        run(args.work, args.index)
