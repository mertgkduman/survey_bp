"""Paired Figure 3 decoding and resumable, independently scored circuit ledgers."""

import argparse
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import statistics
import time

import numpy as np
from scipy.optimize import brentq
from scipy.special import betaln, xlogy, xlog1py
import stim

from bp_registry.canonical.nonbinary import CompiledNonbinaryBP
from bp_registry.circuit.nonbinary_dem import NonbinaryDem
from bp_registry.postprocessing.osd_v2 import Osd, SCORE_ML

NAME = {"surface": "surface_d5_r5_p1e-3", "color": "color_d5_r5_p1e-3", "bb72": "bb72_r6_p1e-3"}
BATCH = 64
MAX_ITERATIONS = 100
OSD_DEPTH = 7
BASIS = "Z"
ARMS = ("binary_bp", "mixed_bp", "binary_osd", "mixed_osd")


def digest(p):
    return sha256(Path(p).read_bytes()).hexdigest()


def atomic(p, value):
    tmp = p.with_name(f".{p.name}.{os.getpid()}")
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    tmp.replace(p)


def cases():
    with Path(__file__).with_name("paper-figure-3.csv").open(newline="") as f:
        return sorted({(r["code"], float(r["p"])) for r in csv.DictReader(f)})


def with_rate(circuit, p):
    result = stim.Circuit()
    for op in circuit:
        if isinstance(op, stim.CircuitRepeatBlock):
            result.append(stim.CircuitRepeatBlock(op.repeat_count, with_rate(op.body_copy(), p)))
            continue
        args = op.gate_args_copy()
        if args and (op.name in ("DEPOLARIZE1", "DEPOLARIZE2", "X_ERROR", "Y_ERROR", "Z_ERROR")
                     or op.name in ("M", "MX", "MY", "MR", "MRX", "MRY")):
            if len(args) != 1 or args[0] not in (0.0, 0.001):
                raise ValueError("the published uniform noise input was changed")
            args = [p if args[0] else 0.0]
        result.append(op.name, op.targets_copy(), args)
    return result


def block_seed(seed, index):
    return int.from_bytes(sha256(f"{seed}:{index}".encode()).digest()[:8], "little")


