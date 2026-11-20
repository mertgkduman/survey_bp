"""Replay aSCED's frozen CPU samples with ordered float64 BP4 on CUDA."""

import argparse
from collections import Counter
from hashlib import sha256
import importlib.util
import json
import math
from pathlib import Path
import time

import numpy as np
from numba import cuda, int32

from bp_registry.cuda_kernels import _decision, _finite


@cuda.jit(device=True)
def _logaddexp(left, right):
    # The existing CUDA stable SPA path uses log(exp(a) + exp(b)) after shifting.
    return max(left, right) + math.log1p(math.exp(-abs(left - right)))


@cuda.jit(fastmath=False)
def flooding(rows, var_ptr, var_edges, columns, labels, prior, syndromes,
             cap, damping, epsilon, check_cap, decision, old, factors,
             c2v, posterior, candidate, counts, valid, nonfinite):
    path, thread, stride = cuda.blockIdx.x, cuda.threadIdx.x, cuda.blockDim.x
    n, edges = len(prior), len(columns)
    status = cuda.shared.array(2, int32)
    if thread == 0:
        status[0], status[1] = 0, 0
    for e in range(thread, edges, stride):
        for state in range(3):
            old[path, e, state] = prior[columns[e], state]
    cuda.syncthreads()
    for iteration in range(1, cap + 1):
        if thread == 0:
            status[0] = 0
        for e in range(thread, edges, stride):
            x, y, z = old[path, e, 0], old[path, e, 1], old[path, e, 2]
            label = labels[e]
            if label == 1:
                llr = _logaddexp(0., -x) - _logaddexp(-y, -z)
            elif label == 2:
                llr = _logaddexp(0., -y) - _logaddexp(-x, -z)
            else:
                llr = _logaddexp(0., -z) - _logaddexp(-x, -y)
            llr = _finite(llr, status)
            factors[path, e] = 1. if llr > 40. else -1. if llr < -40. else math.tanh(llr / 2.)
        cuda.syncthreads()
        for check in range(thread, len(rows) - 1, stride):
            start, stop = rows[check], rows[check + 1]
            sign = -1. if syndromes[path, check] else 1.
            for edge in range(start, stop):
                product = sign
                for other in range(start, stop):
                    if other != edge:
                        product *= factors[path, other]
                if product >= 1.:
                    product = 1. - epsilon
                elif product <= -1.:
                    product = -1. + epsilon
                value = math.log1p(product) - math.log1p(-product)
                c2v[path, edge] = min(check_cap, max(-check_cap, _finite(value, status)))
        cuda.syncthreads()
        for v in range(thread, n, stride):
            for state in range(3):
                value = prior[v, state]
                for position in range(var_ptr[v], var_ptr[v + 1]):
                    e = var_edges[position]
                    if labels[e] != state + 1:
                        value += c2v[path, e]
                posterior[path, v, state] = _finite(value, status)
            candidate[path, v] = _decision(posterior[path, v, 0], posterior[path, v, 1],
                                           posterior[path, v, 2], decision)
        cuda.syncthreads()
        for e in range(thread, edges, stride):
            for state in range(3):
                proposal = posterior[path, columns[e], state]
                if labels[e] != state + 1:
                    proposal -= c2v[path, e]
                value = damping * old[path, e, state] + (1. - damping) * proposal
                old[path, e, state] = _finite(value, status)
        for check in range(thread, len(rows) - 1, stride):
            parity = 0
            for e in range(rows[check], rows[check + 1]):
                symbol = candidate[path, columns[e]]
                parity ^= int(symbol != 0 and symbol != labels[e])
            if parity != syndromes[path, check]:
                cuda.atomic.max(status, 0, 1)
        cuda.syncthreads()
        # Read the shared status before any thread resets it for the next sweep.
        ok = status[0] == 0
        bad = status[1] != 0
        cuda.syncthreads()
        if ok or bad or iteration == cap:
            if thread == 0:
                counts[path], valid[path], nonfinite[path] = iteration, ok, bad
            return


