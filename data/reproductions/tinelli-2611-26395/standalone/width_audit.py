"""Replay and audit every large-ensemble path, then publish nested-prefix outcomes."""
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
from run import digest, atomic, block_seed
from runner import make_graphs
from audit import model_paths, parity_basis, check_block
from audit_core import binomial_interval, paired_stats
from select_arms import write_csv

WIDTHS = (4, 16, 64, 256)


def read(path):
    return json.loads(path.read_text())


def study_pair(args):
    root, primary, case, family = args
    bank_path = root / 'banks' / f'{case:02d}-{family}.json'
    bank = read(bank_path)
    _, circuit, model, identity = setup(root, case)
    if bank['binding'] != identity or bank['primary_choices_sha256'] != digest(primary / 'choices.csv'):
        raise ValueError('frozen input or choices changed')
    if bank['primary_selection_sha256'] != digest(primary / 'selection.csv'):
        raise ValueError('frozen parameter selection changed')
    h, logical = model.binary_image()
    joint_basis = parity_basis(vstack((h, logical), format='csr'))
    expected_first = make_graphs(model, family, 16, bank['weight'])
    expected_forms = [dict(rows=[list(x) for x in g.rows], forms=[list(x) for x in g.forms])
                      for g in expected_first]
    graphs = bank['graphs']
    if (len(graphs) != 64 or graphs[:4] != expected_forms or
        len({frozenset(map(tuple, g['forms'])) for g in graphs}) != 64):
        raise ValueError('nested graph bank differs from primary or contains duplicates')
    prior = np.full((len(model.columns), 16), np.inf)
    with np.errstate(divide='ignore'):
        for i, group in enumerate(model.columns):
            prior[i, :len(group.probabilities)] = -np.log(group.probabilities)
    controls = bank['controls']
    primary_model = setup(primary, case)
    if any(primary_model[3][key] != identity[key] for key in
           ('case', 'code', 'p', 'source_sha256', 'circuit_sha256', 'producer_sha256', 'stim_version')):
        raise ValueError('primary input identity differs')
    source_arm = bank['choice_arm']
    results = {k: {name: [] for name in ('logical','detector','block','sweeps','messages','path_ns')} for k in WIDTHS}
    baseline = {name: [] for name in ('logical','detector','block','iterations','message_ops','elapsed_ns')}
    for block in range(4):
        seed = block_seed(block_seed(26120172, case), block)
        syn, truth = circuit.compile_detector_sampler(seed=seed).sample(64, separate_observables=True)
        base, _ = check_block(primary, 'confirm', case, f'{family}-k1-w0-t32', block,
                              primary_model[1], primary_model[2], primary_model[3], controls, shots=64,
                              joint_basis=joint_basis)
        for name in baseline:
            baseline[name].append(base[name])
        reference_path = primary / 'confirm' / f'{case:02d}' / source_arm / f'{block:04d}.npz'
        # Require exact per-path identities for the selected smaller primary ensemble.
        primary_receipt = read(reference_path.with_suffix('.json'))
        if primary_receipt['npz_sha256'] != digest(reference_path):
            raise ValueError('selected primary ledger hash differs')
        with np.load(reference_path, allow_pickle=False) as f:
            reference = {k: f[k] for k in ('syndromes','truth','candidates','path_work')}
        if not np.array_equal(reference['syndromes'], syn) or not np.array_equal(reference['truth'], truth):
            raise ValueError('selected primary uses a different shot bank')
        best_cost = np.full(64, np.inf)
        found = np.zeros(64, bool)
        best_logical = np.zeros(64, bool)
        fallback_logical = np.zeros(64, bool)
        fallback_detector = np.zeros(64, bool)
        total_sweeps = np.zeros(64, np.int64)
        total_messages = np.zeros(64, np.int64)
        total_ns = np.zeros(64, np.int64)
        for segment in range(16):
            path = root / 'segments' / f'{case:02d}-{family}' / f'{block:02d}-{segment:02d}.npz'
            receipt = read(path.with_suffix('.json'))
            expected = dict(case=case, family=family, block=block, segment=segment, shots=64,
                            graph_first=4 * segment, graphs=4, seed=seed)
            if any(receipt.get(k) != v for k, v in expected.items()) or receipt['bank_sha256'] != digest(bank_path) or receipt['ledger_sha256'] != digest(path):
                raise ValueError(f'segment receipt mismatch {path}')
            with np.load(path, allow_pickle=False) as f:
                if set(f.files) != {'syndromes','truth','candidates','path_work','elapsed_ns'}:
                    raise ValueError('unexpected segment fields')
                event = {k:f[k] for k in f.files}
            if not np.array_equal(event['syndromes'], syn) or not np.array_equal(event['truth'], truth):
                raise ValueError('segment sample differs')
            states, work, elapsed = event['candidates'], event['path_work'], event['elapsed_ns']
            if states.shape != (64,16,len(model.columns)) or work.shape != (64,16,4) or elapsed.shape != (64,16) or np.any(elapsed < 0):
                raise ValueError('segment shape or timing invalid')
            if segment == 0:
                nprimary = reference['candidates'].shape[1]
                if not np.array_equal(states[:,:nprimary],reference['candidates']) or not np.array_equal(work[:,:nprimary],reference['path_work']):
                    raise ValueError('primary selected K4/K16 path evidence differs')
            skipped = np.broadcast_to(~syn.any(axis=1)[:,None], (64,16)).copy()
            if segment == 0:
                skipped[:,0] = False
            if np.any(states[skipped] != 255) or np.any(work[skipped] != 0) or np.any(elapsed[skipped] != 0):
                raise ValueError('invalid zero-syndrome shortcut evidence')
            safe = states.copy()
            safe[skipped] = 0
            bits = matrix_states(model, safe)
            descriptors = [dict(graphs[4 * segment + i // 4], assignment=i % 4) for i in range(16)]
            matrices, targets, edges = model_paths(model, descriptors, family, 16, 32, joint_basis)
            cost = np.add.accumulate(prior[np.arange(len(model.columns)),safe],axis=2)[:,:,-1]
            for j, (checks,(graph,assignment),edge) in enumerate(zip(matrices, targets, edges, strict=True)):
                target = np.array([graph.target(s, assignment) for s in syn])
                valid_aug = np.all((np.asarray(checks @ bits[:,j].T).T & 1) == target,axis=1)
                sweeps, check, variable, conv = work[:,j].T
                live = ~skipped[:,j]
                if (np.any(sweeps < 0) or np.any(sweeps > 32) or np.any((sweeps == 0) & live & syn.any(axis=1)) or
                    not np.array_equal(conv[live],valid_aug[live]) or not np.array_equal(check,edge*sweeps) or
                    not np.array_equal(variable,edge*((sweeps>0)+np.minimum(sweeps,31)))):
                    raise ValueError(f'path work or augmented parity invalid {path}, {j}')
                invalid = np.any((np.asarray(h @ bits[:,j].T).T & 1) != syn,axis=1)
                wrong = np.any((np.asarray(logical @ bits[:,j].T).T & 1) != truth,axis=1)
                if segment == 0 and j == 0:
                    fallback_logical, fallback_detector = wrong.copy(), invalid.copy()
                valid = ~invalid & live
                take = valid & (~found | (cost[:,j] < best_cost))
                best_cost[take] = cost[take,j]
                best_logical[take] = wrong[take]
                found |= valid
                total_sweeps += sweeps
                total_messages += check + variable
                total_ns += elapsed[:,j]
                width = segment * 16 + j + 1
                if width in WIDTHS:
                    err = np.where(found,best_logical,fallback_logical)
                    invalid_final = np.where(found,False,fallback_detector)
                    for key, value in (('logical',err),('detector',invalid_final),('block',err|invalid_final),
                                       ('sweeps',total_sweeps),('messages',total_messages),('path_ns',total_ns)):
                        results[width][key].append(value.copy())
        print(f'audited {case}/{family} block {block}',flush=True)
    return case, family, bank, {k:{name:np.concatenate(chunks) for name,chunks in values.items()}
                                for k,values in results.items()}, {name:np.concatenate(v) for name,v in baseline.items()}


def collect(root, primary, workers):
    tasks = [(root,primary,case,family) for case in (3,8,13) for family in ('bp','obp')]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        output = list(pool.map(study_pair,tasks))
    rows, pairrows, compact = [], [], {}
    for case,family,bank,results,base in output:
        for width in WIDTHS:
            event=results[width]
            row=dict(case=case,code=bank['code'],family=family,weight=bank['weight'],paths=width,shots=256)
            for metric in ('logical','detector','block'):
                n=int(event[metric].sum()); lo,hi=binomial_interval(n,256)
                row.update({metric+'_failures':n, metric+'_rate':n/256, metric+'_low95':lo,metric+'_high95':hi})
            row.update(mean_sweeps=float(event['sweeps'].mean()),mean_messages=float(event['messages'].mean()),
                       mean_warm_path_wall_ms=float(event['path_ns'].mean()/1e6))
            pair=dict(case=case,code=bank['code'],family=family,weight=bank['weight'],paths=width,shots=256,
                      comparison='vs same-family K1 depth32')
            for metric in ('logical','detector','block'):
                for k,v in paired_stats(base[metric],event[metric]).items(): pair[metric+'_'+k]=v
                pair['baseline_'+metric+'_failures']=int(base[metric].sum())
            rows.append(row);pairrows.append(pair)
            for metric in ('logical','detector','block','sweeps','messages','path_ns'):
                compact[f'{case}_{family}_k{width}_{metric}']=event[metric]
        for metric in ('logical','detector','block','iterations','message_ops','elapsed_ns'):
            compact[f'{case}_{family}_k1_{metric}']=base[metric]
    write_csv(root/'width-results.csv',list(rows[0]),rows)
    write_csv(root/'width-pairs.csv',list(pairrows[0]),pairrows)
    np.savez_compressed(root/'width-outcomes.npz',**compact)
    atomic(root/'width-audit.json',{'status':'passed','cases':[3,8,13],'families':['bp','obp'],
           'shots_per_case':256,'widths':list(WIDTHS),'segments_audited':384,
           'results_sha256':digest(root/'width-results.csv'),'pairs_sha256':digest(root/'width-pairs.csv'),
           'outcomes_sha256':digest(root/'width-outcomes.npz'),
           'timing':'sum of warm per-path wall calls across segmented jobs; excludes selection and setup; not directly comparable to standalone full-decode latency',
           'uncertainty':'fixed-sample exact binomial intervals and conservative paired Hoeffding intervals, unadjusted for multiple comparisons'})


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path);p.add_argument('primary',type=Path);p.add_argument('--workers',type=int,default=3)
    a=p.parse_args();collect(a.root.resolve(),a.primary.resolve(),a.workers)