class Decoder:
    def __init__(self, dem):
        self.bp = CompiledNonbinaryBP(dem)
        bit_p = []
        for group in dem.columns:
            for i in range(group.rank):
                bit_p.append(sum(p for u, p in enumerate(group.probabilities) if u & 1 << i))
        mixed = any(c.rank > 1 for c in dem.columns)
        self.osd = Osd(self.bp.h, method="OSD_CS", order=OSD_DEPTH, channel_probabilities=bit_p,
                       matrix_storage="packed", score=SCORE_ML,
                       group_probabilities=[c.probabilities for c in dem.columns] if mixed else None)
        self.prior_llrs = np.log1p(-np.asarray(bit_p)) - np.log(bit_p)

    def warm(self, sample):
        valid_probe = next((s for s in sample if np.any(s)), None)
        if valid_probe is None:
            raise ValueError("warmup requires a real nonzero circuit syndrome")
        self.bp.decode(valid_probe, max_iterations=1, posterior_on_failure=True)
        self.osd.decode(valid_probe.astype(np.uint8), self.prior_llrs)

    def decode(self, shots):
        n, bits = len(shots), self.bp.h.shape[1]
        bp_bits = np.empty((n, (bits + 7) // 8), np.uint8)
        osd_bits = np.empty_like(bp_bits)
        metrics = np.zeros((n, 8), np.int64)
        for i, s in enumerate(shots):
            start = time.perf_counter_ns()
            bp = self.bp.decode(s, max_iterations=MAX_ITERATIONS, posterior_on_failure=True)
            bp_elapsed = time.perf_counter_ns() - start
            initial = self.bp.expand(bp.candidate)
            bp_bits[i] = np.packbits(initial, bitorder="little")
            metrics[i, :5] = (bp_elapsed, bp.iterations, bp.check_messages, bp.variable_messages, int(not bp.converged))
            if bp.converged:
                osd_bits[i] = bp_bits[i]
                continue
            start = time.perf_counter_ns()
            result = self.osd.decode(s.astype(np.uint8), bp.posterior_bit_llr)
            metrics[i, 5:] = (time.perf_counter_ns() - start, result.work["candidate_evaluations"],
                              result.work.get("group_candidate_evaluations", 0))
            osd_bits[i] = np.packbits(result.candidate, bitorder="little")
        return bp_bits, osd_bits, metrics

    def score(self, detectors, truth, packed):
        bits = np.unpackbits(packed, axis=1, count=self.bp.h.shape[1], bitorder="little")
        invalid = np.any(((self.bp.h @ bits.T).T & 1) != detectors, axis=1)
        wrong = np.any(((self.bp.observables @ bits.T).T & 1) != truth, axis=1)
        return wrong, invalid


def score_block(decoders, data):
    out = {}
    for name, decoder in decoders.items():
        metrics = data[name + "_metrics"]
        for stage in ("bp", "osd"):
            wrong, inconsistent = decoder.score(data["detectors"], data["truth"], data[f"{name}_{stage}"])
            if stage == "bp" and not np.array_equal(metrics[:, 4] != 0, inconsistent):
                raise ValueError("kernel convergence and original detector parity differ")
            if stage == "osd" and np.any(inconsistent):
                raise ValueError("OSD failed to satisfy the original detector parity")
            out[f"{name}_{stage}"] = dict(
                shots=len(metrics), failures=int((wrong | inconsistent).sum()),
                observable_failures=int(wrong.sum()), detector_failures=int(inconsistent.sum()),
                iterations=int(metrics[:, 1].sum()), basic_operations=int(metrics[:, 2:4].sum()),
                total_bp_ns=int(metrics[:, 0].sum()),
                osd_calls=int(metrics[:, 4].sum()) if stage == "osd" else 0,
                osd_candidates=int(metrics[:, 6].sum()) if stage == "osd" else 0,
                osd_group_scores=int(metrics[:, 7].sum()) if stage == "osd" else 0,
                total_osd_ns=int(metrics[:, 5].sum()) if stage == "osd" else 0,
            )
    return out


def interval(k, n, alpha=0.05):
    """Beta-binomial mixture confidence sequence at a data-dependent stop."""
    base = betaln(k + 0.5, n - k + 0.5) - betaln(0.5, 0.5) + np.log(alpha)
    f = lambda p: base - xlogy(k, p) - xlog1py(n - k, -p)
    delta = np.finfo(float).tiny
    lo = 0.0 if k == 0 else brentq(f, delta, k / n, xtol=1e-18)
    hi = 1.0 if k == n else brentq(f, k / n, np.nextafter(1.0, 0), xtol=1e-18)
    return [float(lo), float(hi)]


def run(args):
    code, noise = cases()[args.index]
    source = args.circuits / (NAME[code] + ".stim")
    c = with_rate(stim.Circuit.from_file(source), noise)
    dest = args.root / f"{code}-p{noise:.7f}-shard{args.shard:03d}"
    dest.mkdir(parents=True, exist_ok=True)
    circuit_file = dest / "circuit.stim"
    text = str(c) + "\n"
    if not circuit_file.exists():
        circuit_file.write_text(text)
    if circuit_file.read_text() != text:
        raise ValueError("frozen circuit content changed")
    init = time.perf_counter_ns()
    grouped = NonbinaryDem.from_circuit(circuit_file, producer=args.producer)
    group_producer_ns = time.perf_counter_ns() - init
    init = time.perf_counter_ns()
    binary = NonbinaryDem.from_binary_dem(c.detector_error_model())
    binary_producer_ns = time.perf_counter_ns() - init
    decoders = {"binary": Decoder(binary), "mixed": Decoder(grouped)}
    from bp_registry.canonical import nonbinary as kernel
    from bp_registry.circuit import nonbinary_dem as model_source
    from bp_registry.postprocessing import osd_v2 as osd_source
    from bp_registry import check_numerics
    implementation = {Path(p).name: digest(p) for p in
                      [__file__, kernel.__file__, model_source.__file__, osd_source.__file__, check_numerics.__file__]}
    identity = dict(code=code, p=noise, implementation=implementation, seed=block_seed(args.seed, args.index * 4096 + args.shard),
                    circuit_sha256=digest(circuit_file), original_sha256=digest(source),
                    producer_sha256=digest(args.producer), iterations=MAX_ITERATIONS,
                    osd_depth=OSD_DEPTH, stim_version=stim.__version__,
                    samples_per_block=BATCH, basis=BASIS, shard=args.shard)
    manifest = dest / "manifest.json"
    if manifest.exists() and json.loads(manifest.read_text()) != identity:
        raise ValueError("point differs from the frozen manifest")
    atomic(manifest, identity)
    init = time.perf_counter_ns()
    warm, _ = c.compile_detector_sampler(seed=block_seed(identity["seed"], -1)).sample(64, separate_observables=True)
    for decoder in decoders.values():
        decoder.warm(warm)
    warmup_ns = time.perf_counter_ns() - init
    results, receipts = {}, []
    for block in range(args.blocks):
        shots, truth = c.compile_detector_sampler(seed=block_seed(identity["seed"], block)).sample(BATCH, separate_observables=True)
        p = dest / f"block-{block:06d}.npz"
        receipt = p.with_suffix(".json")
        if receipt.exists():
            record = json.loads(receipt.read_text())
            if record["sha256"] != digest(p) or record["manifest_sha256"] != digest(manifest):
                raise ValueError("resumed chunk has invalid identity")
            with np.load(p, allow_pickle=False) as old:
                if not (np.array_equal(old["detectors"], shots) and np.array_equal(old["truth"], truth)):
                    raise ValueError("resumed chunk has different input shots")
                scored = score_block(decoders, old)
            if record["counts"] != scored:
                raise ValueError("resumed chunk has different counts")
        else:
            data = {"detectors": shots, "truth": truth}
            order = ("binary", "mixed") if block % 2 == 0 else ("mixed", "binary")
            for name in order:
                bp, final, work = decoders[name].decode(shots)
                data.update({name + "_bp": bp, name + "_osd": final, name + "_metrics": work})
            scored = score_block(decoders, data)
            temp = p.with_name(f".{p.name}.{os.getpid()}")
            with temp.open("wb") as stream:
                np.savez_compressed(stream, **data)
            temp.replace(p)
            atomic(receipt, {"sha256": digest(p), "manifest_sha256": digest(manifest), "counts": scored})
        for arm, counts in scored.items():
            totals = results.setdefault(arm, {})
            for field, amount in counts.items():
                totals[field] = totals.get(field, 0) + amount
        receipts.append(dict(path=receipt.name, sha256=digest(receipt)))
        if (block + 1) % 4 == 0 or block == 0:
            print(code, noise, args.shard, (block + 1) * BATCH, {k: v["failures"] for k, v in results.items()}, flush=True)
        if args.target and all(t["failures"] >= args.target for t in results.values()):
            break
    stop = "all_error_targets" if args.target and all(t["failures"] >= args.target for t in results.values()) else "block_cap"
    for v in results.values():
        v.update(ler=v["failures"] / v["shots"], ci95=interval(v["failures"], v["shots"]),
                 total_time_ns=v["total_bp_ns"] + v["total_osd_ns"])
    cpu = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name"))
    atomic(dest / "complete.json", {"identity": identity, "parameters": {"blocks": args.blocks, "target": args.target},
          "receipts": receipts, "backend": "cpu", "cpu": cpu, "job": os.getenv("SLURM_JOB_ID"),
          "warmup_ns": warmup_ns, "producer_ns": {"binary": binary_producer_ns, "mixed": group_producer_ns},
          "graphs": {"binary": binary.graph_statistics(), "mixed": grouped.graph_statistics()},
          "stop": stop, "metrics_fields": ["bp_ns", "iterations", "c2v", "v2c", "bp_failure",
                                          "osd_ns", "osd_candidates", "osd_group_scores"],
          "arms": results})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--circuits", type=Path, required=True)
    p.add_argument("--producer", type=Path, required=True)
    p.add_argument("--index", type=int, required=True)
    p.add_argument("--shard", type=int, default=0)
    p.add_argument("--blocks", type=int, default=16)
    p.add_argument("--target", type=int, default=0)
    p.add_argument("--seed", type=int, default=261126)
    a = p.parse_args()
    if a.blocks < 1 or a.target < 0 or not 0 <= a.shard < 4096:
        p.error("blocks, shard and target exceed their declared input domains")
    run(a)
