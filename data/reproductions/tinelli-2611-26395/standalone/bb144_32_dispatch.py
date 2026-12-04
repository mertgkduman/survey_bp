"""Continue the BB144 32-sweep stream with per-block certificate provenance."""

import argparse
import errno
from pathlib import Path
import time
from types import SimpleNamespace

import bb144_dispatch as base
import bb144_mixed as original
from bb144_32_extended import Extended
from run import atomic, digest

BASE_LOAD = base.load
AUDITOR = Path(__file__).resolve()


def read_checkpoint(path, default=None):
    for attempt in range(8):
        try:
            return BASE_LOAD(path, default)
        except OSError as exc:
            if exc.errno != errno.ESTALE or attempt == 7:
                raise
            time.sleep(.05 * (attempt + 1))


class DecoderPool:
    def __init__(self, root, case):
        self.root = root
        self.case = case
        self.decoders = {}

    def decoder(self, extended):
        if extended not in self.decoders:
            constructor = Extended if extended else original.Decoder
            self.decoders[extended] = constructor(self.root, self.case)
        return self.decoders[extended]


def audit(root, case, block, *, replay=False, decoder=None):
    pool = decoder if decoder is not None else DecoderPool(root, case)
    marker = read_checkpoint(original.event_path(root, case, block).with_suffix(".json"))
    extended = "certificate_variant_sha256" in marker["inputs"]
    if extended and case != 0:
        raise ValueError("the wider proof is only qualified at the lowest rate")
    return original.audit(root, case, block, replay=replay, decoder=pool.decoder(extended))


def configure(root, mode):
    def worker_decoder(root, case):
        return Extended(root, case) if case == 0 else original.Decoder(root, case)

    def attest(path, record):
        if ("auditor_sha256" in record and record.get("case") == 0 and "events" in record) or "completions" in record:
            record = record | {"extended_auditor_sha256": digest(AUDITOR),
                               "certificate_variant_sha256": digest(root / "extended" / "variant.json")}
        atomic(path, record)

    base.experiment = SimpleNamespace(RATES=original.RATES, ARMS=original.ARMS, SHOTS=original.SHOTS,
                                      phase=original.phase, work=original.work, audit=audit,
                                      Decoder=DecoderPool if mode == "audit" else worker_decoder)
    base.load = read_checkpoint
    base.atomic = attest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    commands = parser.add_subparsers(dest="mode", required=True)
    worker = commands.add_parser("worker")
    worker.add_argument("case", type=int)
    worker.add_argument("lane", type=int)
    worker.add_argument("lanes", type=int)
    worker.add_argument("--max-blocks", type=int)
    lane = commands.add_parser("audit")
    lane.add_argument("task", type=int)
    commands.add_parser("report")
    args = parser.parse_args()
    configure(args.root, args.mode)
    if args.mode == "worker":
        base.worker(args.root, args.case, args.lane, args.lanes, args.max_blocks)
    elif args.mode == "audit":
        base.audit_lane(args.root, *divmod(args.task, base.AUDIT_LANES))
    else:
        binding = digest(args.root / "extended" / "variant.json")
        for lane in range(base.AUDIT_LANES):
            path = original.phase(args.root, 0) / "audits" / f"{lane:02d}.json"
            receipt = read_checkpoint(path)
            if (receipt["certificate_variant_sha256"] != binding
                    or receipt["extended_auditor_sha256"] != digest(AUDITOR)):
                raise ValueError("the extended block audit lacks its variant identity")
        base.report(args.root, final=True)
