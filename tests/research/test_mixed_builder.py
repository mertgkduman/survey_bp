"""Exercise mixed-alphabet circuit construction, scoring and portable evidence."""
import json
import shutil
from pathlib import Path

import pytest

stim = pytest.importorskip('stim')
pytest.importorskip('numba')
from bp_registry.research.contracts import validate_experiment
from bp_registry.research.runner import run_experiment
from bp_registry.research.results import normalize_result_directory
from bp_registry.research.export import export_package


@pytest.mark.skipif(shutil.which('c++') is None, reason='requires C++20 compiler')
def test_mixed_surface_circuit_evidence_and_package(tmp_path):
    spec = json.loads(Path('research/examples/circuit.json').read_text())
    spec['id'] = 'mixed-surface-smoke'
    spec['problem']['circuit']['text'] = str(stim.Circuit.generated(
        'surface_code:rotated_memory_z', distance=3, rounds=3,
        after_clifford_depolarization=0.01, before_measure_flip_probability=0.01,
        after_reset_flip_probability=0.01))
    spec['decoder'] = {'family':'circuit_mixed_dem_bp', 'implementation':'compiled_nonbinary',
        'rule':'spa', 'numerical_profile':'mixed-dem-spa-f64-v1', 'schedule':'flooding',
        'max_iterations':3, 'tie_break':'zero'}
    spec['sampling']['shots'] = spec['budgets']['max_shots'] = 4
    spec = validate_experiment(spec)
    output = tmp_path / 'run'
    result = run_experiment(spec, output=output)
    events = [json.loads(line) for line in (output / 'events.jsonl').read_text().splitlines()]
    assert len(events) == result['rows'][0]['n'] == 4
    assert all(e['family'] == 'circuit_mixed_dem_bp' and e['outcome'] == ('observable_failure' if e['observable_failure'] else 'observable_success') and e['block_failure'] == (not e['detector_fit'] or e['observable_failure']) for e in events)
    assert any(not e['detector_fit'] and not e['observable_failure'] and e['block_failure'] and e['outcome'] == 'observable_success' for e in events)
    assert result['rows'][0]['block_failures'] == sum(e['block_failure'] for e in events)
    assert result['rows'][0]['detector_inconsistent_shots'] == sum(e['detector_inconsistent'] for e in events)
    assert sum(e['type_i'] for e in events) == result['rows'][0]['type_i']
    assert sum(e['type_ii'] for e in events) == result['rows'][0]['type_ii']
    assert result['effective_configuration']['resolved_circuit_rate_points'][0]['graphs']['ranks'][1:] != [0, 0, 0]
    assert normalize_result_directory(output)['import_manifest']['experiment_id'] == result['experiment_id']
    assert export_package(spec, tmp_path / 'experiment.zip').is_file()
    bad = dict(spec['decoder'], rule='min_sum')
    with pytest.raises(ValueError, match='mixed DEM'):
        validate_experiment(dict(spec, decoder=bad))


@pytest.mark.skipif(shutil.which('c++') is None, reason='requires C++20 compiler')
@pytest.mark.parametrize('affine_rows', [None, 1, 2])
def test_grouped_min_sum_and_affine_decoder_preserve_work_and_import(tmp_path, affine_rows):
    spec = json.loads(Path('research/examples/mixed-circuit.json').read_text())
    spec['id'] = f'grouped-min-sum-{affine_rows}'
    spec['decoder'].update(
        rule='min_sum', numerical_profile='mixed-dem-min-sum-f64-v1',
        mixed_controls={'damping': 0.15, 'alpha': 0.8, 'beta': 0.1},
        max_iterations=8)
    spec['budgets']['max_iterations'] = 8
    spec['sampling']['shots'] = 4
    if affine_rows is not None:
        spec['decoder']['asced'] = {'affine_rows': affine_rows, 'row_weight': 1, 'extra_checks': 2}
    output = tmp_path / 'result'
    result = run_experiment(validate_experiment(spec), output=output)
    events = [json.loads(line) for line in (output / 'events.jsonl').read_text().splitlines()]
    assert normalize_result_directory(output)['import_manifest']['experiment_id'] == result['experiment_id']
    assert result['effective_configuration']['numerical_profile']['controls']['alpha'] == 0.8
    assert all(event['iterations'] <= 8 and event['work_units']['value'] == event['iterations'] for event in events)
    if affine_rows is not None:
        assert all(sum(path['sweeps'] for path in event['affine_paths']) == event['iterations'] for event in events)
        assert all(len(event['affine_paths']) in (1, 2 ** affine_rows) for event in events)
        assert all(event['block_failure'] == (not event['detector_fit'] or event['observable_failure']) for event in events)