class BatchGpu:
    def __init__(self, graphs, cap, capacity, threads):
        self.cap, self.capacity, self.threads = cap, capacity, threads
        self.graphs = []
        for graph, mapping in graphs:
            spec = graph.profile
            if graph.policy is None:
                assert spec.profile_id == 'quaternary-bp4-f64-v3' and spec.check_rule == 'tanh_product'
                damping, epsilon, bound, decision = spec.v2c_damping, spec.product_epsilon, spec.check_cap, 2
            else:
                p = graph.policy
                assert (p.hard_decision, p.check_stabilization, p.zero_syndrome_shortcut, p.resolution.format) == (
                    'strict_pauli', 'exact_unity', False, 'float64')
                damping, epsilon, bound, decision = p.damping, p.product_epsilon, None, 1
            data = tuple(cuda.to_device(getattr(graph, field)) for field in (
                'row_ptr', 'variable_ptr', 'variable_edges', 'variables', 'labels', 'prior_llrs'))
            self.graphs.append((data, mapping, (damping, epsilon, math.inf if bound is None else bound, decision)))
        e = max(len(graph.labels) for graph, _ in graphs)
        m = max(len(graph.row_ptr) - 1 for graph, _ in graphs)
        n = len(graphs[0][0].prior_llrs)
        self.input = cuda.device_array((self.capacity, m), np.uint8)
        self.buffers = tuple(cuda.device_array(shape, dtype) for shape, dtype in (
            ((capacity, e, 3), np.float64), ((capacity, e), np.float64),
            ((capacity, e), np.float64), ((capacity, n, 3), np.float64),
            ((capacity, n), np.uint8), (capacity, np.uint16),
            (capacity, np.uint8), (capacity, np.uint8)))

    def batch(self, device, parameters, working):
        candidate, counts, valid, bad = self.buffers[4:]
        size = len(working)
        assert 0 < size <= self.capacity
        # Slot rows are strided when graph sizes differ, so transfer a contiguous staging array.
        target = self.input[:size]
        if target.shape[1] == working.shape[1]:
            target.copy_to_device(working)
        else:
            target = cuda.to_device(working)
        flooding[size, self.threads](*device, target, self.cap, *parameters, *self.buffers)
        if np.any(bad[:size].copy_to_host()):
            raise FloatingPointError('nonfinite state in CUDA BP4')
        return candidate[:size].copy_to_host(), counts[:size].copy_to_host(), valid[:size].copy_to_host().astype(bool)


