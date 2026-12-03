#!/usr/bin/env python3
"""Bind complete fixed-sample repeats to the original workbench measurements."""

import argparse
from collections import defaultdict
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.stats import beta

from code_capacity import read, sha, write


CAPACITY_DATASETS = {
    "roffe": "roffe-2020-figure3-canonical-bp",
    "mackay": "mackay-unicycle-paper-rates",
    "yao": "yao-bpgd-completion",
    "panteleev": "panteleev-lp1054-full-stack",
}
FAIR = "bb72-fair-beam-relay-v2"
BPSF = "bb72-bpsf-factorial-v2"
PRIOR = "priortilt-figure-1-canonical"
WURSTHORN = "wursthorn-asced-comparison"
VALID = frozenset(("exact", "stabilizer_equivalent"))


def exact(shots, failures, tail=0.025):
    if not 0 <= failures <= shots or shots <= 0:
        raise ValueError("invalid fixed-shot counts")
    return (
        0.0 if not failures else float(beta.ppf(tail, failures, shots - failures + 1)),
        1.0 if failures == shots else float(beta.ppf(1 - tail, failures + 1, shots - failures)),
    )


def single_point(selector, x, old, shots, failures, updates=None, metadata=None):
    low, high = exact(shots, failures)
    return {
        "selector": selector,
        "x": x,
        "original": old,
        "measurement": {"n": shots, "failures": failures, "y": failures / shots,
                        "ci_low": low, "ci_high": high, **(updates or {})},
        "metadata": metadata or {},
    }


def original(row):
    return {"n": row["shots"], "failures": row["failures"], "y": row["rate"],
            "ci_low": row["ci95_low"], "ci_high": row["ci95_high"]}


def validated_records(root, plan_name, label):
    plan_path = root / plan_name
    plan = read(plan_path)
    bind = sha(plan_path)
    width = 5 if label in {"prior", "code-capacity"} else 4
    receipts = root / f"{label}-audits"
    expected = {f"{index:0{width}d}.json" for index in range(len(plan["tasks"]))}
    found = {path.name for path in receipts.glob("*.json")}
    if expected != found:
        raise ValueError(f"{label}: expected {len(expected)} audits, found {len(found)}, "
                         f"missing {sorted(expected - found)[:8]}")
    records = []
    for index, task in enumerate(plan["tasks"]):
        receipt = receipts / f"{index:0{width}d}.json"
        audit = read(receipt)
        if audit["task"] != task or audit.get("plan_sha256", audit.get("campaign_plan_sha256")) != bind:
            raise ValueError(f"receipt belongs to a different frozen task: {receipt}")
        path = audit.get("summary_path", audit.get("marker_path"))
        digest = audit.get("summary_sha256", audit.get("marker_sha256"))
        if sha(root / path) != digest or audit["summary"]["shots"] != task["shots"]:
            raise ValueError(f"result binding differs: {receipt}")
        records.append({**audit, "receipt_sha256": sha(receipt)})
    return plan, records


def panteleev_latency(root, audits):
    times = []
    for audit in audits:
        path = root / audit["summary_path"]
        summary = read(path)
        for filename, digest in summary["chunks"].items():
            chunk = path.with_name(filename)
            if sha(chunk) != digest:
                raise ValueError(f"altered timing ledger: {chunk}")
            with gzip.open(chunk, "rt") as stream:
                times.extend(json.loads(line)["decode_ns"] for line in stream)
    if len(times) != sum(audit["summary"]["shots"] for audit in audits):
        raise ValueError("incomplete LP1054 timing denominator")
    quantiles = (.5, .95, .99)
    values = np.quantile(times, quantiles) / 1e9
    return {str(q): float(value) for q, value in zip(quantiles, values, strict=True)}


