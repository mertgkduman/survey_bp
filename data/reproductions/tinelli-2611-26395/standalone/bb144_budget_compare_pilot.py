"""Audit the paired BB144 pilot with both likelihood proofs in isolation."""

import argparse
from pathlib import Path

import numpy as np

import bb144_budgets as standard
import bb144_budget_extended_dispatch as extended
from bb144_budget_extended import Extended
from run import atomic, digest


def compare(root):
    directory = root / "extended"
    isolate = directory / "pilot"
    isolate.mkdir(parents=True, exist_ok=True)
    for name in ("cases", "parent", "frozen", "inputs.sha256", "extended"):
        target = root / name
        link = isolate / name
        if not link.is_symlink():
            link.symlink_to(target)
        if link.resolve(strict=True) != target.resolve(strict=True):
            raise ValueError("the isolated audit has a different budget input")

    original = standard.event_path(root, 0, 0)
    replay = standard.event_path(isolate, 0, 0)
    expected = standard.audit(root, 0, 0, replay=True)
    decoder = Extended(isolate, 0)
    standard.work(isolate, 0, 0, decoder=decoder)
    measured = extended.audit(isolate, 0, 0, replay=True)
    if not np.array_equal(expected, measured):
        raise ValueError("the stronger proof changed a paired BB144 pilot outcome")

    receipt = dict(status="passed", case=0, block=0, shots=standard.SHOTS,
                   arms=list(standard.ARMS), logical_errors=measured[:, :, 0].sum(axis=0).tolist(),
                   original_event_sha256=digest(original), extended_event_sha256=digest(replay),
                   variant_sha256=digest(directory / "variant.json"), dispatcher_sha256=digest(Path(extended.__file__)),
                   audit_sha256=digest(Path(__file__)))
    atomic(directory / "pilot-audit.json", receipt)
    print("Both proofs passed the independent paired pilot comparison", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    compare(parser.parse_args().root.resolve())
