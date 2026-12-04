"""Run one paired mixed-DEM BP or affine-ensemble block, without fallback."""

import argparse
import csv
import fcntl
from dataclasses import asdict
import itertools
import json
import os
from pathlib import Path
import re
import sys
import time

import numpy as np
from scipy.sparse import vstack

STUDY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDY / 'followup'))
sys.path.insert(0, str(STUDY))
from campaign import setup, seal
from run import atomic, block_seed, digest
from bp_registry.canonical.nonbinary import CompiledNonbinaryBP, NonbinaryBpControls
from bp_registry.circuit.asced_nonbinary import _lift_rows
from bp_registry.circuit.asced_quaternary import CircuitBp4Spec, _free_coordinates, _redundant_rows

SEEDS = {'screen': 26120171, 'confirm': 26120172}
ARM = re.compile(r'^(bp|obp)-k(1|4|16)-w(0|2|4|6)-t(8|32|128)$')


def sample(circuit, phase, case, block, shots):
    seed = block_seed(block_seed(SEEDS[phase], case), block)
    return circuit.compile_detector_sampler(seed=seed).sample(shots, separate_observables=True)


def parse_arm(arm):
    match = ARM.fullmatch(arm)
    if not match:
        raise ValueError('invalid arm')
    family, k, weight, cap = match.groups()
    k, weight, cap = int(k), int(weight), int(cap)
    if (k == 1) != (weight == 0):
        raise ValueError('weight zero is reserved for single-path controls')
    if (k, cap) not in {(1,128), (1,32), (4,32), (16,8), (16,32)}:
        raise ValueError('arm outside the registered budgets')
    return family, k, weight, cap


