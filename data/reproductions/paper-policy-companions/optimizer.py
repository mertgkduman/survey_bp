"""Noise-stratified, multi-fidelity selection by adaptive trust-region proposals."""
import math

import numpy as np
from scipy.stats import qmc

from design import SHARED, key


def space(method, ceiling):
    # All ceilings are hard admissions; smaller proposed caps are search coordinates.
    high = min(ceiling, 100_000)
    low = min(high, 32 if method == "restart" else 8)
    start = min(high, 96)
    if method == "restart":
        # Split CSS decoding must leave room for the root plus all residual runs.
        start = low
    elif method in SHARED or method == "bpsf" or method.endswith("serial"):
        start = min(high, 16)
    table = {"log_cap": (math.log(low), math.log(high), math.log(start))}
    if method not in {"spa", "min-sum", "bp4-spa", "bp4-min-sum", "unicycle"}:
        table["sweeps"] = (1, 64, 8)
    if method in {"damped", "joint-min-sum", "tuned-bpgd", "tuned-qbpgd",
                  "tuned-priortilt", "tuned-relay", "beam", "resolution", "bp4-resolution"}:
        table["damping"] = (0., .75, .15)
    if method in {"scaled", "joint-min-sum", "tuned-bpgd", "tuned-qbpgd",
                  "tuned-priortilt", "tuned-relay", "beam", "bp4-min-sum", "resolution", "bp4-resolution"}:
        table["alpha"] = (.4, 1., .9)
    if method in {"offset", "joint-min-sum", "tuned-bpgd", "tuned-qbpgd",
                  "tuned-priortilt", "tuned-relay", "beam", "bp4-min-sum", "resolution", "bp4-resolution"}:
        table["beta"] = (0., 2., .15)
    if method in {"priortilt", "tuned-priortilt", "relay", "tuned-relay", "beam"}:
        table["initial"] = (2, 100, 20)
    if "prior" in method:
        for i in range(3):
            table.update({f"pi{i}": (.02, .98, .5), f"c1{i}": (0., .6, .15),
                          f"c2{i}": (0., .6, .1), f"theta{i}": (.25, 2., 1.)})
    if "relay" in method:
        table.update(gamma=(-.65, .85, .125), center=(-.45, .70, .21), span=(.08, 1.45, .9))
    if method == "beam":
        table["width"] = (1, 16, 4)
    if "resolution" in method:
        table["format"] = (0., 5.99, 0.)
    if method in {"qbpgd", "tuned-qbpgd"}:
        table.update(log_epsilon=(-12., -4., -10.), prior_scale=(.6, 1.45, 1.))
    if method in {"mbp4", "mbp4-variable-serial"}:
        table["inhibit"] = (.45, 2.4, 1.5)
    if method == "bp4-variable-serial":
        table.update(damping=(0., .5, .1), alpha=(.5, 1., .9), beta=(0., .75, .1))
    if method in {"uniform-memory", "pdbp", "pdprime", "momentum", "sign-flip"}:
        table["mix"] = (.05, .85, .4)
    if method == "momentum":
        table["inhibit"] = (.02, .65, .2)
    return table


class Search:
    def __init__(self, method, ceiling, rng_seed):
        self.method, self.ceiling = method, ceiling
        self.axes = space(method, ceiling)
        self.lo, self.hi, standard = map(np.array, zip(*self.axes.values()))
        span = self.hi - self.lo
        self.origin = (standard - self.lo) / np.where(span > 0, span, 1.)
        self.rng = np.random.default_rng(rng_seed)
        self.sobol = qmc.Sobol(d=len(span), scramble=True, seed=self.rng)

    def resolve(self, u):
        controls = {"sweeps": 8.0}
        values = np.round(self.lo + np.clip(u, 0., 1.) * (self.hi - self.lo), decimals=8)
        controls.update((name, float(value)) for name, value in zip(self.axes, values, strict=True))
        controls["cap"] = max(1, min(self.ceiling, round(math.exp(controls.pop("log_cap")))))
        for name in ("sweeps", "width", "initial", "format"):
            if name in controls:
                controls[name] = float(int(controls[name]))
        return controls

    def propose(self, stage, results):
        if stage == 0:
            # Bound early search near the source/neutral center; points remain
            # multidimensional and never enumerate a Cartesian lattice.
            candidates = [self.origin, *(.6 * self.origin + .4 * self.sobol.random_base2(2))]
            if "format" in self.axes:
                d = list(self.axes).index("format")
                candidates = []
                for fmt in range(6):
                    trial = self.origin.copy()
                    trial[d] = fmt / 5.99
                    candidates.append(trial)
        else:
            ranked = sorted(results, key=score)
            a = np.array(ranked[0]["point"])
            b = np.array(ranked[min(1, len(ranked) - 1)]["point"])
            radius = (.17, .08)[stage - 1]
            # Move toward the leading settings and evaluate new simultaneous
            # perturbations. Keep the incumbent and the other leading basin.
            guide = a + .4 * (a - b)
            draws = self.rng.normal(0., radius, (3, len(a)))
            candidates = [a, b, guide, *(a + d for d in draws)]
        unique = {}
        for point in candidates:
            point = np.clip(point, 0., 1.)
            config = self.resolve(point)
            unique.setdefault(key(config), (point.tolist(), config))
        return list(unique.values())


def score(row):
    return (row["misses"], row["inconsistent"], row["operations"], key(row["controls"]))
