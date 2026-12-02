"""Verify frozen bank nesting and independent joint-rowspace rank before dispatch."""
import argparse
import json
from pathlib import Path
from scipy.sparse import vstack
from audit import parity_basis, independent_forms
from campaign import setup
from runner import make_graphs
from run import atomic, digest


def run(root):
    rows=[]
    for case in (3,8,13):
        _, _, model, identity=setup(root,case)
        h,logical=model.binary_image()
        basis=parity_basis(vstack((h,logical),format='csr'))
        for family in ('bp','obp'):
            path=root/'banks'/f'{case:02d}-{family}.json'; bank=json.loads(path.read_text())
            if bank['binding']!=identity or bank['case']!=case or bank['family']!=family:
                raise ValueError('bank identity mismatch')
            expected=make_graphs(model,family,16,bank['weight'])
            first=[dict(rows=[list(x) for x in graph.rows],forms=[list(x) for x in graph.forms]) for graph in expected]
            graphs=bank['graphs']
            if len(graphs)!=64 or graphs[:4]!=first or len({frozenset(map(tuple,g['forms'])) for g in graphs})!=64:
                raise ValueError('bank nesting or uniqueness invalid')
            for graph in graphs:
                forms=graph['forms']
                if len(forms)!=2 or any(len(f)!=bank['weight'] or len(set(f))!=len(f) for f in forms):
                    raise ValueError('invalid affine support or weight')
                if set(forms[0]) & set(forms[1]) or not independent_forms(forms,basis):
                    raise ValueError('dependent affine forms')
            rows.append(dict(case=case,family=family,weight=bank['weight'],graphs=64,
                             joint_rank=len(basis),sha256=digest(path)))
    for case in (3,8,13):
        bp=json.loads((root/'banks'/f'{case:02d}-bp.json').read_text())
        obp=json.loads((root/'banks'/f'{case:02d}-obp.json').read_text())
        if bp['weight']==obp['weight'] and [g['forms'] for g in bp['graphs']] != [g['forms'] for g in obp['graphs']]:
            raise ValueError('equal-weight BP and OBP banks have differing affine forms')
    atomic(root/'width-bank-audit.json',dict(status='passed',banks=rows,
           method='independent packed-integer GF(2) joint detector-observable rank gate'))
    print(json.dumps(rows,indent=2),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);a=p.parse_args();run(a.root.resolve())
