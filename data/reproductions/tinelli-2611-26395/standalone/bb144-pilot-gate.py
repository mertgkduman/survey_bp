from pathlib import Path
import sys

from bb144_dispatch import advance
from bb144_mixed import audit, event_path, phase
from run import atomic, digest

root=Path(sys.argv[1])
case=int(sys.argv[2])
outcomes=audit(root,case,0,replay=True)
path=event_path(root,case,0)
advance(root,case)
atomic(phase(root,case)/"pilot-audit.json",
       dict(status="passed", case=case, event_sha256=digest(path),
            logical_errors=outcomes[:,:,0].sum(axis=0).tolist(), shots=len(outcomes)))
print(case,len(outcomes),outcomes[:,:,0].sum(axis=0).tolist(),flush=True)
