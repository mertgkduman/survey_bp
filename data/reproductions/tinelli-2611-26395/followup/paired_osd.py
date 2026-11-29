"""Reduce matched OSD outcomes relative to either audited source convention."""

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from scipy.stats import binomtest

from campaign import SHARDS, TUNED_ARMS, cases, digest, matrix_states, setup, tuned_audit

REFERENCES = ("source_100_osd", "source_99_osd")
ARMS = (*REFERENCES, "tuned_osd")


def compare(root):
    with (root / "tuned-audit.csv").open(newline="") as file:
        official = {(r["code"], float(r["p"]), r["arm"]): r for r in csv.DictReader(file)}
    rows = []
    for case, (code, noise) in enumerate(cases()):
        tuned_audit(root, case, False)
        point, _, model, _ = setup(root, case)
        detectors, logical = model.binary_image()
        paired = np.zeros((len(REFERENCES), 2), np.int64)
        counts = np.zeros(len(ARMS), np.int64)
        shots = 0
        for shard in range(SHARDS):
            lane = point / "tuned" / f"{shard:02d}"
            terminal = json.loads((lane / "complete.json").read_text())
            for chunk, receipt in enumerate(terminal["receipts"]):
                file = lane / f"block-{chunk:03d}.npz"
                marker = file.with_suffix(".json")
                if digest(marker) != receipt or json.loads(marker.read_text())["ledger_sha256"] != digest(file):
                    raise ValueError("paired comparison input changed")
                with np.load(file, allow_pickle=False) as event:
                    failures = []
                    for arm in ARMS:
                        index = TUNED_ARMS.index(arm)
                        fallback = event["performance"][index, :, 3].astype(bool)
                        candidate = np.where(fallback[:, None], event["osd_states"][index], event["candidates"][index, :, 0])
                        bits = matrix_states(model, candidate)
                        if np.any(((detectors @ bits.T).T & 1) != event["syndromes"]):
                            raise ValueError("paired OSD output disagrees with the original detector syndrome")
                        failures.append(np.any(((logical @ bits.T).T & 1) != event["truth"], axis=1))
                tuned = failures[-1]
                shots += len(tuned)
                counts += [int(x.sum()) for x in failures]
                for i, ref in enumerate(failures[:-1]):
                    paired[i] += [int((ref & ~tuned).sum()), int((~ref & tuned).sum())]
        for arm, count in zip(ARMS, counts, strict=True):
            source = official[code, noise, arm]
            if shots != int(source["shots"]) or int(count) != int(source["failures"]):
                raise ValueError("pair totals differ from the independent audit")
        for i, reference in enumerate(REFERENCES):
            rescued, added = map(int, paired[i])
            diff = rescued + added
            rows.append(dict(code=code, p=noise, shots=shots, reference=reference, reference_failures=counts[i],
                             tuned_failures=counts[-1], rescued=rescued, added=added,
                             paired_pvalue=binomtest(added, diff).pvalue if diff else 1.))
    with (root / "tuned-osd-pairs.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    compare(cli.parse_args().root)
