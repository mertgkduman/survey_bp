"""Publish compact, source-backed snapshots of reviewed research campaigns.

Only committed summary tables are needed; the raw HPC shot archives are not.
Empty CSV cells stay null. Numerical counts and estimates remain numbers so
consumers can chart them without interpreting display strings.
"""
from __future__ import annotations

import ast
import csv
import hashlib
import io
import math
from pathlib import Path

_BASE = 'data/reproductions/'


def _value(value: str):
    if not value:
        return None
    if value.startswith('['):
        try:
            return ast.literal_eval(value)
        except (ValueError, SyntaxError):
            return value
    try:
        if value.strip().isdigit() or (value.startswith('-') and value[1:].isdigit()):
            return int(value)
        number = float(value)
        return number if math.isfinite(number) else value
    except ValueError:
        return value


def _study(root, *, id, title, description, status, report, source, fields):
    source_bytes = (root / _BASE / source).read_bytes()
    rows = [{key: _value(value) for key, value in row.items()}
            for row in csv.DictReader(io.StringIO(source_bytes.decode('utf-8'), newline=''))]
    if not rows or any(field not in rows[0] for field in fields):
        raise ValueError(f'Missing rows or columns in {source}')
    return {'id': id, 'title': title, 'description': description, 'status': status,
            'report': _BASE + report, 'source': _BASE + source,
            'source_sha256': hashlib.sha256(source_bytes).hexdigest(),
            'columns': [{'key': key, 'label': label} for key, label in fields.items()],
            'rows': rows}


