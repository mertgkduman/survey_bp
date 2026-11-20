"""Audit the completed GPU grid and export one CPU/GPU comparison row per point."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from functools import partial
import json
from pathlib import Path

from verify import verify


def audit_point(root, baseline, kernel, alternates, point):
    point_id = point['point_id']
    path = root / 'points' / f'{point_id:03d}.json'
    if not path.is_file():
        return None
    receipt = json.loads(path.read_text())
    identity = receipt['kernel_sha256']
    supported = identity == kernel or (identity in alternates and receipt.get('ensemble_executor') == 'cuda'
                                       and receipt.get('ensemble_executor_sha256') == alternates[identity])
    if not supported or receipt['point_id'] != point_id or not receipt['full_point']:
        raise ValueError(f'Wrong CUDA evidence identity for point {point_id}')
    row = verify(baseline, path)
    if row['shots'] != point['shots']:
        raise ValueError(f'Wrong retained sample count for point {point_id}')
    row['figure'] = point['figure']
    row['ensemble_executor'] = receipt.get('ensemble_executor', 'host')
    for backend in ('cpu', 'gpu'):
        type_i, type_ii = row.pop(f'{backend}_failures')
        failures = type_i + type_ii
        row[f'{backend}_type_i'] = type_i
        row[f'{backend}_type_ii'] = type_ii
        row[f'{backend}_block_ler'] = failures / row['shots']
        row[f'{backend}_type_i_fraction'] = type_i / failures if failures else None
    row.update({f'{name}_differences': count for name, count in row.pop('differences').items()})
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('--workers', type=int, default=1)
    args = parser.parse_args()
    design = json.loads((args.root / 'grid-design.json').read_text())
    audit = partial(audit_point, args.root, args.baseline, design['kernel_sha256'], design.get('alternate_executors', {}))
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(audit, design['selected']))
    pending = [point['point_id'] for point, result in zip(design['selected'], results, strict=True) if result is None]
    rows = [result for result in results if result is not None]
    totals = {'points': len(rows), 'expected_points': len(results), 'pending_point_ids': pending,
              'shots': sum(row['shots'] for row in rows),
              'outcome_differences': sum(row['outcome_differences'] for row in rows),
              'changed_corrections': sum(row['changed_corrections'] for row in rows),
              'cpu_only_failures': sum(row['cpu_only_failures'] for row in rows),
              'gpu_only_failures': sum(row['gpu_only_failures'] for row in rows),
              'points_with_field_differences': [row['id'] for row in rows if any(
                  value for key, value in row.items() if key.endswith('_differences'))]}
    if rows:
        path = args.root / 'comparison.tmp'
        with path.open('w', newline='') as stream:
            headers = list(dict.fromkeys(key for row in rows for key in row))
            writer = csv.DictWriter(stream, fieldnames=headers)
            writer.writeheader()
            writer.writerows(rows)
        path.replace(args.root / 'comparison.csv')
    path = args.root / 'coverage.tmp'
    path.write_text(json.dumps(totals, indent=2) + '\n')
    path.replace(args.root / 'coverage.json')
    print(json.dumps(totals, indent=2))


if __name__ == '__main__':
    main()
