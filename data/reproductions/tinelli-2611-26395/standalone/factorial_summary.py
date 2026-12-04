"""Write a concise anchor readout from the fully audited path-allocation grid."""
import argparse
import csv
from pathlib import Path

from factorial import ANCHORS, FAMILIES
from audit import read_json
from run import digest


def load_csv(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def summarize(root):
    receipt = read_json(root / "factorial-final.json")
    files = {"results": "factorial-results.csv", "pairs": "factorial-pairs.csv",
             "curves": "factorial-curves.png", "anchors": "factorial-anchor-paths.png"}
    if receipt["status"] != "passed" or any(digest(root / name) != receipt[f"{key}_sha256"]
                                             for key, name in files.items()):
        raise ValueError("the factorial results and audit receipt disagree")
    rows = load_csv(root / files["results"])
    pairs = load_csv(root / files["pairs"])
    index = {(int(r["case"]), r["family"], int(r["weight"]), int(r["k"]), int(r["delta"])): r for r in rows}
    n = receipt["shots_per_rate"]
    output = ["# aSCED path allocation results", "",
              f"The complete grid has {len(rows)} audited measurements, {len(pairs)} paired contrasts and "
              f"{n:,} matched shots per circuit and rate. Every path can use 32 BP sweeps. "
              "The primary tables count both detector failures and wrong logical predictions as block failures.",
              "", "## Matched comparisons at the high-rate anchors", "",
              "Each table entry gives block failures out of " + f"{n:,}. Every ensemble uses row weight four. "
              "The parenthesized labels give the affine depth and number of augmented graphs.", "",
              "| Circuit and rate | Family | Single path | K 16 (2, 4) | K 16 (4, 1) | "
              "K 64 (2, 16) | K 64 (4, 4) | K 64 (6, 1) | K 256 (2, 64) | K 256 (4, 16) | K 256 (6, 4) |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    names = {"surface":"Surface d5", "color":"Color d5", "bb72":"BB72"}
    for code, case in reversed(list(ANCHORS.items())):
        for family in FAMILIES:
            parent = index[case, family, 0, 1, 0]
            cells = [f"{names[code]} · {float(parent['p']):g}", family.upper(), parent["block_errors"]]
            cells.extend(index[case, family, 4, k, delta]["block_errors"]
                         for k, deltas in ((16,(2,4)),(64,(2,4,6)),(256,(2,4,6))) for delta in deltas)
            output.append("| " + " | ".join(cells) + " |")
    output.extend(["", "## Allocating the same paths to different numbers of graphs", "",
                   "These counts cover the six high-rate circuit and family pairs for each comparison. "
                   "A positive difference in the paired table means the deeper affine arm had more block failures.", "",
                   "| Total paths | Comparison | More batches had fewer | Same count | Deeper batches had fewer |",
                   "|---:|---|---:|---:|---:|"])
    for k, deltas in ((16, (4,)), (64, (4,6)), (256,(4,6))):
        for delta in deltas:
            selected = [r for r in pairs if r["comparison"] == "more_batches_at_same_k" and r["weight"] == "4"
                        and int(r["case"]) in ANCHORS.values() and int(r["k"]) == k and int(r["delta"]) == delta]
            differences = [int(r["candidate_block_errors"]) - int(r["reference_block_errors"]) for r in selected]
            output.append(f"| {k} | Δ 2 vs {delta} | {sum(d>0 for d in differences)} | "
                          f"{sum(d==0 for d in differences)} | {sum(d<0 for d in differences)} |")
    resolved = sum(int(row["logical_errors"]) >= 10 for row in rows)
    output.extend(["", f"{resolved} of {len(rows)} rows observed at least ten wrong logical predictions. "
                   "The full table gives separate counts for detector mismatch and logical error on every row. "
                   "The downward triangles in the figures show pointwise 95% upper limits for zero observed block failures.",
                   "", "![Failure curves by circuit rate](factorial-curves.png)", "",
                   "![Comparison by path count at the three high-rate anchors](factorial-anchor-paths.png)", "",
                   "[Full outcome table](factorial-results.csv) · [Paired differences and work](factorial-pairs.csv) · [Audit receipt](factorial-final.json)", ""])
    path = root / "FACTORIAL-RESULTS.md"
    temp = path.with_suffix(".tmp")
    temp.write_text("\n".join(output))
    temp.replace(path)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    summarize(p.parse_args().root)
