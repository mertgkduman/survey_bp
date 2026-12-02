"""Recount the original 4,096-shot follow-ups using the resolution metrics."""

import argparse
from pathlib import Path

import numpy as np

from audit import verified_block
from campaign import BLOCKS, SEEDS, SHARDS, atomic, digest, read_selection, setup, tuned_audit
from deep import load
from resolution import FIELDS, evaluate, inputs


def recount(root, original, stage, case):
    point, circuit, model, original_identity = setup(original, case)
    controls, selection_sha = read_selection(point, original_identity, False)
    gate_sha = tuned_audit(original, case, False) if stage == "asced" else None
    _, _, models, design, _, _, _, graphs = inputs(root, stage, case)
    if any(design[key] != original_identity[key] for key in
           ("case", "code", "p", "source_sha256", "circuit_sha256", "producer_sha256", "stim_version")):
        raise ValueError("the two studies use different decoding problems")
    if any(getattr(controls, field) != expected for field, expected in design["controls"].items()):
        raise ValueError("the two studies use different BP settings")
    arms = design["arms"]
    maps = {"mixed": model.binary_image()}
    totals = np.zeros((len(arms), len(FIELDS)), dtype=np.int64)
    receipts = []
    n = 0
    for shard in range(SHARDS):
        directory = point / stage / f"{shard:02d}"
        manifest = directory / "manifest.json"
        checksum = digest(manifest)
        definition = load(manifest)
        if (definition["seeds"] != SEEDS or definition["shard"] != shard or definition["stage"] != stage
                or definition["arms"] != arms or definition["fast"] or definition["blocks"] != BLOCKS
                or definition["selection_sha256"] != selection_sha or definition["tuned_audit_sha256"] != gate_sha
                or any(definition[k] != v for k, v in original_identity.items())):
            raise ValueError("fixed holdout manifest mismatch")
        for arm, graph in graphs.items():
            record = definition["graphs"][arm]
            if (record["forms"] != [list(f) for f in graph.forms] or record["rows"] != [list(f) for f in graph.rows]
                    or record["caps"] != [100 // (1 << len(graph.forms))] * (1 << len(graph.forms))):
                raise ValueError("fixed holdout uses a different graph or cap")
        done = load(directory / "complete.json")
        if done["manifest_sha256"] != checksum or len(done["receipts"]) != BLOCKS:
            raise ValueError("fixed holdout shard is incomplete")
        receipts.append({"manifest_sha256": checksum, "final_sha256": digest(directory / "complete.json")})
        for block, hash_value in enumerate(done["receipts"]):
            _, event, s, truth = verified_block(directory / f"block-{block:03d}.npz", checksum,
                                                 hash_value, circuit, stage, case, shard, block)
            indices = np.arange(len(s))
            result = evaluate(event, models, maps, s, truth, indices, indices, arms, graphs)
            totals += [[result[arm][key] for key in FIELDS] for arm in arms]
            n += len(s)
    if n != 4096:
        raise ValueError("fixed holdout denominator differs")
    out = root / "original-audits"
    out.mkdir(exist_ok=True)
    rows = [dict(zip(FIELDS, map(int, values), strict=True), code=design["code"], p=design["p"],
                 stage=stage, arm=arm, shots=n) for arm, values in zip(arms, totals, strict=True)]
    atomic(out / f"{stage}-{case:02d}.json", {"origin": str(original), "status": "passed",
                                            "receipts": receipts, "rows": rows})
    print(stage, case, n, totals[:, 0].tolist(), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("original", type=Path)
    parser.add_argument("stage", choices=("tuned", "asced"))
    parser.add_argument("case", type=int)
    args = parser.parse_args()
    recount(args.root, args.original, args.stage, args.case)
