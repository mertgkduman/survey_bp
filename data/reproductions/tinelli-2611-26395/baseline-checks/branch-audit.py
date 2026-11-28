"""Count color decoder differences by the two BP convergence flags."""

import csv
import json
from pathlib import Path
import sys

import numpy as np
import stim

from bp_registry.circuit.nonbinary_dem import NonbinaryDem

root, work = map(Path, sys.argv[1:])
summaries = []
for rate in (0.002, 0.004):
    lanes = sorted((root / "grid").glob(f"color-p{rate:.7f}-shard*"))
    path = lanes[0] / "circuit.stim"
    models = [NonbinaryDem.from_binary_dem(stim.Circuit.from_file(path).detector_error_model()),
              NonbinaryDem.from_circuit(path, producer=root / "bin/nonbinary-dem")]
    observables = [m.binary_image()[1] for m in models]
    categories = np.zeros((2, 2, 2, 2), dtype=np.int64)
    for lane in lanes:
        identity = json.loads((lane / "complete.json").read_text())
        for receipt in identity["receipts"]:
            path = lane / Path(receipt["path"]).with_suffix(".npz")
            with np.load(path, allow_pickle=False) as event:
                conv = [event[method + "_metrics"][:, 4] == 0 for method in ("binary", "mixed")]
                errors = []
                for method, logical in zip(("binary", "mixed"), observables, strict=True):
                    c = np.unpackbits(event[method + "_osd"], axis=1, count=logical.shape[1], bitorder="little")
                    errors.append(np.any(((c @ logical.T) & 1) != event["truth"], axis=1))
                indexing = tuple(x.astype(np.intp) for x in (*conv, *errors))
                np.add.at(categories, indexing, 1)
    for binary in (False, True):
        for mixed in (False, True):
            rows = categories[int(binary), int(mixed)]
            summary = dict(p=rate, binary_converged=binary, mixed_converged=mixed,
                           shots=int(rows.sum()), binary_errors=int(rows[1, :].sum()),
                           mixed_errors=int(rows[:, 1].sum()), binary_only=int(rows[1, 0]),
                           mixed_only=int(rows[0, 1]), both_errors=int(rows[1, 1]),
                           mixed_minus_binary=int(rows[0,1] - rows[1,0]))
            summaries.append(summary)
            print(summary, flush=True)
out = work / "color-branch-audit.csv"
with out.open("w", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=list(summaries[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(summaries)