def capacity(root, repository):
    plan, records = validated_records(root, "code-capacity-plan.json", "code-capacity")
    grouped = defaultdict(list)
    for audit in records:
        grouped[audit["task"]["cohort"]].append(audit)
    points = []
    for i, cohort in enumerate(plan["cohorts"]):
        result = grouped[i]
        if any(row["point_id"] != cohort["point_id"] or row["study"] != cohort["study"] for row in result):
            raise ValueError("wrong historical control in code-capacity ledger")
        summaries = [r["summary"] for r in result]
        n = sum(r["shots"] for r in summaries)
        k = sum(r["failures"] for r in summaries)
        ti, tii = (sum(r["counts"].get(field, 0) for r in summaries) for field in ("type_i", "type_ii"))
        if n != cohort["shots"] or ti + tii != k:
            raise ValueError("wrong code-capacity sample or failure count")
        mean_iterations = sum(r["iterations"] for r in summaries) / n
        metadata = {}
        if all("classical_block_errors" in r for r in summaries):
            classical = sum(r["classical_block_errors"] for r in summaries)
            metadata.update(classical_block_errors=classical, classical_block_error_rate=classical / n,
                            classical_uncertainty="fixed-shot classification, separate from logical failure")
        if cohort["study"] == "mackay":
            metadata["certified_branches_pruned"] = sum(
                read(root / a["summary_path"])["certified_branches_pruned"] for a in result
            )
        if cohort["study"] == "panteleev":
            metadata["latency_quantiles_seconds"] = panteleev_latency(root, result)
        dataset = CAPACITY_DATASETS[cohort["study"]]
        selector = {"dataset_id": dataset, "source_evidence_path": cohort["original_summary"]}
        updates = {
            "type_i": ti, "type_ii": tii,
            "mean_work": mean_iterations, "mean_iterations": mean_iterations,
            "mean_seconds": sum(r["decode_ns"] for r in summaries) / n / 1e9,
        }
        if all("directed_edge_updates" in r for r in summaries):
            updates["mean_directed_edge_updates"] = sum(r["directed_edge_updates"] for r in summaries) / n
        points.append(single_point(selector, cohort["original_job"]["physical_p"], original(cohort["original"]),
                                   n, k, updates, metadata))
    return plan, records, points


def wursthorn(root, repository):
    base = repository / "data/reproductions/wursthorn-2605-06547/comparison.csv"
    with base.open(newline="") as stream:
        rows = {int(row["point_id"]): row for row in csv.DictReader(stream)}
    plan_path = root / "wursthorn-plan.json"
    plan = read(plan_path)
    plan_sha256 = sha(plan_path)
    grouped, records = defaultdict(list), []
    for job in plan["jobs"]:
        index, part = job["point_id"], job["shard"]
        folder = root / "wursthorn" / str(index) / f"{part:02d}"
        receipt = read(folder / "audit.json")
        if (any(receipt[key] != value for key, value in job.items())
                or receipt["plan_sha256"] != plan_sha256
                or sha(folder / "summary.json") != receipt["ledger_summary_sha256"]
                or sha(folder / "manifest.json") != receipt["manifest_sha256"]):
            raise ValueError(f"Wursthorn audit differs: {folder}")
        records.append({**receipt, "receipt_sha256": sha(folder / "audit.json")})
        grouped[index].append(receipt)
    points = []
    for identifier, result in sorted(grouped.items()):
        row = rows[identifier]
        n, ti, tii = (sum(r[field] for r in result) for field in ("shots", "type_i", "type_ii"))
        old = {"n": int(row["shots"]), "failures": int(row["logical_failures"]), "y": float(row["ler"]),
               "ci_low": float(row["ci95_low"]), "ci_high": float(row["ci95_high"])}
        points.append(single_point({"dataset_id": WURSTHORN, "point_id": str(identifier)}, float(row["p"]),
                                   old, n, ti + tii, {"type_i": ti, "type_ii": tii, "mean_iterations": 0,
                                                       "mean_directed_edge_updates": 0}))
    return plan, records, points


