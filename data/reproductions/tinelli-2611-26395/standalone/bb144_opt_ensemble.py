"""Full-path affine ensembles over the BB144 mixed detector model."""

import numpy as np

from bp_registry.canonical.nonbinary import CompiledNonbinaryBP
from bp_registry.circuit.asced_nonbinary import _lift_rows
from bb144_mixed import TRACE, packed


class Ensemble:
    """Decode nested complete-graph prefixes with original-problem scoring."""

    def __init__(self, ref, forms, controls):
        self.ref = ref
        self.forms = tuple(tuple(tuple(map(int, row)) for row in graph) for graph in forms)
        self.controls = controls
        if not self.forms or any(not graph for graph in self.forms):
            raise ValueError("each affine graph must have at least one row")
        self.graphs = {}

    def graph(self, index):
        if index not in self.graphs:
            graph = _lift_rows(self.ref.model, self.ref.base.h, self.ref.base.observables,
                               (), self.forms[index])
            self.graphs[index] = graph, CompiledNonbinaryBP(graph.model, controls=self.controls)
        return self.graphs[index]

    def decode(self, detectors, widths, cap):
        widths = tuple(widths)
        if not widths or any(type(width) is not int or width < 1 for width in widths):
            raise ValueError("positive integer path widths are required")
        if tuple(sorted(set(widths))) != widths:
            raise ValueError("path widths must be distinct and increasing")
        if type(cap) is not int or not 1 <= cap <= np.iinfo(TRACE["sweeps"]).max:
            raise ValueError("sweep cap must fit the path trace")

        max_paths = widths[-1]
        boundaries = []
        count = 0
        for graph in self.forms:
            count += 1 << len(graph)
            boundaries.append(count)
            if count >= max_paths:
                break
        if count < max_paths or not set(widths).issubset(boundaries):
            raise ValueError("each path width must end at a complete affine graph")

        syndrome = packed(detectors)
        trace = np.zeros(max_paths, dtype=TRACE)
        states = np.empty((len(widths), len(self.ref.model.columns)), dtype=np.uint8)
        winners = np.empty(len(widths), dtype=np.int32)
        work = np.zeros((len(widths), 3), dtype=np.int64)
        total = np.zeros(3, dtype=np.int64)
        best = None
        candidate = None
        path = 0
        width_index = 0
        for graph_index, rows in enumerate(self.forms):
            graph, kernel = self.graph(graph_index)
            for assignment in range(1 << len(rows)):
                result = kernel.decode(graph.target(detectors, assignment), max_iterations=cap)
                valid, logical, cost = self.ref.choice(result.candidate, syndrome)
                trace[path] = (result.iterations, result.check_messages, result.variable_messages,
                               valid, logical, cost)
                total += (result.iterations, result.check_messages, result.variable_messages)
                if best is None or (valid and (not trace[best]["valid"] or cost < trace[best]["cost"])):
                    best = path
                    candidate = result.candidate.copy()
                path += 1
                if path == widths[width_index]:
                    states[width_index] = candidate
                    winners[width_index] = best
                    work[width_index] = total
                    width_index += 1
                    if width_index == len(widths):
                        return states, winners, trace, work
        raise RuntimeError("affine graph bank ended before its validated path width")
