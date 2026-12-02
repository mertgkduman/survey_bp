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


def merge(root, base):
    results = {}
    for path in sorted((root / "audits").glob("*.json")):
        for row in json.loads(path.read_text())["rows"]:
            if row["status"] != "complete":
                continue
            key = (row["stage"], row["code"], float(row["p"]), row["arm"])
            if key in results:
                raise ValueError(f"duplicate audited point {key}")
            results[key] = row
    for tag, source_file, output_file, arm_key in (
        ("grid", root / "source.csv", base / "figure-3-best-audited.csv", "method"),
        ("tuned", base / "followup/tuned-audit.csv", base / "followup/tuned-resolved.csv", "arm"),
        ("asced", base / "followup/asced-audit.csv", base / "followup/asced-resolved.csv", "arm"),
    ):
        rows = read(source_file)
        for row in rows:
            key = (tag, row["code"], float(row["p"]), row[arm_key])
            extension = results.get(key)
            if extension is None:
                row["logical_target"] = ("reached" if tag == "grid" and int(row["observable_failures"]) >= TARGET
                                         else "sampling")
                continue
            grid = tag == "grid"
            prefix = int(row["shots"]) if grid else 0
            n = prefix + extension["shots"]
            wrong = extension["logical_errors"] + (int(row["observable_failures"]) if grid else 0)
            if wrong < TARGET:
                raise ValueError(f"target missed for {key}")
            metric = "failures"
            failures = extension["block_failures"] + (int(row[metric]) if grid else 0)
            lo, hi = interval(failures, n)
            logical_lo, logical_hi = interval(wrong, n)
            detectors = extension["detector_failures"] + (int(row["detector_failures"]) if grid else 0)
            # The replay cache preserves decisions and decoder work. It alters timing.
            row.update(shots=n, failures=failures, logical_errors=wrong,
                       detector_failures=detectors, controller_failures=extension["controller_failures"],
                       ler=failures/n, ci95_low=lo, ci95_high=hi, logical_target="reached",
                       logical_error_rate=wrong/n, logical_error_low=logical_lo, logical_error_high=logical_hi,
                       continuation_shots=extension["shots"],
                       iterations=extension["iterations"]+(int(row["iterations"]) if grid else 0),
                       basic_operations=extension["basic_operations"]+(int(row["basic_operations"]) if grid else 0),
                       cohort="retained source and extension" if grid else "fresh resolution holdout")
            if grid:
                row["observable_failures"] = wrong
                row["controller_failures"] = detectors
                if row["paper_ler"]:
                    row["paper_inside_interval"] = lo <= float(row["paper_ler"]) <= hi
            else:
                row["logical_failures"] = ""
                row["nonconvergence"] = extension["controller_failures"]
            for field in tuple(row):
                if ("cpu_" in field or "gpu_" in field or field.endswith("_ns") or field in
                        ("check_messages", "variable_messages", "added", "rescued", "paired_pvalue", "hardware")):
                    row[field] = ""
            for field in ("osd_calls", "osd_candidates"):
                row[field] = extension[field] + (int(row[field]) if grid else 0)
            if grid:
                row["osd_group_scores"] = ""
        write(output_file, rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("base", type=Path)
    a = parser.parse_args()
    merge(a.root, a.base)
