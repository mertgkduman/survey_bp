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
BP_CORE_ARMS = {'source_100', 'tuned'}
ARMS = {
 PAIRED: {'source_100': 'Source BP · d=0', 'tuned': 'Tuned BP · settings vary by rate'},
 'grid': {'binary_bp':'Binary BP', 'mixed_bp':'Mixed-alphabet BP', 'binary_osd':'Binary BP + OSD-CS-7', 'mixed_osd':'Mixed-alphabet BP + OSD-CS-7'},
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


def verify_bp_core_pairs(rows: list[dict]) -> None:
    pairs = defaultdict(list)
    for row in rows:
        if row['arm'] not in BP_CORE_ARMS:
            continue
        key = (row['code'], float(row['p']))
        n, original, continuation = (int(row[k]) for k in ('shots', 'original_shots', 'continuation_shots'))
        if (row['logical_target'] != 'reached' or not 10 <= int(row['logical_errors']) <= int(row['failures']) <= n
                or original != 4096 or continuation < 0 or n != original + continuation
                or any(int(row[k]) for k in ('osd_calls', 'osd_candidates'))):
            raise ValueError(f'Incomplete Tinelli BP-core measurement for {key}, {row["arm"]}')
        pairs[key].append((row['arm'], n, continuation))
    if len(pairs) != 14 or any(
            len(pair) != 2 or {arm for arm, _, _ in pair} != BP_CORE_ARMS or pair[0][1:] != pair[1][1:]
            for pair in pairs.values()):
        raise ValueError('Tinelli BP-core comparison needs two matched arms at each of the 14 rates')


def add_tinelli_results(catalog: dict, root: Path, asset) -> None:
    reports = [
        ('BB72-TEN-ERRORS.md', 'BB72 results through K=256'),
        ('RESULTS.md', 'Standalone fixed-shot comparisons'),
        ('FACTORIAL-RESULTS.md', 'Path allocation · 370 measurements'),
    ]
    catalog['papers'].append({'paper_id': PAPER, 'title': 'Non-Binary Detector Error Models',
        'identity': 'arXiv:2611.26395v1', 'kind': 'paper', 'source_url': 'https://arxiv.org/abs/2611.26395v1',
        'evidence_path': f'{BASE}/README.md',
        'result_reports': [asset(root, f'{BASE}/standalone/{path}', label=label, kind='report')
                           for path, label in reports]})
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
        if tag == 'tuned':
            verify_bp_core_pairs(rows)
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
            if tag == 'tuned' and arm in BP_CORE_ARMS:
                metadata['original_shots'] = int(row['original_shots'])
                metadata['bp_controls'] = json.loads(row['controls'])
                metadata['logical_observation'] = {
                    'rate': float(row['logical_error_rate']),
                    'ci_low': float(row['logical_error_low']),
                    'ci_high': float(row['logical_error_high']),
                }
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
            if tag != 'deep' and 'detector_failures' in metadata:
                point['type_i'] = metadata['detector_failures']
                point['type_ii'] = failures - point['type_i']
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
        assets = [asset(root, path, label='Audited results', kind='csv'),
                  asset(root, f'{BASE}/{report}', label='Study report', kind='report')]
        if tag == PAIRED:
            assets.extend([
                asset(root, f'{BASE}/followup/tuned-audit.json', label='Audit receipt', kind='receipt'),
                asset(root, f'{BASE}/followup/selection.csv', label='Frozen BP settings', kind='csv'),
            ])
        if tag == 'tuned':
            assets.extend([
                asset(root, f'{BASE}/followup/tuned-audit.csv', label='Original 4,096-shot results', kind='csv'),
                asset(root, f'{BASE}/followup/selection.csv', label='Frozen BP settings', kind='csv'),
            ])
        catalog['datasets'].append({'dataset_id':dataset, 'label':title, 'paper_id':PAPER, 'evidence_status':status, 'source_path':path, 'points':[point for points in groups.values() for point in points], 'assets':assets, 'caveat':'Audited retained circuit-memory results.'})
    add_bb72_width_results(catalog, root, asset)
    add_bb72_pbit_reference(catalog, root, asset)


def add_bb72_width_results(catalog: dict, root: Path, asset) -> None:
    base = f'{BASE}/standalone'
    _add_bb72_width_cohort(catalog, root, asset, 'tinelli-bb72-ten', 10,
                           f'{base}/bb72-ten-errors.csv', f'{base}/bb72-ten-receipt.json')
    _add_bb72_width_cohort(catalog, root, asset, 'tinelli-bb72-width50', 50,
                           f'{base}/bb72-width50-audited.csv', f'{base}/bb72-width50-audited.json')


def _add_bb72_width_cohort(catalog: dict, root: Path, asset, dataset: str, target: int,
                           path: str, receipt_path: str) -> None:
    table = root / path
    receipt = json.loads((root / receipt_path).read_text())
    if receipt['status'] != 'passed' or receipt['csv_sha256'] != sha256(table.read_bytes()).hexdigest():
        raise ValueError('BB72 width results do not match their audit receipt')
    with table.open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    widths = (1, 4, 8, 16, 32, 64, 128, 256)
    all_rates = (.0003, .0005, .001, .002)
    rates = tuple(sorted({float(row['p']) for row in rows}))
    if target == 10 and rates != all_rates:
        raise ValueError('BB72 ten-error cohort requires all circuit rates')
    if target == 50:
        audited_cases = {str(all_rates.index(rate)) for rate in rates}
        if (not audited_cases or receipt['target'] != target or receipt['rows'] != len(rows)
                or receipt['cases'].keys() != audited_cases
                or any(len(lanes) != 32 for lanes in receipt['cases'].values())):
            raise ValueError('BB72 50-error cohort does not bind every retained rate to its audit')
    expected = {(width, rate) for width in widths for rate in rates}
    if len(rows) != len(expected) or {(int(row['k']), float(row['p'])) for row in rows} != expected or any(
            row['status'] != 'audited' or not target <= int(row['logical_errors']) <= int(row['conditional_shots'])
            for row in rows):
        raise ValueError('BB72 width results are incomplete')
    for rate in rates:
        denominators = {int(row['conditional_shots']) for row in rows if float(row['p']) == rate}
        if len(denominators) != 1:
            raise ValueError(f'BB72 widths do not share the same shots at p={rate:g}')
    work_path = f'{BASE}/standalone/bb72-ten-work.csv'
    work_receipt = f'{BASE}/standalone/bb72-ten-work.json'
    work = {}
    if target == 10 and (root / work_path).is_file():
        measured = json.loads((root / work_receipt).read_text())
        if (measured['status'] != 'passed' or measured['source_table_sha256'] != receipt['csv_sha256']
                or measured['work_table_sha256'] != sha256((root / work_path).read_bytes()).hexdigest()):
            raise ValueError('BB72 work table does not match the audited result')
        with (root / work_path).open(newline='') as stream:
            work_rows = list(csv.DictReader(stream))
        work = {(int(row['k']), float(row['p'])): row for row in work_rows}
        if len(work_rows) != len(rows) or work.keys() != expected:
            raise ValueError('BB72 work table has incomplete or duplicated points')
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
            rate, n = float(row['p']), int(row['conditional_shots'])
            logical, detector, block = (int(row[k]) for k in ('logical_errors', 'detector_errors', 'block_errors'))
            type_ii = block - detector
            if not 0 <= type_ii <= logical <= block <= n:
                raise ValueError('inconsistent BB72 logical and detector error counts')
            measured = work.get((width, rate))
            if measured and int(measured['conditional_shots']) != n:
                raise ValueError('BB72 work used a different conditional sample')
            mean_sweeps = row.get('mean_sweeps') or (measured and measured['mean_sweeps'])
            points.append({'x':rate, 'y':float(row['logical_rate']),
                'n':n, 'failures':logical,
                'ci_low':float(row['logical_lo95']), 'ci_high':float(row['logical_hi95']),
                'status':'complete', 'metric':'Logical observation error rate', 'mean_work':None,
                'work_unit':None, 'type_i':logical-type_ii, 'type_ii':type_ii,
                'mean_iterations':float(mean_sweeps) if mean_sweeps is not None else None, 'mean_seconds':None,
                'metadata':{'source_evidence_path':path, 'metric':'Logical observation error rate',
                    'logical_errors':logical, 'logical_target':'reached',
                    'block_observation':{'y':float(row['block_rate']), 'ci_low':float(row['block_lo95']),
                        'ci_high':float(row['block_hi95']), 'failures':block, 'type_i':detector, 'type_ii':type_ii},
                    'denominator_definition':'representative shots conditioned on at least two faults',
                    'uncertainty_method':'pointwise 95% confidence sequences with exact zero- and one-fault contributions',
                    'cohort_kind':dataset}})
        all_points.extend(points)
        catalog['result_series'].append({'dataset_id':dataset, 'code_id':CODES['bb72'], 'circuit_id':CODES['bb72'],
            'decoder_id':did, 'source_decoder_id':arm, 'label':label, 'channel_kind':'embedded_circuit',
            'points':points, 'series_id':f'{dataset}-bb72-{arm}'})
    if target == 50:
        catalog['datasets'].append({'dataset_id':dataset, 'label':'Tuned BB72 aSCED · 50 logical errors',
            'paper_id':PAPER, 'evidence_status':'controlled_comparison', 'source_path':path, 'points':all_points,
            'assets':[asset(root,path,label='Audited results',kind='csv'),
                      asset(root,receipt_path,label='Audit receipt',kind='receipt')],
            'caveat':'Only rates that passed the 50-logical-error audit are included.'})
        return
    catalog['datasets'].append({'dataset_id':dataset, 'label':'Tuned BB72 aSCED · ten logical errors',
        'paper_id':PAPER, 'evidence_status':'controlled_comparison', 'source_path':path, 'points':all_points,
        'assets':[asset(root,path,label='Audited results',kind='csv'),
                  asset(root,receipt_path,label='Audit receipt',kind='receipt'),
                  asset(root,f'{BASE}/standalone/BB72-TEN-ERRORS.md',label='Study report',kind='report'),
                  asset(root,f'{BASE}/standalone/bb72-ten-paired.csv',label='Paired differences',kind='csv'),
                  asset(root,f'{BASE}/standalone/BB72-TEN-ERRORS-PROTOCOL.md',label='Replay protocol',kind='report')],
        'caveat':'Paired representative multiple-fault draws with exact zero- and one-fault contributions.'})
    if work:
        catalog['datasets'][-1]['assets'].extend([
            asset(root, work_path, label='Audited mean BP sweeps', kind='csv'),
            asset(root, work_receipt, label='Sweep audit receipt', kind='receipt'),
        ])


BB72_PBIT_DATASET = 'tinelli-bb72-pbit-reference'
BB72_PBIT_CIRCUIT = 'bb72-pbit-fig2a'
BB72_PBIT_LABELS = {
    'bp-osd': 'BP+OSD', 'relay-bp': 'Relay-BP', 'cascade': 'Cascade',
    'tesseract': 'Tesseract', 'p-bit': 'p-bit decoder', 'correlated-p-bit': 'Correlated p-bit decoder',
}


def add_bb72_pbit_reference(catalog: dict, root: Path, asset) -> None:
    """Retain the supplied figure's coordinates and asymmetric error bars."""
    base = f'{BASE}/standalone'
    source_path = f'{base}/bb72-pbit-fig2a-points.csv'
    report = f'{base}/BB72-PBIT-REFERENCE.md'
    dataset = BB72_PBIT_DATASET
    circuit = BB72_PBIT_CIRCUIT
    metric = 'Logical error per logical qubit per syndrome round'
    status = 'source_reported'
    source_url = 'https://arxiv.org/html/2610.17520#S4'
    grouped = defaultdict(list)
    coordinates = set()
    with (root / source_path).open(newline='') as stream:
        for row in csv.DictReader(stream):
            decoder = row['decoder']
            percent, rate, plus, minus = (float(row[k]) for k in
                                           ('p_axis_percent', 'logical_error_rate', 'error_plus', 'error_minus'))
            if (decoder not in BB72_PBIT_LABELS or (decoder, percent) in coordinates
                    or not 0 < percent < 1 or not 0 < rate - minus <= rate <= rate + plus < 1):
                raise ValueError('Invalid or duplicated BB72 Figure 2(a) point')
            coordinates.add((decoder, percent))
            grouped[decoder].append({
                'x': percent / 100., 'y': rate, 'n': None, 'failures': None,
                'ci_low': rate - minus, 'ci_high': rate + plus, 'status': 'complete', 'metric': metric,
                'metadata': {'source_evidence_path': source_path, 'source_figure': '2a',
                             'source_url': source_url, 'metric': metric, 'source_axis_percent': percent,
                             'source_error_plus': plus, 'source_error_minus': minus,
                             'denominator_definition': 'per logical qubit per syndrome round',
                             'uncertainty_method': 'Asymmetric bars retained from the supplied figure',
                             'cohort_kind': dataset},
            })
    if [len(grouped[arm]) for arm in BB72_PBIT_LABELS] != [4, 9, 5, 10, 5, 5]:
        raise ValueError('Incomplete BB72 Figure 2(a) series')
    catalog['circuits'].append({
        'circuit_id': circuit, 'label': 'BB72 · p-bit Figure 2(a) circuit memory',
        'comparison_label': 'BB72 · p-bit Figure 2(a)',
    })
    for arm, label in BB72_PBIT_LABELS.items():
        did = f'{dataset}-{arm}'
        catalog['decoders'].append({'decoder_id': did, 'label': label, 'evidence_status': status,
                                    'configuration': {'source': source_path, 'arm': arm}})
        catalog['result_series'].append({
            'dataset_id': dataset, 'code_id': circuit, 'circuit_id': circuit, 'decoder_id': did,
            'source_decoder_id': arm, 'label': label, 'channel_kind': 'embedded_circuit',
            'points': grouped[arm], 'series_id': did,
        })
    catalog['datasets'].append({
        'dataset_id': dataset, 'label': 'p-bit Figure 2(a) · BB72 source points', 'paper_id': PAPER,
        'evidence_status': status, 'source_path': source_path, 'source_url': source_url,
        'points': [point for arm in BB72_PBIT_LABELS for point in grouped[arm]],
        'assets': [asset(root, source_path, label='Source points and error bars', kind='csv'),
                   asset(root, report, label='Figure provenance', kind='report')],
        'caveat': 'Source rates per logical qubit per syndrome round from the supplied figure.',
    })


def normalize_tinelli_optional_points(catalog: dict) -> None:
    """Mark unavailable work, runtime, and error-type data explicitly.

    Retained width-study extensions supply mean sweeps but no comparable work
    count or runtime. Figure coordinates supply neither those quantities nor
    error-type counts. Preserve every available measurement unchanged.
    """
    datasets = {'tinelli-d5-width50', 'tinelli-bb72-block50', 'tinelli-width50',
                BB72_PBIT_DATASET}
    for collection in ('datasets', 'result_series'):
        for item in catalog[collection]:
            if item['dataset_id'] not in datasets:
                continue
            for point in item['points']:
                for field in ('mean_work', 'work_unit', 'mean_seconds', 'type_i', 'type_ii'):
                    point.setdefault(field, None)
