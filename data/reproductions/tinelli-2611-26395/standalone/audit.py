"""Replay a complete frozen mixed-DEM cohort and publish paired comparisons."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
from scipy.sparse import vstack

STUDY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDY / 'followup'))
sys.path.insert(0, str(STUDY))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from campaign import setup, matrix_states
from run import block_seed, digest, cases
from bp_registry.circuit.asced_nonbinary import _lift_rows
from audit_core import score_paths
from standalone_report import publish
from runner import parse_arm
from dispatch import ANCHORS, VIEWS, FAMILIES, arm_id

SEEDS = {'screen': 26120171, 'confirm': 26120172}
BLOCK_SHOTS = 64
TOTAL = {'screen': 256, 'confirm': 1024}


def read_json(path):
    return json.loads(path.read_text())


def parity_basis(matrix):
    """Independent packed-integer GF(2) elimination of the joint row space."""
    matrix = matrix.tocsr()
    basis = {}
    for i in range(matrix.shape[0]):
        bits = 0
        for index in matrix.indices[matrix.indptr[i]:matrix.indptr[i + 1]]:
            bits ^= 1 << int(index)
        while bits:
            pivot = bits.bit_length() - 1
            if pivot not in basis:
                basis[pivot] = bits
                break
            bits ^= basis[pivot]
    return basis


def independent_forms(forms, basis):
    augmented = basis.copy()
    for form in forms:
        bits = sum(1 << int(index) for index in form)
        while bits:
            pivot = bits.bit_length() - 1
            if pivot not in augmented:
                augmented[pivot] = bits
                break
            bits ^= augmented[pivot]
        if not bits:
            return False
    return True


def model_paths(model, descriptors, family, count, cap, joint_basis=None):
    """Reconstruct every augmented parity matrix and audit graph structure."""
    if len(descriptors) != count:
        raise ValueError('incorrect path count')
    h, logical = model.binary_image()
    cache = {}
    pairs = []
    matrices, targets, edges = [], [], []
    for i, spec in enumerate(descriptors):
        rows = tuple(tuple(map(int, x)) for x in spec['rows'])
        forms = tuple(tuple(map(int, x)) for x in spec['forms'])
        assignment = int(spec['assignment'])
        if (family == 'bp' and rows) or (family == 'obp' and not rows):
            raise ValueError('graph family does not match redundancy')
        if any(len(r) != 2 or not 0 <= r[0] < h.shape[0] or not 0 <= r[1] < h.shape[0]
               or r[0] == r[1] for r in rows):
            raise ValueError('invalid redundant detector row')
        if count == 1:
            if forms or assignment != 0:
                raise ValueError('single-path control contains affine constraints')
        else:
            if len(forms) != 2 or assignment != i % 4:
                raise ValueError('incorrect affine assignment order')
            if (len(set(forms[0]) & set(forms[1])) or
                any(len(set(f)) != len(f) or any(x < 0 or x >= h.shape[1] for x in f) for f in forms)):
                raise ValueError('invalid affine forms')
            if joint_basis is not None and not independent_forms(forms, joint_basis):
                raise ValueError('affine forms are dependent modulo the joint detector/observable row space')
            if i % 4 == 0:
                pairs.append(forms)
            elif forms != pairs[-1]:
                raise ValueError('assignments do not share a graph')
        key = rows, forms
        if key not in cache:
            graph = _lift_rows(model, h, logical, rows, forms)
            checks, observables = graph.model.binary_image()
            if (checks[:h.shape[0]] != h).nnz or (observables != logical).nnz:
                raise ValueError('augmented graph changed original problem')
            if any(a.probabilities != b.probabilities for a, b in zip(graph.model.columns, model.columns, strict=True)):
                raise ValueError('augmented graph changed priors')
            cache[key] = graph, checks, graph.model.graph_statistics()['edges']
        graph, checks, edge_count = cache[key]
        matrices.append(checks)
        targets.append((graph, assignment))
        edges.append(edge_count)
    if len(pairs) != len(set(pairs)):
        raise ValueError('repeated affine graph pair')
    return matrices, targets, edges


def check_block(root, phase, case, arm, block, circuit, model, identity, expected_controls, shots=BLOCK_SHOTS, cache=None,
                joint_basis=None):
    file = root / phase / f'{case:02d}' / arm / f'{block:04d}.npz'
    receipt = read_json(file.with_suffix('.json'))
    manifest_file = file.with_suffix('.graph.json')
    manifest = read_json(manifest_file)
    family, count, weight, cap = parse_arm(arm)
    fields = dict(case=case, phase=phase, arm=arm, block=block)
    seed = block_seed(block_seed(SEEDS[phase], case), block)
    for key, value in (identity | fields | {'shots': shots, 'seed': seed}).items():
        if receipt.get(key) != value:
            raise ValueError(f'receipt identity mismatch {file}: {key}')
    if receipt.get('controls') != expected_controls:
        raise ValueError('tuned controls differ from frozen selection')
    if (receipt.get('npz_sha256') != digest(file) or
        receipt.get('graph_manifest_sha256') != digest(manifest_file)):
        raise ValueError('receipt hash mismatch')
    expected_manifest = fields | {'controls': expected_controls, 'path_caps': [cap] * count,
                                  'graphs': receipt['graphs']}
    if manifest != expected_manifest or receipt.get('path_caps') != [cap] * count:
        raise ValueError('graph manifest mismatch')
    descriptors = manifest['graphs']
    if count > 1 and any(len(form) != weight for d in descriptors for form in d['forms']):
        raise ValueError('affine weight differs from arm')
    signature = json.dumps(descriptors, sort_keys=True, separators=(',', ':'))
    if cache is not None and cache:
        if cache['signature'] != signature:
            raise ValueError('graph descriptors changed between blocks')
        matrices, targets, edges, prior = cache['matrices'], cache['targets'], cache['edges'], cache['prior']
    else:
        matrices, targets, edges = model_paths(model, descriptors, family, count, cap, joint_basis)
        prior = np.full((len(model.columns), 16), np.inf)
        with np.errstate(divide='ignore'):
            for i, group in enumerate(model.columns):
                prior[i, :len(group.probabilities)] = -np.log(group.probabilities)
        if cache is not None:
            cache.update(signature=signature, matrices=matrices, targets=targets, edges=edges, prior=prior)
    with np.load(file, allow_pickle=False) as archive:
        if set(archive.files) != {'syndromes', 'truth', 'candidates', 'path_work', 'selected', 'elapsed_ns'}:
            raise ValueError('unexpected evidence fields')
        event = {k: archive[k] for k in archive.files}
    syndromes, truth = circuit.compile_detector_sampler(seed=seed).sample(shots, separate_observables=True)
    if not np.array_equal(syndromes, event['syndromes']) or not np.array_equal(truth, event['truth']):
        raise ValueError('Stim sample does not reproduce')
    states, work = event['candidates'], event['path_work']
    if states.shape != (shots, count, len(model.columns)) or work.shape != (shots, count, 4):
        raise ValueError('wrong candidate or work shape')
    skipped = np.zeros((shots, count), dtype=bool)
    skipped[:, 1:] = ~syndromes.any(axis=1)[:, None]
    if np.any(states[skipped] != 255) or np.any(work[skipped] != 0):
        raise ValueError('invalid zero-syndrome skipped path')
    safe_states = states.copy()
    safe_states[skipped] = 0
    bits = matrix_states(model, safe_states)
    for j, (checks, (graph, assignment), edge_count) in enumerate(zip(matrices, targets, edges, strict=True)):
        target = np.array([graph.target(s, assignment) for s in syndromes])
        valid = np.all((np.asarray(checks @ bits[:, j].T).T & 1) == target, axis=1)
        sweeps, check, variable, converged = work[:, j].T
        live = ~skipped[:, j]
        if (np.any(sweeps < 0) or np.any(sweeps > cap) or
            np.any((sweeps == 0) & live & syndromes.any(axis=1)) or
            not np.array_equal(converged[live], valid[live]) or not np.array_equal(check, edge_count * sweeps) or
            not np.array_equal(variable, edge_count * ((sweeps > 0) + np.minimum(sweeps, cap - 1)))):
            raise ValueError(f'path parity or directed work mismatch: {file}, path {j}')
    costs = np.add.accumulate(prior[np.arange(len(model.columns)), safe_states], axis=2)[:, :, -1]
    h, logical = model.binary_image()
    scored = score_paths(h, logical, costs, bits, syndromes, truth, event['selected'], work,
                         [cap] * count, event['elapsed_ns'])
    bank = hashlib.sha256(syndromes.tobytes() + truth.tobytes()).digest()
    return scored, bank


def audit_case(args):
    root, phase, case, arms, row = args
    _, circuit, model, identity = setup(root, case)
    h, logical = model.binary_image()
    joint_basis = parity_basis(vstack((h, logical), format='csr'))
    controls = {'rule': row['rule'], 'damping': float(row['damping']),
                'alpha': float(row['alpha']), 'beta': float(row['beta'])}
    records = {}
    for arm in sorted(arms):
        chunks, bank, cache = [], hashlib.sha256(), {}
        for block in range(TOTAL[phase] // BLOCK_SHOTS):
            chunk, bank_part = check_block(root, phase, case, arm, block, circuit, model, identity, controls,
                                           cache=cache, joint_basis=joint_basis)
            chunks.append(chunk)
            bank.update(bank_part)
        record = {field: np.concatenate([c[field] for c in chunks]) for field in
                  ('logical', 'detector', 'block', 'iterations', 'message_ops', 'elapsed_ns')}
        record['bank'] = bank.hexdigest()
        records[(case, arm)] = record
        print(f'audited {phase} case={case} arm={arm}', flush=True)
    return records


def audit(root, phase, workers=1):
    design = read_json(root / f'{phase}-design.json')
    if not design:
        raise ValueError('empty frozen design')
    choices = {}
    if phase == 'confirm':
        with (root / 'choices.csv').open(newline='') as f:
            for row in csv.DictReader(f):
                key = (row['code'], row['view'], row['family'])
                if key in choices:
                    raise ValueError('duplicate frozen choice')
                choices[key] = row['arm']
    expected_rows = []
    for case, (code, p) in enumerate(cases()):
        if phase == 'screen' and ANCHORS[code] != case:
            continue
        for view in VIEWS:
            for family in FAMILIES:
                baseline = arm_id(family, 1, 0, view)
                candidates = [arm_id(family, k, w, view) for k in (4, 16) for w in (2, 4, 6)]
                if phase == 'confirm':
                    choice = choices[(code, view, family)]
                    if choice not in candidates:
                        raise ValueError('confirmation choice outside frozen screen')
                    candidates = [choice]
                expected_rows.extend(dict(case=case, code=code, p=p, view=view, family=family,
                                          arm=arm, baseline=baseline, control=arm == baseline)
                                     for arm in [baseline, *candidates])
    if design != expected_rows:
        raise ValueError('frozen design is incomplete or changed')
    identities = {(int(r['case']), r['arm']) for r in design}
    expected_case_count = 3 if phase == 'screen' else 14
    if len({x[0] for x in identities}) != expected_case_count:
        raise ValueError('incomplete case set')
    with (root / 'selection.csv').open(newline='') as f:
        selection = {int(r['case']): r for r in csv.DictReader(f)}
    if workers < 1:
        raise ValueError('workers must be positive')
    case_ids = sorted({c for c, _ in identities})
    tasks = [(root, phase, case, [arm for c, arm in identities if c == case], selection[case])
             for case in case_ids]
    if workers == 1:
        parts = map(audit_case, tasks)
        records = {k: v for part in parts for k, v in part.items()}
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            records = {k: v for part in pool.map(audit_case, tasks) for k, v in part.items()}
    publish(root, phase, records)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('phase', choices=tuple(SEEDS))
    parser.add_argument('--workers', type=int, default=1)
    args = parser.parse_args()
    audit(args.root.resolve(), args.phase, args.workers)
