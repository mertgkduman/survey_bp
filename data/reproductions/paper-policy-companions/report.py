"""Join separately timed backends and independently score the sealed candidates."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from campaign import DEFAULT_ROOT, collect, write
from design import digest, merge_cases, read
from engine import Point

COLUMNS = ("shots", "failures", "nonconverged", "total_iterations", "total_basic_operations",
           "mean_time_s", "mean_time_per_iteration_s", "total_time_s")
NUMERIC = set(COLUMNS)


def audit(point, terminal_path, root):
    terminal = read(terminal_path)
    if terminal["controls"]["cap"] > point.case["budget"]:
        raise ValueError("Selected cap exceeds the rechecked source budget")
    totals = {k: 0 for k in ("misses", "inconsistent", "iterations", "operations", "decode_ns", "shots")}
    for chunk, ref in enumerate(terminal["ledgers"]):
        marker_path = root / ref["path"]
        if digest(marker_path) != ref["sha256"]:
            raise ValueError(f"Confirmation receipt changed {marker_path}")
        marker = read(marker_path)
        if digest(marker_path.with_suffix(".npz")) != marker["ledger_sha256"]:
            raise ValueError(f"Confirmation event ledger changed {marker_path}")
        config = marker["configuration"]
        for field in ("case", "controls", "backend", "plan_sha256"):
            if terminal[field] != config[field]:
                raise ValueError(f"Confirmation configuration changed {marker_path}")
        if terminal["policy"] != config["method"]:
            raise ValueError(f"Confirmation policy changed {marker_path}")
        sample_path = root / "samples" / point.case["id"] / f"confirmation-{chunk:04d}.npz"
        if digest(sample_path) != marker["configuration"]["sample_sha256"]:
            raise ValueError(f"Confirmation samples differ {sample_path}")
        with np.load(sample_path, allow_pickle=False) as data:
            samples = {b: (data[f"{b}_syndrome"], data[f"{b}_truth"]) for b in ("x", "z") if f"{b}_syndrome" in data}
            sample_ids = data["ids"]
        with np.load(marker_path.with_suffix(".npz"), allow_pickle=False) as data:
            if not np.array_equal(data["ids"], sample_ids):
                raise ValueError(f"Shot identities differ {marker_path}")
            width = {b: point.code.n if point.code is not None else point.model[b][1].table.variable_count
                     for b in samples}
            words = {b: np.unpackbits(data[f"{b}_candidate"], axis=1, count=width[b], bitorder="little")
                     for b in samples if f"{b}_candidate" in data}
            expected = point.score(samples, words)
            for b, (misses, inconsistent) in expected.items():
                if (not np.array_equal(misses, data[f"{b}_failure"]) or
                        not np.array_equal(inconsistent, data[f"{b}_inconsistent"])):
                    raise ValueError(f"Original-problem outcomes differ {marker_path}")
            work = data["work"]
            components = len(words) if point.code is None else 1
            if np.any(work < 0) or np.any(work[:, 0] > components * terminal["controls"]["cap"]):
                raise ValueError(f"Decoder work violates paper cap {marker_path}")
            totals["iterations"] += int(work[:, 0].sum())
            totals["operations"] += int(work[:, 1].sum())
            for index, name in enumerate(("misses", "inconsistent")):
                vals = [out[index] for out in expected.values()]
                totals[name] += int(sum(v.sum() for v in vals) if components > 1 else np.logical_or.reduce(vals).sum())
        totals["decode_ns"] += marker["summary"]["decode_ns"]
        totals["shots"] += len(sample_ids) * components
    if any(terminal[k] != value for k, value in totals.items()):
        raise ValueError(f"Independently reconstructed totals disagree {terminal_path}")


def generate(root, published, supplements=(), limit=None):
    origins = [root, *supplements]
    plan = read(root / "plan.json")
    known = {case["id"]: case for case in plan["cases"]}
    rows = {}
    corrected_mbbp = next((p for p in supplements if "serial-261125" in p.name), None)
    mbbp_origins = origins[origins.index(corrected_mbbp):] if corrected_mbbp else origins
    for origin in origins:
        if origin != root:
            merge_cases(known, read(origin / "plan.json")["cases"])
        status = collect(origin, verify_ledgers=limit is None)
        with status.open(newline="") as f:
            for row in csv.DictReader(f):
                key = row["case"], row["policy"], row["backend"]
                if row["policy"] == "mbbp" and origin not in mbbp_origins:
                    continue
                if row["status"] == "audited" or key not in rows:
                    rows[key] = (row, origin)
    papers = {}
    table = []
    audited = []
    cases = list(known.values())
    if limit is not None:
        examples = (("a5", .06), ("priortilt-bb144-memory-x", .002), ("gb46", .06),
                    ("toric128", .075), ("bb72", .05), ("b1", .04))
        cases = sorted(cases, key=lambda c: (examples.index((c["code"], c["p"]))
                       if (c["code"], c["p"]) in examples else len(examples), c["id"]))
    for c in cases:
        point = None
        all_arms = []
        routes = c["routes"]
        if limit is not None:
            priority = ("bpgd", "qbpgd", "tuned-bpgd", "tuned-qbpgd", "priortilt", "relay")
            routes = sorted(routes, key=lambda r: priority.index(r[0]) if r[0] in priority else len(priority))
        for method, lane in routes:
            must = ("cpu", "gpu") if lane == "gpu" else ("cpu",)
            variants = {}
            for device in must:
                row, origin = rows.get((c["id"], method, device), ({}, root))
                if row.get("status") != "audited":
                    queue = "paired" if device == "cpu" and lane == "gpu" else device
                    failure = next((p for folder in reversed(mbbp_origins if method == "mbbp" else origins)
                                    if (p := folder / "results" / c["id"] / method / f"{queue}-failure.json").exists()), None)
                    variants[device] = ({"status": "failed", "reason": read(failure)["error"]}
                                        if failure else {"status": "queued"})
                    continue
                if limit is not None and len(audited) >= limit:
                    variants[device] = {"status": "awaiting_audit"}
                    continue
                if point is None:
                    point = Point(c)
                receipt = Path(row["receipt"])
                try:
                    audit(point, receipt, origin)
                except ValueError as error:
                    variants[device] = {"status": "audit_failed", "reason": str(error)}
                    continue
                audited.append((c["id"], method, device))
                info = {k: float(row[k]) if row[k] and "time" in k else int(row[k]) if row[k] else None
                        for k in NUMERIC}
                variants[device] = info | {"status": "audited", "hardware": row["hardware"],
                    "controls": json.loads(row["controls"]), "bases": json.loads(row["bases"])}
            all_arms.append({"policy": method, "backends": variants})
            out = {k: c[k] for k in ("id", "code", "channel", "p", "budget", "budget_status")}
            out["policy"] = method
            out["matched_device_settings"] = ("cpu" in variants and "gpu" in variants and
                                                 variants["cpu"].get("controls") is not None and
                                                 variants["cpu"].get("controls") == variants["gpu"].get("controls"))
            for device in ("cpu", "gpu"):
                v = variants.get(device, {})
                out[f"{device}_status"] = v.get("status", "unavailable")
                for k in COLUMNS:
                    out[f"{device}_{k}"] = v.get(k)
            table.append(out)
        for method, reason in c["excluded"].items():
            all_arms.append({"policy": method, "reason": reason, "backends": {}})
        record = {k: c[k] for k in ("id", "code", "p", "channel", "budget", "budget_status",
                                    "budget_source", "datasets", "figures")}
        record["arms"] = all_arms
        for paper in c["papers"]:
            papers.setdefault(paper, []).append(record)
    out = root / "device-comparison.csv"
    temporary = out.with_suffix(".tmp")
    with temporary.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(table[0]))
        w.writeheader()
        w.writerows(table)
    temporary.replace(out)
    body = {"schema": "paper-policy-companions-v1", "plan_sha256": digest(root / "plan.json"),
            "audited": len(audited), "points": len(cases), "papers": papers}
    write(root / "policy-companions.json", body, compact=True)
    if published:
        write(published, body, compact=True)
    print(f"Independently verified {len(audited)} CPU/GPU rows.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--publish", type=Path)
    parser.add_argument("--supplement", type=Path, action="append", default=[])
    parser.add_argument("--limit-audits", type=int)
    args = parser.parse_args()
    generate(args.root, args.publish, args.supplement, args.limit_audits)
