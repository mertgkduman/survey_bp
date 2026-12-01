from pathlib import Path
import hashlib

import pytest

from bp_registry.research.campaign_summaries import build_campaign_summaries


ROOT = Path(__file__).resolve().parents[2]


def test_reviewed_studies_keep_counts_intervals_and_snapshot_status():
    data = build_campaign_summaries(ROOT)
    assert data['schema_version'] == 1
    studies = {s['id']: s for s in data['studies']}
    assert {k: len(s['rows']) for k, s in studies.items()} == {
        'asced-paired': 28, 'gb126-finite-bias': 8, 'soft-asced': 140,
        'advanced-tuning': 11, 'tinelli-tuned-100': 84,
        'tinelli-asced-100': 56, 'tinelli-deep-400-interim': 96,
        'circuit-asced-runtime': 96, 'bb70-affine-weights': 3,
        'gb126-refinement-holdout': 3, 'gb126-refinement-convergence': 2,
    }
    assert all((ROOT / s['report']).is_file() for s in studies.values())
    for study in studies.values():
        assert hashlib.sha256((ROOT / study['source']).read_bytes()).hexdigest() == study['source_sha256']
    rows = studies['soft-asced']['rows']
    assert len({(r['code'], r['p'], r['method'], r['reference']) for r in rows}) == len(rows)
    for code in {r['code'] for r in rows}:
        assert len({r['reference'] for r in rows if r['code'] == code}) == 1
    for row in studies['asced-paired']['rows']:
        for arm in ('zero', 'regular'):
            assert row[f'{arm}_ler'] == pytest.approx(row[f'{arm}_errors'] / row[f'{arm}_shots'])
            assert row[f'{arm}_ci95_low'] <= row[f'{arm}_ler'] <= row[f'{arm}_ci95_high']
        assert row['paired_shots'] <= min(row['zero_shots'], row['regular_shots'])
    assert 'interim' in studies['tinelli-deep-400-interim']['status'].lower()
    for row in studies['tinelli-deep-400-interim']['rows']:
        assert row['status'] == 'complete'
        assert row['logical_error_rate'] == pytest.approx(row['logical_errors'] / row['shots'])
        assert row['block_failures'] >= row['logical_errors']


def test_missing_values_and_zero_failure_uncertainty_survive():
    studies = {s['id']: s for s in build_campaign_summaries(ROOT)['studies']}
    zero = next(row for row in studies['soft-asced']['rows'] if row['errors'] == 0)
    assert zero['ler'] == 0
    assert zero['ci95'][1] > 0
    assert zero['type_i_fraction'] is None
    paired = studies['asced-paired']['rows']
    assert any(row['paper_ler'] is None for row in paired)
