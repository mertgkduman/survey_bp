"""Project verified targeted extensions onto their original published rate grids."""

import argparse
import csv
import json
from pathlib import Path

from resolution import TARGET
from run import interval


def write(path, rows):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, list(dict.fromkeys(k for row in rows for k in row)), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def read(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def audited_rows(directory, original=False):
    indexed = {}
    for path in sorted(directory.glob("*.json")):
        receipt = json.loads(path.read_text())
        if original and receipt["status"] != "passed":
            raise ValueError(f"unapproved original audit {path}")
        for row in receipt["rows"]:
            if not original and row["status"] != "complete":
                continue
            key = (row["stage"], row["code"], float(row["p"]), row["arm"])
            if key in indexed:
                raise ValueError(f"duplicate audited point {key}")
            indexed[key] = row
    return indexed


def merge(root, base):
    results = audited_rows(root / "audits")
    originals = audited_rows(root / "original-audits", original=True)
    for tag, source_file, output_file, arm_key in (
        ("grid", root / "source.csv", base / "figure-3-best-audited.csv", "method"),
        ("tuned", base / "followup/tuned-audit.csv", base / "followup/tuned-resolved.csv", "arm"),
        ("asced", base / "followup/asced-audit.csv", base / "followup/asced-resolved.csv", "arm"),
    ):
        rows = read(source_file)
        for row in rows:
            key = (tag, row["code"], float(row["p"]), row[arm_key])
            extension = results.get(key)
            grid = tag == "grid"
            if grid:
                prefix = {
                    "shots": int(row["shots"]),
                    "logical_errors": int(row["observable_failures"]),
                    "block_failures": int(row["failures"]),
                    "detector_failures": int(row["detector_failures"]),
                    "controller_failures": int(row["detector_failures"]),
                    **{k: int(row[k]) for k in ("iterations", "basic_operations", "osd_calls", "osd_candidates")},
                }
            else:
                prefix = originals.get(key)
            if prefix is None:
                row["logical_target"] = "sampling"
                continue
            if grid and extension is None:
                row["logical_target"] = "reached" if prefix["logical_errors"] >= TARGET else "sampling"
                continue
            added = extension or {}
            if extension is not None and (added["logical_errors"] + (prefix["logical_errors"] if grid else 0) < TARGET):
                raise ValueError(f"target missed for {key}")
            n = prefix["shots"] + added.get("shots", 0)
            wrong = prefix["logical_errors"] + added.get("logical_errors", 0)
            failures = prefix["block_failures"] + added.get("block_failures", 0)
            lo, hi = interval(failures, n)
            logical_lo, logical_hi = interval(wrong, n)
            row.update(shots=n, failures=failures, logical_errors=wrong,
                       ler=failures/n, ci95_low=lo, ci95_high=hi,
                       logical_target="reached" if wrong >= TARGET else "sampling",
                       logical_error_rate=wrong/n, logical_error_low=logical_lo, logical_error_high=logical_hi,
                       original_shots=prefix["shots"], continuation_shots=added.get("shots", 0))
            for field in ("detector_failures", "controller_failures", "iterations", "basic_operations",
                          "osd_calls", "osd_candidates"):
                row[field] = prefix[field] + added.get(field, 0)
            if grid:
                row["observable_failures"] = wrong
                if row["paper_ler"]:
                    row["paper_inside_interval"] = lo <= float(row["paper_ler"]) <= hi
            else:
                row["nonconvergence"] = row["controller_failures"]
                row["cohort"] = "original holdout and independent extension" if extension else "original holdout"
            if extension is not None:
                if grid:
                    row["cohort"] = "retained source and independent extension"
                    row["osd_group_scores"] = ""
                # Replayed decoder work is comparable, memoized elapsed time is not.
                for field in tuple(row):
                    if ("cpu_" in field or "gpu_" in field or field.endswith("_ns") or field in
                            ("check_messages", "variable_messages", "hardware")):
                        row[field] = ""
            if not grid:
                # The old paired significance and convergence-only metric refer to the fixed study.
                for field in ("logical_failures", "paired_pvalue", "rescued", "added"):
                    row[field] = ""
        write(output_file, rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("base", type=Path)
    a = parser.parse_args()
    merge(a.root, a.base)
