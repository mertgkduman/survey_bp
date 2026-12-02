"""Compare the binary Figure 3 control to the LDPC parallel sum-product backend."""
import argparse
from importlib.metadata import version
import json
from pathlib import Path
import sys

from ldpc import BpDecoder
import numpy as np
import stim

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run import block_seed, digest
from bp_registry.canonical.nonbinary import CompiledNonbinaryBP
from bp_registry.circuit.nonbinary_dem import NonbinaryDem


def replay(lane, output, blocks):
    source = lane / "circuit.stim"
    identity = json.loads((lane / "manifest.json").read_text())
    if digest(source) != identity["circuit_sha256"] or stim.__version__ != identity["stim_version"]:
        raise ValueError("confirmation circuit or Stim version differs")
    circuit = stim.Circuit.from_file(source)
    model = NonbinaryDem.from_binary_dem(circuit.detector_error_model())
    h, logical = model.binary_image()
    native = BpDecoder(h, error_channel=[g.probabilities[1] for g in model.columns], max_iter=100,
                       bp_method="product_sum", schedule="parallel", input_vector_type="syndrome",
                       omp_thread_count=1)
    canonical = CompiledNonbinaryBP(model)
    observations = []
    for i in range(blocks):
        s, truth = circuit.compile_detector_sampler(seed=block_seed(identity["seed"], i)).sample(
            64, separate_observables=True)
        correction = np.zeros((2, len(s), h.shape[1]), np.uint8)
        sweeps = np.zeros((len(s), 2), np.uint16)
        for k, syndrome in enumerate(s):
            if not syndrome.any():
                continue
            result = canonical.decode(syndrome, max_iterations=100)
            correction[0,k], sweeps[k,0] = result.candidate, result.iterations
            correction[1,k] = native.decode(syndrome.astype(np.uint8))
            sweeps[k,1] = native.iter
        invalid = np.stack([np.any(((h @ c.T).T & 1) != s, axis=1) for c in correction], axis=1)
        wrong = np.stack([np.any(((logical @ c.T).T & 1) != truth, axis=1) for c in correction], axis=1)
        observations.append((s, truth, np.packbits(correction, axis=2, bitorder="little"), invalid, wrong, sweeps))
    keys = ("syndrome", "truth", "candidates", "invalid", "wrong", "sweeps")
    np.savez_compressed(output, **{k: np.stack(v) for k, v in zip(keys, zip(*observations), strict=True)})
    output.with_suffix(".json").write_text(json.dumps({"sha256": digest(output), "identity": identity,
          "script_sha256": digest(__file__), "ldpc": version("ldpc"), "blocks": blocks})+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lane", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("blocks", type=int)
    a = parser.parse_args()
    replay(a.lane, a.output, a.blocks)
