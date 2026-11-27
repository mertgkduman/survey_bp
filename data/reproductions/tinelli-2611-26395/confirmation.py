"""Run the fixed, fresh confirmation grid and verify all paired outcomes."""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path

import numpy as np
from scipy.stats import binomtest
import stim

from bp_registry.circuit.nonbinary_dem import NonbinaryDem
from report import report
from run import ARMS, BATCH, block_seed, cases, run

SEED = 2611271


def schedule():
    paper_cases = cases()
    with Path(__file__).with_name("confirmation-plan.csv").open(newline="") as file:
        budget = list(csv.DictReader(file))
    planned = [(paper_cases.index((row["code"], float(row["p"]))),
                int(row["shards"]), int(row["blocks_per_shard"])) for row in budget]
    if len({index for index, _, _ in planned}) != len(planned):
        raise ValueError("duplicate confirmation cases")
    if any(not 1 <= shards <= 4096 or blocks < 1 for _, shards, blocks in planned):
        raise ValueError("confirmation budget outside worker bounds")
    return [(index, shard, blocks)
            for shard in range(max(shards for _, shards, _ in planned))
            for index, shards, blocks in planned if shard < shards]


def run_task(args):
    tasks = schedule()
    if not 0 <= args.task < len(tasks):
        raise ValueError("array task index outside the scheduled range")
    index, shard, blocks = tasks[args.task]
    run(argparse.Namespace(index=index, shard=shard, blocks=blocks, target=0,
                           seed=SEED, root=args.root, producer=args.producer,
                           circuits=args.circuits))


def check_completion(root):
    paper_cases = cases()
    expected = {}
    for index, shard, blocks in schedule():
        code, rate = paper_cases[index]
        name = f"{code}-p{rate:.7f}-shard{shard:03d}"
        expected[name] = (block_seed(SEED, index * 4096 + shard), blocks)
    actual = {lane.name for lane in root.glob("*-shard*")}
    if actual != expected.keys():
        raise ValueError(f"missing lanes {sorted(expected.keys() - actual)}; unexpected lanes {sorted(actual - expected.keys())}")
    for name, (seed, blocks) in sorted(expected.items()):
        path = root / name / "complete.json"
        if not path.is_file():
            raise ValueError(f"unfinished lane {name}")
        terminal = json.loads(path.read_text())
        if (terminal["identity"]["seed"] != seed or terminal["parameters"] != {"blocks": blocks, "target": 0}
                or terminal["stop"] != "block_cap" or len(terminal["receipts"]) != blocks
                or set(terminal["arms"]) != set(ARMS)
                or any(row["shots"] != blocks * BATCH for row in terminal["arms"].values())):
            raise ValueError(f"terminal result differs from fixed budget in {name}")


def paired_osd(root, producer, output):
    """Count OSD discordance by predicting observables from both candidates."""
    counts = defaultdict(lambda: np.zeros(4, np.int64))
    maps = {}
    for lane in sorted(root.glob("*-shard*")):
        terminal = json.loads((lane / "complete.json").read_text())
        identity = terminal["identity"]
        key = identity["code"], identity["p"]
        if key not in maps:
            circ = lane / "circuit.stim"
            binary = NonbinaryDem.from_binary_dem(stim.Circuit.from_file(circ).detector_error_model())
            mixed = NonbinaryDem.from_circuit(circ, producer=producer)
            maps[key] = [model.binary_image()[1] for model in (binary, mixed)]
        for receipt in terminal["receipts"]:
            with np.load(lane / Path(receipt["path"]).with_suffix(".npz"), allow_pickle=False) as event:
                failures = []
                for name, observables in zip(("binary", "mixed"), maps[key], strict=True):
                    bits = np.unpackbits(event[f"{name}_osd"], axis=1, count=observables.shape[1], bitorder="little")
                    prediction = (bits @ observables.T) & 1
                    failures.append(np.any(prediction != event["truth"], axis=1))
                categories = failures[0].astype(np.uint8) + 2 * failures[1]
                counts[key] += np.bincount(categories, minlength=4)
    rows = []
    for (code, rate), (neither, binary, mixed, both) in sorted(counts.items()):
        discordant = int(binary + mixed)
        n = neither + discordant + both
        rows.append(dict(code=code, p=rate, shots=n, neither=neither, binary_only=binary,
                         mixed_only=mixed, both=both, mixed_minus_binary=(mixed - binary) / n,
                         paired_pvalue=binomtest(int(mixed), discordant).pvalue if discordant else 1.0))
    if not rows:
        raise ValueError("no completed evidence for paired OSD analysis")
    temporary = output.with_suffix(".tmp")
    with temporary.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(output)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("schedule", "work", "audit", "pair"))
    cli.add_argument("--root", type=Path)
    cli.add_argument("--producer", type=Path)
    cli.add_argument("--circuits", type=Path)
    cli.add_argument("--output", type=Path)
    cli.add_argument("--task", type=int)
    args = cli.parse_args()
    if args.action == "schedule":
        for task, (index, shard, blocks) in enumerate(schedule()):
            code, rate = cases()[index]
            print(task, code, rate, index, shard, blocks, sep="\t")
    elif args.action == "work":
        run_task(args)
    elif args.action == "audit":
        check_completion(args.root)
        report(args.root, args.producer, args.output)
        paired_osd(args.root, args.producer, args.output.with_name("paired-osd.csv"))
    else:
        paired_osd(args.root, args.producer, args.output)


if __name__ == "__main__":
    main()
