"""Independently evaluate the paper's equations on audited color disagreements."""

import csv
from pathlib import Path
import sys

import numpy as np

from bp_registry.circuit.nonbinary_dem import NonbinaryDem
from run import Decoder

root, output = map(Path, sys.argv[1:])
replay = root / "osd-source-check.mQlwbY" / "osd-replay.csv"
parity = np.asarray([i.bit_count() & 1 for i in range(16)], dtype=bool)


class EquationOracle:
    def __init__(self, model):
        self.model = model
        self.sizes = [1 << group.rank for group in model.columns]
        self.bits = np.arange(16)
        self.log_prior = np.full((len(self.sizes), 16), -np.inf, dtype=np.longdouble)
        edges = []
        for i, group in enumerate(model.columns):
            self.log_prior[i, :self.sizes[i]] = np.log(np.asarray(group.probabilities, dtype=np.longdouble))
            labels = {}
            for bit, support in enumerate(group.basis):
                for row in support:
                    if row < model.detector_count:
                        labels[row] = labels.get(row, 0) | (1 << bit)
            edges.extend((row, i, label) for row, label in labels.items())
        self.rows, self.groups, self.labels = np.asarray(sorted(edges)).T
        self.contributions = parity[self.labels[:, None] & self.bits]
        self.counts = np.bincount(self.rows, minlength=model.detector_count)
        self.check_ends = np.cumsum(self.counts)
        self.check_starts = self.check_ends - self.counts
        self.indices = np.full((model.detector_count, int(max(self.counts))), len(edges), dtype=int)
        for row, (left, right) in enumerate(zip(self.check_starts, self.check_ends, strict=True)):
            self.indices[row, :right-left] = np.arange(left, right)
        self.first = np.ones((model.detector_count, 1), dtype=np.longdouble)
        self.positions = self.indices != len(edges)
        self.h, self.l = model.binary_image()

    def expand(self, states):
        return np.asarray([(int(v) >> i) & 1 for v, g in zip(states, self.model.columns, strict=True)
                           for i in range(g.rank)], dtype=np.uint8)

    @staticmethod
    def parity_projection(values, bits):
        return np.logaddexp.reduce(np.where(bits, -np.inf, values), axis=-1) - np.logaddexp.reduce(
            np.where(bits, values, -np.inf), axis=-1)

    def run(self, syndrome):
        m = np.zeros(len(self.rows), dtype=np.longdouble)
        saturated = 0
        for it in range(1, 101):
            t = self.log_prior.copy()
            np.add.at(t, self.groups, -m[:, None] * self.contributions)
            incoming = t[self.groups].copy()
            incoming += m[:, None] * self.contributions
            lam = self.parity_projection(incoming, self.contributions)
            factors = np.r_[np.tanh(lam / 2), np.longdouble(1)][self.indices]
            pre = np.concatenate((self.first, np.cumprod(factors[:, :-1], axis=1)), axis=1)
            post = np.concatenate((np.cumprod(factors[:, :0:-1], axis=1)[:, ::-1], self.first), axis=1)
            product = (pre * post)[self.positions]
            hard = np.abs(product) == 1
            saturated += int(hard.sum())
            # Use the documented canonical unary guard only at exact floating-point saturation.
            product[hard] = np.sign(product[hard]) * (1 - np.longdouble(1e-12))
            m = (1 - 2*syndrome[self.rows].astype(np.longdouble)) * 2 * np.arctanh(product)
            t = self.log_prior.copy()
            np.add.at(t, self.groups, -m[:, None] * self.contributions)
            states = np.argmax(t, axis=1)
            candidate = self.expand(states)
            if np.array_equal((self.h @ candidate) & 1, syndrome):
                return candidate, it, None, saturated
        post = np.asarray([self.parity_projection(t[i], (self.bits & (1 << bit)) != 0)
                           for i, group in enumerate(self.model.columns) for bit in range(group.rank)], dtype=float)
        return candidate, it, post, saturated


with replay.open(newline="") as stream:
    selected = [row for row in csv.DictReader(stream) if row["arm"] == "mixed"]
stats = []
models = {}
for row in selected:
    rate = float(row["p"])
    lane = root / "grid" / row["lane"]
    if rate not in models:
        dem = NonbinaryDem.from_circuit(lane / "circuit.stim", producer=root / "bin/nonbinary-dem")
        models[rate] = Decoder(dem), EquationOracle(dem)
    decoder, oracle = models[rate]
    index = int(row["index"])
    with np.load(lane / (row["chunk"] + ".npz"), allow_pickle=False) as block:
        s = block["detectors"][index].astype(np.uint8)
        l = block["truth"][index]
        canonical = np.unpackbits(block["mixed_osd"][index], count=oracle.h.shape[1], bitorder="little")
    x, it, post, saturations = oracle.run(s)
    decoded = x if post is None else decoder.osd.decode(s, post).candidate
    assert np.array_equal((oracle.h @ decoded) & 1, s)
    bp = decoder.bp.decode(s, max_iterations=100, posterior_on_failure=True)
    gap = float(np.max(np.abs(bp.posterior_bit_llr - post))) if post is not None and not bp.converged else None
    stats.append(dict(p=rate, lane=lane.name, chunk=row["chunk"], index=index,
                      canonical_iterations=bp.iterations, oracle_iterations=it,
                      same_convergence=bp.converged == (post is None),
                      same_bp_candidate=np.array_equal(decoder.bp.expand(bp.candidate), x),
                      max_posterior_delta=gap, same_osd_candidate=np.array_equal(canonical, decoded),
                      canonical_failure=np.any(((oracle.l @ canonical) & 1) != l),
                      oracle_failure=np.any(((oracle.l @ decoded) & 1) != l),
                      saturated_checks=saturations))
    if len(stats) % 16 == 0:
        print(f"{len(stats)} of {len(selected)} checked", flush=True)
with (output / "equation-oracle.csv").open("w", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=list(stats[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(stats)
for rate in sorted(models):
    sub = [r for r in stats if r["p"] == rate]
    print(rate, len(sub), "convergence matches", sum(r["same_convergence"] for r in sub),
          "BP matches", sum(r["same_bp_candidate"] for r in sub),
          "OSD matches", sum(r["same_osd_candidate"] for r in sub),
          "failure matches", sum(r["canonical_failure"] == r["oracle_failure"] for r in sub),
          "saturations", sum(r["saturated_checks"] for r in sub), flush=True)
