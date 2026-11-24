"""Detector-gated composition of bounded circuit aSCED and PriorTilt."""

from dataclasses import dataclass

import numpy as np

from bp_registry.canonical.prior_tilt import PriorResult, PriorTiltDecoder, PriorTiltSpec
from bp_registry.compiled_contracts import immutable_array

from .asced_quaternary import CircuitBp4Asced, CircuitBp4Result, CircuitBp4Spec


@dataclass(frozen=True)
class CircuitAscedHybridResult:
    candidate: np.ndarray
    prediction: np.ndarray
    syndrome_valid: bool
    iterations: int
    directed_updates: int
    asced: CircuitBp4Result
    fallback: PriorResult | None


class CircuitAscedPriorTilt:
    """Use PriorTilt only when the bounded aSCED prefix cannot fit the detectors."""

    def __init__(self, model, asced_spec: CircuitBp4Spec, prior_tilt_spec: PriorTiltSpec, *, seed=0):
        self.asced = CircuitBp4Asced(model, asced_spec)
        self.prior_tilt = PriorTiltDecoder(model.table, model.prior_llrs, prior_tilt_spec, seed)
        self.model = model

    def decode(self, detector_bits, *, shot: int):
        if type(shot) is not int or not 0 <= shot < 2 ** 63 - 1:
            raise ValueError("shot index outside the decoder seed domain")
        result = self.asced.decode(detector_bits)
        if result.syndrome_valid:
            return CircuitAscedHybridResult(result.candidate, result.prediction, True,
                                           result.iterations, result.directed_updates, result, None)
        target = np.asarray(detector_bits, dtype=np.uint8) ^ self.model.syndrome_bias
        fallback = self.prior_tilt.decode(target, shot=shot)
        candidate = fallback.candidate
        valid = np.array_equal((self.asced.grouped.original @ candidate) & 1, target)
        if valid != fallback.converged:
            raise RuntimeError("PriorTilt fallback disagrees with original detector validation")
        prediction = ((self.model.observable_matrix @ candidate) & 1) ^ self.model.observable_bias
        return CircuitAscedHybridResult(
            immutable_array(candidate, np.uint8), immutable_array(prediction, np.uint8), valid,
            result.iterations + fallback.iterations, result.directed_updates + fallback.directed_edge_updates,
            result, fallback,
        )
