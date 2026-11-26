"""Independent circuit fault groups with binary detector and observable maps."""

from dataclasses import dataclass
import json
from pathlib import Path
import subprocess

import numpy as np
from scipy.sparse import csr_matrix


@dataclass(frozen=True, slots=True)
class FaultGroup:
    """Bit i of a state selects basis signature i in the joint symptom space."""

    basis: tuple[tuple[int, ...], ...]
    probabilities: tuple[float, ...]

    def __post_init__(self):
        if not 1 <= self.rank <= 4 or len(self.probabilities) != 1 << self.rank:
            raise ValueError("fault groups must have one through four independent bits")
        if any(tuple(sorted(set(axis))) != axis for axis in self.basis):
            raise ValueError("basis supports must be sorted and unique")
        if len(self.state_signatures()) != len(self.probabilities):
            raise ValueError("dependent fault-group signatures")
        mass = np.asarray(self.probabilities)
        if np.any(mass < 0) or not np.isclose(mass.sum(), 1.0, rtol=0.0, atol=2e-12):
            raise ValueError("invalid categorical fault probabilities")

    @property
    def rank(self):
        return len(self.basis)

    def state_signatures(self):
        masks = [sum(1 << k for k in axis) for axis in self.basis]
        states = {0}
        for mask in masks:
            states |= {state ^ mask for state in states}
        return states


@dataclass(frozen=True, slots=True)
class NonbinaryDem:
    detector_count: int
    observable_count: int
    columns: tuple[FaultGroup, ...]

    def __post_init__(self):
        if self.detector_count < 1 or self.observable_count < 0:
            raise ValueError("invalid detector or observable dimensions")
        n = self.detector_count + self.observable_count
        if any(not 0 <= k < n for column in self.columns for axis in column.basis for k in axis):
            raise ValueError("fault signature exceeds the detector/observable space")

    @classmethod
    def from_dict(cls, value):
        return cls(
            value["detector_count"], value["observable_count"],
            tuple(FaultGroup(tuple(tuple(axis) for axis in c["basis"]), tuple(c["probabilities"]))
                  for c in value["columns"]),
        )

    @classmethod
    def from_file(cls, path):
        return cls.from_dict(json.loads(Path(path).read_text()))

    @classmethod
    def from_circuit(cls, circuit_path, *, producer):
        """Run the repository's compiled split-merge-regroup tool."""
        output = subprocess.check_output([str(Path(producer).resolve()), str(circuit_path)])
        return cls.from_dict(json.loads(output))

    @classmethod
    def from_binary_dem(cls, dem):
        from .dem import DemBinaryModel

        model = DemBinaryModel.from_dem(dem)
        if model.syndrome_bias.any() or model.observable_bias.any():
            raise ValueError("bias-free binary image is required")
        detectors = model.table.check_count
        variables = model.table.variable_count
        checks = csr_matrix((np.ones(len(model.variables), np.uint8), model.variables, model.row_ptr),
                            shape=(detectors, variables)).tocsc()
        obs = model.observable_matrix
        probabilities = np.exp(-np.logaddexp(0.0, model.prior_llrs))
        columns = []
        for j, p in enumerate(probabilities):
            a, b = checks.indptr[j:j + 2]
            support = tuple(map(int, checks.indices[a:b])) + tuple(detectors + int(k) for k in np.flatnonzero(obs[:, j]))
            if support:
                columns.append(FaultGroup((support,), (float(1 - p), float(p))))
        return cls(detectors, obs.shape[0], tuple(columns))

    def binary_image(self):
        """Return basis-bit checks and observations, with contiguous group bits."""
        rows, cols = [], []
        offset = 0
        for group in self.columns:
            for j, axis in enumerate(group.basis):
                rows.extend(axis)
                cols.extend([offset + j] * len(axis))
            offset += group.rank
        image = csr_matrix((np.ones(len(rows), np.uint8), (rows, cols)),
                           shape=(self.detector_count + self.observable_count, offset))
        return image[:self.detector_count], image[self.detector_count:]

    def graph_statistics(self):
        """Count edges and distinct Tanner graph 4-cycles."""
        neighborhoods = []
        for group in self.columns:
            neighborhoods.append(sorted({k for axis in group.basis for k in axis if k < self.detector_count}))
        from collections import Counter
        from itertools import combinations
        multiplicity = Counter(pair for neighbors in neighborhoods for pair in combinations(neighbors, 2))
        return {
            "variables": len(self.columns),
            "edges": sum(map(len, neighborhoods)),
            "four_cycles": sum(n * (n - 1) // 2 for n in multiplicity.values()),
            "ranks": [sum(c.rank == r for c in self.columns) for r in range(1, 5)],
        }
