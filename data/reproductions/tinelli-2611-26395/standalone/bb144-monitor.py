from pathlib import Path
import sys
import time

from bb144_dispatch import load, report
from bb144_mixed import ARMS, RATES, phase

root=Path(sys.argv[1])
while True:
    complete=report(root)
    lines=["# BB144 mixed-alphabet DEM", "",
           "The 12-round Z-memory comparison uses paired Stim shots and a 32-sweep cap per path.", "",
           "| Noise | Shots | Logical errors by arm | Status |", "|---:|---:|---|---|"]
    for case,p in enumerate(RATES):
        directory=phase(root,case)
        done=load(directory/"complete.json")
        progress=done or load(directory/"progress.json")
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
    if complete:
        break
    time.sleep(60)
