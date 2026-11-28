"""Compare retained failure-discordant OSD candidate lists with a pinned LDPC oracle."""

import csv
import hashlib
import importlib.util
from pathlib import Path
import sys

import numpy as np
import stim

from bp_registry.circuit.nonbinary_dem import NonbinaryDem
from run import Decoder

repo, campaign, output = map(Path, sys.argv[1:])
spec = importlib.util.spec_from_file_location("native_osd", repo / ".planning/spikes/056-efficient-osd/native.py")
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)
native.LIBRARY = output / "reference.so"
PER_DIRECTION = 16


def digest(data):
    return hashlib.sha256(np.packbits(data, axis=-1, bitorder="little").tobytes()).hexdigest()


def cost(model, candidates):
    total = np.zeros(len(candidates), dtype=np.longdouble)
    offset = 0
    for group in model.columns:
        n = group.rank
        bits = candidates[:, offset: offset + n]
        states = bits @ (1 << np.arange(n, dtype=np.uint8))
        total -= np.log(np.array(group.probabilities, dtype=np.longdouble))[states]
        offset += n
    return total


def disparity_shots(lanes, decoders):
    found = [0, 0]
    for lane in lanes:
        for chunk in sorted(lane.glob("block-*.npz")):
            with np.load(chunk, allow_pickle=False) as event:
                truth, detector = event["truth"], event["detectors"]
                packed = [event[f"{arm}_osd"] for arm in ("binary", "mixed")]
                bits = [np.unpackbits(p, axis=1, count=decoder.bp.h.shape[1], bitorder="little")
                        for decoder, p in zip(decoders, packed, strict=True)]
                reports = [np.any(((rows @ decoder.bp.observables.T) & 1) != truth, axis=1)
                           for decoder, rows in zip(decoders, bits, strict=True)]
                for shot in np.flatnonzero(reports[0] != reports[1]):
                    direction = int(reports[1][shot])
                    if found[direction] == PER_DIRECTION:
                        continue
                    found[direction] += 1
                    yield lane.name, chunk.stem, int(shot), direction, detector[shot], truth[shot], [b[shot] for b in bits]
                    if found == [PER_DIRECTION, PER_DIRECTION]:
                        return
    raise ValueError(f"insufficient discordant trials: {found}")


def compare(rate):
    lanes = sorted((campaign / "grid").glob(f"color-p{rate:.7f}-shard*"))
    if not lanes or not all((lane / "complete.json").is_file() for lane in lanes):
        raise ValueError(f"missing completed lanes at {rate}")
    path = lanes[0] / "circuit.stim"
    binary = NonbinaryDem.from_binary_dem(stim.Circuit.from_file(path).detector_error_model())
    mixed = NonbinaryDem.from_circuit(path, producer=campaign / "bin/nonbinary-dem")
    models = (binary, mixed)
    decoders = [Decoder(model) for model in models]
    references = [native.Native(decoder.bp.h.toarray(), 7) for decoder in decoders]
    try:
        for lane, chunk, index, direction, observed, truth, recorded in disparity_shots(lanes, decoders):
            syndrome = observed.astype(np.uint8)
            for arm, model, decoder, reference, stored in zip(
                    ("binary", "mixed"), models, decoders, references, recorded, strict=True):
                bp = decoder.bp.decode(syndrome, max_iterations=100, posterior_on_failure=True)
                row = dict(p=rate, lane=lane, chunk=chunk, index=index, discordant_arm=("binary", "mixed")[direction],
                           arm=arm, iterations=bp.iterations, converged=bp.converged,
                           recorded_failure=bool(np.any(((decoder.bp.observables @ stored) & 1) != truth)))
                if bp.converged:
                    if not np.array_equal(decoder.bp.expand(bp.candidate), stored):
                        raise ValueError("BP candidate differs from retained sample")
                    yield row
                    continue
                result = decoder.osd.decode(syndrome, bp.posterior_bit_llr, materialize_candidates=True)
                if not np.array_equal(result.candidate, stored):
                    raise ValueError("canonical OSD winner differs from retained sample")
                actual = result.candidates()
                _, expected = reference.decode(syndrome, bp.posterior_bit_llr)
                _, native_ties = reference.decode(syndrome, bp.posterior_bit_llr, control_ties=False)
                scoring = cost(model, actual)
                minimum = float(scoring.min())
                delta = float(scoring[result.selected_index] - scoring.min())
                optimal = scoring <= scoring.min() + 1e-12
                optimal_truths = np.any(((actual[optimal] @ decoder.bp.observables.T) & 1) != truth, axis=1)
                native_selected = native_ties[np.argmin(cost(model, native_ties))]
                native_tied_fail = bool(np.any(((decoder.bp.observables @ native_selected) & 1) != truth))
                row.update(columns=actual.shape[1], candidates=len(actual), candidates_native=len(expected),
                           same_ordered_candidates=bool(np.array_equal(actual, expected)),
                           canonical_candidate_digest=digest(actual), reference_candidate_digest=digest(expected),
                           native_tie_order_same=bool(np.array_equal(expected, native_ties)),
                           min_cost=minimum, canonical_score_excess=delta,
                           optimal_logical_tie=bool(optimal_truths.any() and not optimal_truths.all()),
                           native_tie_order_failure=native_tied_fail)
                yield row
    finally:
        for ref in references:
            ref.close()


all_rows = []
for rate in (0.002, 0.004):
    rows = list(compare(rate))
    all_rows.extend(rows)
    arms = [r for r in rows if not r["converged"]]
    print(f"p={rate}: {len(rows)//2} discordant shots, {len(arms)} OSD sequences, "
          f"{sum(not r['same_ordered_candidates'] for r in arms)} sequence differences, "
          f"{sum(r['canonical_score_excess'] > 1e-12 for r in arms)} score differences, "
          f"{sum(r['optimal_logical_tie'] for r in arms)} cross-outcome score ties, "
          f"{sum(r['native_tie_order_same'] is False for r in arms)} native tie-order differences.",
          flush=True)
with (output / "osd-replay.csv").open("w", newline="") as file:
    writer = csv.DictWriter(file, fieldnames=list(dict.fromkeys(k for r in all_rows for k in r)), lineterminator="\n")
    writer.writeheader()
    writer.writerows(all_rows)
