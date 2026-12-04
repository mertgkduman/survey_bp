"""Qualify, independently score and reduce the paired 50-error width ledgers."""

import argparse
from pathlib import Path

import numpy as np
from scipy.stats import binom

from bb72_precision import summarize
from campaign import matrix_states
from factorial import read_json
from run import atomic, cases, digest, interval
from select_arms import write_csv
from width50 import (CAP, METRICS, SHOTS, TARGET, WIDTHS, Decoder, Sampler, decode_batch,
                     event_path, observation_word, packed, phase, read_rows, weighted_sweeps)

LANES = 32


def selected(trace, winners):
    return trace[winners][["valid", "logical"]]


def exact_work(sampler, decoder):
    # Repeat each single-site state with multiplicity 15 / number of states.
    sizes = sampler.sizes
    if np.any(15 % sizes):
        raise ValueError("cannot enumerate the uniform single-fault mixture with integer weights")
    single = sampler.signatures[np.arange(len(sizes))[:, None], np.arange(15) % sizes[:, None] + 1]
    raw, counts = np.unique(single.reshape(-1, single.shape[-1]), axis=0, return_counts=True)
    totals = np.zeros((len(WIDTHS), len(METRICS)), np.int64)
    work = np.zeros(len(WIDTHS), np.int64)
    for start in range(0, len(raw), SHOTS):
        sample = decode_batch(raw[start:start + SHOTS], decoder)
        weights = counts[start:start + SHOTS]
        totals += np.einsum("i,ijk->jk", weights, sample["outcomes"])
        work += weighted_sweeps(sample["sweeps"], sample["inverse"], weights)
    zero = decode_batch(np.zeros_like(raw[:1]), decoder)
    w0, w1 = binom.pmf((0, 1), len(sizes), sampler.p)
    return (w0 * zero["outcomes"][0] + w1 * totals / counts.sum(),
            w0 * weighted_sweeps(zero["sweeps"], zero["inverse"]) + w1 * work / counts.sum())


def legacy(root, case):
    binding = read_json(root / "legacy.json")
    ten = Path(binding["root"])
    audit = ten / "bb72-ten-receipt.json"
    path = ten / "continuation" / f"{case:02}" / "manifest.json"
    if digest(audit) != binding["audit_sha256"] or digest(path) != read_json(audit)["manifests"][str(case)]:
        raise ValueError("earlier BB72 physical and decoder manifest changed")
    manifest = read_json(path)
    work = root / "bb72-ten-work.csv"
    receipt = read_json(work.with_suffix(".json"))
    if (receipt["status"] != "passed" or receipt["source_table_sha256"] != digest(ten / "bb72-ten-errors.csv")
            or receipt["work_table_sha256"] != digest(work)):
        raise ValueError("legacy executed-work observations were not audited")
    rows = {int(row["k"]): row for row in read_rows(work) if int(row["case"]) == case}
    return manifest, rows


def qualify(root, case):
    directory = phase(root, case)
    path = directory / "manifest.json"
    manifest = read_json(path)
    sampler, decoder = Sampler(directory, manifest), Decoder(root, manifest)
    raw, _ = sampler.draw(0, check=True)
    detectors = np.unpackbits(raw, axis=1, count=decoder.nd, bitorder="little")
    # Check ordinary draws as well as the longest observed certificate paths.
    observed = [decoder.decode_widths(d) for d in detectors[:24]]
    order = sorted(range(len(observed)), key=lambda j: observed[j][3] or WIDTHS[-1], reverse=True)
    checks = sorted(set(range(8)) | set(order[:8]))
    for i in checks:
        trace, winner, _, proof = observed[i]
        full, final, _, _ = decoder.decode_widths(detectors[i], use_certificate=False)
        live = trace["sweeps"] >= 0
        if not np.array_equal(selected(trace, winner), selected(full, final)) or not np.array_equal(
                trace["sweeps"][live], full["sweeps"][live]):
            raise ValueError(f"canonical full-width replay differs at case {case}, proof {proof}")
    if manifest["prior_n"]:
        old, work = legacy(root, case)
        exact = np.asarray(old["exact_rates"])
        low_work = np.asarray([float(work[k]["exact_weighted_sweeps"]) for k in WIDTHS])
    else:
        exact, low_work = exact_work(sampler, decoder)
    atomic(directory / "qualification.json", dict(case=case, status="passed", manifest_sha256=digest(path),
        replays=len(checks), exact_weighted_errors=exact.tolist(), exact_weighted_sweeps=low_work.tolist()))
    print("qualified", case, len(checks), "full replays", flush=True)


