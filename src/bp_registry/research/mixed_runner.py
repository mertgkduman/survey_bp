"""Portable circuit runs using the checked split/merge/regroup producer."""
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile
import time

import numpy as np

from .contracts import _repository_value, sweep_stim_text
from .runner import _adaptive_sampling, _point_limits, _stopping_reason


def mixed_circuit_rows(spec, repository, *, emit=None):
    import stim
    from bp_registry.canonical.nonbinary import CompiledNonbinaryBP, NonbinaryBpControls
    from bp_registry.circuit.nonbinary_dem import NonbinaryDem
    from bp_registry.circuit.asced_nonbinary import MixedDemAsced, affine_bank

    decoder, sampling = spec['decoder'], spec['sampling']
    settings = decoder.get('mixed_controls', {'damping': 0., 'alpha': 1., 'beta': 0.})
    controls = NonbinaryBpControls(
        rule='min-sum' if decoder['rule'] == 'min_sum' else 'sum-product', **settings)
    ref = spec['problem']['circuit']
    text = ref['text'] if ref['kind'] == 'inline_stim' else _repository_value(repository, ref['id'])
    if isinstance(text, dict):
        text = text.get('text', text.get('circuit'))
    if not isinstance(text, str):
        raise ValueError('registered circuit must resolve to Stim text')
    source = Path(__file__).resolve().parents[1] / 'circuit/native/nonbinary_dem.cc'
    source_hash = sha256(source.read_bytes()).hexdigest()
    rows, resolved, total_used = [], [], 0
    with tempfile.TemporaryDirectory(prefix='bp-mixed-dem-') as directory:
        work = Path(directory)
        producer = work / 'nonbinary-dem'
        try:
            subprocess.run(['c++', '-std=c++20', '-O3', '-DNDEBUG', str(source), '-o', str(producer)], check=True, capture_output=True, text=True)
        except FileNotFoundError as error:
            raise RuntimeError('Mixed DEM execution requires a C++20 compiler named c++') from error
        except subprocess.CalledProcessError as error:
            raise RuntimeError('Mixed DEM producer compilation failed: ' + error.stderr) from error
        producer_hash = sha256(producer.read_bytes()).hexdigest()
        for point_index, point in enumerate(spec['rate_points']):
            sweep = spec['channel'].get('noise_sweep')
            current = text if sweep is None else sweep_stim_text(text, source_probability=float(sweep['source_probability']), physical_p=float(point['physical_p']))
            circuit = stim.Circuit(current)
            circuit_file = work / 'circuit.stim'
            circuit_file.write_text(current)
            try:
                model = NonbinaryDem.from_circuit(circuit_file, producer=producer)
            except subprocess.CalledProcessError as error:
                raise ValueError('Circuit is unsupported by the mixed DEM producer; inspect producer error output') from error
            if (model.detector_count, model.observable_count) != (circuit.num_detectors, circuit.num_observables):
                raise ValueError('Mixed model dimensions do not match the circuit')
            kernel = CompiledNonbinaryBP(model, controls=controls)
            affine = decoder.get('asced')
            ensemble = None
            if affine is not None:
                try:
                    graphs = affine_bank(model, extra_checks=affine['extra_checks'], weight=affine['row_weight'])
                except ValueError as error:
                    raise ValueError('Cannot construct mixed DEM aSCED graph: ' + str(error)) from error
                ensemble = MixedDemAsced(graphs[affine['affine_rows']], controls, budget=decoder['max_iterations'])
            sampler = circuit.compile_detector_sampler(seed=int(sampling['seed']) + point_index)
            start = sampling['shot_start']
            budget = spec['budgets']['max_shots']
            if budget is not None and total_used + start > budget:
                raise RuntimeError('total max_shots reached while drawing the circuit prefix')
            for _ in range(start):
                sampler.sample(shots=1, separate_observables=True)
            total_used += start
            limits = _point_limits(spec, point_index)
            failures = type_i = type_ii = index = 0
            while True:
                if budget is not None and total_used >= budget:
                    raise RuntimeError('total max_shots reached before stopping targets')
                detector, truth = sampler.sample(shots=1, separate_observables=True)
                begin = time.perf_counter()
                syndrome = detector[0].astype(np.uint8)
                if ensemble is None:
                    result = kernel.decode(syndrome, max_iterations=decoder['max_iterations'])
                    candidate, results, selected = result.candidate, (result,), None
                else:
                    candidate, results, selected = ensemble.decode(syndrome)
                bits = kernel.expand(candidate)
                predicted = np.asarray(kernel.observables @ bits, dtype=np.uint8) & 1
                fit = bool(np.array_equal(np.asarray(kernel.h @ bits, dtype=np.uint8) & 1, detector[0]))
                if ensemble is None and fit != bool(result.converged):
                    raise RuntimeError('kernel convergence disagrees with original detector projection')
                iterations = sum(result.iterations for result in results)
                wrong = bool(np.any(predicted != truth[0]))
                invalid, logical = wrong and not fit, fit and wrong
                failure = wrong
                block_failure = not fit or wrong
                failures += failure; type_i += invalid; type_ii += logical
                stop = _stopping_reason(limits, shots=index + 1, failures=failures, type_i=type_i, type_ii=type_ii)
                elapsed = time.perf_counter() - begin
                row = {'kind':'shot','family':'circuit_mixed_dem_bp','rate_index':point_index,'p':point.get('physical_p'),'decoder_p0':None,
                       'setting_label':point['label'],'shot_id':start+index,'detector_events':detector[0].astype(int).tolist(),
                       'observable_truth':truth[0].astype(int).tolist(),'observable_prediction':predicted.astype(int).tolist(),
                       'candidate_states':candidate.astype(int).tolist(), 'detector_fit':fit,'observable_failure':wrong,
                       'detector_inconsistent':not fit,'block_failure':block_failure,'type_i':invalid,'type_ii':logical,'outcome':'observable_failure' if failure else 'observable_success',
                       'termination_reason':'zero_syndrome_shortcut' if iterations == 0 and fit else 'detector_fit' if fit else 'iteration_cap',
                       'converged':fit,'iterations':int(iterations),'work_units':{'unit':'circuit_dem_bp_sweeps','value':int(iterations),
                       'check_messages':sum(int(result.check_messages) for result in results),'variable_messages':sum(int(result.variable_messages) for result in results)},
                       'decode_seconds':elapsed,'end_to_end_seconds':elapsed,'sampling_mode':'adaptive_stopping' if _adaptive_sampling(limits) else 'fixed_shots',
                       'sampling_stop_mode':limits['stop_mode'],'sampling_stop_reason':stop}
                if ensemble is not None:
                    row['affine_paths'] = [{'assignment': i, 'sweeps': int(result.iterations), 'converged': bool(result.converged)} for i, result in enumerate(results)]
                    row['selected_affine_path'] = selected
                if emit is None: rows.append(row)
                else: emit(row)
                total_used += 1
                if stop is not None: break
                index += 1
            import json
            model_bytes = json.dumps({'detector_count':model.detector_count,'observable_count':model.observable_count,
                'columns':[{'basis':c.basis,'probabilities':c.probabilities} for c in model.columns]},sort_keys=True,separators=(',',':')).encode()
            resolved.append({'label':point['label'],'physical_p':point.get('physical_p'),'stim_sha256':sha256(current.encode()).hexdigest(),
                             'dem_sha256':sha256(model_bytes).hexdigest(),'graphs':model.graph_statistics()})
    return rows, {'dem_sha256':[x['dem_sha256'] for x in resolved], 'adapter':dict(decoder),
        'producer_source_sha256':source_hash,'producer_binary_sha256':producer_hash,'producer_build':'c++ -std=c++20 -O3 -DNDEBUG',
        'numerical_profile':{'backend':'compiled-nonbinary','rule':decoder['rule'], 'controls':settings, 'epsilon':1e-12},
        'detectors':circuit.num_detectors,'observables':circuit.num_observables,
        'dem_projection':'split/merge/regroup circuit fault groups; categorical 2/4/8/16-state variables',
        'observable_evaluation':'primary failure is any observable mismatch; type_i is mismatch without detector fit and type_ii is mismatch with detector fit. Separate block_failure counts detector inconsistency or observable mismatch',
        'resolved_circuit_rate_points':resolved,'sampling_prefix_drawn':int(sampling['shot_start'])}
