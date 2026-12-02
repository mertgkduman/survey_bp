"""Frozen nested affine graph bank and segmented large-ensemble execution."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import sys
import time

import numpy as np
from scipy.sparse import vstack

STUDY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDY / 'followup'))
sys.path.insert(0, str(STUDY))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from campaign import setup, seal
from run import atomic, block_seed, digest
from runner import make_graphs, sample
from bp_registry.canonical.nonbinary import CompiledNonbinaryBP, NonbinaryBpControls
from bp_registry.circuit.asced_nonbinary import _lift_rows
from bp_registry.circuit.asced_quaternary import _free_coordinates

ANCHORS = {'bb72': 3, 'color': 8, 'surface': 13}
COUNT = 64
SEGMENT = 4
SHOTS = 64
CAP = 32


def identity_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def generate(model, family, weight):
    """Retain canonical first four graph forms; deterministically append 60 unique graphs."""
    initial = make_graphs(model, family, 16, weight)
    h, obs = model.binary_image()
    forms = [tuple(tuple(x) for x in graph.forms) for graph in initial]
    redundant = tuple(tuple(x) for x in initial[0].rows)
    free = list(map(int, _free_coordinates(vstack((h, obs), format='csr'))))
    owners = [owner for owner, group in enumerate(model.columns) for _ in range(group.rank)]
    if len(free) < 2 * weight:
        raise ValueError('not enough free coordinates')
    known = {frozenset(pair) for pair in forms}
    if len(known) != len(forms):
        raise ValueError('initial graphs repeat under swapped affine forms')
    # Candidate permutations are deterministic and independent of all shots.
    # Owner uniqueness avoids choosing two coordinates from one categorical variable.
    attempt = 0
    while len(forms) < COUNT:
        entropy = hashlib.sha256(f'width-v2:{weight}:{attempt}'.encode()).digest()
        rng = np.random.default_rng(int.from_bytes(entropy[:8], 'little'))
        chosen, used = [], set()
        for idx in rng.permutation(len(free)):
            coordinate = free[int(idx)]
            if owners[coordinate] not in used:
                chosen.append(coordinate)
                used.add(owners[coordinate])
                if len(chosen) == 2 * weight:
                    break
        if len(chosen) != 2 * weight:
            raise ValueError('insufficient distinct fault groups')
        pair = tuple(tuple(sorted(chosen[i:i + weight])) for i in (0, weight))
        key = frozenset(pair)
        if key not in known:
            known.add(key)
            forms.append(pair)
        attempt += 1
        if attempt > 100000:
            raise ValueError('could not construct 64 distinct graphs')
    return [{'rows': [list(x) for x in redundant], 'forms': [list(x) for x in pair]} for pair in forms]


def prepare(root, primary):
    with (primary / 'choices.csv').open(newline='') as f:
        choices = {(r['code'], r['view'], r['family']): r['arm'] for r in csv.DictReader(f)}
    with (primary / 'selection.csv').open(newline='') as f:
        selections = {int(r['case']): r for r in csv.DictReader(f)}
    design = []
    for code, case in ANCHORS.items():
        _, circuit, model, binding = setup(root, case)
        sel = selections[case]
        controls = {'rule': sel['rule'], 'damping': float(sel['damping']),
                    'alpha': float(sel['alpha']), 'beta': float(sel['beta'])}
        for family in ('bp', 'obp'):
            arm = choices[(code, 'depth32', family)]
            weight = int(arm.split('-w')[1].split('-')[0])
            graphs = generate(model, family, weight)
            manifest = {'version': 1, 'case': case, 'code': code, 'family': family, 'weight': weight,
                        'controls': controls, 'path_cap': CAP, 'assignments': 4,
                        'graphs': graphs, 'binding': binding, 'choice_arm': arm,
                        'primary_choices_sha256': digest(primary / 'choices.csv'),
                        'primary_selection_sha256': digest(primary / 'selection.csv')}
            dest = root / 'banks' / f'{case:02d}-{family}.json'
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists() and json.loads(dest.read_text()) != manifest:
                raise ValueError('existing bank differs')
            if not dest.exists():
                atomic(dest, manifest)
            for block in range(4):
                for segment in range(COUNT // SEGMENT):
                    design.append({'case': case, 'family': family, 'block': block, 'segment': segment})
    path = root / 'width-tasks.csv'
    content = 'case,family,block,segment\n' + ''.join(
        f"{d['case']},{d['family']},{d['block']},{d['segment']}\n" for d in design)
    if path.exists() and path.read_text() != content:
        raise ValueError('existing task grid differs')
    path.write_text(content)
    print(f'frozen six 64-graph banks; {len(design)} segment tasks', flush=True)


def run(root, task):
    with (root / 'width-tasks.csv').open(newline='') as f:
        tasks = list(csv.DictReader(f))
    row = tasks[task]
    case, block, segment, family = int(row['case']), int(row['block']), int(row['segment']), row['family']
    bank_path = root / 'banks' / f'{case:02d}-{family}.json'
    manifest = json.loads(bank_path.read_text())
    _, circuit, model, binding = setup(root, case)
    if binding != manifest['binding']:
        raise ValueError('bank input identity changed')
    out = root / 'segments' / f'{case:02d}-{family}' / f'{block:02d}-{segment:02d}.npz'
    receipt = out.with_suffix('.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    if receipt.exists():
        old = json.loads(receipt.read_text())
        if old['ledger_sha256'] != digest(out) or old['bank_sha256'] != digest(bank_path):
            raise ValueError('existing segment differs')
        return
    syndromes, truth = sample(circuit, 'confirm', case, block, SHOTS)
    h, obs = model.binary_image()
    controls = NonbinaryBpControls(**manifest['controls'])
    selected_graphs = manifest['graphs'][segment * SEGMENT:(segment + 1) * SEGMENT]
    graphs = [_lift_rows(model, h, obs, tuple(map(tuple, g['rows'])), tuple(map(tuple, g['forms'])))
              for g in selected_graphs]
    decoders = [CompiledNonbinaryBP(g.model, controls=controls) for g in graphs]
    candidates = np.full((SHOTS, SEGMENT * 4, len(model.columns)), 255, np.uint8)
    work = np.zeros((SHOTS, SEGMENT * 4, 4), np.int64)
    elapsed = np.zeros((SHOTS, SEGMENT * 4), np.int64)
    for graph, decoder in zip(graphs, decoders, strict=True):
        decoder.decode(graph.target(syndromes[0], 0), max_iterations=1)
    for i, syndrome in enumerate(syndromes):
        for g, (graph, decoder) in enumerate(zip(graphs, decoders, strict=True)):
            for assignment in range(4):
                path = 4 * g + assignment
                # Match primary policy: on zero syndrome only global path zero runs.
                if not syndrome.any() and (segment or path):
                    continue
                t0 = time.perf_counter_ns()
                result = decoder.decode(graph.target(syndrome, assignment), max_iterations=CAP)
                elapsed[i, path] = time.perf_counter_ns() - t0
                candidates[i, path] = result.candidate
                work[i, path] = result.iterations, result.check_messages, result.variable_messages, int(result.converged)
    seal(out, {'syndromes': syndromes, 'truth': truth, 'candidates': candidates,
               'path_work': work, 'elapsed_ns': elapsed})
    atomic(receipt, {'case': case, 'family': family, 'block': block, 'segment': segment,
                     'shots': SHOTS, 'graph_first': segment * SEGMENT, 'graphs': SEGMENT,
                     'bank_sha256': digest(bank_path), 'ledger_sha256': digest(out),
                     'seed': block_seed(block_seed(26120172, case), block),
                     'timing_scope': 'warm wall clock per path including decoder call; excludes graph setup, selection, transfers and scoring'})
    print(f'finished {case}/{family}/{block}/{segment}', flush=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=('prepare', 'work'))
    p.add_argument('root', type=Path)
    p.add_argument('arg')
    a = p.parse_args()
    if a.command == 'prepare':
        prepare(a.root.resolve(), Path(a.arg).resolve())
    else:
        run(a.root.resolve(), int(a.arg))