def check_block(ledger, marker, raw, faults, decoder, take, replay):
    if digest(ledger) != marker["sha256"]:
        raise ValueError("sealed width event hash changed")
    bits = np.unpackbits(raw, count=decoder.nd + decoder.no, axis=1, bitorder="little")
    keys = np.packbits(bits[:, :decoder.nd], axis=1, bitorder="little")
    unique_keys, inverse = np.unique(keys, axis=0, return_inverse=True)
    inverse = inverse.reshape(-1)
    unique = np.unpackbits(unique_keys, count=decoder.nd, axis=1, bitorder="little")
    truth = observation_word(bits[:, decoder.nd:])
    with np.load(ledger, allow_pickle=False) as event:
        if any(not np.array_equal(event[k], value) for k, value in (
                ("raw", raw), ("faults", faults), ("inverse", inverse))):
            raise ValueError("physical input replay changed")
        offsets, groups, values = event["offsets"], event["groups"], event["values"]
        n, ngroups = len(unique), len(decoder.model.columns)
        if (len(offsets) != n * len(WIDTHS) + 1 or offsets[0] != 0 or offsets[-1] != len(groups)
                or len(groups) != len(values) or np.any(np.diff(offsets) < 0) or np.any(groups >= ngroups)):
            raise ValueError("invalid sparse width candidates")
        owners = np.repeat(np.arange(n * len(WIDTHS)), np.diff(offsets))
        if np.any(np.diff(owners * ngroups + groups) <= 0):
            raise ValueError("duplicate categorical state in a width witness")
        state = np.zeros((n * len(WIDTHS), ngroups), np.uint8)
        state[owners, groups] = values
        state = state.reshape(n, len(WIDTHS), ngroups)
        matched, observed = np.empty((n, len(WIDTHS)), bool), np.empty((n, len(WIDTHS)), np.uint16)
        for width in range(len(WIDTHS)):
            coordinates = matrix_states(decoder.model, state[:, width])
            matched[:, width] = np.all(((decoder.h @ coordinates.T).T & 1) == unique, axis=1)
            observed[:, width] = observation_word((decoder.logical @ coordinates.T).T & 1)
        wrong, missed = observed[inverse] != truth[:, None], ~matched[inverse]
        outcomes = np.stack((wrong, missed, wrong | missed), axis=-1)
        proof, winners, sweeps = event["proof"], event["winners"], event["sweeps"]
        visited = np.where(proof == 0, WIDTHS[-1], proof)
        live = np.arange(WIDTHS[-1] + 1)[None, :] <= visited[:, None]
        if (not np.array_equal(matched, event["valid"]) or not np.array_equal(observed, event["observations"])
                or not np.array_equal(outcomes, event["outcomes"])
                or not np.array_equal(outcomes.sum(axis=0), marker["counts"])
                or not np.array_equal(weighted_sweeps(sweeps, inverse), marker["sweeps"])
                or np.any(winners[:, 0] != 0) or np.any(winners[:, 1:] < 1)
                or np.any(winners[:, 1:] > np.minimum(np.asarray(WIDTHS[1:]), visited[:, None]))
                or np.any(sweeps[live] < 0) or np.any(sweeps[~live] != -1)):
            raise ValueError("independent detector, logical or sweep audit disagrees")
        native = decoder.bb72.certificate if decoder.bb72 is not None else decoder.certificate
        for row in np.flatnonzero((proof > 0) & unique.any(axis=1)):
            width = max(1, np.searchsorted(WIDTHS, proof[row]))
            syndrome = packed(unique[row])
            if decoder.bb72 is None:
                _, _, cost = decoder.choice(state[row, width], syndrome)
            else:
                _, cost = summarize(state[row, width], decoder.bb72.sig, decoder.bb72.priors)
            if not matched[row, width] or not native.same_logical(syndrome, int(observed[row, width]), cost):
                raise ValueError("a stopped width has no verified likelihood certificate")
        retries = set(np.unique(inverse[:take][outcomes[:take, -1, 0]]).tolist())
        if replay:
            retries.add(0)
        for row in retries:
            trace, winner, _, _ = decoder.decode_widths(unique[row], use_certificate=False)
            used = live[row]
            if (not np.array_equal(trace[winner]["valid"], matched[row])
                    or not np.array_equal(trace[winner]["logical"], observed[row])
                    or not np.array_equal(trace["sweeps"][used], sweeps[row, used])):
                raise ValueError("an audited trajectory differs from full canonical replay")
        return outcomes[:take], weighted_sweeps(sweeps, inverse[:take])


