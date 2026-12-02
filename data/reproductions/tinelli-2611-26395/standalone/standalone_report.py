"""Produce fixed-cohort mixed-DEM summaries and paired comparisons."""

import csv
import json
from pathlib import Path

import numpy as np

from audit_core import binomial_interval, paired_stats
from select_arms import select, write_csv


def publish(root, phase, records):
    """Publish audited per-shot records keyed by (case, arm).

    Every record has logical, detector, block, iterations, message_ops and
    elapsed_ns arrays, plus one common-bank digest. No provisional rows are
    admitted. The runner and audit own replay and receipt verification.
    """
    root = Path(root)
    design = json.loads((root / f'{phase}-design.json').read_text())
    if not design:
        raise ValueError('empty design')
    expected = {(int(r['case']), r['arm']) for r in design}
    if set(records) != expected:
        raise ValueError('record identities differ from frozen design')
    n = {'screen': 256, 'confirm': 1024}[phase]
    for row in design:
        key = (int(row['case']), row['arm'])
        base = (int(row['case']), row['baseline'])
        if base not in records or records[base]['bank'] != records[key]['bank']:
            raise ValueError(f'comparison bank mismatch: {key}')
        for field in ('logical', 'detector', 'block', 'iterations', 'message_ops', 'elapsed_ns'):
            if np.asarray(records[key][field]).shape != (n,):
                raise ValueError(f'incomplete {field} for {key}')
    summaries, pairs = [], []
    for row in design:
        key = (int(row['case']), row['arm'])
        record = records[key]
        base = records[(key[0], row['baseline'])]
        item = dict(row) | {'phase': phase, 'status': 'audited', 'shots': n}
        for label, field in (('logical_errors', 'logical'), ('detector_failures', 'detector'),
                             ('block_failures', 'block')):
            count = int(np.count_nonzero(record[field]))
            low, high = binomial_interval(count, n)
            item.update({label: count, label + '_rate': count / n,
                         label + '_low95': low, label + '_high95': high})
        item['iterations'] = int(np.sum(record['iterations'], dtype=np.int64))
        item['message_ops'] = int(np.sum(record['message_ops'], dtype=np.int64))
        item['mean_wall_ms'] = float(np.mean(record['elapsed_ns']) / 1e6)
        summaries.append(item)
        if not row['control']:
            pair = dict(row) | {'phase': phase, 'shots': n, 'comparison': 'affine_vs_same_family_control'}
            for field in ('logical', 'detector', 'block'):
                for name, value in paired_stats(base[field], record[field]).items():
                    pair[field + '_' + name] = value
            pair['baseline_mean_wall_ms'] = float(np.mean(base['elapsed_ns']) / 1e6)
            pair['candidate_mean_wall_ms'] = item['mean_wall_ms']
            pair['baseline_message_ops'] = int(np.sum(base['message_ops'], dtype=np.int64))
            pair['candidate_message_ops'] = item['message_ops']
            pairs.append(pair)
    # Compare overcomplete and original single-path controls at matching depth.
    controls = {(int(r['case']), r['view'], r['family']): r for r in design if r['control']}
    for (case, view, family), row in sorted(controls.items()):
        if family != 'obp':
            continue
        reference = controls.get((case, view, 'bp'))
        if reference is None:
            raise ValueError('missing matched BP control for OBP comparison')
        candidate = records[(case, row['arm'])]
        base = records[(case, reference['arm'])]
        if candidate['bank'] != base['bank']:
            raise ValueError('BP and OBP bank mismatch')
        pair = dict(row) | {'baseline': reference['arm'], 'phase': phase, 'shots': n,
                            'comparison': 'obp_vs_bp_control'}
        for field in ('logical', 'detector', 'block'):
            for name, value in paired_stats(base[field], candidate[field]).items():
                pair[field + '_' + name] = value
        pair['baseline_mean_wall_ms'] = float(np.mean(base['elapsed_ns']) / 1e6)
        pair['candidate_mean_wall_ms'] = float(np.mean(candidate['elapsed_ns']) / 1e6)
        pair['baseline_message_ops'] = int(np.sum(base['message_ops'], dtype=np.int64))
        pair['candidate_message_ops'] = int(np.sum(candidate['message_ops'], dtype=np.int64))
        pairs.append(pair)
    write_csv(root / f'{phase}-audit.csv', list(summaries[0]), summaries)
    if pairs:
        write_csv(root / f'{phase}-pairs.csv', list(pairs[0]), pairs)
    if phase == 'screen':
        candidates = [r for r in summaries if not r['control']]
        path = root / 'screen-candidates.csv'
        write_csv(path, list(candidates[0]), candidates)
        expected_candidates = json.loads((root / 'expected-candidates.json').read_text())
        choices, ranking = select(expected_candidates, candidates, n)
        # Do not silently replace a choice once confirmation has been designed.
        if (root / 'confirm-design.json').exists():
            with (root / 'choices.csv').open(newline='') as f:
                if list(csv.DictReader(f)) != choices:
                    raise ValueError('re-audit choices differ from frozen confirmation selection')
        else:
            write_csv(root / 'choices.csv', ('code', 'view', 'family', 'arm'), choices)
        write_csv(root / 'choices-ranking.csv',
                  ('code', 'view', 'family', 'arm', 'rank', 'shots', 'logical_errors',
                   'block_failures', 'message_ops'), ranking)
