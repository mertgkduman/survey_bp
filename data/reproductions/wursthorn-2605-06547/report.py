"""Report observed points and digitized paper ordinates from the aSCED jobs."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np
from scipy.stats import beta

HERE = Path(__file__).resolve().parent
AUTHOR_CODES = {"gb46": "GB_46_2", "toric128": "Toric_128_2", "gb126": "GB_126_28"}
AUTHOR_ARMS = {"BP4-aSCED4": "BP4_aSCED4_delta2", "BP4-aSCED16-d4": "BP4_aSCED16_delta4",
               "OBP4-aSCED16-d4": "OBP4_aSCED16_delta4", "BP4-aSCED16": "BP4_aSCED16_delta2",
               "OBP4-aSCED16": "OBP4_aSCED16_delta2", "OBP4-aSCED64": "OBP4_aSCED64_delta2",
               "OBP4-aSCED256": "OBP4_aSCED256_delta2"}


def interval(errors, shots, *, stopped_at_target):
    low = float(beta.ppf(.025, errors, shots-errors+1)) if errors else 0.
    upper_shape = shots-errors if stopped_at_target else shots-errors+1
    high = float(beta.ppf(.975, errors if stopped_at_target else errors+1, upper_shape)) if errors < shots else 1.
    return low, high


def verify_point(root, summary):
    counts = np.zeros(3, dtype=np.int64)
    sweeps = 0
    for chunk in summary["ledger_chunks"]:
        path = root / chunk["file"]
        if sha256(path.read_bytes()).hexdigest() != chunk["sha256"]:
            raise ValueError(f"Ledger digest drift: {path}")
        with np.load(path, allow_pickle=False) as events:
            n = chunk["retained"]
            counts += np.bincount(events["outcome"][:n], minlength=3)
            sweeps += int(events["path_iterations"][:n].sum())
            weights = np.where(events["path_valid"], events["path_weight"], 255)
            winners = np.where((weights < 255).any(axis=1), weights.argmin(axis=1), -1)
            if len(winners) != chunk["stored"] or np.any(winners != events["winner"]):
                raise ValueError(f"Path selection disagrees with ledger: {path}")
    if (int(counts.sum()), *counts[1:], int(counts[1:].sum())) != (
            summary["shots"], summary["type_i"], summary["type_ii"], summary["logical_failures"]):
        raise ValueError(f"Incorrect retained count in {root}")
    if sweeps != summary["iterations"]:
        raise ValueError(f"Incorrect BP sweep count in {root}")


def rows(root, *, completed_only=False, audit=False):
    grid = json.loads((HERE / "grid.json").read_text())
    with (HERE / "paper-points.csv").open(newline="") as handle:
        paper = {(r["figure"], r["arm"], float(r["p"]), r["metric"]): float(r["reported"])
                 for r in csv.DictReader(handle)}
    author_data = {}
    for index, point in enumerate(grid):
        directory = root / "points" / f"{index:03d}"
        summary_path = directory / "summary.json"
        if not summary_path.exists():
            if not completed_only:
                yield dict(point_id=index, **point, status="awaiting_results")
            continue
        summary = json.loads(summary_path.read_text())
        complete = summary["status"] == "complete"
        if not complete and completed_only:
            continue
        manifest = json.loads((directory / "manifest.json").read_text())
        if any(summary[key] != value for key, value in point.items()):
            raise ValueError(f"Point differs from grid: {summary_path}")
        if audit and complete:
            verify_point(directory, summary)
        n, failures = summary["shots"], summary["logical_failures"]
        arm = point["arm"].removesuffix(" (strict tie)")
        reference = paper.get((point["figure"], arm, point["p"], "ler"))
        source_path = Path(AUTHOR_CODES[point["code"]]) / AUTHOR_ARMS.get(arm, arm) / "LER.json"
        if source_path not in author_data:
            path = root / "source" / "Results" / source_path
            author_data[source_path] = ({float(p): y for p, y in json.loads(path.read_text()).items()}
                                        if path.is_file() else {})
        cross_code = point["figure"] == "2" and arm == "BP4"
        fraction = paper.get(("4", arm, point["p"], "type_i_fraction")) if point["code"] == "toric128" else None
        low, high = interval(failures, n, stopped_at_target=failures == manifest["target"]) if complete else (None, None)
        yield {**{k: v for k, v in summary.items() if k != "ledger_chunks"},
               "ci95_low": low, "ci95_high": high, "paper_ler_approx": reference,
               "paper_ler_note": "The plotted path matches released Toric128 data" if cross_code else None,
               "released_author_ler": author_data[source_path].get(point["p"]),
               "type_i_fraction": summary["type_i"]/failures if failures else None,
               "paper_type_i_fraction_approx": fraction,
               "mean_iterations": summary["iterations"]/n,
               "mean_directed_edge_updates": summary["directed_edge_updates"]/n}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_root", type=Path)
    parser.add_argument("--completed-only", action="store_true")
    parser.add_argument("--audit", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    results = list(rows(args.run_root, completed_only=args.completed_only, audit=args.audit))
    fields = list(dict.fromkeys(k for row in results for k in row))
    handle = args.output.open("w", newline="") if args.output else sys.stdout
    try:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    finally:
        if args.output:
            handle.close()
