"""Reproducible paired BP damping block with independently scored candidates."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

import numpy as np
import stim

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run
import bp_registry.canonical.nonbinary as kernel
import bp_registry.circuit.nonbinary_dem as dem_module
from bp_registry.canonical.nonbinary import CompiledNonbinaryBP, NonbinaryBpControls
from bp_registry.circuit.nonbinary_dem import NonbinaryDem


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def parse():
    p = argparse.ArgumentParser()
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--stage', required=True)
    p.add_argument('--case', type=int, required=True)
    p.add_argument('--dem', choices=('binary', 'mixed'), required=True)
    p.add_argument('--block', type=int, required=True)
    p.add_argument('--shots', type=int, required=True)
    p.add_argument('--deltas', required=True)
    p.add_argument('--seed', type=int, required=True)
    p.add_argument('--audit', action='store_true')
    a = p.parse_args()
    if not a.stage or a.stage in ('.', '..') or '/' in a.stage or '\\' in a.stage:
        p.error('stage must be a single path component')
    if not 0 <= a.case < len(run.cases()) or not 0 <= a.block < 131072 or a.shots < 1:
        p.error('case, block or shots outside supported range')
    try:
        a.deltas = [float(x) for x in a.deltas.split(',')]
        for x in a.deltas:
            NonbinaryBpControls(damping=x)
    except ValueError as exc:
        p.error(str(exc))
    if len(set(a.deltas)) != len(a.deltas):
        p.error('duplicate deltas')
    return a


def calculate(a, circuit, circuit_file, producer):
    if a.dem == 'binary':
        model = NonbinaryDem.from_binary_dem(circuit.detector_error_model())
    else:
        model = NonbinaryDem.from_circuit(circuit_file, producer=producer)
    h, obs = model.binary_image()
    seed = run.block_seed(a.seed, a.case * 131072 + a.block)
    syndromes, truth = circuit.compile_detector_sampler(seed=seed).sample(a.shots, separate_observables=True)
    candidates = np.empty((len(a.deltas), a.shots, (h.shape[1] + 7) // 8), dtype=np.uint8)
    iterations = np.empty((len(a.deltas), a.shots), dtype=np.int32)
    wrong = np.empty((len(a.deltas), a.shots), dtype=bool)
    invalid = np.empty_like(wrong)
    for d, delta in enumerate(a.deltas):
        decoder = CompiledNonbinaryBP(model, controls=NonbinaryBpControls(damping=delta))
        converged = np.empty(a.shots, dtype=bool)
        for i, syndrome in enumerate(syndromes):
            result = decoder.decode(syndrome, max_iterations=100, posterior_on_failure=True)
            candidates[d, i] = np.packbits(decoder.expand(result.candidate), bitorder='little')
            iterations[d, i] = result.iterations
            converged[i] = result.converged
        bits = np.unpackbits(candidates[d], axis=1, count=h.shape[1], bitorder='little')
        invalid[d] = np.any(((h @ bits.T).T & 1) != syndromes, axis=1)
        wrong[d] = np.any(((obs @ bits.T).T & 1) != truth, axis=1)
        if not np.array_equal(~invalid[d], converged):
            raise ValueError('kernel convergence disagrees with independent detector parity')
    return dict(deltas=np.array(a.deltas), wrong=wrong, invalid=invalid, iterations=iterations,
                candidates=candidates, syndromes=syndromes, truth=truth,
                candidate_bits=np.array(h.shape[1], dtype=np.int64))


def main():
    a = parse()
    code, rate = run.cases()[a.case]
    source = a.root / 'circuits' / (run.NAME[code] + '.stim')
    producer = a.root / 'bin' / 'nonbinary-dem'
    circuit = run.with_rate(stim.Circuit.from_file(source), rate)
    circuit_text = str(circuit) + '\n'
    identity = dict(version=1, stage=a.stage, case=a.case, dem=a.dem, block=a.block,
                    shots=a.shots, deltas=a.deltas, seed=a.seed,
                    sampling_seed=run.block_seed(a.seed, a.case * 131072 + a.block),
                    code=code, p=rate, max_iterations=100, source_sha256=digest(source),
                    circuit_sha256=hashlib.sha256(circuit_text.encode()).hexdigest(),
                    producer_sha256=digest(producer), stim_version=stim.__version__,
                    runner_sha256=digest(__file__), run_sha256=digest(run.__file__),
                    kernel_sha256=digest(kernel.__file__), dem_sha256=digest(dem_module.__file__))
    dest = a.root / a.stage / f'{a.case:02d}-{a.dem}'
    dest.mkdir(parents=True, exist_ok=True)
    stem = dest / f'{a.block:05d}'
    npz, receipt = stem.with_suffix('.npz'), stem.with_suffix('.json')
    with stem.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if receipt.exists():
            saved = json.loads(receipt.read_text())
            if saved.get('identity') != identity or not npz.exists() or saved.get('npz_sha256') != digest(npz):
                raise ValueError('stale or corrupted block receipt')
            if not a.audit:
                print(f'resumed {npz}')
                return
        elif a.audit:
            raise ValueError('audit requires an existing complete block')
        with tempfile.TemporaryDirectory(prefix='damping-') as tmpdir:
            circuit_file = Path(tmpdir) / 'circuit.stim'
            circuit_file.write_text(circuit_text)
            data = calculate(a, circuit, circuit_file, producer)
        if a.audit:
            with np.load(npz, allow_pickle=False) as saved_data:
                if set(saved_data.files) != set(data) or any(not np.array_equal(saved_data[k], v) for k, v in data.items()):
                    raise ValueError('audit replay differs from saved block')
            print(f'audited {npz}')
            return
        # Same-directory replacement ensures readers see complete files. Receipt is the commit marker.
        with tempfile.NamedTemporaryFile(dir=dest, prefix='.block-', suffix='.npz', delete=False) as stream:
            temp_npz = Path(stream.name)
            try:
                np.savez_compressed(stream, **data)
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException:
                temp_npz.unlink(missing_ok=True)
                raise
        temp_npz.replace(npz)
        run.atomic(receipt, {'identity': identity, 'npz_sha256': digest(npz)})
        print(f'wrote {npz}')


if __name__ == '__main__':
    main()