def make_graphs(model, family, k, weight):
    h, obs = model.binary_image()
    redundant = (_redundant_rows(h, CircuitBp4Spec(extra_checks=min(24, max(1, h.shape[0] // 8))))
                 if family == 'obp' else ())
    if k == 1:
        return [_lift_rows(model, h, obs, redundant, ())]
    # Free coordinates modulo the original joint rowspace are linearly independent
    # modulo that rowspace. Disjoint supports therefore give independent forms.
    free = list(map(int, _free_coordinates(vstack((h, obs), format='csr'))))
    owners = [owner for owner, group in enumerate(model.columns) for _ in range(group.rank)]
    # At most one coordinate per fault group per graph; greedily minimize shared
    # detector neighbors to avoid short cycles when feasible.
    columns = h.tocsc()
    supports = [set(map(int, columns.indices[columns.indptr[i]:columns.indptr[i + 1]]))
                for i in range(h.shape[1])]
    rank = {x: i for i, x in enumerate(free)}
    graphs = []
    used_pairs = set()
    for graph in range(k // 4):
        chosen, used_owners = [], set()
        for j in range(2 * weight):
            pool = [x for x in free if owners[x] not in used_owners]
            if not pool:
                raise ValueError('insufficient independent fault groups')
            # Rotating order makes graph pairs distinct while preserving nesting.
            rotation = graph * 2 * weight
            x = min(pool, key=lambda x: (sum(len(supports[x] & supports[y]) for y in chosen),
                                          (rank[x] - rotation) % len(free)))
            chosen.append(x)
            used_owners.add(owners[x])
        forms = tuple(tuple(sorted(chosen[i:i + weight])) for i in (0, weight))
        if forms in used_pairs:
            raise ValueError('affine graphs are not distinct')
        used_pairs.add(forms)
        graphs.append(_lift_rows(model, h, obs, redundant, forms))
    return graphs


def run(root, case, phase, arm, block, shots):
    # A lock serializes scheduler retries, including the first writer.
    parse_arm(arm)
    if not 0 <= case < 14 or block < 0 or shots < 1 or phase not in SEEDS:
        raise ValueError('invalid block identity')
    out = root / phase / f'{case:02d}' / arm
    out.mkdir(parents=True, exist_ok=True)
    path = out / f'{block:04d}.npz'
    graph_path = path.with_suffix('.graph.json')
    receipt_path = path.with_suffix('.json')
    with (out / f'{block:04d}.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if receipt_path.exists():
            receipt = json.loads(receipt_path.read_text())
            from run import NAME, cases
            code, _ = cases()[case]
            expected = dict(case=case, phase=phase, arm=arm, block=block, shots=shots,
                            seed=block_seed(block_seed(SEEDS[phase], case), block),
                            inputs_sha256=digest(root / 'inputs.sha256'),
                            source_sha256=digest(root / 'circuits' / f'{NAME[code]}.stim'),
                            producer_sha256=digest(root / 'bin/nonbinary-dem'),
                            npz_sha256=digest(path), graph_manifest_sha256=digest(graph_path),
                            selection_sha256=digest(root / 'selection.csv'))
            if any(receipt.get(key) != value for key, value in expected.items()):
                raise ValueError('existing block failed identity checks')
            return
        _run_unlocked(root, case, phase, arm, block, shots)


def _run_unlocked(root, case, phase, arm, block, shots):
    family, k, weight, cap = parse_arm(arm)
    if not 0 <= case < 14 or block < 0 or shots < 1:
        raise ValueError('invalid case, block or shot count')
    dest, circuit, model, identity = setup(root, case)
    with (root / 'selection.csv').open(newline='') as file:
        rows = [r for r in csv.DictReader(file) if int(r['case']) == case]
    if len(rows) != 1 or rows[0]['circuit_sha256'] != identity['circuit_sha256']:
        raise ValueError('selection does not match circuit')
    row = rows[0]
    controls = NonbinaryBpControls(row['rule'], float(row['damping']), float(row['alpha']), float(row['beta']))
    graphs = make_graphs(model, family, k, weight)
    decoders = [CompiledNonbinaryBP(graph.model, controls=controls) for graph in graphs]
    paths = [(g, a) for g in range(len(graphs)) for a in range(1 if k == 1 else 4)]
    descriptors = [dict(rows=graphs[g].rows, forms=graphs[g].forms, assignment=a) for g, a in paths]
    syndromes, truth = sample(circuit, phase, case, block, shots)
    # Warm each decoder outside measured shots, including JIT compilation.
    probe = next((s for s in syndromes if np.any(s)), None)
    if probe is None:
        checks, _ = model.binary_image()
        probe = checks[:, checks.indices[0]].toarray().ravel().astype(np.uint8)
    for graph, decoder in zip(graphs, decoders, strict=True):
        decoder.decode(graph.target(probe, 0), max_iterations=1)
    candidates = np.full((shots, k, len(model.columns)), 255, np.uint8)
    work = np.zeros((shots, k, 4), np.int64)
    selected = np.full(shots, -1, np.int16)
    elapsed = np.zeros(shots, np.int64)
    h, _ = model.binary_image()
    with np.errstate(divide='ignore'):
        costs = [-np.log(g.probabilities) for g in model.columns]
    for i, syndrome in enumerate(syndromes):
        start = time.perf_counter_ns()
        valid = []
        for j, (g, assignment) in enumerate(paths):
            if j and not np.any(syndrome):
                break
            result = decoders[g].decode(graphs[g].target(syndrome, assignment), max_iterations=cap)
            candidates[i, j] = result.candidate
            work[i, j] = result.iterations, result.check_messages, result.variable_messages, int(result.converged)
            bits = decoders[g].expand(result.candidate)
            if np.array_equal(np.asarray(h @ bits).ravel() & 1, syndrome):
                cost = sum(c[int(v)] for c, v in zip(costs, result.candidate, strict=True))
                valid.append((cost, j))
        if valid:
            selected[i] = min(valid, key=lambda pair: pair[0])[1]
        elapsed[i] = time.perf_counter_ns() - start
    out = root / phase / f'{case:02d}' / arm
    out.mkdir(parents=True, exist_ok=True)
    path = out / f'{block:04d}.npz'
    graph_path = path.with_suffix('.graph.json')
    receipt_path = path.with_suffix('.json')
    manifest = dict(case=case, phase=phase, arm=arm, block=block, controls=asdict(controls),
                    path_caps=[cap] * k, graphs=descriptors)
    manifest = json.loads(json.dumps(manifest))
    if receipt_path.exists():
        receipt = json.loads(receipt_path.read_text())
        if (receipt['npz_sha256'] != digest(path) or receipt['graph_manifest_sha256'] != digest(graph_path)
                or json.loads(graph_path.read_text()) != manifest or receipt['shots'] != shots):
            raise ValueError('existing block failed identity checks')
        return
    atomic(graph_path, manifest)
    seal(path, dict(syndromes=syndromes, truth=truth, candidates=candidates,
                    path_work=work, selected=selected, elapsed_ns=elapsed))
    cpu = next((line.split(':', 1)[1].strip() for line in Path('/proc/cpuinfo').read_text().splitlines()
                if line.startswith('model name')), 'unknown')
    receipt = dict(identity, case=case, phase=phase, arm=arm, block=block, shots=shots,
                   seed=block_seed(block_seed(SEEDS[phase], case), block), controls=asdict(controls),
                   path_caps=[cap] * k, graphs=descriptors, cpu=cpu,
                   graph_manifest_sha256=digest(graph_path), npz_sha256=digest(path),
                   selection_sha256=digest(root / 'selection.csv'),
                   timing_scope='warm serial path decoding and original-valid candidate selection; excludes setup')
    atomic(receipt_path, receipt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('case', type=int)
    parser.add_argument('phase', choices=SEEDS)
    parser.add_argument('arm')
    parser.add_argument('block', type=int)
    parser.add_argument('--shots', type=int, default=64)
    args = parser.parse_args()
    run(args.root.resolve(), args.case, args.phase, args.arm, args.block, args.shots)


if __name__ == '__main__':
    main()
