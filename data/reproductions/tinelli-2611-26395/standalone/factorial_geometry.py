"""Count 4-cycles introduced by affine rows in the mixed Tanner graphs."""

import argparse
from pathlib import Path

import numpy as np

from factorial import ANCHORS, DEPTHS, FAMILIES, PATHS, bank_file, graph_at
from audit import read_json
from campaign import setup
from run import digest
from select_arms import write_csv


def geometry(root, destination):
    gate = read_json(root / "factorial-banks.json")
    rows = []
    for code, case in ANCHORS.items():
        bank_path = bank_file(root, case)
        bank = read_json(bank_path)
        if gate["status"] != "passed" or gate["sha256"][str(case)] != digest(bank_path):
            raise ValueError("calculate geometry only for a verified bank")
        _, _, model, identity = setup(root, case)
        if identity != bank["identity"]:
            raise ValueError("unexpected graph input")
        h, _ = model.binary_image()
        owners = np.repeat(np.arange(len(model.columns)), [g.rank for g in model.columns])
        basis_rows = [set(h.indices[h.indptr[i]:h.indptr[i+1]]) for i in range(h.shape[0])]
        for family in FAMILIES:
            original = basis_rows + [basis_rows[a] ^ basis_rows[b] for a, b in bank["families"][family]]
            neighborhoods = [{int(owners[i]) for i in row} for row in original]
            for weight, limit in bank["max_paths"].items():
                weight = int(weight)
                for delta in DEPTHS:
                    added = []
                    for graph in range(limit // (1 << delta)):
                        forms = [{int(owners[i]) for i in row} for row in graph_at(bank, weight, delta, graph)]
                        introduced = 0
                        earlier = list(neighborhoods)
                        for form in forms:
                            for old in earlier:
                                overlap = len(form & old)
                                introduced += overlap * (overlap - 1) // 2
                            earlier.append(form)
                        added.append(introduced)
                    for k in PATHS:
                        if k <= limit and k % (1 << delta) == 0:
                            count = k // (1 << delta)
                            prefix = added[:count]
                            rows.append(dict(code=code, family=family, weight=weight, delta=delta, k=k,
                                             batches=count, aff_edges_per_graph=weight*delta,
                                             min_added_four_cycles=min(prefix),
                                             max_added_four_cycles=max(prefix),
                                             mean_added_four_cycles=float(np.mean(prefix)),
                                             cycle_free_graphs=prefix.count(0)))
    write_csv(destination, list(rows[0]), rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    geometry(args.root, args.output)
