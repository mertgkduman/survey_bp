"""Reconcile the complete audited Figure 3 grid without pooling campaigns."""

import argparse
import csv
import json
from pathlib import Path


def read(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def by_arm(rows):
    result = {(r["code"], float(r["p"]), r["method"]): r for r in rows}
    if len(result) != len(rows):
        raise ValueError("duplicate result row")
    return result


def pair_status(data, source, chosen):
    result = {}
    for p in data:
        key = p["code"], float(p["p"])
        binary, mixed = key + ("binary_osd",), key + ("mixed_osd",)
        n, na, nb, both = (int(p[key]) for key in ("shots", "binary_only", "mixed_only", "both"))
        if key in result or binary not in chosen or mixed not in chosen:
            raise ValueError(f"duplicate or unexpected paired stratum {key}")
        if n != na + nb + both + int(p["neither"]):
            raise ValueError(f"incomplete paired counts {key}")
        if any(int(chosen[arm]["shots"]) != n for arm in (binary, mixed)):
            raise ValueError(f"unmatched paired denominators {key}")
        if na + both != int(chosen[binary]["failures"]) or nb + both != int(chosen[mixed]["failures"]):
            raise ValueError(f"wrong paired marginal counts {key}")
        paper_delta = float(source[mixed]["paper_ler"]) - float(source[binary]["paper_ler"]) if binary in source else None
        result[key] = dict(code=key[0], p=key[1], shots=n, binary_only=na, mixed_only=nb, both=both,
                           paper_mixed_minus_binary=paper_delta, measured_mixed_minus_binary=(nb-na)/n,
                           paired_pvalue=float(p["paired_pvalue"]))
    if set(result) != {key[:2] for key in chosen if key[2].endswith("_osd")}:
        raise ValueError("paired confirmation coverage differs from the audited grid")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("paper", "initial", "initial_pairs", "confirmation", "confirmation_pairs", "plan", "output"):
        parser.add_argument("--" + name.replace("_", "-"), type=Path, required=True)
    args = parser.parse_args()
    source = by_arm(read(args.paper))
    initial = by_arm(read(args.initial))
    confirm = by_arm(read(args.confirmation))
    plan = {(p["code"], float(p["p"])): 64 * int(p["shards"]) * int(p["blocks_per_shard"])
            for p in read(args.plan)}
    if len(source) != 54 or len(initial) != 56 or set(source) - initial.keys():
        raise ValueError("initial source coverage differs from Figure 3")
    if set(plan) - {k[:2] for k in initial} or any(n < 1 for n in plan.values()):
        raise ValueError("confirmation plan includes an unexpected stratum or shot budget")
    expected = {k for k in initial if k[:2] in plan}
    if set(confirm) != expected or any(int(r["shots"]) != plan[k[:2]] for k, r in confirm.items()):
        raise ValueError("confirmation coverage or planned denominators differ")
    chosen = initial | confirm
    paired = pair_status(read(args.initial_pairs), source, initial)
    paired.update(pair_status(read(args.confirmation_pairs), source, confirm))
    rows = []
    for key, s in sorted(source.items()):
        r = chosen[key]
        if not all(s[k] == r[k] for k in ("paper_ler", "paper_ci95_low", "paper_ci95_high")):
            raise ValueError(f"reference source differs at {key}")
        n, k = int(r["shots"]), int(r["failures"])
        lo, hi = float(r["ci95_low"]), float(r["ci95_high"])
        p, p_lo, p_hi = (float(s[field]) for field in ("paper_ler", "paper_ci95_low", "paper_ci95_high"))
        rows.append(dict(code=key[0], p=key[1], arm=key[2], stage="confirmation" if key in confirm else "initial",
                         shots=n, failures=k, ler=k/n, local_lo=lo, local_hi=hi, paper_ler=p,
                         paper_lo=p_lo, paper_hi=p_hi, expected_failures_at_paper_ler=n*p,
                         paper_estimate_in_local_interval=lo <= p <= hi, intervals_overlap=lo <= p_hi and p_lo <= hi))
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "assessment.json").write_text(json.dumps(dict(
        source_points=len(rows), nonoverlap=sum(not r["intervals_overlap"] for r in rows),
        paper_estimates_covered=sum(r["paper_estimate_in_local_interval"] for r in rows),
        zero_failure_rows=sum(r["failures"] == 0 for r in rows),
        confirmation_paired_shots=sum(plan.values()),
        paired_OSD=list(paired.values()),
    ), indent=2) + "\n")
    with (args.output / "source-point-assessment.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Compared {len(rows)} source ordinates.")


if __name__ == "__main__":
    main()
