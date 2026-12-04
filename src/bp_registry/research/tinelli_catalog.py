"""Retained Tinelli Figure 3 and separately audited follow-up cohorts."""
from collections import defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path

BASE = 'data/reproductions/tinelli-2611-26395'
PAPER = 'tinelli-2611-26395-v1'
CODES = {k: f'tinelli-{k}-memory-z' for k in ('surface', 'color', 'bb72')}
PAIRED = 'bp-core-holdout'
ARMS = {
 'grid': {'binary_bp':'Binary BP', 'mixed_bp':'Mixed-alphabet BP', 'binary_osd':'Binary BP + OSD-CS-7', 'mixed_osd':'Mixed-alphabet BP + OSD-CS-7'},
 PAIRED: {'source_100': 'Source BP · d=0', 'tuned': 'Tuned BP · settings vary by rate'},
 'tuned': {'source_100':'Source BP · 100 sweeps', 'source_99':'Source BP · 99 sweeps', 'tuned':'Tuned BP · 100 sweeps', 'source_100_osd':'Source BP + OSD · 100 sweeps', 'source_99_osd':'Source BP + OSD · 99 sweeps', 'tuned_osd':'Tuned BP + OSD · 100 sweeps'},
 'asced': {'tuned':'Tuned BP · aSCED cohort', 'overcomplete':'Overcomplete · aSCED cohort', 'asced_2x50':'aSCED 2 × 50', 'asced_4x25':'aSCED 4 × 25'},
 'deep': {'untuned_bp':'Untuned BP · 400 sweeps', 'untuned_bp_osd':'Untuned BP + OSD · 400 sweeps', 'tuned_bp':'Tuned BP · 400 sweeps', 'tuned_bp_osd':'Tuned BP + OSD · 400 sweeps', 'asced_2x200':'aSCED 2 × 200', 'asced_4x100':'aSCED 4 × 100', 'asced_2x200_osd':'aSCED 2 × 200 + OSD', 'asced_4x100_osd':'aSCED 4 × 100 + OSD'},
}


def _paired_holdout(table: Path, rows: list[dict]) -> list[dict]:
    """Bind the two 100-sweep BP-only arms to the retained confirmation audit."""
    receipt = json.loads(table.with_suffix('.json').read_text())
    if (receipt['stage'] != 'tuned' or receipt['fast'] or receipt['cases'] != list(range(14))
            or receipt['rows'] != len(rows) or receipt['table_sha256'] != sha256(table.read_bytes()).hexdigest()):
        raise ValueError('Tinelli BP holdout audit receipt does not match the table')

    def case_key(row):
        return row['code'], float(row['p'])

    with table.with_name('selection.csv').open(newline='') as stream:
        selected = {case_key(row): row for row in csv.DictReader(stream)}
    paired = [row for row in rows if row['arm'] in ARMS[PAIRED]]
    baseline = {case_key(row): row for row in paired if row['arm'] == 'source_100'}
    tuned = {case_key(row): row for row in paired if row['arm'] == 'tuned'}
    if len(paired) != 28 or len(selected) != 14 or baseline.keys() != selected.keys() or tuned.keys() != selected.keys():
        raise ValueError('Tinelli BP holdout needs two arms at each of 14 frozen settings')
    for row in paired:
        if (int(row['shots']) != 4096 or any(int(row[field]) for field in ('osd_calls', 'osd_candidates', 'osd_ns'))
                or int(row['failures']) != int(row['nonconvergence']) + int(row['logical_failures'])):
            raise ValueError('Invalid Tinelli BP-only holdout counts')
    neutral = {'cap': 100, 'rule': 'sum-product', 'damping': 0, 'alpha': 1, 'beta': 0}
    for key, source in baseline.items():
        row, setting = tuned[key], selected[key]
        controls = {field: float(setting[field]) for field in ('alpha', 'beta', 'damping')}
        controls['rule'] = setting['rule']
        if (json.loads(source['controls']) != neutral or json.loads(row['controls']) != controls
                or int(row['rescued']) - int(row['added']) != int(source['failures']) - int(row['failures'])):
            raise ValueError(f'Tinelli BP holdout pair does not match its audit or frozen settings: {key}')
    return paired


