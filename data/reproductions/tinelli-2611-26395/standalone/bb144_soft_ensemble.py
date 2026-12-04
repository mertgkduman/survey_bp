"""Single-trajectory affine ensembles on the mixed detector model.

Each affine row has a binary auxiliary variable with prior log odds `bias`.
The auxiliary variables remain in BP throughout the trajectory. Candidate
validity and likelihood are evaluated on the original physical model.
"""

import math
from bisect import insort

import numpy as np

from bp_registry.canonical.nonbinary import CompiledNonbinaryBP
from bp_registry.circuit.nonbinary_dem import FaultGroup, NonbinaryDem
from bb144_mixed import TRACE, packed


class SoftEnsemble:
    """Decode one BP trajectory per affine graph with live auxiliary bits."""

    def __init__(self, ref, forms, controls, bias):
        if not np.isfinite(bias) or bias < 0:
            raise ValueError("auxiliary log odds must be finite and nonnegative")
        self.bias = float(bias)
        self._initialize(ref, forms, controls)

    def _initialize(self, ref, forms, controls):
        self.ref = ref
        self.forms = tuple(tuple(tuple(map(int, row)) for row in graph) for graph in forms)
        if not self.forms or any(not graph or any(not row for row in graph) for graph in self.forms):
            raise ValueError("each affine graph must have nonempty rows")
        self.controls = controls
        self.graphs = {}
        self._shifted_columns = {}
        self._coordinate_owners = tuple(
            (owner, bit) for owner, group in enumerate(ref.model.columns)
            for bit in range(group.rank)
        )

    def _physical_columns(self, depth):
        if depth not in self._shifted_columns:
            detector_count = self.ref.model.detector_count
            shifted = []
            for group in self.ref.model.columns:
                if not any(index >= detector_count for axis in group.basis for index in axis):
                    shifted.append(group)
                    continue
                axes = tuple(tuple(index if index < detector_count else index + depth
                                   for index in axis) for axis in group.basis)
                shifted.append(FaultGroup(axes, group.probabilities))
            self._shifted_columns[depth] = tuple(shifted)
        return self._shifted_columns[depth]

    def graph(self, index):
        if index not in self.graphs:
            forms = self.forms[index]
            depth = len(forms)
            detector_count = self.ref.model.detector_count
            columns = list(self._physical_columns(depth))
            changed = {}
            for row, form in enumerate(forms):
                for coordinate in form:
                    if not 0 <= coordinate < len(self._coordinate_owners):
                        raise ValueError("affine coordinate outside the original model")
                    owner, bit = self._coordinate_owners[coordinate]
                    if owner not in changed:
                        changed[owner] = [list(axis) for axis in columns[owner].basis]
                    axis = changed[owner][bit]
                    detector = detector_count + row
                    if detector in axis:
                        raise ValueError("duplicate coordinate in an affine row")
                    insort(axis, detector)
            for owner, axes in changed.items():
                columns[owner] = FaultGroup(tuple(tuple(axis) for axis in axes),
                                            columns[owner].probabilities)
            if self.bias is not None:
                exp_bias = math.exp(-self.bias)
                p_one = exp_bias / (1.0 + exp_bias)
                probabilities = (1.0 - p_one, p_one)
                columns.extend(FaultGroup(((detector_count + row,),), probabilities)
                               for row in range(depth))
            model = NonbinaryDem(detector_count + depth, self.ref.model.observable_count,
                                 tuple(columns))
            self.graphs[index] = depth, CompiledNonbinaryBP(model, controls=self.controls)
        return self.graphs[index]

    def decode(self, detectors, widths, cap):
        detectors = np.asarray(detectors)
        if (detectors.shape != (self.ref.model.detector_count,)
                or detectors.dtype.kind not in "bui"
                or np.any((detectors != 0) & (detectors != 1))):
            raise ValueError("binary original detector syndrome required")
        detectors = detectors.astype(np.uint8, copy=False)
        widths = tuple(widths)
        if not widths or any(type(width) is not int or width < 1 for width in widths):
            raise ValueError("positive integer graph widths are required")
        if tuple(sorted(set(widths))) != widths or widths[-1] > len(self.forms):
            raise ValueError("widths must be distinct increasing graph prefixes")
        if type(cap) is not int or not 1 <= cap <= np.iinfo(TRACE["sweeps"]).max:
            raise ValueError("sweep cap must fit the path trace")

        syndrome = packed(detectors)
        trace = np.zeros(widths[-1], dtype=TRACE)
        states = np.empty((len(widths), len(self.ref.model.columns)), dtype=np.uint8)
        winners = np.empty(len(widths), dtype=np.int32)
        work = np.zeros((len(widths), 3), dtype=np.int64)
        total = np.zeros(3, dtype=np.int64)
        best = None
        candidate = None
        width_index = 0
        for path in range(widths[-1]):
            depth, kernel = self.graph(path)
            target = np.concatenate((detectors, np.zeros(depth, dtype=np.uint8)))
            result = kernel.decode(target, max_iterations=cap)
            physical = result.candidate[:len(self.ref.model.columns)]
            valid, logical, cost = self.ref.choice(physical, syndrome)
            trace[path] = (result.iterations, result.check_messages, result.variable_messages,
                           valid, logical, cost)
            total += (result.iterations, result.check_messages, result.variable_messages)
            if best is None or (valid and (not trace[best]["valid"] or cost < trace[best]["cost"])):
                best = path
                candidate = physical.copy()
            if path + 1 == widths[width_index]:
                states[width_index] = candidate
                winners[width_index] = best
                work[width_index] = total
                width_index += 1
                if width_index == len(widths):
                    return states, winners, trace, work
        raise RuntimeError("affine bank ended before its validated graph width")


class ZeroEnsemble(SoftEnsemble):
    """Use the all-zero affine assignment on each of the same graph supports."""

    def __init__(self, ref, forms, controls):
        self.bias = None
        self._initialize(ref, forms, controls)
