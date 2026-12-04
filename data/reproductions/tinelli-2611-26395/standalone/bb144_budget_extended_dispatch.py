"""Continue paired BB144 budgets with version-bound per-block audit."""
import argparse
import errno
from pathlib import Path
import time
from types import SimpleNamespace

import bb144_budget_dispatch as paired
import bb144_budgets as original
from bb144_budget_extended import Extended
from run import atomic, digest

base = paired.base
BASE_LOAD = base.load
SOURCE = Path(__file__).resolve()


def read_checkpoint(path, default=None):
    for attempt in range(8):
        try:
            return BASE_LOAD(path, default)
        except OSError as error:
            if error.errno != errno.ESTALE or attempt == 7:
                raise
            time.sleep(.05 * (attempt + 1))


class DecoderPool:
    def __init__(self, root, case):
        self.root, self.case = root, case
        self.decoders = {}

    def decoder(self, use_extended):
        if use_extended not in self.decoders:
            self.decoders[use_extended] = (Extended(self.root, self.case, qualified=True)
                                            if use_extended else original.Decoder(self.root, self.case))
        return self.decoders[use_extended]


def audit(root, case, block, *, replay=False, decoder=None):
    pool = decoder if decoder is not None else DecoderPool(root, case)
    marker = read_checkpoint(original.event_path(root, case, block).with_suffix(".json"))
    if marker is None or not isinstance(marker.get("inputs"), dict):
        raise ValueError("missing audited event identity")
    variant = marker["inputs"].get("certificate_variant_sha256")
    if variant is not None:
        if case != 0 or variant != digest(root / "extended" / "variant.json"):
            raise ValueError("event uses an unregistered certificate variant")
    return original.audit(root, case, block, replay=replay, decoder=pool.decoder(variant is not None))


def configure(root, mode):
    def worker_decoder(root, case):
        return Extended(root, case, qualified=True) if case == 0 else original.Decoder(root, case)

    def attest(path, record):
        if (("auditor_sha256" in record and record.get("case") == 0 and "events" in record)
                or "completions" in record or "results_receipt_sha256" in record):
            record = record | {"extended_auditor_sha256": digest(SOURCE),
                               "certificate_variant_sha256": digest(root / "extended" / "variant.json")}
        atomic(path, record)

    base.experiment = SimpleNamespace(RATES=original.RATES, ARMS=original.ARMS, SHOTS=original.SHOTS,
        phase=original.phase, work=original.work, audit=audit,
        Decoder=DecoderPool if mode == "audit" else worker_decoder)
    base.load = read_checkpoint
    base.atomic = attest
    paired.atomic = attest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    commands = parser.add_subparsers(dest="mode", required=True)
    worker = commands.add_parser("worker")
    worker.add_argument("case", type=int, choices=range(len(original.RATES)))
    worker.add_argument("lane", type=int)
    worker.add_argument("lanes", type=int)
    worker.add_argument("--max-blocks", type=int)
    lane = commands.add_parser("audit")
    lane.add_argument("task", type=int, choices=range(base.AUDIT_LANES * len(original.RATES)))
    report = commands.add_parser("report")
    report.add_argument("--final", action="store_true")
    commands.add_parser("monitor")
    args = parser.parse_args()
    configure(args.root, args.mode)
    if args.mode == "worker":
        base.worker(args.root, args.case, args.lane, args.lanes, args.max_blocks)
    elif args.mode == "audit":
        base.audit_lane(args.root, *divmod(args.task, base.AUDIT_LANES))
    elif args.mode == "monitor":
        while not base.report(args.root):
            time.sleep(60)
    else:
        if args.final:
            binding = digest(args.root / "extended" / "variant.json")
            for index in range(base.AUDIT_LANES):
                receipt = read_checkpoint(original.phase(args.root, 0) / "audits" / f"{index:02d}.json")
                if (receipt is None or receipt.get("certificate_variant_sha256") != binding
                        or receipt.get("extended_auditor_sha256") != digest(SOURCE)):
                    raise ValueError("case zero audit lacks qualified backend provenance")
        done = base.report(args.root, final=args.final)
        if args.final:
            paired.paired_report(args.root)
        print("all rates reached target" if done else "sampling", flush=True)


if __name__ == "__main__":
    main()
