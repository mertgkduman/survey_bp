"""Evaluate fixed aSCED syndrome maps and path selection on the device."""

from collections import Counter
import time

import numpy as np
from numba import cuda


def _csr(bits):
    rows = np.zeros(len(bits) + 1, np.int32)
    np.cumsum(np.count_nonzero(bits, axis=1), out=rows[1:])
    columns = np.nonzero(bits)[1].astype(np.int32)
    return rows, columns


@cuda.jit
def _map_syndromes(syndrome, rows, cols, shifts, begin, count, target):
    item = cuda.grid(1)
    n, m = syndrome.shape[0], len(rows) - 1
    if item >= n * m * count:
        return
    block, check = item // m, item % m
    shot, virtual = block % n, begin + block // n
    sign = shifts[virtual, check]
    for i in range(rows[check], rows[check + 1]):
        sign ^= syndrome[shot, cols[i]]
    target[block, check] = sign


@cuda.jit
def _record_paths(results, counts, valid, bad, original, row_ptr, columns, labels,
                  begin, count, first_path, selected, best_weight, winner,
                  path_iters, path_weights, path_valid, status):
    shot = cuda.grid(1)
    if shot >= len(original):
        return
    for virtual in range(count):
        i = virtual * len(original) + shot
        path = first_path + begin + virtual
        if bad[i]:
            cuda.atomic.max(status, 0, 2)
        # The output width is the physical correction width, including when BP has virtual bits.
        weight = 0
        for v in range(selected.shape[1]):
            weight += int(results[i, v] != 0)
        path_iters[shot, path] = counts[i]
        path_weights[shot, path] = weight
        path_valid[shot, path] = valid[i]
        if not valid[i]:
            continue
        for check in range(len(row_ptr) - 1):
            parity = 0
            for e in range(row_ptr[check], row_ptr[check + 1]):
                symbol = results[i, columns[e]]
                parity ^= int(symbol != 0 and symbol != labels[e])
            if parity != original[shot, check]:
                cuda.atomic.max(status, 0, 1)
        if weight < best_weight[shot]:
            best_weight[shot], winner[shot] = weight, path
            for v in range(selected.shape[1]):
                selected[shot, v] = results[i, v]


class DeviceEnsemble:
    def __init__(self, base, prepared, point, runner, flooding):
        self.base, self.runner, self.flooding = base, runner, flooding
        self.original, self.logical, _, _, _ = prepared
        variables = self.original.shape[1] // 2
        x, z = np.split(self.original, 2, axis=1)
        labels = x + 3 * z - 2 * (x & z)
        rows, columns = _csr(labels)
        self.original_device = tuple(map(cuda.to_device, (rows, columns, labels[labels != 0])))
        self.count = 1 << point['delta']
        virtual = ((np.arange(self.count)[:, None] >> np.arange(point['delta'])) & 1).astype(np.uint8)
        self.mapping = []
        for _, mapping, _ in base.graphs:
            m = len(self.original)
            rows, columns = _csr(mapping[:, :m])
            shifts = (virtual @ mapping[:, m:].T) & 1
            self.mapping.append(tuple(map(cuda.to_device, (rows, columns, shifts))))
        self.variables = variables
        self.paths = point['paths']

    def decode(self, errors):
        times = Counter()
        start = time.perf_counter()
        syndrome = self.runner.parity(errors, self.original)
        times['host_setup'] += time.perf_counter() - start
        start = time.perf_counter()
        dsyndrome = cuda.to_device(syndrome)
        n = len(errors)
        outputs = (*tuple(cuda.to_device(array) for array in (
            np.zeros_like(errors), np.full(n, self.variables + 1, np.int16), np.full(n, -1, np.int16))),
            cuda.device_array((n, self.paths), dtype=np.uint16),
            cuda.device_array((n, self.paths), dtype=np.uint8),
            cuda.device_array((n, self.paths), dtype=np.bool_),
            cuda.to_device(np.zeros(1, np.int32)))
        per_call = self.base.capacity // n
        for index, ((graph, mapping, parameters), maps) in enumerate(zip(self.base.graphs, self.mapping, strict=True)):
            for begin in range(0, self.count, per_call):
                count = min(self.count - begin, per_call)
                slots = n * count
                size = slots * mapping.shape[0]
                _map_syndromes[(size + 127) // 128, 128](dsyndrome, *maps, begin, count, self.base.input)
                self.flooding[slots, self.base.threads](*graph, self.base.input, self.base.cap,
                                                       *parameters, *self.base.buffers)
                _record_paths[(n + 127) // 128, 128](*self.base.buffers[4:], dsyndrome, *self.original_device,
                                                      begin, count, index * self.count, *outputs)
        if outputs[-1].copy_to_host()[0]:
            raise FloatingPointError('CUDA ensemble has nonfinite messages or an invalid original syndrome')
        selected, winner, iters, weights, valid = (outputs[i].copy_to_host() for i in (0, 2, 3, 4, 5))
        times['cuda_decode_and_transfer'] += time.perf_counter() - start
        start = time.perf_counter()
        has_winner = winner >= 0
        if not np.array_equal(self.runner.parity(selected[has_winner], self.original), syndrome[has_winner]):
            raise ValueError('Selected CUDA recovery has an invalid original syndrome')
        logical = self.runner.parity(selected, self.logical) != self.runner.parity(errors, self.logical)
        outcome = np.where(has_winner, np.where(np.any(logical, axis=1), 2, 0), 1).astype(np.uint8)
        times['host_score'] += time.perf_counter() - start
        return dict(truth=errors, syndrome=syndrome, selected=selected, winner=winner, outcome=outcome,
                    path_iterations=iters, path_weight=weights, path_valid=valid, osd_calls=np.zeros(n, np.uint8)), times
