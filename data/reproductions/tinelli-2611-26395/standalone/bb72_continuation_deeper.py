"""Qualify and attest a larger bound for the same BB72 likelihood proof."""

import argparse
import ctypes as ct
from pathlib import Path

import numpy as np

import bb72_continuation as continuation
from bb72_continuation import DET_BYTES, DecoderPool, RepresentativeSampler, event_path, phase
from bb72_continuation_native import NativeLogicalCertificate, pool as standard_pool, verify_variant
from factorial import read_json
from run import atomic, digest

MAX_COST_FACTOR = 12
QUALIFICATION_SHOTS = 64
MIN_HARD_REPLAYS = 12


def variant_path(root):
    return root / "native" / "deeper" / "variant.json"


def signatures(root):
    directory = variant_path(root).parent
    return {"driver_sha256": digest(Path(__file__)),
            "source_sha256": digest(directory / "certificate.cc"),
            "library_sha256": digest(directory / "certificate.so"),
            "prior_backend_sha256": verify_variant(root), "maximum_cost_factor": MAX_COST_FACTOR}


def pool(root, case):
    decoded = DecoderPool(root, case)
    certificate = NativeLogicalCertificate(
        decoded.decoder.certificate, variant_path(root).with_name("certificate.so"))
    limit = certificate.lib.certificate_cost_limit
    limit.argtypes = []
    limit.restype = ct.c_double
    if limit() != MAX_COST_FACTOR:
        raise ValueError("the compiled certificate cost factor differs from its registration")
    decoded.decoder.certificate = certificate
    return decoded


def qualify(root, case):
    directory = phase(root, case)
    sampler = RepresentativeSampler(root, read_json(directory / "manifest.json"))
    reference, candidate = standard_pool(root, case), pool(root, case)
    shots, _ = sampler.sample(20418289 + case)
    for shot in shots[:QUALIFICATION_SHOTS]:
        key = shot[:DET_BYTES].tobytes()
        expected = reference.decode(key)
        actual = candidate.decode(key)
        if any(not np.array_equal(a, b) for a, b in zip(expected[:2], actual[:2], strict=True)):
            raise ValueError("the extended certificate changes a representative outcome")
    standard = verify_variant(root)
    challenge = root / "prototype" / f"deeper-triage-{case}.json"
    references = []
    for _, _, proof, index, syndrome in read_json(challenge)["points"]:
        if not proof[1][0]:
            continue
        path = event_path(directory, index)
        marker = read_json(path.with_suffix(".json"))
        if marker.get("certificate_variant_sha256") != standard or marker["sha256"] != digest(path):
            raise ValueError("the established hard outcome has different provenance")
        with np.load(path, allow_pickle=False) as event:
            if event["proof"][syndrome] or np.any(event["sweeps"][syndrome] < 0):
                raise ValueError("the reference must have run all 256 canonical paths")
            shot = event["raw"][np.flatnonzero(event["inverse"] == syndrome)[0]]
            actual = candidate.decode(shot[:DET_BYTES].tobytes())
            if (not np.array_equal(actual[0], event["observed"][syndrome])
                    or not np.array_equal(actual[1], event["valid"][syndrome])):
                raise ValueError("the extended proof changes a full canonical reference")
        references.append((index, syndrome, marker["sha256"], int(actual[2])))
    if len(references) < MIN_HARD_REPLAYS or not any(entry[3] for entry in references):
        raise ValueError("insufficient independently scored hard qualification cases")
    atomic(variant_path(root).with_name(f"qualification-{case}.json"),
           dict(status="passed", case=case, sources=signatures(root), representative=QUALIFICATION_SHOTS,
                challenge_sha256=digest(challenge), canonical_hard_references=references))
    print("extended certificate qualified", case, QUALIFICATION_SHOTS, len(references), flush=True)


def register(root):
    sources = signatures(root)
    qualifications = {}
    for case in range(3):
        path = variant_path(root).with_name(f"qualification-{case}.json")
        receipt = read_json(path)
        if (receipt["status"] != "passed" or receipt["case"] != case or receipt["sources"] != sources
                or receipt["representative"] != QUALIFICATION_SHOTS
                or len(receipt["canonical_hard_references"]) < MIN_HARD_REPLAYS):
            raise ValueError("the extended certificate lacks a qualified outcome replay")
        qualifications[str(case)] = digest(path)
    atomic(variant_path(root), dict(sources=sources, qualifications=qualifications))


def verify(root):
    target = variant_path(root)
    record = read_json(target)
    if (record["sources"] != signatures(root) or set(record["qualifications"]) != {"0", "1", "2"}
            or any(digest(target.with_name(f"qualification-{case}.json")) != sha
                   for case, sha in record["qualifications"].items())):
        raise ValueError("the extended certificate attestation has changed")
    return digest(target)


def work(root, case, lane, lanes):
    binding = verify(root)

    def attest(path, receipt):
        if "candidate_groups" in receipt:
            receipt = receipt | {"certificate_variant_sha256": binding}
        atomic(path, receipt)

    continuation.DecoderPool = pool
    continuation.atomic = attest
    continuation.work(root, case, lane, lanes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    commands = parser.add_subparsers(dest="mode", required=True)
    q = commands.add_parser("qualify")
    q.add_argument("case", type=int, choices=range(3))
    commands.add_parser("register")
    w = commands.add_parser("work")
    w.add_argument("case", type=int, choices=range(3))
    w.add_argument("lane", type=int)
    w.add_argument("lanes", type=int)
    args = parser.parse_args()
    if args.mode == "qualify":
        qualify(args.root, args.case)
    elif args.mode == "register":
        register(args.root)
    else:
        work(args.root, args.case, args.lane, args.lanes)
