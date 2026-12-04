from pathlib import Path
import sys
import time

from bb144_32_dispatch import read_checkpoint
import bb144_dispatch as dispatch
from bb144_mixed import ARMS, RATES, phase

dispatch.load = read_checkpoint
root=Path(sys.argv[1])
once = "--once" in sys.argv[2:]
while True:
    complete=dispatch.report(root)
    lines=["# BB144 mixed-alphabet DEM", "",
           "The 12-round Z-memory comparison uses paired Stim shots and a 32-sweep cap per path.", "",
           "| Noise | Shots | Logical errors by arm | Status |", "|---:|---:|---|---|"]
    for case,p in enumerate(RATES):
        directory=phase(root,case)
        done=read_checkpoint(directory/"complete.json")
        progress=done or read_checkpoint(directory/"progress.json")
        if progress:
            shown=", ".join(str(row[0]) for row in progress["counts"])
            status="target reached" if done else "sampling"
            lines.append(f"| {p:g} | {progress['shots']:,} | {shown} | {status} |")
        else:
            lines.append(f"| {p:g} | 0 | | qualification or first block |")
    lines += ["", "Arm order is "+", ".join(ARMS)+".", "",
              "[Rates, counts and confidence bounds](bb144-progress.csv)", ""]
    output=root/"BB144-MIXED-PROGRESS.md"
    temp=output.with_suffix(".tmp")
    temp.write_text("\n".join(lines))
    temp.replace(output)
    if complete or once:
        break
    time.sleep(60)
