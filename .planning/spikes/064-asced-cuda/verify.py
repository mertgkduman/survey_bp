"""Reconstruct the hardware event ledger and check receipt counts and hashes."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

import numpy as np


def file_hash(path):
    return sha256(path.read_bytes()).hexdigest()


def verify(baseline, receipt_path):
    receipt = json.loads(receipt_path.read_text())
    identifier = f"{receipt['point_id']:03d}"
    source = baseline / 'points' / identifier
    delta_root = receipt_path.parent / identifier
    assert file_hash(source / 'manifest.json') == receipt['cpu_manifest_sha256']
    oracle = json.loads((source / 'summary.json').read_text())
    shots, sweeps, reference_sweeps = 0, 0, 0
    outcomes, reference_outcomes = np.zeros(3, np.int64), np.zeros(3, np.int64)
    transitions = np.zeros((3, 3), np.int64)
    changed_corrections = 0
    differences = Counter()
    for i, event in enumerate(receipt['fingerprint']):
        cpu_event = oracle['ledger_chunks'][i]
        path = source / event['file']
        assert cpu_event['file'] == event['file'] and cpu_event['retained'] == event['retained']
        assert file_hash(path) == event['cpu_sha256'] == cpu_event['sha256']
        with np.load(path, allow_pickle=False) as chunk:
            reference = {name: chunk[name][:event['retained']] for name in chunk}
        result = {name: values.copy() for name, values in reference.items()}
        # Early CPU ledgers stored small sweep caps as uint8. CUDA always uses uint16.
        result['path_iterations'] = result['path_iterations'].astype(np.uint16)
        if 'delta_sha256' in event:
            path = delta_root / event['file']
            assert file_hash(path) == event['delta_sha256']
            with np.load(path, allow_pickle=False) as delta:
                for name, values in result.items():
                    if name in delta:
                        result[name] = delta[name]
                    elif name + '_indices' in delta:
                        values.ravel()[delta[name + '_indices']] = delta[name + '_values']
        digest = sha256()
        for name, values in result.items():
            expected_dtype = np.dtype(np.uint16) if name == 'path_iterations' else reference[name].dtype
            assert reference[name].shape == values.shape and values.dtype == expected_dtype
            differences[name] += int(np.count_nonzero(values != reference[name]))
            digest.update(name.encode())
            digest.update(values.tobytes())
        assert digest.hexdigest() == event['gpu_fields_sha256']
        assert np.array_equal(result['winner'] < 0, result['outcome'] == 1)
        rank = np.where(result['path_valid'], result['path_weight'], np.uint16(256))
        chosen = np.where(result['path_valid'].any(axis=1), rank.argmin(axis=1), -1)
        assert np.array_equal(result['winner'], chosen)
        counts = np.count_nonzero(result['selected'], axis=1)
        valid = chosen >= 0
        assert np.array_equal(counts[valid], rank[np.flatnonzero(valid), chosen[valid]])
        outcomes += np.bincount(result['outcome'], minlength=3)
        reference_outcomes += np.bincount(reference['outcome'], minlength=3)
        transitions += np.bincount(3 * reference['outcome'] + result['outcome'], minlength=9).reshape(3, 3)
        changed_corrections += int(np.count_nonzero(np.any(result['selected'] != reference['selected'], axis=1)))
        sweeps += int(result['path_iterations'].sum())
        reference_sweeps += int(reference['path_iterations'].sum())
        shots += len(result['outcome'])
    assert shots == receipt['shots']
    assert outcomes.tolist() == receipt['counts_gpu'] and reference_outcomes.tolist() == receipt['counts_cpu']
    assert sweeps == receipt['work_gpu'] and reference_sweeps == receipt['work_cpu']
    assert dict(differences) == receipt['differences']
    if receipt['full_point']:
        assert shots == oracle['shots'] and len(receipt['fingerprint']) == len(oracle['ledger_chunks'])
    timing = receipt['stage_seconds']
    cuda = timing['cuda_decode_and_transfer']
    decode = cuda + sum(timing.get(name, 0.) for name in ('host_setup', 'host_map', 'host_select_and_validate', 'host_score'))
    speedup = median(receipt['cpu_seconds']) / median(receipt['gpu_seconds']) if receipt['cpu_seconds'] else None
    return dict(id=identifier, code=oracle['code'], case=oracle['arm'], p=oracle['p'], shots=shots,
                full_point=receipt['full_point'], device=receipt['device'], cpu_failures=reference_outcomes[1:].tolist(),
                gpu_failures=outcomes[1:].tolist(), differences=dict(differences), changed_corrections=changed_corrections,
                cpu_only_failures=int(transitions[1:,0].sum()), gpu_only_failures=int(transitions[0,1:].sum()),
                speedup_vs_workers=receipt['cpu_workers'],
                warm_timing_sample_shots=receipt['timing_sample_shots'], median_warm_decode_speedup=speedup,
                seconds_cuda_with_transfers=cuda, seconds_warm_full_decode=decode,
                seconds_replay_including_evidence=sum(timing.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('receipts', type=Path, nargs='+')
    args = parser.parse_args()
    print(json.dumps([verify(args.baseline, path) for path in args.receipts], indent=2))


if __name__ == '__main__':
    main()
