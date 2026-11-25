"""Prepare deterministic, qualified graph banks for soft aSCED width sweeps."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json

import numpy as np

from bp_registry.css import gf2_rank
from run import CODES, bits, gb126_weight_six, parity, read_alist, span_map


STEMS = tuple(CODES)
HARD_WIDTH = {"gb46": 16, "toric128": 64, "gb126": 64}
DEFAULT_WIDTH = 768
MAX_WIDTH = 1536
SOURCE_COMMIT = "816772071486615dfc7d71d1e15df597edc58a26"


def row_roles(splitters):
    roles = []
    for row in splitters:
        labels = np.unique(row[row != 0])
        if len(labels) != 1 or labels[0] not in (1, 3):
            raise ValueError("released affine templates must retain CSS row roles")
        roles.append(int(labels[0]))
    return roles


def fewer_redundant_rows(baseline, measured, delta):
    for label in (1, 3):
        for _ in range(delta // 2):
            for i in np.flatnonzero(np.any(baseline == label, axis=1))[::-1]:
                reduced = np.delete(baseline, i, axis=0)
                if gf2_rank(bits(reduced)) == len(measured):
                    baseline = reduced
                    break
            else:
                raise ValueError("cannot keep the requested overcomplete row count")
    return baseline


def pack(source, output, code, delta, size):
    stem, m, m_oc, _, _ = CODES[code]
    inputs = {}

    def load(relative, *, pauli=True):
        path = source / relative
        inputs[str(relative)] = sha256(path.read_bytes()).hexdigest()
        return read_alist(path, pauli=pauli)

    measured = load(f"Codes/{stem}/{stem}_H_{m}.alist")
    logical = load(f"Codes/{stem}/{stem}_L.alist")
    hbits = bits(measured)
    n = measured.shape[1]
    if (gf2_rank(hbits) != m or gf2_rank(np.vstack((hbits, bits(logical)))) != 2*n-m
            or parity(measured, hbits).any() or parity(logical, hbits).any()):
        raise ValueError("invalid measured stabilizer or logical maps")
    weight = 6 if code == "gb126" else 4
    baseline = None
    templates, qualified = [], []
    measured_roles = {label: measured[np.any(measured == label, axis=1)] == label for label in (1, 3)}

    def add(matrix, mapping, splitters):
        affine = bits(np.vstack((measured, splitters)))
        if (len(splitters) != delta or np.any(np.count_nonzero(splitters, axis=1) != weight)
                or gf2_rank(parity(splitters, hbits)) != delta
                or mapping.shape != (m_oc, m + delta) or gf2_rank(mapping) != m + delta
                or not np.array_equal((mapping @ affine) & 1, bits(matrix))
                or np.any(~np.any(matrix, axis=1))):
            raise ValueError(f"invalid affine transformation in {code}, delta {delta}, graph {len(qualified)}")
        qualified.append((matrix, mapping, splitters))

    if code == "gb126":
        baseline = load(f"Codes/{stem}/{stem}_H_{m_oc}.alist")
        if delta == 2:
            for matrix, mapping in gb126_weight_six(measured, baseline, min(size, HARD_WIDTH[code])):
                add(matrix, mapping, matrix[-delta:])
        reduced = fewer_redundant_rows(baseline, measured, delta)
        base_map = span_map(hbits, bits(reduced))
        mapping = np.zeros((m_oc, m + delta), np.uint8)
        mapping[:-delta, :m], mapping[-delta:, m:] = base_map, np.eye(delta, dtype=np.uint8)
        templates.append((mapping, [1]*(delta//2) + [3]*(delta//2)))
    else:
        folder = f"Extended_PCMs/{stem}_H_{m_oc}_delta{delta}"
        num_released = len(list((source / folder / "H0").glob("H0_l*.alist")))
        for index in range(min(size, num_released)):
            extended = load(f"{folder}/H0/H0_l{index}.alist")
            matrix = load(f"{folder}/H/H_l{index}.alist")
            mapping = load(f"{folder}/M/M_l{index}.alist", pauli=False)
            if not np.array_equal(extended[:m], measured):
                raise ValueError("released affine basis changes the measured prefix")
            splitters = extended[m:]
            add(matrix, mapping, splitters)
            templates.append((mapping, row_roles(splitters)))
    prefix = len(qualified)
    seen = {np.ascontiguousarray(item[2]).tobytes() for item in qualified}
    rng = np.random.default_rng(np.random.SeedSequence([260506547, 261124, STEMS.index(code), delta]))
    pauli = np.array([[0, 3], [1, 2]], np.uint8)
    transformed_measured = [(mapping[:, :m] @ hbits) & 1 for mapping, _ in templates]
    for index in range(prefix, size):
        template = (index - prefix) % len(templates)
        mapping, roles = templates[template]
        for _ in range(10_000):
            splitters = np.zeros((delta, n), np.uint8)
            for q, role in enumerate(roles):
                peers = measured_roles[role]
                within = np.asarray(roles[:q]) == role
                for _ in range(4_000):
                    support = rng.choice(n, weight, replace=False)
                    if np.any(peers[:, support].sum(axis=1) > 1):
                        continue
                    if np.any((splitters[:q][within][:, support] != 0).sum(axis=1) > 1):
                        continue
                    splitters[q, support] = role
                    break
                else:
                    raise ValueError("splitter support search exhausted")
            identity = splitters.tobytes()
            if identity not in seen and gf2_rank(parity(splitters, hbits)) == delta:
                seen.add(identity)
                break
        else:
            raise ValueError("distinct full-rank splitter search exhausted")
        sym = transformed_measured[template] ^ ((mapping[:, m:] @ bits(splitters)) & 1)
        add(pauli[sym[:, :n], sym[:, n:]], mapping, splitters)
    matrices, maps, splitters = (np.stack(v) for v in zip(*qualified, strict=True))
    archive = output / f"{code}-d{delta}.npz"
    np.savez_compressed(archive, checks=matrices, maps=maps, splitters=splitters,
                        measured=measured, logical=logical)
    payload = dict(code=code, delta=delta, size=size, weight=weight,
                   reference_prefix_graphs=prefix, source_commit=SOURCE_COMMIT, input_sha256=inputs,
                   sha256=sha256(archive.read_bytes()).hexdigest())
    archive.with_suffix(".json").write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(code, delta, size, prefix, payload["sha256"], flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--code", required=True, choices=STEMS)
    parser.add_argument("--delta", required=True, choices=(2, 4), type=int)
    parser.add_argument("--size", default=DEFAULT_WIDTH, type=int)
    args = parser.parse_args()
    if not 1 <= args.size <= MAX_WIDTH:
        parser.error("size outside bank limit")
    pack(args.source, args.output, args.code, args.delta, args.size)
