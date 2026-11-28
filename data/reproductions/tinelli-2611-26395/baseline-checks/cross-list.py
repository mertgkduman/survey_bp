"""Check how binary OSD corrections rank in the paper's mixed-state list."""

import csv
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import stim

from bp_registry.circuit.nonbinary_dem import NonbinaryDem
from reference import translate
from run import Decoder

root, work = map(Path, sys.argv[1:])
native = root.parent / "stim-author"
records = []


def symptom(support):
    return sum(1 << item for item in support)


def group_assignment(raw, grouped, binary):
    mapping = {}
    m = grouped.detector_count
    for index, (column, export) in enumerate(zip(grouped.columns, raw["columns"], strict=True)):
        axes = [symptom(v) for v in column.basis]
        inverse = {}
        for coordinate in range(1 << column.rank):
            key = 0
            for bit, axis in enumerate(axes):
                if coordinate & (1 << bit):
                    key ^= axis
            inverse[key] = coordinate
        for part in export["parts"]:
            key = symptom([*part["flipped_detectors"], *(m+v for v in part["flipped_observables"])])
            if key in mapping:
                raise ValueError("duplicate merged symptom")
            mapping[key] = index, inverse[key]
    coordinates = [mapping[symptom(group.basis[0])] for group in binary.columns]
    if len(coordinates) != len(mapping):
        raise ValueError("binary part coverage differs")
    return coordinates


def cost(grouped, candidates):
    result = np.zeros(len(candidates), dtype=np.longdouble)
    start = 0
    for group in grouped.columns:
        width = group.rank
        state = candidates[:, start:start+width] @ (1 << np.arange(width, dtype=np.uint8))
        result -= np.log(np.asarray(group.probabilities, dtype=np.longdouble))[state]
        start += width
    return result


for p in (0.002, 0.004):
    lanes = sorted((root / "grid").glob(f"color-p{p:.7f}-shard*"))
    path = lanes[0] / "circuit.stim"
    binary = NonbinaryDem.from_binary_dem(stim.Circuit.from_file(path).detector_error_model())
    grouped = NonbinaryDem.from_circuit(path, producer=root / "bin/nonbinary-dem")
    author = json.loads(subprocess.check_output([str(native), "analyze_errors_nb", "--format", "json", "--in", str(path)]))
    assert [g.basis for g in grouped.columns] == [g.basis for g in translate(author).columns]
    mapping = group_assignment(author, grouped, binary)
    decoder = Decoder(grouped)
    h, z = decoder.bp.h, decoder.bp.observables
    _, zb = binary.binary_image()
    examined = [0, 0]
    for lane in lanes:
        for path in sorted(lane.glob("block-*.npz")):
            with np.load(path, allow_pickle=False) as event:
                eligible = (event["binary_metrics"][:, 4] != 0) & (event["mixed_metrics"][:, 4] != 0)
                b = np.unpackbits(event["binary_osd"], axis=1, count=zb.shape[1], bitorder="little")
                g = np.unpackbits(event["mixed_osd"], axis=1, count=z.shape[1], bitorder="little")
                truth = event["truth"]
                wrong_b = np.any(((b @ zb.T) & 1) != truth, axis=1)
                wrong_g = np.any(((g @ z.T) & 1) != truth, axis=1)
                for i in np.flatnonzero(eligible & (wrong_b != wrong_g)):
                    direction = int(wrong_g[i])
                    if examined[direction] == 32:
                        continue
                    s = event["detectors"][i].astype(np.uint8)
                    states = np.zeros(len(grouped.columns), np.uint8)
                    for part in np.flatnonzero(b[i]):
                        index, coordinate = mapping[part]
                        states[index] ^= coordinate
                    mapped = decoder.bp.expand(states)
                    assert np.array_equal((h @ mapped) & 1, s)
                    assert np.array_equal((z @ mapped) & 1, (zb @ b[i]) & 1)
                    bp = decoder.bp.decode(s, max_iterations=100, posterior_on_failure=True)
                    assert not bp.converged
                    result = decoder.osd.decode(s, bp.posterior_bit_llr, materialize_candidates=True)
                    assert np.array_equal(result.candidate, g[i])
                    proposed = result.candidates()
                    costs = cost(grouped, np.stack((mapped, result.candidate)))
                    records.append(dict(p=p, lane=lane.name, chunk=path.stem, index=int(i),
                                        binary_failure=bool(wrong_b[i]), mixed_failure=bool(wrong_g[i]),
                                        binary_correction_in_mixed_list=bool(np.any(np.all(proposed == mapped, axis=1))),
                                        binary_minus_mixed_joint_cost=float(costs[0]-costs[1])))
                    examined[direction] += 1
                    if examined == [32, 32]:
                        break
            if examined == [32, 32]:
                break
        if examined == [32, 32]:
            break
    if examined != [32, 32]:
        raise ValueError(f"insufficient discordant shots {p}: {examined}")
    for direction in (False, True):
        rows = [r for r in records if r["p"] == p and r["mixed_failure"] == direction]
        in_list = sum(r["binary_correction_in_mixed_list"] for r in rows)
        cheaper = sum(r["binary_minus_mixed_joint_cost"] < -1e-12 for r in rows)
        print(p, f"mixed failed = {direction}", len(rows), f"in list {in_list}", f"cheaper {cheaper}", flush=True)
with (work / "cross-list.csv").open("w", newline="") as file:
    writer = csv.DictWriter(file, fieldnames=list(records[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
