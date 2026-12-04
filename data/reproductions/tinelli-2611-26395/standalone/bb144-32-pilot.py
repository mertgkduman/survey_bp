"""Seal and independently check an isolated representative 32-sweep pilot."""

from pathlib import Path
import sys

from bb144_32_dispatch import audit
from bb144_32_extended import Extended, verify
from bb144_mixed import event_path, work
from run import atomic, digest

root = Path(sys.argv[1])
mode = sys.argv[2]
case = 0
block = 456721
sandbox = root / "extended" / "pilot"
sandbox.mkdir(parents=True, exist_ok=True)
for name in ("bin", "cases", "extended", "production-inputs.sha256"):
    link = sandbox / name
    if not link.is_symlink():
        link.symlink_to(root / name)
    if link.resolve() != (root / name).resolve():
        raise ValueError("the pilot uses different frozen inputs")
if mode == "work":
    work(sandbox, case, block, decoder=Extended(sandbox, case))
elif mode == "audit":
    scores = audit(sandbox, case, block, replay=True)
    atomic(root / "extended" / "pilot-audit.json", dict(status="passed", case=case,
           block=block, event_sha256=digest(event_path(sandbox, case, block)),
           variant_sha256=verify(root, case), errors=scores.sum(axis=0).tolist()))
    print("passed isolated 32-sweep pilot audit", scores.sum(axis=0)[:, 0].tolist(), flush=True)
else:
    raise ValueError(mode)
