"""Compare both frozen posterior timing conventions with the source curve."""

import csv
import json
from pathlib import Path
import sys

from run import interval

root = Path(sys.argv[1])


def read(path):
    with path.open(newline="") as source:
        return list(csv.DictReader(source))


def paired_map(path):
    out = {}
    for row in read(path):
        key = row["code"], float(row["p"]), row["arm"]
        if key in out:
            raise ValueError(f"duplicate replay result {key}")
        out[key] = row
    return out


initial = paired_map(root / "initial/summary.csv")
confirm = paired_map(root / "confirmation/summary.csv")
if len(initial) != 28 or len(confirm) != 24:
    raise ValueError("planned posterior-timing comparison arms are incomplete")
chosen = initial | confirm
report = []
for row in read(root / "source-points.csv"):
    if not row["method"].startswith("mixed_"):
        continue
    key = row["code"], float(row["p"])
    default = chosen[*key, "baseline"]
    earlier = chosen[*key, "last_posterior_before_final_check"]
    n = int(default["shots"])
    if int(earlier["shots"]) != n:
        raise ValueError(f"unpaired timing lanes {key}")
    field = "failures" if row["method"] == "mixed_osd" else "plain_bp_failures"
    p, paper_lo, paper_hi = (float(row[k]) for k in ("paper_ler", "paper_ci95_low", "paper_ci95_high"))
    for label, result in (("baseline", default), ("last_posterior_before_final_check", earlier)):
        failures = int(result[field])
        lo, hi = interval(failures, n)
        report.append(dict(code=key[0], p=key[1], method=row["method"], posterior_timing=label,
                           batch="confirmation" if (*key, label) in confirm else "initial",
                           shots=n, failures=failures, ler=failures/n, local_lo=lo, local_hi=hi,
                           paper_ler=p, paper_lo=paper_lo, paper_hi=paper_hi,
                           paper_estimate_in_local_interval=lo <= p <= hi,
                           intervals_overlap=lo <= paper_hi and paper_lo <= hi))
if len(report) != 54:
    raise ValueError("expected 27 mixed source ordinates per interpretation")
with (root / "order-assessment.csv").open("w", newline="") as output:
    writer = csv.DictWriter(output, fieldnames=list(report[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(report)
summary = {name: {metric: sum(row[metric] for row in report if row["posterior_timing"] == name)
                  for metric in ("paper_estimate_in_local_interval", "intervals_overlap")}
           for name in ("baseline", "last_posterior_before_final_check")}
(root / "order-assessment.json").write_text(json.dumps(summary, indent=2) + "\n")
print(summary)