def audit(root, case, lane):
    directory = phase(root, case)
    identity = directory / "manifest.json"
    stop_path = directory / "complete.json"
    manifest, stop = read_json(identity), read_json(stop_path)
    binding = digest(identity)
    if stop["manifest_sha256"] != binding or stop["status"] != "reached":
        raise ValueError("audit needs a matching completed common prefix")
    destination = directory / "audits" / f"{lane:02}.json"
    if destination.exists():
        saved = read_json(destination)
        if saved["stop_sha256"] != digest(stop_path) or saved.get("auditor_sha256") != digest(Path(__file__)):
            raise ValueError("foreign audit receipt")
        return
    sampler, decoder = Sampler(directory, manifest), Decoder(root, manifest)
    totals, work = np.zeros((len(WIDTHS), len(METRICS)), np.int64), np.zeros(len(WIDTHS), np.int64)
    shots, last, chain = 0, None, []
    for block in range(lane, stop["blocks"], LANES):
        path = event_path(directory, block)
        marker = read_json(path.with_suffix(".json"))
        if marker["manifest_sha256"] != binding or marker["block"] != block:
            raise ValueError("foreign width ledger")
        take = stop["last_shots"] if block == stop["blocks"] - 1 else SHOTS
        flags, sweeps = check_block(path, marker, *sampler.draw(block), decoder, take, block % 401 == 0)
        totals += flags.sum(axis=0)
        work += sweeps
        shots += take
        chain.append(marker["sha256"])
        if block == stop["blocks"] - 1:
            last = flags[-1, :, 0].astype(int).tolist()
    destination.parent.mkdir(exist_ok=True)
    atomic(destination, dict(case=case, lane=lane, stop_sha256=digest(stop_path),
           auditor_sha256=digest(Path(__file__)), shots=shots,
           counts=totals.tolist(), sweeps=work.tolist(), chain=chain, last=last))


def report(root):
    rows, receipts = [], {}
    for case, (code, p) in enumerate(cases()):
        directory = phase(root, case)
        stop_path = directory / "complete.json"
        paths = [directory / "audits" / f"{lane:02}.json" for lane in range(LANES)]
        if not stop_path.exists() or not all(path.exists() for path in paths):
            continue
        stop = read_json(stop_path)
        manifest = read_json(directory / "manifest.json")
        qual = read_json(directory / "qualification.json")
        audit_rows = [read_json(path) for path in paths]
        for lane, summary in enumerate(audit_rows):
            if (summary["case"] != case or summary["lane"] != lane or summary["stop_sha256"] != digest(stop_path)
                    or len(summary["chain"]) != len(range(lane, stop["blocks"], LANES))):
                raise ValueError("wrong or incomplete independent audit lanes")
        counts = np.asarray([row["counts"] for row in audit_rows]).sum(axis=0)
        sweeps = np.asarray([row["sweeps"] for row in audit_rows]).sum(axis=0)
        total = counts + manifest["prior_counts"]
        n = sum(row["shots"] for row in audit_rows)
        last = next(row["last"] for row in audit_rows if row["last"] is not None)
        if (n != stop["new_shots"] or total.tolist() != stop["counts"] or sweeps.tolist() != stop["sweeps"]
                or min(total[:, 0]) < TARGET or min(total[:, 0] - last) >= TARGET):
            raise ValueError("independent audit did not recover the first qualifying shot")
        exact = np.asarray(qual["exact_weighted_errors"])
        low_work = np.asarray(qual["exact_weighted_sweeps"])
        mass = binom.sf(1, manifest["sites"], p)
        prior_n = manifest["prior_n"]
        final_n = n + prior_n
        cohorts = [(n, counts)]
        if prior_n:
            previous, work = legacy(root, case)
            old = np.asarray(previous["previous_counts"])
            orig_n = previous["previous_shots"]
            cohorts.append((orig_n, old))
            if prior_n > orig_n:
                cohorts.append((prior_n-orig_n, np.asarray(manifest["prior_counts"])-old))
            sweeps += [int(work[k]["conditional_sweeps"]) for k in WIDTHS]
        for i, width in enumerate(WIDTHS):
            row = dict(case=case, code=code, p=p, k=width, conditional_shots=final_n,
                       new_representative_shots=n, target=TARGET, status="audited",
                       conditional_sweeps=int(sweeps[i]), mean_sweeps=float(low_work[i]+mass*sweeps[i]/final_n))
            for j, metric in enumerate(METRICS):
                bound = sum((size * np.asarray(interval(int(values[i,j]), size, .05/len(cohorts)))
                             for size, values in cohorts), start=np.zeros(2)) / final_n
                row.update({f"{metric}_errors": int(total[i,j]), f"{metric}_rate": float(exact[i,j]+mass*total[i,j]/final_n),
                            f"{metric}_lo95": float(exact[i,j]+mass*bound[0]),
                            f"{metric}_hi95": float(exact[i,j]+mass*bound[1])})
            rows.append(row)
        receipts[str(case)] = [digest(path) for path in paths]
    if rows:
        csv = root / "width50-audited.csv"
        temporary = csv.with_suffix(".tmp")
        write_csv(temporary, list(rows[0]), rows)
        temporary.replace(csv)
        atomic(csv.with_suffix(".json"), dict(status="passed", target=TARGET, rows=len(rows),
                                               cases=receipts, csv_sha256=digest(csv)))
    print(f"Audited {len(receipts)} of {len(cases())} rates and {len(rows)} width measurements", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("qualify", "audit", "report"):
        mode = commands.add_parser(action)
        mode.add_argument("root", type=Path)
        if action != "report":
            mode.add_argument("case", type=int)
        if action == "audit":
            mode.add_argument("lane", type=int)
    options = vars(parser.parse_args())
    {"qualify": qualify, "audit": audit, "report": report}[options.pop("action")](**options)
