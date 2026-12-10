"""Plan and independently reconcile paired sum-product damping stages."""

import argparse
import csv
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.stats import beta

from run_block import digest, run


GRID = (0, .1, .2, .3, .4, .45, .5, .55, .6, .65, .7, .75, .8, .85, .9, .95)
MODELS = ("binary", "mixed")
SEEDS = {"screen": 26120901, "local": 26120902, "fine": 26120903, "confirm": 26120904}
BLOCK_SIZES = {"screen": 32, "local": 64, "fine": 64, "confirm": 128}
MATERIAL_FACTOR = 1.5


def write_exact(path, text):
    if path.exists():
        if path.read_text() != text:
            raise ValueError(f"frozen output would change: {path}")
        return
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text)
    tmp.replace(path)


def freeze_plan(root, stage, choices):
    size = BLOCK_SIZES[stage]
    rows = []
    for block in range(max((c["shots"] // size for c in choices.values()), default=0)):
        for (case, dem), choice in sorted(choices.items()):
            if choice["shots"] % size:
                raise ValueError("stage shot budget must be a multiple of its block size")
            if block * size >= choice["shots"]:
                continue
            grid = ",".join(f"{d:g}" for d in choice["grid"])
            rows.append(f"{case}\t{dem}\t{block}\t{size}\t{grid}\t{SEEDS[stage]}\n")
    directory = root / "plans"
    directory.mkdir(parents=True, exist_ok=True)
    write_exact(directory / f"{stage}.tsv", "".join(rows))
    serializable = [dict(case=case, dem=dem, **c) for (case, dem), c in sorted(choices.items())]
    write_exact(directory / f"{stage}.json", json.dumps(serializable, indent=2) + "\n")
    print(stage, len(rows), "paired-model block tasks,", len(choices), "model/rate points")


def read_plan(root, stage):
    rows = []
    for line in (root / "plans" / f"{stage}.tsv").read_text().splitlines():
        case, dem, block, shots, grid, seed = line.split("\t")
        rows.append((int(case), dem, int(block), int(shots), tuple(map(float, grid.split(","))), int(seed)))
    return rows


def collect(root, stage):
    cases = run.cases()
    expected = dict()
    variants = {}
    blocks = defaultdict(list)
    stimulus = {}
    frozen = root / "frozen"
    source_hashes = dict(runner_sha256=digest(Path(__file__).with_name("run_block.py")),
                         run_sha256=digest(run.__file__),
                         kernel_sha256=digest(frozen / "src/bp_registry/canonical/nonbinary.py"),
                         dem_sha256=digest(frozen / "src/bp_registry/circuit/nonbinary_dem.py"),
                         producer_sha256=digest(root / "bin/nonbinary-dem"))
    for case, dem, block, shots, grid, seed in read_plan(root, stage):
        key = (case, dem, block)
        path = root / stage / f"{case:02d}-{dem}" / f"{block:05d}.json"
        if key in expected:
            raise ValueError(f"duplicate block {key}")
        expected[key] = path
        code, p = cases[case]
        if not path.exists():
            raise FileNotFoundError(f"stage {stage} is incomplete at {path}")
        receipt = json.loads(path.read_text())
        identity = receipt["identity"]
        expected_identity = dict(stage=stage, case=case, code=code, p=p, dem=dem, block=block,
                                 shots=shots, deltas=list(grid), seed=seed, max_iterations=100,
                                 sampling_seed=run.block_seed(seed, case * 131072 + block),
                                 source_sha256=digest(root / "circuits" / f"{run.NAME[code]}.stim"),
                                 **source_hashes)
        if any(identity[k] != v for k, v in expected_identity.items()):
            raise ValueError(f"receipt does not match the frozen plan: {path}")
        variant = (identity["circuit_sha256"], identity["stim_version"])
        if variants.setdefault(case, variant) != variant:
            raise ValueError(f"circuit or Stim version changed at case {case}")
        payload = path.with_suffix(".npz")
        if receipt["npz_sha256"] != digest(payload):
            raise ValueError(f"block digest changed: {payload}")
        with np.load(payload, allow_pickle=False) as data:
            if not np.array_equal(data["deltas"], grid):
                raise ValueError(f"block grid changed: {payload}")
            if any(data[k].shape != (len(grid), shots) for k in ("wrong", "invalid", "iterations")):
                raise ValueError(f"incorrect block dimensions: {payload}")
            if np.any((data["iterations"] < 0) | (data["iterations"] > 100)):
                raise ValueError(f"iteration cap violation: {payload}")
            sample = sha256(data["syndromes"].tobytes() + data["truth"].tobytes()).hexdigest()
            if stimulus.setdefault((case, block), sample) != sample:
                raise ValueError(f"binary and mixed samples differ: {payload}")
            blocks[case, dem].append((block, grid, data["wrong"], data["invalid"], data["iterations"]))
    actual = set((root / stage).glob("*/*.json"))
    if actual != set(expected.values()):
        raise ValueError(f"unexpected receipts in {stage}: {actual - set(expected.values())}")
    scores = {}
    for key, values in blocks.items():
        values.sort(key=lambda record: record[0])
        grid = values[0][1]
        if any(value[0] != block or value[1] != grid for block, value in enumerate(values)):
            raise ValueError(f"noncontiguous blocks or incompatible grids at {key}")
        tables = [np.concatenate([v[i] for v in values], axis=1) for i in (2, 3, 4)]
        scores[key] = Scores(grid, *tables)
    return scores


class Scores:
    def __init__(self, grid, wrong, invalid, iterations):
        self.grid = grid
        self.wrong = wrong
        self.invalid = invalid
        self.iterations = iterations
        self.failure = wrong | invalid
        self.n = wrong.shape[1]
        self.count = dict(zip(grid, self.failure.sum(axis=1).tolist(), strict=True))
        self.work = dict(zip(grid, iterations.sum(axis=1).tolist(), strict=True))
        self.ranked = sorted(grid, key=lambda d: (self.count[d], self.work[d], d))


def local_plan(scores):
    choices = {}
    for key, score in scores.items():
        leaders = []
        for delta in score.ranked:
            if all(abs(delta - d) >= .074 for d in leaders):
                leaders.append(delta)
            if len(leaders) == 3:
                break
        grid = {0, *leaders}
        for delta in leaders[:2]:
            i = GRID.index(delta)
            if i:
                grid.update((GRID[i - 1], round((GRID[i - 1] + delta) / 2, 4)))
            if i + 1 < len(GRID):
                grid.update((GRID[i + 1], round((GRID[i + 1] + delta) / 2, 4)))
            else:
                grid.add(.975)
        shots = 1024 if score.count[score.ranked[0]] <= 3 else 512
        choices[key] = dict(grid=sorted(grid), shots=shots, screen_leaders=leaders)
    return choices


def fine_plan(scores):
    choices = {}
    for key, score in scores.items():
        best, alternate = score.ranked[:2]
        coarse = next(d for d in score.ranked if d in GRID)
        coarse_count = score.count[coarse]
        if best == coarse or coarse_count < 6 or coarse_count <= MATERIAL_FACTOR * score.count[best]:
            continue
        nearby = [round(best + step, 4) for step in (-.025, -.0125, .0125, .025)]
        grid = {0, best, alternate, coarse, *(d for d in nearby if 0 <= d < 1)}
        choices[key] = dict(grid=sorted(grid), shots=512, local_best=best, local_coarse=coarse,
                            local_best_failures=score.count[best], local_coarse_failures=coarse_count)
    return choices


def confirmation_plan(local, fine):
    choices = {}
    for key, local_score in local.items():
        score = fine.get(key, local_score)
        best, runner = score.ranked[:2]
        # Size the fixed holdout for roughly 25 selected failures, within the practical cap.
        projected = 25 * score.n / max(0.5, score.count[best])
        shots = next((n for n in (2048, 4096) if n >= projected), 8192)
        choices[key] = dict(grid=sorted({0, best, runner}), shots=shots, selected=best, runner_up=runner,
                            selection_stage="fine" if key in fine else "local",
                            selection_shots=score.n, selected_selection_failures=score.count[best],
                            runner_selection_failures=score.count[runner])
    return choices


def final_status(selected, runner):
    """Fixed-holdout one-sided 95% bound on improvement by this runner-up."""
    union = int(np.count_nonzero(selected | runner))
    a_only = int(np.count_nonzero(selected & ~runner))
    b_only = int(np.count_nonzero(~selected & runner))
    if union == 0:
        return "unresolved: zero paired failures", a_only, b_only, union
    upper = 1.0 if a_only == union else beta.ppf(.975, a_only + 1, union - a_only)
    lower = 0.0 if b_only == 0 else beta.ppf(.025, b_only, union - b_only + 1)
    if MATERIAL_FACTOR * upper - lower < MATERIAL_FACTOR - 1:
        status = "runner-up 1.5x gain ruled out (pointwise 95%)"
    elif selected.sum() > MATERIAL_FACTOR * runner.sum():
        status = "runner-up shows >=1.5x observed gain; ranking unresolved"
    else:
        status = "runner-up gain below 1.5x in holdout; precision unresolved"
    return status, a_only, b_only, union


def write_csv(path, rows):
    if not rows:
        return
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def summarize(root, stage, scores):
    cases = run.cases()
    rows = []
    for (case, dem), score in sorted(scores.items()):
        code, rate = cases[case]
        for i, delta in enumerate(score.grid):
            rows.append(dict(case=case, code=code, p=rate, dem=dem, delta=delta, shots=score.n,
                             block_failures=score.count[delta], detector_failures=int(score.invalid[i].sum()),
                             logical_errors=int(score.wrong[i].sum()), iterations=score.work[delta]))
    write_csv(root / f"{stage}.csv", rows)


def finish(root, scores):
    cases = run.cases()
    choices = json.loads((root / "plans/confirm.json").read_text())
    rows = []
    for choice in choices:
        case, dem = choice["case"], choice["dem"]
        code, rate = cases[case]
        score = scores[case, dem]
        selected = score.grid.index(choice["selected"])
        runner = score.grid.index(choice["runner_up"])
        status, a_only, b_only, union = final_status(score.failure[selected], score.failure[runner])
        for role, i in (("default", score.grid.index(0)), ("selected", selected), ("runner_up", runner)):
            delta = score.grid[i]
            default = score.failure[score.grid.index(0)]
            candidate = score.failure[i]
            rows.append(dict(case=case, code=code, p=rate, dem=dem, role=role, delta=delta,
                             shots=score.n, block_failures=score.count[delta],
                             detector_failures=int(score.invalid[i].sum()),
                             logical_errors=int(score.wrong[i].sum()), iterations=score.work[delta],
                             default_only=int((default & ~candidate).sum()),
                             candidate_only=int((~default & candidate).sum()),
                             selection_status=status, selection_stage=choice["selection_stage"],
                             selection_shots=choice["selection_shots"],
                             selected_selection_failures=choice["selected_selection_failures"],
                             runner_selection_failures=choice["runner_selection_failures"],
                             selected_only_vs_runner=a_only, runner_only_vs_selected=b_only,
                             selected_runner_failure_union=union))
    write_csv(root / "final.csv", rows)
    print(f"verified {len(scores)} held-out points and wrote {root / 'final.csv'}")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("screen", "local", "fine", "confirm", "finish"))
    cli.add_argument("root", type=Path)
    args = cli.parse_args()
    root = args.root
    if args.action == "screen":
        freeze_plan(root, "screen", {(i, dem): dict(grid=GRID, shots=256)
                                     for i in range(len(run.cases())) for dem in MODELS})
    elif args.action == "local":
        scores = collect(root, "screen")
        summarize(root, "screen", scores)
        freeze_plan(root, "local", local_plan(scores))
    elif args.action == "fine":
        scores = collect(root, "local")
        summarize(root, "local", scores)
        freeze_plan(root, "fine", fine_plan(scores))
    elif args.action == "confirm":
        local, fine = collect(root, "local"), collect(root, "fine")
        summarize(root, "fine", fine)
        freeze_plan(root, "confirm", confirmation_plan(local, fine))
    else:
        finish(root, collect(root, "confirm"))


if __name__ == "__main__":
    main()
