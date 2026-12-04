"""Separately qualified 24x certificate for the paired BB144 sweep budgets."""

import argparse
from pathlib import Path
from time import perf_counter

import numpy as np

from bb144_budgets import Decoder, event_path, sample, selected
from bb144_32_extended import ExtendedCertificate
from bb144_mixed import read
from run import atomic, digest

CASE = 0
FRESH = 32
HARD = 8
CANONICAL = 4


def signatures(root):
    extended = root / "extended"
    return {"driver_sha256": digest(Path(__file__)),
            "certificate_driver_sha256": digest(Path(__file__).with_name("bb144_32_extended.py")),
            "library_sha256": digest(extended / "certificate.so"),
            "source_sha256": digest(extended / "certificate.cc"),
            "parent_variant_sha256": digest(extended / "32-variant.json"),
            "budget_manifest_sha256": digest(root / "cases" / "00" / "manifest.json"),
            "budget_qualification_sha256": digest(root / "cases" / "00" / "qualification.json")}


def validate_parent(root):
    variant = read(root / "extended" / "32-variant.json")
    sources = variant["sources"]
    current = signatures(root)
    if (sources["library_sha256"] != current["library_sha256"]
            or sources["source_sha256"] != current["source_sha256"]
            or sources["driver_sha256"] != current["certificate_driver_sha256"]):
        raise ValueError("the staged certificate differs from its qualified 32-sweep variant")


def verify(root):
    validate_parent(root)
    target = root / "extended" / "variant.json"
    qualification = target.with_name("qualification.json")
    variant = read(target)
    if variant["sources"] != signatures(root) or variant["qualification_sha256"] != digest(qualification):
        raise ValueError("the paired-cap certificate identity has changed")
    return digest(target)


class Extended(Decoder):
    def __init__(self, root, case, *, qualified=True):
        if case != CASE:
            raise ValueError("this paired-cap certificate is qualified for the lowest rate only")
        super().__init__(root, case, qualified=qualified)
        self.certificate = ExtendedCertificate(self, root / "extended" / "certificate.so")
        if qualified:
            self.provenance["certificate_variant_sha256"] = verify(root)


def qualification(root):
    validate_parent(root)
    decoder = Decoder(root, CASE)
    old_certificate = decoder.certificate
    new_certificate = ExtendedCertificate(decoder, root / "extended" / "certificate.so")
    detectors, _ = sample(decoder.circuit, "qualification", CASE, 913, FRESH)
    reference_events = []
    event = event_path(root, CASE, 0)
    marker = read(event.with_suffix(".json"))
    if (marker["event_sha256"] != digest(event) or marker["manifest_sha256"] != decoder.binding
            or marker["inputs"] != decoder.provenance):
        raise ValueError("the pilot used a different frozen decoder")
    with np.load(event, allow_pickle=False) as ledger:
        hard = np.flatnonzero(np.any(ledger["proof"] == 0, axis=1))
        if len(hard) < HARD:
            raise ValueError("the pilot has too few untruncated cases for challenge qualification")
        for index in hard[:HARD]:
            reference_events.append((int(index), ledger["detectors"][index].copy(),
                                     selected(ledger["trace"][index], ledger["winners"][index])[["valid", "logical"]].copy()))
    records = []
    for index, syndrome in enumerate(detectors):
        result = {}
        projections = []
        for name, certificate in (("reference", old_certificate), ("extended", new_certificate)):
            decoder.certificate = certificate
            start = perf_counter()
            _, winners, trace, proof = decoder.decode(syndrome)
            result[name + "_seconds"] = perf_counter() - start
            result[name + "_proof"] = proof.tolist()
            projections.append(selected(trace, winners)[["valid", "logical"]].copy())
        if not np.array_equal(*projections):
            raise ValueError("the extended certificate changed fresh paired-cap output")
        if index < CANONICAL:
            _, winners, trace, _ = decoder.decode(syndrome, use_certificate=False, shared=False)
            if not np.array_equal(projections[1], selected(trace, winners)[["valid", "logical"]]):
                raise ValueError("full independent budget trajectories disagree with the certificate")
        records.append(result)
    challenges = []
    decoder.certificate = new_certificate
    for index, syndrome, reference in reference_events:
        _, winners, trace, proof = decoder.decode(syndrome)
        if not np.array_equal(reference, selected(trace, winners)[["valid", "logical"]]):
            raise ValueError("the extended certificate changed a recorded full-path output")
        challenges.append(dict(shot=index, proof=proof.tolist()))
    dest = root / "extended" / "qualification.json"
    atomic(dest, dict(status="passed", case=CASE, sources=signatures(root), original_inputs=decoder.provenance,
                      fresh=records, canonical_full_replays=CANONICAL,
                      pilot_event_sha256=marker["event_sha256"], pilot_challenges=challenges))
    print("qualified paired-cap extended proof", len(records), len(challenges), flush=True)


def register(root):
    validate_parent(root)
    target = root / "extended" / "qualification.json"
    receipt = read(target)
    if (receipt["status"] != "passed" or receipt["case"] != CASE
            or receipt["sources"] != signatures(root) or len(receipt["fresh"]) != FRESH
            or len(receipt["pilot_challenges"]) != HARD or receipt["canonical_full_replays"] != CANONICAL):
        raise ValueError("the paired-cap certificate lacks qualification")
    path = target.with_name("variant.json")
    value = dict(sources=signatures(root), qualification_sha256=digest(target))
    if path.exists() and read(path) != value:
        raise ValueError("the existing paired-cap certificate identity differs")
    if not path.exists():
        atomic(path, value)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("mode", choices=("qualify", "register"))
    args = parser.parse_args()
    (qualification if args.mode == "qualify" else register)(args.root)
