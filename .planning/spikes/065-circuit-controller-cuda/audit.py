"""Audit paired decoder output and export the reported timing comparisons."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

import numpy as np


NAMES = ('priortilt','relay','beam','bpsf')


def audit(root, batches):
    results = []
    for batch in batches:
        inputs = {}
        for method in NAMES:
            receipt = json.loads((root/batch/f'{method}.json').read_text())
            assert receipt['method']==method and receipt['device']=='NVIDIA H200'
            for kind,sample in receipt['samples'].items():
                path = root/batch/f'{method}-{kind}.npz'
                with np.load(path,allow_pickle=False) as p:
                    n = sample['shots']
                    assert len(p['ids'])==len(np.unique(p['ids']))==n
                    binding = sha256(p['ids'].tobytes()+p['syndrome'].tobytes()+p['observed'].tobytes()).hexdigest()
                    assert inputs.setdefault(kind,(binding,receipt['noise_sha256']))==(binding,receipt['noise_sha256'])
                    cand = int(np.count_nonzero(np.any(p['cpu_candidate']!=p['gpu_candidate'],axis=1)))
                    work = int(np.count_nonzero(np.any(p['cpu_work']!=p['gpu_work'],axis=1)))
                    outcome = int(np.count_nonzero(p['cpu_failures']!=p['gpu_failures']))
                    assert (cand,work,outcome)==(sample['candidate_diffs'],sample['work_diffs'],sample['outcome_diffs'])
                    assert int(p['cpu_work'][:,1].sum())==sample['cpu_sweeps']
                    timings = sample['timing']
                    cpu1,cpu4,gpu = (median(timings[name+'_seconds']) for name in ('cpu1','cpu4','gpu'))
                    assert np.allclose([cpu1/gpu,cpu4/gpu],[sample['speedup_vs_cpu1'],sample['speedup_vs_cpu4']])
                    results.append(dict(batch=batch,cohort=kind,method=method,shots=n,device=receipt['device'],
                                        cpu1_ms=1000*cpu1,cpu4_ms=1000*cpu4,gpu_ms=1000*gpu,
                                        gpu_speedup_vs_cpu1=cpu1/gpu,gpu_speedup_vs_cpu4=cpu4/gpu,
                                        cpu1_batch1_median_ms=1000*median(timings['cpu1_serial_latency_seconds']),
                                        gpu_batch1_median_ms=1000*median(timings['gpu_serial_latency_seconds']),
                                        candidate_diffs=cand,work_diffs=work,outcome_diffs=outcome,
                                        cpu_failures=int(p['cpu_failures'].sum()),gpu_failures=int(p['gpu_failures'].sum()),
                                        cpu_nonconverged=int(np.count_nonzero(p['cpu_work'][:,0]==0)),
                                        gpu_nonconverged=int(np.count_nonzero(p['gpu_work'][:,0]==0)),
                                        max_cpu_sweeps=int(p['cpu_work'][:,1].max()),cpu_sweeps=sample['cpu_sweeps'],
                                        extra_gpu_sweeps=sample['extra_gpu_sweeps'],sample_sha256=binding,
                                        ledger_sha256=sha256(path.read_bytes()).hexdigest()))
    return results


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('--batches',nargs='+',default=['benchmark','scale'])
    parser.add_argument('--output',type=Path,required=True)
    options = parser.parse_args()
    rows = audit(options.root,options.batches)
    with options.output.open('w',newline='') as stream:
        writer = csv.DictWriter(stream,fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    print(f'{len(rows)} audited timing rows and {sum(row["shots"] for row in rows)} decoder-shot comparisons')
