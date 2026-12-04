"""Qualified BB144 32-sweep worker with a deeper likelihood certificate."""

import argparse
import ctypes as ct
from pathlib import Path
from weakref import finalize

import numpy as np

from bb144_mixed import Decoder
from run import atomic, digest

QUALIFICATION_CASES = 64
HARD_CASES = 64


def signatures(root):
    directory = root / "extended"
    return {"driver_sha256": digest(Path(__file__)),
            "library_sha256": digest(directory / "certificate.so"),
            "source_sha256": digest(directory / "certificate.cc"),
            "production_inputs_sha256": digest(root / "production-inputs.sha256")}


class ExtendedCertificate:
    def __init__(self, decoder, library):
        lib = ct.CDLL(str(library))
        pointer = ct.c_void_p
        lib.certificate_detector_count.restype = ct.c_int
        lib.certificate_cost_limit.restype = ct.c_double
        lib.make_model.argtypes = [ct.c_int, pointer, pointer, pointer, pointer]
        lib.make_model.restype = pointer
        lib.same_logical.argtypes = [pointer, pointer, ct.c_uint16, ct.c_double, ct.c_int]
        lib.same_logical.restype = ct.c_bool
        lib.destroy_model.argtypes = [pointer]
        if lib.certificate_detector_count() != decoder.model.detector_count or lib.certificate_cost_limit() != 24:
            raise ValueError("extended likelihood certificate has different dimensions or depth")
        self.word_bytes = 8 * ((decoder.model.detector_count + 63) // 64)
        words, costs, logical, owners = [], [], [], []
        for owner, states in enumerate(decoder.signatures):
            for state, signature in enumerate(states[1:], 1):
                cost = decoder.weights[owner, state]
                if np.isfinite(cost):
                    words.append((signature & decoder.mask).to_bytes(self.word_bytes, "little"))
                    costs.append(cost)
                    logical.append(signature >> decoder.model.detector_count)
                    owners.append(owner)
        words = np.frombuffer(b"".join(words), "<u8")
        costs = np.asarray(costs, np.float64)
        logical = np.asarray(logical, np.uint16)
        owners = np.asarray(owners, np.int32)
        self.model = lib.make_model(len(costs), words.ctypes.data, costs.ctypes.data,
                                    logical.ctypes.data, owners.ctypes.data)
        self._release = finalize(self, lib.destroy_model, self.model)
        self._search = lib.same_logical

    def same_logical(self, syndrome, logical, cost):
        word = np.frombuffer(syndrome.to_bytes(self.word_bytes, "little"), "<u8")
        bound = cost + 1e-8 * max(1., abs(cost))
        return self._search(self.model, word.ctypes.data, logical, bound, 240000)


def verify(root, case):
    from bb144_mixed import read
    path = root / "extended" / "variant.json"
    variant = read(path)
    qualification = root / "extended" / f"qualification-{case}.json"
    if (variant["sources"] != signatures(root) or set(variant["qualifications"]) != {"0"}
            or variant["qualifications"][str(case)] != digest(qualification)):
        raise ValueError("extended worker identity or qualification changed")
    return digest(path)


class Extended(Decoder):
    def __init__(self, root, case, *, qualified=True):
        if case != 0:
            raise ValueError("the extended worker is qualified for p=0.001 only")
        super().__init__(root, case, qualified=qualified)
        self.certificate = ExtendedCertificate(self, root / "extended" / "certificate.so")
        if qualified:
            self.provenance["certificate_variant_sha256"] = verify(root, case)


def qualify(root, case):
    from bb144_mixed import read, sample
    standard = Decoder(root, case)
    reference_certificate = standard.certificate
    extended_certificate = ExtendedCertificate(standard, root / "extended" / "certificate.so")
    detectors, _ = sample(standard.circuit, "qualification", case, 731, QUALIFICATION_CASES)
    checks = []
    for syndrome in detectors:
        standard.certificate = reference_certificate
        _, left, ltrace, _ = standard.decode(syndrome)
        standard.certificate = extended_certificate
        _, right, rtrace, proof = standard.decode(syndrome)
        if (not np.array_equal(ltrace[left]["valid"], rtrace[right]["valid"])
                or not np.array_equal(ltrace[left]["logical"], rtrace[right]["logical"])):
            raise ValueError("extended certificate changed a representative logical outcome")
        checks.append(int(proof))
    references = []
    for path in sorted((root / "events" / f"{case:02d}").glob("*/*.npz")):
        marker = read(path.with_suffix(".json"))
        if (marker["event_sha256"] != digest(path) or marker["manifest_sha256"] != standard.binding
                or marker["inputs"] != standard.provenance):
            raise ValueError("the original full-path reference changed")
        with np.load(path, allow_pickle=False) as ledger:
            selected = np.flatnonzero((ledger["proof"] == 0) & ledger["trace"][:, 2]["valid"])
            for shot in selected:
                syndrome = ledger["detectors"][shot]
                standard.certificate = extended_certificate
                _, chosen, trace, proof = standard.decode(syndrome)
                old = ledger["trace"][shot, ledger["winners"][shot]]
                if (not np.array_equal(old["valid"], trace[chosen]["valid"])
                        or not np.array_equal(old["logical"], trace[chosen]["logical"])):
                    raise ValueError("extended certificate changed an existing full-path outcome")
                references.append(dict(block=int(path.stem), shot=int(shot), event_sha256=marker["event_sha256"],
                                       proof=int(proof)))
                if len(references) == HARD_CASES:
                    break
        if len(references) == HARD_CASES:
            break
    if len(references) != HARD_CASES or not any(item["proof"] for item in references):
        raise ValueError("insufficient prior full-path challenge cases")
    dest = root / "extended" / f"qualification-{case}.json"
    atomic(dest, dict(status="passed", case=case, manifest_sha256=standard.binding, sources=signatures(root),
                      original_inputs=standard.provenance, representative_proofs=checks, references=references))
    print("qualified extended BB144 certificate", case, len(checks), len(references), flush=True)


def register(root, case):
    from bb144_mixed import read
    path = root / "extended" / f"qualification-{case}.json"
    result = read(path)
    if (case != 0 or result["status"] != "passed" or result["sources"] != signatures(root)
            or len(result["representative_proofs"]) != QUALIFICATION_CASES
            or len(result["references"]) != HARD_CASES):
        raise ValueError("extended certificate lacks qualification")
    atomic(root / "extended" / "variant.json",
           dict(sources=signatures(root), qualifications={str(case): digest(path)}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("mode", choices=("qualify", "register"))
    parser.add_argument("case", type=int, choices=(0,))
    args = parser.parse_args()
    (qualify if args.mode == "qualify" else register)(args.root, args.case)
