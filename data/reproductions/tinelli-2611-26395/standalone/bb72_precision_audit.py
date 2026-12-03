"""Independently validate emitted BB72 outcomes, nested selection and evidence."""
import argparse
from pathlib import Path

import numpy as np
from scipy.sparse import vstack

from bb72_precision import CAP, CASES, DET_BYTES, WIDTHS, Decoder, stimulus
from campaign import matrix_states, setup
from factorial import read_json, stimulus as original_stimulus
from audit import independent_forms, parity_basis
from run import atomic, digest


def qualified(root, parent):
    reference = None
    checks = []
    for case in CASES:
        decoder = Decoder(root, case)
        _, circuit, model, _ = setup(root, case)
        h, logical = model.binary_image()
        joint = vstack((h, logical), format="csr")
        basis = parity_basis(joint)
        if reference is not None and (joint.shape != reference.shape or (joint != reference).nnz):
            raise ValueError("ordered original binary maps changed over noise rates")
        reference = joint
        for rows in decoder.forms:
            if not independent_forms(rows, basis):
                raise ValueError("shared affine rows fail the joint logical rank check")
        s, _ = original_stimulus(circuit, case, 0)
        packed = np.packbits(s, axis=1, bitorder="little")
        candidates = np.unique(packed[packed.any(axis=1)], axis=0)
        checked = proven = 0
        for ix in np.linspace(0, len(candidates)-1, min(7, len(candidates)), dtype=int):
            syndrome = candidates[ix]
            quick, ch, _, stop = decoder.decode(syndrome)
            full, cf, _, _ = decoder.decode(syndrome, use_certificate=False)
            if not np.array_equal(quick[ch][["valid", "logical"]], full[cf][["valid", "logical"]]):
                raise ValueError(f"certificate or nested path selection differs from exhaustive replay for {case}")
            checked += 1
            proven += stop > 0

        old_path = parent / "audit" / f"{case:02d}-bp-00.npz"
        old_marker = read_json(old_path.with_suffix(".json"))
        if old_marker["ledger_sha256"] != digest(old_path):
            raise ValueError("previous audited shot evidence changed")
        with np.load(old_path, allow_pickle=False) as old:
            for i in np.linspace(0, len(packed)-1, 6, dtype=int):
                trace, winner, _, _ = decoder.decode(packed[i])
                _, truth = original_stimulus(circuit, case, 0)
                obs = int.from_bytes(np.packbits(truth[i], bitorder="little").tobytes(), "little")
                for column, k in enumerate(WIDTHS):
                    key = "w0_d0_k1" if k == 1 else f"w4_d2_k{k}"
                    if key in old:
                        outcome = trace[winner[column]]
                        expected = (int(outcome["logical"] != obs), int(not outcome["valid"]))
                        if tuple(old[key][i, :2]) != expected:
                            raise ValueError("new selection or original parity scoring differs from factorial evidence")
        checks.append(dict(case=case, exhaustive_replays=checked, certified_replays=int(proven),
                           previous_paired_shots=6, bank_sha256=digest(root / f"bank-{case}.json")))
    atomic(root / "qualification.json", {"status":"passed", "checks":checks,
                                         "auditor_sha256":digest(Path(__file__))})


