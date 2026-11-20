"""Check evolving CPU and CUDA BP messages on two affected GB126 paths."""

import importlib.util
import json
import math
from pathlib import Path
import sys

import numpy as np

from bp_registry.quaternary.compiled import _candidate_matches, _v2_sweep_into

from replay import BatchGpu, flooding


def load_runner(root):
    spec = importlib.util.spec_from_file_location('frozen_asced', root / 'frozen' / 'late' / 'run.py')
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    return runner


def diagnose(root):
    point = root / 'points' / '145'
    spec = json.loads((point / 'manifest.json').read_text())
    runner = load_runner(root)
    original, _, graphs, cap, hashes = runner.prepare(root / 'source', spec)
    assert spec['input_sha256'] == hashes and cap == 200
    output = []
    for shot, index in ((225, 244), (237, 220)):
        with np.load(point / '0000000.npz', allow_pickle=False) as archive:
            syndrome = archive['syndrome'][shot]
            assert np.array_equal(runner.parity(archive['truth'][shot:shot+1], original)[0], syndrome)
            stop = int(archive['path_iterations'][shot, index])
        graph_index, virtual = divmod(index, 1 << spec['delta'])
        graph, mapping = graphs[graph_index]
        bits = [(virtual >> bit) & 1 for bit in range(spec['delta'])]
        observed = ((np.concatenate((syndrome, np.array(bits, np.uint8))) @ mapping.T) & 1).astype(np.uint8)
        gpu = BatchGpu([graphs[graph_index]], cap=1, capacity=1, threads=64)
        device, _, params = gpu.graphs[0]
        prior = graph.prior_llrs
        old = prior[graph.variables].copy()
        new = np.empty_like(old)
        comm, c2v = np.empty(len(graph.labels)), np.empty(len(graph.labels))
        beliefs, candidate = np.empty_like(prior), np.zeros(len(prior), np.uint8)
        checks = {1, 2, 4, 8, 16, 32, 64, 96, 128, 160, 192, 196, 197, 198, 199, 200}
        rows = []
        for sweep in range(1, cap + 1):
            if sweep <= stop:
                _v2_sweep_into(graph.row_ptr, graph.variable_ptr, graph.variable_edges,
                               graph.variables, graph.labels, old, prior, observed, math.inf,
                               graph.profile.product_epsilon, graph.profile.v2c_damping,
                               comm, c2v, beliefs, new, candidate, True)
                old, new = new, old
            if sweep in checks:
                gpu.cap = sweep
                c, counts, valid = gpu.batch(device, params, observed[None, :])
                stored = [gpu.buffers[i][0].copy_to_host() for i in (0, 2, 3)]
                maxima = [float(np.max(np.abs(ref - actual))) for ref, actual in zip((old, c2v, beliefs), stored, strict=True)]
                rows.append(dict(sweep_cap=sweep, cpu_sweeps=min(sweep,stop), gpu_sweeps=int(counts[0]),
                                 cpu_valid=bool(_candidate_matches(graph.row_ptr, graph.variables, graph.labels, candidate, observed)),
                                 gpu_valid=bool(valid[0]), candidate_symbol_diffs=int(np.count_nonzero(c[0] != candidate)),
                                 max_abs_v2c_C2V_posterior_diff=maxima))
        output.append(dict(shot=shot, path=index, trajectories=rows))
    ptx = next(iter(flooding.inspect_asm().values()))
    return {'cases': output, 'ptx_fma_f64_count': ptx.count('fma.rn.f64')}


if __name__ == '__main__':
    print(json.dumps(diagnose(Path(sys.argv[1])), indent=2))
