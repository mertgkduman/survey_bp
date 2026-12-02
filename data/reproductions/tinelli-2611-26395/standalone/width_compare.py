"""Compare audited BP and OBP nested prefixes on the same retained shots."""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit_core import paired_stats
from select_arms import write_csv
from run import digest, atomic


def run(root):
    audit=json.loads((root/'width-audit.json').read_text())
    if audit['status']!='passed' or audit['outcomes_sha256']!=digest(root/'width-outcomes.npz'):
        raise ValueError('missing or changed audited outcomes')
    rows=[]
    with np.load(root/'width-outcomes.npz',allow_pickle=False) as data:
        for case in (3,8,13):
            bp=json.loads((root/'banks'/f'{case:02d}-bp.json').read_text())
            obp=json.loads((root/'banks'/f'{case:02d}-obp.json').read_text())
            for k in (1,4,16,64,256):
                row=dict(case=case,code=bp['code'],paths=k,shots=256,bp_weight=bp['weight'],
                         obp_weight=obp['weight'],same_affine_forms=(k==1 or
                           [x['forms'] for x in bp['graphs'][:k//4]]==[x['forms'] for x in obp['graphs'][:k//4]]))
                for metric in ('logical','detector','block'):
                    a=data[f'{case}_bp_k{k}_{metric}'];b=data[f'{case}_obp_k{k}_{metric}']
                    row['bp_'+metric+'_failures']=int(a.sum());row['obp_'+metric+'_failures']=int(b.sum())
                    for name,val in paired_stats(a,b).items(): row[metric+'_'+name]=val
                rows.append(row)
    write_csv(root/'width-redundancy-pairs.csv',list(rows[0]),rows)
    atomic(root/'width-redundancy-pairs.json',dict(status='passed',source_outcomes_sha256=audit['outcomes_sha256'],
           table_sha256=digest(root/'width-redundancy-pairs.csv'),note='Color BP and OBP weights differ; equal weight rows use identical affine forms.'))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root',type=Path);a=p.parse_args();run(a.root.resolve())
