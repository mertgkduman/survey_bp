"""Select affine policies from complete, independently audited screening rows.

Expected JSON is a list of {code, view, family, arm} identities, one per
candidate. The input audit CSV must have exactly those candidate identities
with phase=screen, status=audited, and integer shots, logical_errors,
block_failures, and message_ops. Controls must not appear in that CSV.
"""

import argparse
import csv
import json
from pathlib import Path

KEY = ('code', 'view', 'family', 'arm')
GROUP = KEY[:3]
METRICS = ('shots', 'logical_errors', 'block_failures', 'message_ops')


def identity(row):
    if any(not isinstance(row.get(k), str) or not row[k] for k in KEY):
        raise ValueError(f'invalid identity: {row}')
    return tuple(row[k] for k in KEY)


def select(expected, rows, shots):
    if shots <= 0:
        raise ValueError('shots must be positive')
    expected_keys = [identity(x) for x in expected]
    if not expected_keys or len(expected_keys) != len(set(expected_keys)):
        raise ValueError('expected identities empty or duplicated')
    indexed = {}
    for row in rows:
        key = identity(row)
        if key in indexed:
            raise ValueError(f'duplicate screening candidate: {key}')
        if row.get('phase') != 'screen' or row.get('status') != 'audited':
            raise ValueError(f'candidate is not an audited screen: {key}')
        try:
            values = {k: int(row[k]) for k in METRICS}
        except (KeyError, ValueError, TypeError) as exc:
            raise ValueError(f'invalid metric for {key}') from exc
        if (values['shots'] != shots or values['logical_errors'] < 0 or
            values['logical_errors'] > values['block_failures'] or
            values['block_failures'] > shots or values['message_ops'] < 0):
            raise ValueError(f'invalid counts or incomplete denominator for {key}')
        indexed[key] = values
    if set(indexed) != set(expected_keys):
        raise ValueError(f'candidate set mismatch; missing={sorted(set(expected_keys)-set(indexed))}, '
                         f'extra={sorted(set(indexed)-set(expected_keys))}')
    groups = {}
    for key, values in indexed.items():
        groups.setdefault(key[:3], []).append((key, values))
    choices, ranking = [], []
    for group, candidates in sorted(groups.items()):
        candidates.sort(key=lambda item: (item[1]['logical_errors'], item[1]['block_failures'],
                                          item[1]['message_ops'], item[0][3]))
        for rank, (key, values) in enumerate(candidates, 1):
            ranking.append(dict(zip(KEY, key)) | {'rank': rank} | values)
        choices.append(dict(zip(KEY, candidates[0][0])))
    return choices, ranking


def write_csv(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    with temp.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, type=Path, help='audited screening CSV')
    parser.add_argument('--expected', required=True, type=Path, help='JSON list of exact candidate identities')
    parser.add_argument('--output', required=True, type=Path, help='choices CSV')
    parser.add_argument('--shots', type=int, default=256)
    args = parser.parse_args()
    expected = json.loads(args.expected.read_text())
    if not isinstance(expected, list):
        raise ValueError('expected JSON must be a list')
    with args.input.open(newline='') as f:
        rows = list(csv.DictReader(f))
    choices, ranking = select(expected, rows, args.shots)
    write_csv(args.output, KEY, choices)
    write_csv(args.output.with_name(args.output.stem + '-ranking.csv'),
              (*KEY, 'rank', *METRICS), ranking)
    print(f'{len(choices)} selected groups from {len(ranking)} audited candidates')


if __name__ == '__main__':
    main()
