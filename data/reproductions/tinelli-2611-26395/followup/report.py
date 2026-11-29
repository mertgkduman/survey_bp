"""Describe completed paired comparisons using their audited denominators."""

import csv
from hashlib import sha256
import json
from pathlib import Path
import sys


def read(root, stage, expected_rows):
    table = root / f"{stage}-audit.csv"
    receipt = json.loads((root / f"{stage}-audit.json").read_text())
    if (receipt["stage"] != stage or receipt["fast"] or receipt["cases"] != list(range(14))
            or receipt["rows"] != expected_rows
            or receipt["table_sha256"] != sha256(table.read_bytes()).hexdigest()):
        raise ValueError(f"incomplete audit for {stage}")
    with table.open(newline="") as stream:
        rows = {(row["code"], float(row["p"]), row["arm"]): row for row in csv.DictReader(stream)}
    if len(rows) != expected_rows or any(int(row["shots"]) != 4096 for row in rows.values()):
        raise ValueError(f"invalid paired denominator for {stage}")
    return rows


def fmt(row):
    return f"{row['failures']} / {float(row['cpu_mean_us'])/1000:.3f}"


def section(report, title, rows, arms):
    report.extend([f"## {title}", "", "Each cell gives block failures and mean CPU milliseconds per shot.", "",
                   "| Circuit | Physical rate | " + " | ".join(arms) + " |",
                   "|---|---:|" + "---:|" * len(arms)])
    for code, rate in sorted({key[:2] for key in rows}):
        values = [fmt(rows[code, rate, arm]) for arm in arms]
        report.append(f"| {code} | {rate:g} | " + " | ".join(values) + " |")
    report.append("")


root = Path(sys.argv[1])
tuned = read(root, "tuned", 84)
asced = read(root, "asced", 56)
out = ["# Tuned BP and aSCED on mixed-alphabet detector models", "",
       "Each stage uses 57,344 independent Stim shots across the 14 source circuit/rate pairs.",
       "The four aSCED arms share their own holdout. Selection uses disjoint training streams.",
       "The cap is 100 total BP sweeps per shot. OSD work is recorded separately.",
       "The mixed-alphabet study uses the CPU kernel.", ""]
section(out, "Tuned BP", tuned, ["source_100", "source_99", "tuned", "source_100_osd", "source_99_osd", "tuned_osd"])
section(out, "aSCED relative to tuned BP", asced, ["tuned", "overcomplete", "asced_2x50", "asced_4x25"])
out.append("The audited tables give the pointwise intervals, paired outcome differences, "
           "total iterations and message operations, and separate amortized BP and OSD times.")
out.append("")
out.append("[Tuned BP](tuned-audit.csv) · [aSCED](asced-audit.csv)")
(root / "RESULTS.md").write_text("\n".join(out) + "\n")