def add_tinelli_results(catalog: dict, root: Path, asset) -> None:
    catalog['papers'].append({'paper_id': PAPER, 'title': 'Non-Binary Detector Error Models', 'identity': 'arXiv:2611.26395v1', 'kind': 'paper', 'source_url': 'https://arxiv.org/abs/2611.26395v1', 'evidence_path': f'{BASE}/README.md'})
    for code, label in [('surface','Surface code d=5 · Z memory'), ('color','Color code d=5 · Z memory'), ('bb72','BB72 · Z memory')]:
        catalog['circuits'].append({'circuit_id': CODES[code], 'label': label, 'comparison_label': label})
    configs = [
      ('grid', 'figure-3-best-audited.csv', 'RESOLUTION.md', 'Tinelli Figure 3 source controls', 'canonical_adaptation'),
      (PAIRED, 'followup/tuned-audit.csv', 'followup/RESULTS.md', 'Tinelli BP-core tuning · paired holdout', 'controlled_comparison'),
      ('tuned', 'followup/tuned-resolved.csv', 'followup/RESULTS.md', 'Tinelli tuned BP · 100 sweeps', 'controlled_comparison'),
      ('asced', 'followup/asced-resolved.csv', 'followup/RESULTS.md', 'Tinelli aSCED · 100 sweeps', 'controlled_comparison'),
      ('deep', 'followup/deep-400-final.csv', 'followup/deep-400-results.md', 'Tinelli 400 sweeps', 'controlled_comparison')]
    for tag, file, report, title, status in configs:
        path=f'{BASE}/{file}'; dataset=f'tinelli-{tag}'
        with (root / path).open(newline='') as f: rows=list(csv.DictReader(f))
        if tag == PAIRED:
            rows = _paired_holdout(root / path, rows)
        groups=defaultdict(list)
        for row in rows:
            arm=row['method' if tag=='grid' else 'arm']; code=row['code']; n=int(row['shots'])
            if arm not in ARMS[tag]:
                raise ValueError(f'Unregistered Tinelli {tag} arm: {arm}')
            metric='Logical observation error rate' if tag=='deep' else 'Block failure rate'
            failures=int(row['logical_errors' if tag=='deep' else 'failures'])
            y=float(row['logical_error_rate' if tag=='deep' else 'ler'])
            metadata={'source_evidence_path':path, 'metric':metric, 'denominator_definition':'sampled Z-memory shots', 'uncertainty_method':'confidence sequence', 'cohort_kind':f'tinelli-{tag}', 'source_figure':'3' if tag=='grid' else None}
            for field in ('detector_failures','observable_failures','nonconvergence','logical_failures','detector_nonconvergence','block_failures','controls'):
                if row.get(field): metadata[field]=row[field] if field=='controls' else int(row[field])
            logical = row.get('logical_errors') or row.get('observable_failures')
            if logical:
                metadata['logical_errors'] = int(logical)
            if tag != PAIRED:
                metadata['logical_target'] = row.get('logical_target', 'reached')
            if row.get('cohort'):
                metadata['cohort'] = row['cohort']
            if row.get('continuation_shots'):
                metadata['continuation_shots'] = int(row['continuation_shots'])
            point={'x':float(row['p']), 'y':y, 'n':n, 'failures':failures, 'ci_low':float(row['ci95_low']), 'ci_high':float(row['ci95_high']), 'status':'complete', 'metric':metric, 'mean_work':None, 'work_unit':None, 'type_i':None, 'type_ii':None, 'mean_iterations':int(row['iterations'])/n, 'mean_seconds':float(row['cpu_mean_us'])*1e-6 if row.get('cpu_mean_us') else None, 'metadata':metadata}
            if tag=='grid' and row.get('paper_ler'): point['source_value']=float(row['paper_ler'])
            if tag == PAIRED:
                point['type_i'] = int(row['nonconvergence'])
                point['type_ii'] = int(row['logical_failures'])
                point['confidence_level'] = 0.95
                if arm == 'tuned':
                    metadata['paired_bp_tuning'] = {
                        'rescued': int(row['rescued']), 'added': int(row['added']),
                        'p_value': float(row['paired_pvalue']), 'controls': json.loads(row['controls']),
                    }
            groups[(code,arm)].append(point)
        for arm,label in ARMS[tag].items():
            if not any(a==arm for _,a in groups): continue
            did=f'tinelli-{tag}-{arm}'
            configuration = {'source': path, 'arm': arm}
            if tag == PAIRED:
                configuration.update(max_sweeps=100, postprocessing='none')
            catalog['decoders'].append({'decoder_id':did, 'label':label, 'evidence_status':status, 'configuration':configuration})
        for (code,arm), points in groups.items():
            did=f'tinelli-{tag}-{arm}'
            catalog['result_series'].append({'dataset_id':dataset, 'code_id':CODES[code], 'circuit_id':CODES[code], 'decoder_id':did, 'source_decoder_id':arm, 'label':ARMS[tag][arm], 'channel_kind':'embedded_circuit', 'points':points, 'series_id':f'{dataset}-{code}-{arm}'})
        assets = [asset(root,path,label='Audited results',kind='csv'),
                  asset(root,f'{BASE}/{report}',label='Study report',kind='report')]
        if tag == PAIRED:
            assets.extend([
                asset(root, f'{BASE}/followup/tuned-audit.json', label='Audit receipt', kind='receipt'),
                asset(root, f'{BASE}/followup/selection.csv', label='Frozen BP settings', kind='csv'),
            ])
        catalog['datasets'].append({'dataset_id':dataset, 'label':title, 'paper_id':PAPER, 'evidence_status':status, 'source_path':path, 'points':[point for points in groups.values() for point in points], 'assets':assets, 'caveat':'Audited retained circuit-memory results.'})
    add_bb72_width_results(catalog, root, asset)


