"""Bounded original-model likelihood certificates for the BB144 experiment."""

import ctypes as ct
from weakref import finalize

import numpy as np


class LogicalCertificate:
    def __init__(self, model, library, weights, signatures):
        lib = ct.CDLL(str(library))
        pointer = ct.c_void_p
        lib.certificate_detector_count.restype = ct.c_int
        lib.certificate_cost_limit.restype = ct.c_double
        lib.make_model.argtypes = [ct.c_int, pointer, pointer, pointer, pointer]
        lib.make_model.restype = pointer
        lib.same_logical.argtypes = [pointer, pointer, ct.c_uint16, ct.c_double, ct.c_int]
        lib.same_logical.restype = ct.c_bool
        lib.destroy_model.argtypes = [pointer]
        if lib.certificate_detector_count() != model.detector_count or lib.certificate_cost_limit() != 12:
            raise ValueError("the native likelihood certificate has different dimensions or search depth")
        self.word_bytes = 8 * ((model.detector_count + 63) // 64)
        detector_mask = (1 << model.detector_count) - 1
        packed, costs, logical, groups = [], [], [], []
        for owner, states in enumerate(signatures):
            for state, signature in enumerate(states[1:], 1):
                cost = weights[owner, state]
                if np.isfinite(cost):
                    packed.append((signature & detector_mask).to_bytes(self.word_bytes, "little"))
                    costs.append(cost)
                    logical.append(signature >> model.detector_count)
                    groups.append(owner)
        words = np.frombuffer(b"".join(packed), "<u8")
        cost = np.asarray(costs, np.float64)
        observables = np.asarray(logical, np.uint16)
        owners = np.asarray(groups, np.int32)
        self.model = lib.make_model(len(cost), words.ctypes.data, cost.ctypes.data,
                                    observables.ctypes.data, owners.ctypes.data)
        self._release = finalize(self, lib.destroy_model, self.model)
        self._search = lib.same_logical

    def same_logical(self, syndrome, logical, cost):
        """Prove that competitive candidates cannot emit a different logical word."""
        word = np.frombuffer(syndrome.to_bytes(self.word_bytes, "little"), "<u8")
        # Enlarge the likelihood cutoff before pruning floating-point sums.
        bound = cost + 1e-8 * max(1., abs(cost))
        return self._search(self.model, word.ctypes.data, logical, bound, 240000)