def gpu_decode(runner, errors, prepared, point, gpu):
    original, logical, _, _, _ = prepared
    timings = Counter()
    start = time.perf_counter()
    syndrome = runner.parity(errors, original)
    shots, n = errors.shape
    best = np.zeros_like(errors)
    weights = np.full(shots, n + 1, np.int16)
    winner = np.full(shots, -1, np.int16)
    path_iters = np.empty((shots, point['paths']), np.uint16)
    path_weight = np.empty_like(path_iters, np.uint8)
    path_valid = np.empty_like(path_iters, bool)
    virtual = ((np.arange(1 << point['delta'])[:, None] >> np.arange(point['delta'])) & 1).astype(np.uint8)
    timings['host_setup'] += time.perf_counter() - start
    for graph_index, (device, mapping, parameters) in enumerate(gpu.graphs):
        per_call = max(1, gpu.capacity // shots)
        for begin in range(0, len(virtual), per_call):
            start = time.perf_counter()
            # M(z, g) = M_z z XOR M_g g, preserving the recorded GF(2) map.
            base = (syndrome @ mapping[:, :syndrome.shape[1]].T) & 1
            shift = (virtual[begin:begin+per_call] @ mapping[:, syndrome.shape[1]:].T) & 1
            working = np.ascontiguousarray((base[None, :, :] ^ shift[:, None, :]).reshape(-1, mapping.shape[0]))
            timings['host_map'] += time.perf_counter() - start
            start = time.perf_counter()
            candidates, iterations, flags = gpu.batch(device, parameters, working)
            timings['cuda_decode_and_transfer'] += time.perf_counter() - start
            start = time.perf_counter()
            for offset in range(len(shift)):
                idx = graph_index * len(virtual) + begin + offset
                segment = slice(offset * shots, (offset + 1) * shots)
                v, c = flags[segment], candidates[segment]
                if np.any(v) and not np.array_equal(runner.parity(c[v], original), syndrome[v]):
                    raise ValueError('Converged CUDA path violated the original syndrome')
                w = np.count_nonzero(c, axis=1)
                better = v & (w < weights)
                best[better], weights[better], winner[better] = c[better], w[better], idx
                path_iters[:, idx], path_weight[:, idx], path_valid[:, idx] = iterations[segment], w, v
            timings['host_select_and_validate'] += time.perf_counter() - start
    start = time.perf_counter()
    fail = np.any(runner.parity(best, logical) != runner.parity(errors, logical), axis=1)
    outcomes = np.where(winner < 0, 1, np.where(fail, 2, 0)).astype(np.uint8)
    timings['host_score'] += time.perf_counter() - start
    return dict(truth=errors, syndrome=syndrome, selected=best, winner=winner, outcome=outcomes,
                path_iterations=path_iters, path_weight=path_weight, path_valid=path_valid,
                osd_calls=np.zeros(shots, np.uint8)), timings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--point', type=int, required=True)
    parser.add_argument('--capacity', type=int, default=4096)
    parser.add_argument('--threads', type=int, default=64)
    parser.add_argument('--workers', type=int, default=0, help='Matched CPU timing workers. Zero skips fresh CPU timing.')
    parser.add_argument('--chunks', type=int, default=0, help='Use the entire retained point by default.')
    parser.add_argument('--device-ensemble', action='store_true', help='Map and select paths on the device.')
    options = parser.parse_args()
    root = options.baseline
    folder = root / 'points' / f'{options.point:03d}'
    manifest = json.loads((folder / 'manifest.json').read_text())
    summary = json.loads((folder / 'summary.json').read_text())
    assert summary['status'] == 'complete'
    frozen = root / 'frozen'
    drivers = [frozen / 'run.py', frozen / 'late' / 'run.py', frozen / 'ties' / 'run.py']
    driver, = [path for path in drivers if sha256(path.read_bytes()).hexdigest() == manifest['driver_sha256']]
    fields = ('code', 'figure', 'arm', 'p', 'paths', 'delta', 'overcomplete', 'construction', 'hard_decision', 'comparator')
    point = {field: manifest[field] for field in fields if field in manifest}
    assert not point.get('comparator') and options.capacity >= 256
    spec = importlib.util.spec_from_file_location('frozen_asced', driver)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    start = time.perf_counter()
    prepared = runner.prepare(root / 'source', point)
    prepare_seconds = time.perf_counter() - start
    assert prepared[-1] == manifest['input_sha256'] and prepared[3] == manifest['iterations']
    assert prepared[2][0][0].effective_numerics == manifest['kernel']
    assert cuda.is_available() and not cuda.config.ENABLE_CUDASIM
    start = time.perf_counter()
    gpu = BatchGpu(prepared[2], prepared[3], options.capacity, options.threads)
    if options.device_ensemble:
        from device_ensemble import DeviceEnsemble
        decoder = DeviceEnsemble(gpu, prepared, point, runner, flooding).decode
    else:
        def decoder(errors):
            return gpu_decode(runner, errors, prepared, point, gpu)
    device_upload_seconds = time.perf_counter() - start
    timings = Counter()
    differences = Counter()
    counts = np.zeros(3, np.int64)
    cpu_counts = np.zeros(3, np.int64)
    gpu_work = cpu_work = 0
    options.output.mkdir(parents=True, exist_ok=True)
    output = options.output / f'{options.point:03d}.json'
    delta_root = options.output / f'{options.point:03d}'
    delta_root.mkdir(exist_ok=True)
    chunks = summary['ledger_chunks'][:options.chunks or None]
    with np.load(folder / chunks[0]['file'], allow_pickle=False) as archive:
        tiny = archive['truth'][:8]
        timing_sample = archive['truth']
    cold = time.perf_counter()
    decoder(tiny)
    warmup_seconds = time.perf_counter() - cold
    cpu_repeats, gpu_repeats = [], []
    if options.workers:
        runner.decode(tiny, prepared, point, options.workers)
        for _ in range(3):
            start = time.perf_counter()
            reference = runner.decode(timing_sample, prepared, point, options.workers)
            cpu_repeats.append(time.perf_counter() - start)
            start = time.perf_counter()
            gpu_result, _ = decoder(timing_sample)
            gpu_repeats.append(time.perf_counter() - start)
        matched = {key: bool(np.array_equal(value, gpu_result[key])) for key, value in reference.items()}
        print('timing sample', options.point, matched, 'CPU', cpu_repeats, 'GPU', gpu_repeats, flush=True)
    else:
        matched = None
    fingerprints = []
    total = 0
    first_differences = []
    for chunk in chunks:
        start = time.perf_counter()
        path = folder / chunk['file']
        assert sha256(path.read_bytes()).hexdigest() == chunk['sha256']
        kept = chunk['retained']
        with np.load(path, allow_pickle=False) as archive:
            reference = {key: archive[key][:kept] for key in archive}
        timings['read_hash_load_cpu_ledger'] += time.perf_counter() - start
        result, elapsed = decoder(reference['truth'])
        timings.update(elapsed)
        start = time.perf_counter()
        digest = sha256()
        delta = {}
        for name, reference_values in reference.items():
            values = result[name]
            flags = values != reference_values
            differences[name] += int(np.count_nonzero(flags))
            if np.any(flags):
                indices = np.flatnonzero(flags)
                if indices.nbytes + indices.size * values.itemsize < values.nbytes:
                    delta[name + '_indices'] = indices
                    delta[name + '_values'] = values.ravel()[indices]
                else:
                    delta[name] = values
            if name in ('outcome', 'winner', 'selected') and np.any(flags) and len(first_differences) < 16:
                for row in np.flatnonzero(flags.reshape(kept, -1).any(axis=1))[:16-len(first_differences)]:
                    first_differences.append({'field': name, 'shot': int(total + row),
                                              'cpu': reference[name][row].tolist(), 'gpu': values[row].tolist()})
            digest.update(name.encode())
            digest.update(values.tobytes())
        event = {'file': chunk['file'], 'cpu_sha256': chunk['sha256'], 'gpu_fields_sha256': digest.hexdigest(), 'retained': kept}
        timings['compare_and_hash_gpu'] += time.perf_counter() - start
        start = time.perf_counter()
        if delta:
            destination = delta_root / chunk['file']
            temporary = destination.with_suffix('.tmp')
            with temporary.open('wb') as handle:
                np.savez_compressed(handle, **delta)
            temporary.replace(destination)
            event['delta_sha256'] = sha256(destination.read_bytes()).hexdigest()
        fingerprints.append(event)
        timings['write_delta_ledger'] += time.perf_counter() - start
        counts += np.bincount(result['outcome'], minlength=3)
        cpu_counts += np.bincount(reference['outcome'], minlength=3)
        gpu_work += int(result['path_iterations'].sum())
        cpu_work += int(reference['path_iterations'].sum())
        total += kept
        if len(fingerprints) in (1, len(chunks)) or len(fingerprints) % 64 == 0:
            print(options.point, len(fingerprints), '/', len(chunks), 'shots', total, 'counts', counts.tolist(),
                  'gpu_seconds', timings['cuda_decode_and_transfer'], 'outcome_diffs', differences['outcome'], flush=True)
    if not options.chunks:
        assert total == summary['shots'] and cpu_counts[1:].tolist() == [summary['type_i'], summary['type_ii']]
        assert cpu_work == summary['iterations']
    receipt = dict(point_id=options.point, point=point, shots=total, full_point=not options.chunks,
                   ensemble_executor='cuda' if options.device_ensemble else 'host',
                   ensemble_executor_sha256=sha256(Path(__file__).with_name('device_ensemble.py').read_bytes()).hexdigest() if options.device_ensemble else None,
                   counts_gpu=counts.tolist(), counts_cpu=cpu_counts.tolist(), work_gpu=gpu_work, work_cpu=cpu_work,
                   differences=dict(differences), first_differences=first_differences, fingerprint= fingerprints,
                   device=cuda.get_current_device().name.decode(), threads=options.threads, capacity=options.capacity,
                   prepare_seconds=prepare_seconds, upload_graph_seconds=device_upload_seconds,
                   warmup_seconds=warmup_seconds, stage_seconds=dict(timings),
                   timing_sample_shots=len(timing_sample), cpu_workers=options.workers, cpu_seconds=cpu_repeats,
                   gpu_seconds=gpu_repeats, timing_sample_field_agreement=matched,
                   cpu_manifest_sha256=sha256((folder / 'manifest.json').read_bytes()).hexdigest(),
                   kernel_sha256=sha256(Path(__file__).read_bytes()).hexdigest())
    runner.atomic_json(output, receipt)


if __name__ == '__main__':
    main()