def score_marker(root, marker, decoder):
    record = read_json(marker)
    case, stratum, block = (record[k] for k in ("case","stratum","block"))
    if marker.stem != f"{case}-{stratum:02d}-{block:05d}":
        raise ValueError("shard name conflicts with its receipt")
    event = marker.with_suffix(".npz")
    receipt = root / "audited" / marker.name
    decision = dict(event_sha256=digest(event), marker_sha256=digest(marker),
                    auditor_sha256=digest(Path(__file__)), case=case, stratum=stratum, block=block)
    if (record["event_sha256"] != decision["event_sha256"] or
            record["design_sha256"] != digest(root/"design.json") or
            record["worker_sha256"] != digest(Path(__file__).with_name("bb72_precision.py"))):
        raise ValueError("event does not match frozen runner and design")
    if receipt.exists():
        previous = read_json(receipt)
        if any(previous.get(k) != v for k,v in decision.items()):
            raise ValueError(f"existing audit differs for {marker.stem}")
        return
    raw, weights = stimulus(root, case, stratum, block, record["requested"])
    packed, inverse = np.unique(raw[:, :DET_BYTES], axis=0, return_inverse=True)
    inverse = inverse.reshape(-1)
    with np.load(event, allow_pickle=False) as data:
        for name, expected in (("raw",raw), ("multiplicity",weights), ("inverse",inverse)):
            if not np.array_equal(data[name], expected):
                raise ValueError(f"changed cohort or multiplicity for {marker.stem}")
        traces, winners, states, stops = (data[k] for k in ("trace","winner","states","stopped"))
    ns = len(packed)
    if (traces.shape != (ns, WIDTHS[-1]+1) or winners.shape != (ns, len(WIDTHS))
            or stops.shape != (ns,) or states.shape != (ns, len(WIDTHS), len(decoder.priors))):
        raise ValueError("shot and path ledger shapes disagree")
    syndrome = np.unpackbits(packed, axis=1, bitorder="little")
    count = np.where(stops != 0, stops, WIDTHS[-1])
    live = np.arange(1+WIDTHS[-1])[None,:] <= count[:,None]
    if (np.any(traces["sweeps"][live] < 0) or np.any(traces["sweeps"][live] > CAP)
            or np.any(traces["sweeps"][~live] != -1) or np.any(traces["sweeps"][live & syndrome.any(axis=1)[:,None]] == 0)):
        raise ValueError("visited BP paths are outside the frozen prefix or cap")
    for i, (row, stop) in enumerate(zip(traces, stops, strict=True)):
        if winners[i,0] != 0:
            raise ValueError("the single-path control has the wrong witness")
        for column, width in enumerate(WIDTHS[1:], 1):
            admissible = np.flatnonzero(row["valid"][1:min(width,count[i])+1]) + 1
            chosen = admissible[np.argmin(row["nll"][admissible])] if len(admissible) else 1
            if winners[i,column] != chosen:
                raise ValueError("the retained path is not the stable minimum original-prior path")
        if stop and syndrome[i].any():
            p = int.from_bytes(packed[i].tobytes(), "little")
            final = row[stop]
            if not final["valid"] or not decoder.certificate.same_logical(p,int(final["logical"]),float(final["nll"])):
                raise ValueError("truncated paths lack a sufficient original-model certificate")
    h, logical = decoder.model.binary_image()
    n = int(weights.sum())
    truth = np.ascontiguousarray(raw[:, DET_BYTES:]).view("<u2").ravel()
    metric = np.empty((len(WIDTHS), 3), dtype=np.int64)
    selected = traces[np.arange(ns)[:, None], winners]
    for k in range(len(WIDTHS)):
        coordinates = matrix_states(decoder.model,states[:,k])
        valid = np.all(((h @ coordinates.T).T & 1) == syndrome, axis=1)
        logical_bits = (logical @ coordinates.T).T & 1
        obs = np.ascontiguousarray(np.packbits(logical_bits,axis=1,bitorder="little")).view("<u2").ravel()
        nll = np.add.accumulate(decoder.priors[np.arange(states.shape[2]), states[:,k]],axis=1)[:,-1]
        measured = selected[:,k]
        if (not np.array_equal(valid, measured["valid"]) or not np.array_equal(obs, measured["logical"])
                or not np.array_equal(nll,measured["nll"])):
            raise ValueError("witness candidate disagrees with the independent original model projection")
        wrong, bad = obs[inverse] != truth, ~valid[inverse]
        metric[k] = weights @ wrong, weights @ bad, weights @ (wrong | bad)
    if n != record["shots"]:
        raise ValueError("shot denominator changed")
    receipt.parent.mkdir(exist_ok=True)
    atomic(receipt, decision | dict(shots=n, records=len(raw), syndromes=ns, certified=int(np.count_nonzero(stops)),
                                  logical=metric[:,0].tolist(), detector=metric[:,1].tolist(), block_failures=metric[:,2].tolist()))


def audit(root, case):
    decoder = Decoder(root, case)
    for marker in sorted((root/"events").glob(f"{case}-*.json")):
        score_marker(root, marker, decoder)
    print("audited", case, len(list((root/"audited").glob(f"{case}-*.json"))), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    actions = parser.add_subparsers(dest="command",required=True)
    action = actions.add_parser("case")
    action.add_argument("case",type=int,choices=CASES)
    action = actions.add_parser("qualify")
    action.add_argument("parent",type=Path)
    args = parser.parse_args()
    if args.command == "case":
        audit(args.root,args.case)
    else:
        qualified(args.root,args.parent)
