"""Bind worker revisions and check exact results when tuned BP shares a trajectory."""
import argparse
import ast
import hashlib
import json
from pathlib import Path

import numpy as np

from resolution import atomic, cases, digest, inputs, run_batch, sample, tuned_prediction

REVISIONS = (
    "34752cccd80dd64fb76c7b63bb6764e46f0119202d665ad6edbbd62a15d6a0a8",
    "aebe586a7b45067fa9c2e94a3fd45e41e6a3babe72b7f133f0b9d766a2a020c6",
    "f1497569c4e43027233e55b2f41519cf8ecccd7144097c9b5b1ea54d4e42aea2",
    "73b546d996cc486c4859e06f8ad219d0571ed4fa9c87c46b8b9dc3e6e3be4077",
)


def freeze_audit(root):
    revision_map = {}
    definitions = []
    for identifier in REVISIONS:
        path = root / "worker-versions" / f"{identifier[:8]}.py"
        if digest(path) != identifier:
            raise ValueError(f"worker revision differs from its recorded hash: {path}")
        revision_map[identifier] = str(path.relative_to(root))
        tree = ast.parse(path.read_text())
        definitions.append({node.name: ast.dump(node) for node in tree.body if isinstance(node, ast.FunctionDef)})
    # These four functions define experiment identity, stimuli, post-decode scoring and deduplication.
    for name in ("inputs", "sample", "unique_shots", "evaluate"):
        if len({d[name] for d in definitions}) != 1:
            raise ValueError(f"worker revisions change a scientific treatment: {name}")
    if len({d["decoder"] for d in definitions[:-1]}) != 1:
        raise ValueError("pre-optimization revisions differ in how they decode")
    for line in (root / "inputs.sha256").read_text().splitlines():
        sha, rel = line.split(maxsplit=1)
        source = root / revision_map.get(sha, rel)
        if digest(source) != sha:
            raise ValueError(f"campaign input mismatch: {rel}")
    return {"inventory_sha256": digest(root / "inputs.sha256"), "worker_revisions": revision_map,
            "unchanged_treatment_functions": ["inputs", "sample", "unique_shots", "evaluate"],
            "historical_block_attribution": "Earlier receipts did not record a worker hash. These bytes are the complete recorded revision set."}


def replay(root, case):
    directory, circuit, models, identity, _, jobs, fallback, _ = inputs(root, "tuned", case)
    # Include new IID samples and observed cases chosen by sweeps/convergence.
    det, _ = sample(circuit, "tuned", case, 8123)
    chosen = [det[:64]]
    for ix in (0, 1, 2, 3, 5, 8, 13, 21):
        path = directory / f"{ix:08d}.npz"
        if not path.is_file():
            continue
        with np.load(path, allow_pickle=False) as data:
            work = data["path_work"][..., 0, 0]
            near_cap = np.argmin(np.abs(work[:3] - 99), axis=1)
            indices = np.unique(np.concatenate([work.argmax(axis=1), near_cap]))
            chosen.append(data["detectors"][data["first"][indices]])
    detectors = np.unique(np.concatenate(chosen), axis=0)
    model = models["mixed"]
    arms = identity["arms"]
    expected = run_batch(model, detectors, arms, jobs, fallback)
    actual_rows = [tuned_prediction(model, s[None, :], arms, jobs, fallback) for s in detectors]
    for key, value in expected.items():
        other = np.concatenate([row[key] for row in actual_rows], axis=1)
        if key == "performance":
            value, other = value[..., 2:], other[..., 2:]
        if not np.array_equal(value, other):
            raise ValueError(f"optimized and original output differ for case {case}, field {key}")
    source, earlier = expected["path_work"][:2, :, 0, 0]
    return dict(case=case, distinct_detectors=len(detectors), probe_sha256=hashlib.sha256(detectors.tobytes()).hexdigest(),
                source_99_limit=int((earlier == 99).sum()), source_100_limit=int((source == 100).sum()),
                zero_syndrome=int((~detectors.any(axis=1)).sum()), osd_calls=int(expected["performance"][..., 3].sum()))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--case", type=int, choices=range(len(cases())))
    args=parser.parse_args()
    if args.case is not None:
        report=replay(args.root, args.case)
        atomic(args.root / "worker-versions" / f"test-{args.case:02d}.json", report)
        print(report, flush=True)
    else:
        receipt=freeze_audit(args.root)
        checks=[json.loads((args.root/"worker-versions"/f"test-{i:02d}.json").read_text())
                for i in range(len(cases()))]
        if [r["case"] for r in checks] != list(range(len(cases()))) or not sum(r["source_100_limit"] for r in checks):
            raise ValueError("equivalence audit does not cover all cases and the source cap")
        atomic(args.root/"worker-provenance.json", receipt | {"status": "passed", "paired_kernel_checks": checks})