def add_bb72_width_results(catalog: dict, root: Path, asset) -> None:
    path = f'{BASE}/standalone/bb72-ten-errors.csv'
    receipt_path = f'{BASE}/standalone/bb72-ten-receipt.json'
    table = root / path
    receipt = json.loads((root / receipt_path).read_text())
    if receipt['status'] != 'passed' or receipt['csv_sha256'] != sha256(table.read_bytes()).hexdigest():
        raise ValueError('BB72 width results do not match their audit receipt')
    with table.open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    widths = (1, 4, 8, 16, 32, 64, 128, 256)
    expected = {(width, rate) for width in widths for rate in (.0003, .0005, .001, .002)}
    if len(rows) != len(expected) or {(int(row['k']), float(row['p'])) for row in rows} != expected or any(
            row['status'] != 'audited' or int(row['logical_errors']) < 10 for row in rows):
        raise ValueError('BB72 width results are incomplete')
    dataset = 'tinelli-bb72-ten'
    all_points = []
    for width in widths:
        arm = f'k{width}'
        label = 'Tuned mixed BP · 32 sweeps' if width == 1 else f'Tuned aSCED K={width} · 32 sweeps/path'
        did = f'{dataset}-{arm}'
        catalog['decoders'].append({'decoder_id':did, 'label':label, 'evidence_status':'controlled_comparison',
                                    'configuration':{'source':path, 'k':width, 'max_sweeps':32, 'postprocessing':'none'}})
        points = []
        for row in rows:
            if int(row['k']) != width:
                continue
            points.append({'x':float(row['p']), 'y':float(row['logical_rate']),
                'n':int(row['conditional_shots']), 'failures':int(row['logical_errors']),
                'ci_low':float(row['logical_lo95']), 'ci_high':float(row['logical_hi95']),
                'status':'complete', 'metric':'Logical observation error rate', 'mean_work':None,
                'work_unit':None, 'type_i':None, 'type_ii':None, 'mean_iterations':None, 'mean_seconds':None,
                'metadata':{'source_evidence_path':path, 'metric':'Logical observation error rate',
                    'logical_errors':int(row['logical_errors']), 'logical_target':'reached',
                    'denominator_definition':'representative shots conditioned on at least two faults',
                    'uncertainty_method':'pointwise 95% confidence sequences with exact zero- and one-fault contributions',
                    'cohort_kind':dataset}})
        all_points.extend(points)
        catalog['result_series'].append({'dataset_id':dataset, 'code_id':CODES['bb72'], 'circuit_id':CODES['bb72'],
            'decoder_id':did, 'source_decoder_id':arm, 'label':label, 'channel_kind':'embedded_circuit',
            'points':points, 'series_id':f'{dataset}-bb72-{arm}'})
    catalog['datasets'].append({'dataset_id':dataset, 'label':'Tuned BB72 aSCED · ten logical errors',
        'paper_id':PAPER, 'evidence_status':'controlled_comparison', 'source_path':path, 'points':all_points,
        'assets':[asset(root,path,label='Audited results',kind='csv'),
                  asset(root,receipt_path,label='Audit receipt',kind='receipt'),
                  asset(root,f'{BASE}/standalone/BB72-TEN-ERRORS.md',label='Study report',kind='report')],
        'caveat':'Paired representative multiple-fault draws with exact zero- and one-fault contributions.'})
