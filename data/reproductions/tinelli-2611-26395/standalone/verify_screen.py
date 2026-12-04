"""Independently replay the completed screen with the rank-gated auditor."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import hashlib
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from audit import audit_case
from standalone_report import publish


def load_csv(path):
    with path.open(newline='') as f:
        return list(csv.DictReader(f))


def run(root, workers):
    design = json.loads((root / 'screen-design.json').read_text())
    identities = {(int(r['case']), r['arm']) for r in design}
    with (root / 'selection.csv').open(newline='') as f:
        selections = {int(r['case']): r for r in csv.DictReader(f)}
    cases = sorted({c for c, _ in identities})
    if cases != [3, 8, 13]:
        raise ValueError('screen anchor cases changed')
    tasks = [(root, 'screen', case, [arm for c, arm in identities if c == case], selections[case]) for case in cases]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        records = {key: value for part in pool.map(audit_case, tasks) for key, value in part.items()}
    with TemporaryDirectory(prefix='nbdem-rank-audit-') as tmp:
        stage = Path(tmp)
        for name in ('screen-design.json', 'expected-candidates.json'):
            shutil.copy2(root / name, stage / name)
        publish(stage, 'screen', records)
        expected_choices = load_csv(root / 'choices.csv')
        if load_csv(stage / 'choices.csv') != expected_choices:
            raise ValueError('rank-audited choices differ from frozen choices')
        original = load_csv(root / 'screen-audit.csv')
        current = load_csv(stage / 'screen-audit.csv')
        fields = ('case', 'code', 'p', 'view', 'family', 'arm', 'baseline', 'control', 'shots',
                  'logical_errors', 'detector_failures', 'block_failures', 'iterations', 'message_ops')
        if len(original) != len(current) or any(any(a.get(k) != b.get(k) for k in fields)
                                                for a, b in zip(original, current, strict=True)):
            raise ValueError('rank-audited scientific counters differ from frozen audit')
        digest = hashlib.sha256((stage / 'choices.csv').read_bytes()).hexdigest()
        summary = dict(status='passed', cases=cases, arms=len(identities), design_rows=len(design),
                       shots_per_arm=256, rank_gate='independent packed-integer GF(2) elimination',
                       frozen_choices_sha256=digest,
                       auditor_sha256=hashlib.sha256(Path(__file__).with_name('audit.py').read_bytes()).hexdigest())
        path = root / 'screen-rank-verification.json'
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(summary, indent=2) + '\n')
        temp.replace(path)
        print(json.dumps(summary), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--workers', type=int, default=3)
    args = parser.parse_args()
    run(args.root.resolve(), args.workers)
