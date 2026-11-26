"""Audit retained Figure 3 shot blocks and prepare the LER/latency comparison."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path

import numpy as np
import stim

from bp_registry.circuit.nonbinary_dem import NonbinaryDem
from run import block_seed, digest, interval, BATCH


def paper_points():
    path = Path(__file__).with_name("paper-figure-3.csv")
    with path.open(newline="") as f:
        return {(r["code"], float(r["p"]), r["method"]): r for r in csv.DictReader(f)}


def verify_outcomes(matrices, packed, detector, truth):
    h, l = matrices
    candidate = np.unpackbits(packed, axis=1, count=h.shape[1], bitorder="little")
    bad_syndrome = np.any(((h @ candidate.T).T & 1) != detector, axis=1)
    bad_prediction = np.any(((l @ candidate.T).T & 1) != truth, axis=1)
    return bad_syndrome, bad_prediction


def report(root, producer, output):
    source = paper_points()
    sums = defaultdict(lambda: defaultdict(int))
    lanes = defaultdict(set)
    rejects = []
    models = {}
    for lane in sorted(root.glob("*-shard*")):
        manifest = lane / "manifest.json"
        if not manifest.exists():
            continue
        ident = json.loads(manifest.read_text())
        bound = digest(manifest)
        circuit_path = lane / "circuit.stim"
        if digest(circuit_path) != ident["circuit_sha256"] or digest(producer) != ident["producer_sha256"]:
            raise ValueError(f"replay inputs differ {lane}")
        key = (ident["code"], ident["p"])
        if ident["shard"] in lanes[key]:
            raise ValueError(f"duplicate shard {lane}")
        lanes[key].add(ident["shard"])
        if key not in models:
            circuit = stim.Circuit.from_file(circuit_path)
            models[key] = (circuit, ident["circuit_sha256"], NonbinaryDem.from_binary_dem(circuit.detector_error_model()).binary_image(),
                           NonbinaryDem.from_circuit(circuit_path, producer=producer).binary_image())
        circuit, circuit_identity, binary, mixed = models[key]
        if ident["circuit_sha256"] != circuit_identity:
            raise ValueError(f"mixed circuit identities {lane}")
        counts = defaultdict(lambda: defaultdict(int))
        done = lane / "complete.json"
        markers = sorted(lane.glob("block-*.json"))
        for index, receipt in enumerate(markers):
            if receipt.stem != f"block-{index:06d}":
                raise ValueError(f"noncontiguous shot data {lane}")
            rec = json.loads(receipt.read_text())
            data = receipt.with_suffix(".npz")
            if digest(data) != rec["sha256"] or rec["manifest_sha256"] != bound:
                raise ValueError(f"broken shot binding {receipt}")
            detector, truth = circuit.compile_detector_sampler(seed=block_seed(ident["seed"], index)).sample(
                BATCH, separate_observables=True)
            with np.load(data, allow_pickle=False) as event:
                if not (np.array_equal(detector, event["detectors"]) and np.array_equal(truth, event["truth"])):
                    raise ValueError(f"Stim sampler does not reproduce {data}")
                for name, model in (("binary", binary), ("mixed", mixed)):
                    meters = event[name + "_metrics"]
                    if np.any(meters < 0) or np.any(meters[:, 1] > ident["iterations"]):
                        raise ValueError(f"invalid work counters {data}")
                    if np.any(meters[~detector.any(axis=1), 1:4]):
                        raise ValueError(f"zero syndrome committed BP work {data}")
                    for kind in ("bp", "osd"):
                        arm = f"{name}_{kind}"
                        inconsistent, wrong = verify_outcomes(model, event[arm], detector, truth)
                        if kind == "bp" and not np.array_equal(inconsistent, meters[:, 4] != 0):
                            raise ValueError(f"convergence and detector parity differ {data}")
                        if kind == "osd" and np.any(inconsistent):
                            raise ValueError(f"OSD violated detector parity {data}")
                        recorded = rec["counts"][arm]
                        reference = {"shots": len(detector), "failures": int((wrong | inconsistent).sum()),
                            "detector_failures": int(inconsistent.sum()), "observable_failures": int(wrong.sum()),
                            "iterations": int(meters[:, 1].sum()), "basic_operations": int(meters[:, 2:4].sum()),
                            "total_bp_ns": int(meters[:, 0].sum()), "total_osd_ns": int(meters[:, 5].sum()) if kind == "osd" else 0,
                            "osd_calls": int(meters[:, 4].sum()) if kind == "osd" else 0,
                            "osd_candidates": int(meters[:, 6].sum()) if kind == "osd" else 0,
                            "osd_group_scores": int(meters[:, 7].sum()) if kind == "osd" else 0}
                        if reference != recorded:
                            raise ValueError(f"incorrect shot/count reduction {arm} {data}")
                        for field, value in reference.items():
                            counts[arm][field] += value
        if done.exists():
            terminal = json.loads(done.read_text())
            for arm, fields in counts.items():
                if any(v != terminal["arms"][arm][k] for k, v in fields.items()):
                    raise ValueError(f"terminal result differs {lane}")
            if len(terminal["receipts"]) != len(markers) or any(
                receipt["path"] != path.name or receipt["sha256"] != digest(path)
                for receipt, path in zip(terminal["receipts"], markers, strict=True)):
                raise ValueError(f"terminal ledger differs {lane}")
        else:
            rejects.append(str(lane))
        for arm, counts in counts.items():
            for field, value in counts.items():
                sums[(*key, arm)][field] += value
    rows = []
    for (code, p, arm), m in sorted(sums.items()):
        ref = source.get((code, p, arm), {})
        n = m["shots"]
        lo, hi = interval(m["failures"], n)
        bp_seconds, osd_seconds = m["total_bp_ns"] / 1e9, m["total_osd_ns"] / 1e9
        value = ref.get("paper_ler")
        rows.append(dict(code=code, p=p, method=arm, **m, ler=m["failures"] / n,
            ci95_low=lo, ci95_high=hi, paper_ler=value, paper_ci95_low=ref.get("paper_ci95_low"),
            paper_ci95_high=ref.get("paper_ci95_high"),
            paper_inside_interval=None if value is None else lo <= float(value) <= hi,
            cpu_mean_us=(bp_seconds + osd_seconds) * 1e6 / n,
            cpu_mean_bp_us=bp_seconds * 1e6 / n,
            cpu_mean_osd_us=osd_seconds * 1e6 / n,
            cpu_mean_us_per_bp_iteration=bp_seconds * 1e6 / m["iterations"] if m["iterations"] else None,
            cpu_total_time_s=bp_seconds + osd_seconds, cpu_total_bp_time_s=bp_seconds, cpu_total_osd_time_s=osd_seconds,
            shards=len(lanes[code, p])))
    if rows:
        tmp = output.with_suffix(".tmp")
        with tmp.open("w", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=rows[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        tmp.replace(output)
    print(f"Independently audited {len(rows)} method/noise rows and {sum(r['shots'] for r in rows)//4} paired shots.", flush=True)
    if rejects:
        print(f"Included sealed blocks from {len(rejects)} unfinished shards.", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--producer", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    a = cli.parse_args()
    report(a.root, a.producer, a.output)