def build_campaign_summaries(repo_root: Path) -> dict:
    """Return deterministic study data from reviewed repository CSV summaries."""
    root = Path(repo_root)
    common = {'code': 'Code', 'p': 'Physical rate'}
    studies = [
        _study(root, id='asced-paired', title='Regular and all-zero aSCED',
            description='28 paired code/rate points. Each arm stops at ten logical block failures; intervals use each arm’s retained prefix and paired counts use the shorter common prefix. Failure combines nonconvergence and logical disagreement after convergence.',
            status='Audited; complete', report='wursthorn-2605-06547/BIASED-AFFINE.md', source='wursthorn-2605-06547/bias-grid/paired-paper-grid.csv',
            fields={**common, 'K': 'Trajectories', 'zero_shots': 'All-zero shots', 'zero_errors': 'All-zero failures', 'zero_ler': 'All-zero LER', 'zero_ci95_low': 'All-zero 95% lower', 'zero_ci95_high': 'All-zero 95% upper', 'regular_shots': 'Regular shots', 'regular_errors': 'Regular failures', 'regular_ler': 'Regular LER', 'regular_ci95_low': 'Regular 95% lower', 'regular_ci95_high': 'Regular 95% upper', 'paired_shots': 'Common shots', 'paired_left_only': 'All-zero-only failures', 'paired_right_only': 'Regular-only failures'}),
        _study(root, id='gb126-finite-bias', title='GB126 finite-bias aSCED',
            description='Eight independent held-out rate points, using shared streams for finite-bias, all-zero and regular arms. Each stops at ten failures; the bias was selected on a separate screen. Intervals are pointwise.',
            status='Audited; complete', report='wursthorn-2605-06547/BIASED-AFFINE.md', source='wursthorn-2605-06547/bias-grid/gb126-biased.csv',
            fields={**common, 'bias_log_odds': 'Zero log odds', 'bias_shots': 'Biased shots', 'bias_errors': 'Biased failures', 'bias_ler': 'Biased LER', 'bias_ci95_low': 'Biased 95% lower', 'bias_ci95_high': 'Biased 95% upper', 'zero_shots': 'All-zero shots', 'zero_ler': 'All-zero LER', 'regular_shots': 'Regular shots', 'regular_ler': 'Regular LER'}),
        _study(root, id='soft-asced', title='Runtime-matched soft aSCED',
            description='Fresh paired holdouts of 2,048 shots per code/rate; calibration used separate shots. Runtime is measured warm CPU time relative to the exhaustive reference. Zero observed failures do not imply zero underlying risk; ci95 contains the interval.',
            status='Audited; complete', report='wursthorn-2605-06547/SOFT-ASCED.md', source='wursthorn-2605-06547/soft-asced-grid/results.csv',
            fields={**common, 'method': 'Method', 'reference': 'Reference', 'shots': 'Shots', 'errors': 'Failures', 'ler': 'LER', 'ci95': '95% interval', 'width': 'Graphs', 'paths': 'Paths', 'seconds': 'CPU seconds', 'runtime_ratio': 'Runtime / reference'}),
        _study(root, id='advanced-tuning', title='Advanced BP tuning confirmation',
            description='11 unfiltered circuit-memory confirmation points, with separate X and Z basis samples. LER per cycle and its pointwise 95% interval are derived from both basis results; modes and decoder budgets differ.',
            status='Audited; complete', report='priortilt-2611-13373-advanced-tuning/RESULTS.md', source='priortilt-2611-13373-advanced-tuning/comparison.csv',
            fields={'mode': 'Mode', **common, 'method': 'Method', 'damping': 'Damping', 'alpha': 'Scaling', 'beta': 'Offset', 'x_shots': 'X shots', 'x_errors': 'X errors', 'z_shots': 'Z shots', 'z_errors': 'Z errors', 'ler_per_cycle': 'LER / cycle', 'ci95_low': '95% lower', 'ci95_high': '95% upper'}),
        _study(root, id='tinelli-tuned-100', title='Tinelli mixed-alphabet tuned BP: 100 sweeps',
            description='14 circuit/rate points, 4,096 shared shots per arm. Selection and confirmation draws are disjoint; source 99-sweep and OSD controls are distinct arms. Failure includes detector nonconvergence or logical failure.',
            status='Audited; complete', report='tinelli-2611-26395/followup/RESULTS.md', source='tinelli-2611-26395/followup/tuned-audit.csv',
            fields={**common, 'arm': 'Arm', 'shots': 'Shots', 'failures': 'Block failures', 'nonconvergence': 'Nonconvergence', 'logical_failures': 'Logical failures', 'ler': 'Block failure rate', 'ci95_low': '95% lower', 'ci95_high': '95% upper', 'cpu_mean_us': 'CPU µs / shot'}),
        _study(root, id='tinelli-asced-100', title='Tinelli mixed-alphabet aSCED: 100 sweeps',
            description='14 circuit/rate points, 4,096 paired shots per arm, on a fresh cohort distinct from tuned-BP confirmation. The sweep cap is shared across paths. Failure includes detector nonconvergence or logical failure.',
            status='Audited; complete', report='tinelli-2611-26395/followup/RESULTS.md', source='tinelli-2611-26395/followup/asced-audit.csv',
            fields={**common, 'arm': 'Arm', 'shots': 'Shots', 'failures': 'Block failures', 'nonconvergence': 'Nonconvergence', 'logical_failures': 'Logical failures', 'ler': 'Block failure rate', 'ci95_low': '95% lower', 'ci95_high': '95% upper', 'cpu_mean_us': 'CPU µs / shot'}),
        _study(root, id='tinelli-deep-400-interim', title='Tinelli deep 400-sweep interim snapshot',
            description='Audited interim snapshot: 12 completed circuit/rate points; two lowest BB72 rates were still sampling at the snapshot. Eight arms per completed point stopped when each had ten wrong logical observations. Intervals are confidence sequences. Logical observation error is distinct from block failure, which also includes detector nonconvergence. CPU hardware varies.',
            status='Audited interim snapshot; campaign incomplete', report='tinelli-2611-26395/followup/DEEP-400.md', source='tinelli-2611-26395/followup/deep-400-interim.csv',
            fields={**common, 'arm': 'Arm', 'status': 'Point status', 'shots': 'Shots', 'logical_errors': 'Wrong logical observations', 'logical_error_rate': 'Logical error rate', 'ci95_low': '95% lower', 'ci95_high': '95% upper', 'detector_nonconvergence': 'Detector nonconvergence', 'block_failures': 'Block failures', 'cpu_mean_us': 'CPU µs / shot'})]
    studies.extend([
        _study(root, id='circuit-asced-runtime', title='Circuit aSCED and advanced decoders',
            description='Matched X and Z memory samples, separately reported by basis and cohort: hard means selected BP40 stalls and fresh means unfiltered shots. Timing uses one CPU thread and includes probe and graph construction. Small failure counts have substantial uncertainty; configurations differ.',
            status='Audited; complete', report='circuit-asced/SOFT-ASCED.md', source='circuit-asced/soft-study/comparison.csv',
            fields={'code': 'Code', 'rate': 'Physical rate', 'basis': 'Memory basis', 'cohort': 'Cohort', 'arm': 'Arm', 'shots': 'Shots', 'errors': 'Observable failures', 'invalid': 'Detector mismatches', 'ms_per_shot': 'CPU ms / shot', 'updates': 'Directed updates'}),
        _study(root, id='bb70-affine-weights', title='BB70 affine-weight confirmation',
            description='Fresh paired confirmation at p=0.002 with 131,072 shots per memory basis. The 95% intervals combine exact basis intervals with at least 95% simultaneous coverage. Rows with alias_of identify identical layouts rather than additional samples.',
            status='Audited; complete', report='circuit-asced/affine-weight-study/README.md', source='circuit-asced/affine-weight-study/confirmation.csv',
            fields={'arm': 'Arm', 'layout': 'Layout', 'alias_of': 'Alias of', 'x_shots': 'X shots', 'x_errors': 'X errors', 'z_shots': 'Z shots', 'z_errors': 'Z errors', 'ler_per_cycle': 'LER / cycle', 'ci95_low': '95% lower', 'ci95_high': '95% upper'}),
        _study(root, id='gb126-refinement-holdout', title='GB126 p=0.03 bias refinement holdout',
            description='Independent paired holdout of 262,144 unfiltered shared shots after a separate stratified screen. Type I is nonconvergence; Type II is logical disagreement after convergence. The paired differences remain unresolved.',
            status='Audited; complete', report='wursthorn-2605-06547/gb126-bias-refinement/README.md', source='wursthorn-2605-06547/gb126-bias-refinement/holdout.csv',
            fields={'arm': 'Arm', 'bias': 'Log odds', 'shots': 'Shots', 'errors': 'Failures', 'type_i': 'Type I', 'type_ii': 'Type II', 'ler': 'LER', 'ci95_low': '95% lower', 'ci95_high': '95% upper', 'paired_exact_p': 'Paired exact p'}),
        _study(root, id='gb126-refinement-convergence', title='GB126 p=0.03 convergence replay',
            description='H200 replay of 4,096 shared holdout-prefix shots, comparing hard zero with finite bias. GPU batch throughput timings include differing full-scan and pruned work; see report for measurement details.',
            status='Audited; complete', report='wursthorn-2605-06547/gb126-bias-refinement/README.md', source='wursthorn-2605-06547/gb126-bias-refinement/convergence-030.csv',
            fields={'arm': 'Arm', 'bias': 'Log odds', 'shots': 'Shots', 'full_sweeps': 'Full BP sweeps', 'pruned_sweeps': 'Pruned BP sweeps', 'full_ms_per_shot': 'Full GPU ms / shot', 'pruned_ms_per_shot': 'Pruned GPU ms / shot', 'nonzero_affine_winners': 'Nonzero affine winners'})])
    by_id = {study['id']: study for study in studies}
    for row in by_id['soft-asced']['rows']:
        row['ci95_low'], row['ci95_high'] = row['ci95']
    by_id['soft-asced']['chart'] = {
        'x_key': 'p', 'group_key': 'code', 'x_label': 'Physical rate',
        'y_label': 'Block failure rate',
        'description': 'Each code uses its own exhaustive reference; 2,048 matched shots per rate. Soft width is calibrated per rate and method; equal-L controls are not runtime matched. Zero-failure estimates remain in the table with upper bounds.',
        'series': [{'label': label, 'y_key': 'ler', 'low_key': 'ci95_low',
                    'high_key': 'ci95_high', 'filter': {'method': method}}
                   for method, label in [('hard', 'Exhaustive reference'), ('soft2', 'Soft Δ=2 runtime matched'), ('soft4', 'Soft Δ=4 runtime matched'), ('equalL2', 'Soft Δ=2 equal L'), ('equalL4', 'Soft Δ=4 equal L')]]}
    def curve(label, prefix):
        return {'label': label, 'y_key': prefix + '_ler',
                'low_key': prefix + '_ci95_low', 'high_key': prefix + '_ci95_high'}
    by_id['asced-paired']['chart'] = {
        'x_key': 'p', 'group_key': 'code', 'x_label': 'Physical rate',
        'y_label': 'Block failure rate',
        'description': 'Ten-failure stopping; pointwise 95% intervals.',
        'series': [curve('All-zero', 'zero'), curve('Regular', 'regular')]}
    by_id['gb126-finite-bias']['chart'] = {
        'x_key': 'p', 'group_key': 'code', 'x_label': 'Physical rate',
        'y_label': 'Block failure rate',
        'description': 'Held-out comparison; bias selected on a separate screen.',
        'series': [curve('Finite bias', 'bias'), curve('All-zero', 'zero'), curve('Regular', 'regular')]}
    for study_id, arms in (
        ('tinelli-tuned-100', ('source_100', 'source_99', 'tuned', 'source_100_osd', 'source_99_osd', 'tuned_osd')),
        ('tinelli-asced-100', ('tuned', 'overcomplete', 'asced_2x50', 'asced_4x25')),
    ):
        by_id[study_id]['chart'] = {
            'x_key': 'p', 'group_key': 'code', 'x_label': 'Physical rate',
            'y_label': 'Block failure rate',
            'description': 'Separate paired 4,096-shot cohort per study; settings may vary by rate.',
            'series': [{'label': arm, 'y_key': 'ler', 'low_key': 'ci95_low',
                        'high_key': 'ci95_high', 'filter': {'arm': arm}} for arm in arms]}
    return {'schema_version': 1, 'studies': studies}
