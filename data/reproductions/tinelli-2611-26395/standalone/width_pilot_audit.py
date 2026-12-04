"""Check prefix pilot samples and candidates against audited primary ledgers."""
import argparse
import numpy as np
from pathlib import Path
import json
from audit import check_block
from campaign import setup
from run import digest, atomic


def run(root, primary):
    rows=[]
    for case in (3,8,13):
        _, circuit, model, identity=setup(primary,case)
        for family in ('bp','obp'):
            bank=json.loads((root/'banks'/f'{case:02d}-{family}.json').read_text())
            event=root/'segments'/f'{case:02d}-{family}'/'00-00.npz'
            receipt=json.loads(event.with_suffix('.json').read_text())
            if receipt['ledger_sha256']!=digest(event): raise ValueError('pilot ledger hash differs')
            check_block(primary,'confirm',case,bank['choice_arm'],0,circuit,model,identity,bank['controls'])
            ref=primary/'confirm'/f'{case:02d}'/bank['choice_arm']/'0000.npz'
            with np.load(event,allow_pickle=False) as a, np.load(ref,allow_pickle=False) as b:
                for name in ('syndromes','truth'):
                    if not np.array_equal(a[name],b[name]): raise ValueError('pilot samples differ')
                for name in ('candidates','path_work'):
                    if not np.array_equal(a[name][:,:b[name].shape[1]],b[name]):
                        raise ValueError('pilot prefix differs from selected primary')
            rows.append(dict(case=case,family=family,primary_arm=bank['choice_arm'],pilot_sha256=digest(event)))
    atomic(root/'width-pilot-audit.json',dict(status='passed',rows=rows))
    print('six matched pilot segment and primary path ledgers passed',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('primary',type=Path);a=p.parse_args()
    run(a.root.resolve(),a.primary.resolve())