def fair_timings(root, audit):
    summary = audit["summary"]
    totals = {gamma: {mode: 0 for mode in ("beam", "relay")} for gamma in summary["total_c2v"]}
    event_path = (root / audit["summary_path"]).with_name("events.jsonl")
    digest = sha256()
    shots = 0
    with event_path.open("rb") as stream:
        for line in stream:
            digest.update(line)
            event = json.loads(line)
            for gamma, timing in totals.items():
                runtime = event["arms"][gamma]["runtime_ns"]
                for mode in timing:
                    timing[mode] += runtime["initial"] + runtime[f"{mode}_extra"]
            shots += 1
    if shots != summary["shots"] or digest.hexdigest() != summary["ledger_sha256"]:
        raise ValueError(f"altered BB72 timing ledger: {event_path}")
    return totals


def bb72(root, repository, kind):
    plan, records = validated_records(root, f"{kind}-plan.json", kind)
    grouped, paired = defaultdict(list), defaultdict(set)
    for audit in records:
        task = audit["task"]
        rate, config = task["rate"], task["configuration"]
        summary = audit["summary"]
        if kind == "fair":
            summary = {**summary, "total_runtime_ns": fair_timings(root, audit)}
        grouped[rate, config].append(summary)
        paired[rate, task["part"]].add(audit["summary"]["physical_samples_sha256"])
    if any(len(hashes) != 1 for hashes in paired.values()):
        raise ValueError(f"{kind} arms do not share the same physical samples")
    reference = root / f"{kind}-frozen" / "reference" / "result.json"
    if sha(reference) != plan["source_result_sha256"]:
        raise ValueError("original BB72 selection or summary differs")
    baseline = read(reference)
    points = []
    for rate, n in sorted(plan["shots_per_rate"].items()):
        if kind == "fair":
            configs = [
                (f"{method}-{gamma}-{old['selected_profile']}", old, gamma, method, old["selected_profile"])
                for gamma, methods in baseline["selected_summaries"][rate].items()
                for method, old in methods.items()
            ]
        else:
            configs = [(c, old, None, None, c) for c, old in baseline["summaries"][rate].items()]
        for identifier, old, gamma, method, profile in sorted(configs):
            group = grouped[rate, profile]
            if sum(row["shots"] for row in group) != n:
                raise ValueError(f"{kind} incomplete matched cohort for {rate}/{profile}")
            before = {"n": old["shots"], "failures": old["failures"], "y": old["failures"] / old["shots"],
                      "ci_low": old["failure_interval_95"][0], "ci_high": old["failure_interval_95"][1]}
            if kind == "fair":
                failures = sum(count for r in group for outcome, count in r["outcomes"][gamma][method].items()
                               if outcome not in VALID)
                updates = {"mean_work": sum(r["total_c2v"][gamma][method] for r in group) / n,
                           "mean_seconds": sum(r["total_runtime_ns"][gamma][method] for r in group) / n / 1e9}
                options = {}
            else:
                failures = sum(r["failures"] for r in group)
                work = [sum(r["mean_work_vector"][key] * r["shots"] for r in group) / n
                        for key in ("check_to_variable_updates", "variable_to_check_updates")]
                runtime = group[0]["runtime"]
                if any((r["runtime"]["method"], r["runtime"]["scope"]) != (runtime["method"], runtime["scope"])
                       for r in group):
                    raise ValueError("BB72 BP-SF runtime accounting differs across matched shards")
                updates = {"mean_work": work[0], "mean_directed_edge_updates": sum(work),
                           "mean_seconds": sum(r["runtime"]["mean_ns"] * r["shots"] for r in group) / n / 1e9}
                options = {"runtime_available_shots": n, "runtime_method": runtime["method"],
                           "runtime_scope": runtime["scope"]}
            selector = {"dataset_id": FAIR if kind == "fair" else BPSF,
                        "input_id": "bb72", "source_decoder_id": identifier}
            points.append(single_point(selector, int(rate[1:]) / 1000, before, n, failures, updates, options))
    return plan, records, points


def prior(root, repository):
    plan, records = validated_records(root, "prior-plan.json", "prior")
    reference = repository / "data/reproductions/priortilt-2611-13373/comparison.csv"
    if sha(reference) != plan["source_comparison_sha256"]:
        raise ValueError("original PriorTilt comparisons changed")
    grouped, matching = defaultdict(list), defaultdict(set)
    for receipt in records:
        task = receipt["task"]
        cohort = plan["cohorts"][task["cohort"]]
        job = cohort["job"]
        if receipt["point_id"] != job["id"]:
            raise ValueError("wrong memory circuit or decoder")
        matching[job["code"], job["p"], task["basis"], task["start"], task["shots"]].add(receipt["noise_sha256"])
        grouped[task["cohort"], task["basis"]].append(receipt)
    if any(len(hashes) != 1 for hashes in matching.values()):
        raise ValueError("matched PriorTilt sample extents differ")
    points = []
    for i, cohort in enumerate(plan["cohorts"]):
        job, row = cohort["job"], cohort["original"]
        metadata, old_basis = {}, {}
        estimate, low, high = 0.0, 0.0, 0.0
        for basis in ("x", "z"):
            receipts = sorted(grouped[i, basis], key=lambda r: r["task"]["start"])
            n = 0
            for receipt in receipts:
                if receipt["task"]["start"] != n:
                    raise ValueError(f"noncontiguous fixed sample for {job['id']} {basis}")
                n += receipt["summary"]["shots"]
            summaries = [r["summary"] for r in receipts]
            if n != cohort["shots"][basis]:
                raise ValueError("invalid fixed-shot basis denominator")
            k = sum(r["errors"] for r in summaries)
            counts = [sum(s["joint_counts"][j] for s in summaries) for j in range(4)]
            if sum(counts) != n or counts[1] + counts[3] != k:
                raise ValueError("invalid PriorTilt observable denominator or count")
            lo, hi = exact(n, k, tail=.0125)
            estimate += k / n
            low, high = low + lo, high + hi
            additional = {"shots": n, "errors": k, "nonconvergence": counts[2] + counts[3],
                          "type_i": counts[3], "type_ii": counts[1],
                          "mean_iterations": sum(s["iterations"] for s in summaries) / n,
                          "mean_directed_edge_updates": sum(s["directed_edge_updates"] for s in summaries) / n,
                          "mean_decode_ms": sum(s["decode_ns"] for s in summaries) / n / 1e6}
            metadata.update({f"{basis}_{key}": value for key, value in additional.items()})
            old_basis.update({f"{basis}_{key}": int(row[f"{basis}_{key}"]) for key in ("shots", "errors")})
        selector = {"dataset_id": PRIOR, "input_id": f"priortilt-{job['code'].lower()}-memory-x",
                    "source_decoder_id": f"priortilt-paper-{job['method']}"}
        before = {"n": None, "failures": None, "y": float(row["ler_per_cycle"]), **old_basis,
                  "ci_low": float(row["ci95_low"]), "ci_high": float(row["ci95_high"])}
        cycles = job["cycles"]
        points.append({"selector": selector, "x": job["p"], "original": before,
                       "measurement": {"n": None, "failures": None, "y": estimate / cycles,
                                       "ci_low": low / cycles, "ci_high": high / cycles},
                       "metadata": metadata})
    return plan, records, points


COLLECTORS = {"code-capacity": capacity, "wursthorn": wursthorn,
              "fair": lambda root, repo: bb72(root, repo, "fair"),
              "bpsf": lambda root, repo: bb72(root, repo, "bpsf"), "prior": prior}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("repository", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--studies", choices=COLLECTORS, nargs="+", default=list(COLLECTORS))
    args = parser.parse_args()
    all_points, evidence = [], {}
    for study in args.studies:
        plan, records, points = COLLECTORS[study](args.root, args.repository)
        for i, record in enumerate(points):
            record["repeat_id"] = f"{study}-{i:03d}"
        all_points.extend(points)
        evidence[study] = {"plan": plan, "audits": records}
        print(study, "points", len(points), "receipts", len(records))
    encoded = (json.dumps(evidence, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    archive = gzip.compress(encoded, mtime=0)
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "audits.json.gz").open("xb") as stream:
        stream.write(archive)
    write(args.output / "measurements.json", {
        "schema": "workbench-fixed-shot-repeats-v1", "audit_sha256": sha256(archive).hexdigest(),
        "points": all_points,
    })


if __name__ == "__main__":
    main()
