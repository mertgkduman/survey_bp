"""Qualify, score and collect the paired BB70 aSCED width ledgers."""

import argparse
import csv
from pathlib import Path
from time import perf_counter

import numpy as np
import stim

from bb70_campaign import (AUDIT_LANES, CAP, CASES, EXACT_LANES, HERE, MAX_BLOCKS, METRICS, MODELS, SEEDS,
                      SHOTS, TARGET, WIDTHS, Sampler, WidthDecoder, decode_batch, event, folder,
                      iids, inputs, ready, save_result, sweep_work, train)
from bb144_mixed import projections
from bb144_support import qualify as qualify_physical
from bp_registry.canonical.nonbinary import NonbinaryBpControls
from run import atomic, digest, interval
from select_arms import write_csv
from bb144_mixed import read
from width50_audit import check_block

K256_TARGET = 10


def check_bank(decoder):
    def add(pivots, word):
        while word:
            high = word.bit_length() - 1
            previous = pivots.get(high)
            if previous is None:
                pivots[high] = word
                return True
            word ^= previous
        return False

    original = {}
    for matrix in (decoder.h, decoder.logical):
        for lo, hi in zip(matrix.indptr[:-1], matrix.indptr[1:], strict=True):
            add(original, sum(1 << int(i) for i in matrix.indices[lo:hi]))
    owners = np.repeat(np.arange(len(decoder.model.columns)), [c.rank for c in decoder.model.columns])
    shapes = {tuple(map(tuple, pair)) for pair in decoder.forms}
    if len(shapes) != 64:
        raise ValueError("expected 64 distinct BB70 augmented graphs")
    for pair in decoder.forms:
        if (len(pair) != 2 or any(len(row) != 4 for row in pair)
                or len(set(owners[np.asarray(pair).ravel()])) != 8):
            raise ValueError("the two affine rows must use eight distinct fault groups")
        extended = original.copy()
        if not all(add(extended, sum(1 << i for i in row)) for row in pair):
            raise ValueError("affine assignments must preserve every original logical class")


def check_tuning(dest, case, circuit, decoder, label, selection):
    path = dest / "training.npz"
    if digest(path) != selection["training_sha256"]:
        raise ValueError("tuning ledger does not match the selection")
    expected_detectors, expected_truth = iids(circuit, SEEDS["select"], case, 512)
    records = selection["histories"][label]
    with np.load(path, allow_pickle=False) as ledger:
        if not (np.array_equal(ledger["selection_detectors"], expected_detectors)
                and np.array_equal(ledger["selection_truth"], expected_truth)):
            raise ValueError("independent tuning selection samples changed")
        for index, row in enumerate(records):
            name = f"{label}_{index}"
            state = ledger[f"{name}_states"]
            work = ledger[f"{name}_work"]
            errors = ledger[f"{name}_errors"]
            stage = "selection" if row["stage"] == "select" else "training"
            repaired, predicted = projections(decoder.model, state)
            logical = np.any(predicted != ledger[f"{stage}_truth"], axis=1)
            detector = np.any(repaired != ledger[f"{stage}_detectors"], axis=1)
            if (not np.array_equal(errors, np.stack((logical, detector, logical | detector), axis=1))
                    or row["block_failures"] != int(np.sum(logical | detector))
                    or row["logical_errors"] != int(logical.sum())
                    or row["directed_messages"] != int(work[:, 1:].sum())):
                raise ValueError("tuning evidence differs from the original parity maps")
    best = min((r for r in records if r["stage"] == "select"),
               key=lambda r: (r["block_failures"], r["directed_messages"]))
    if NonbinaryBpControls(**best["controls"]) != decoder.controls:
        raise ValueError("the frozen setting is not the held-out tuning winner")
    return {key: best[key] for key in ("controls", "block_failures", "logical_errors", "directed_messages")}


def qualify(root, case):
    manifest, binding = inputs(root, case)
    dest = folder(root, case)
    gate = dest / "qualification.json"
    if gate.exists():
        ready(root, case)
        return
    circuit = stim.Circuit.from_file(dest / "circuit.stim")
    selection = train(root, case, binding)
    sampler = Sampler(root, case)
    raw, counts = sampler.draw(0, 48, qualify=True)
    syndromes = np.unpackbits(raw, axis=1, count=circuit.num_detectors, bitorder="little")
    results = {}
    for label in MODELS:
        decoder = WidthDecoder(root, case, label, selection)
        physical = qualify_physical(circuit, decoder.model, replays=16, random_moments=128)
        check_bank(decoder)
        tuning = check_tuning(dest, case, circuit, decoder, label, selection)
        # Warm the 64 graphs before measuring this small confirmation-style fixture.
        nonzero = next(row for row in syndromes if row.any())
        decoder.decode_widths(nonzero, use_certificate=False)
        if len(decoder.graphs) != 64:
            raise ValueError("the full-width replay must visit every graph")
        for _, graph in decoder.graphs.values():
            if graph.edge_count != decoder.base.edge_count + 8:
                raise ValueError("affine graph edge accounting changed")
        start = perf_counter()
        retained = decode_batch(raw, decoder)
        seconds = perf_counter() - start
        longest = np.argsort(-np.where(retained["proof"] == 0, 256, retained["proof"]), kind="stable")
        keys = np.packbits(syndromes, axis=1, bitorder="little")
        chosen = np.unique(keys, axis=0)
        replays = sorted(set(range(8)) | set(longest[:8]))
        for index in replays:
            syndrome = np.unpackbits(chosen[index], count=decoder.nd, bitorder="little")
            trace, winners, _, _ = decoder.decode_widths(syndrome, use_certificate=False)
            actual = retained["sweeps"][index]
            visited = actual >= 0
            if (not np.array_equal(trace["sweeps"][visited], actual[visited])
                    or not np.array_equal(trace[winners]["valid"], retained["valid"][index])
                    or not np.array_equal(trace[winners]["logical"], retained["observations"][index])):
                raise ValueError(f"{label} certificate selection differs from full canonical paths")
        example = dest / f"qualification-{label}.npz"
        save_result(example, decoder, raw, counts, binding, 0)
        check_block(example, read(example.with_suffix(".json")), raw, counts, decoder, len(raw), True)
        results[label] = dict(physical=physical, tuning=tuning, full_replays=len(replays),
                              pilot_shots=len(raw), pilot_seconds=seconds, graph_edge_count=decoder.base.edge_count,
                              pilot_certificate_exits=int(np.sum(retained["proof"] > 0)),
                              pilot_sha256=digest(example))
        print("qualified", case, label, f"{seconds:.3f}s per {len(raw)} pilot shots", tuning, flush=True)
    _, exact_mass = sampler.exact()
    atomic(gate, dict(status="passed", manifest_sha256=binding,
                      selection_sha256=digest(dest / "selection.json"), results=results,
                      exact_signatures=len(exact_mass), multi_fault_mass=sampler.multi_mass))


def exact(root, case, lane):
    _, binding, selection = ready(root, case)
    dest = folder(root, case) / "exact"
    dest.mkdir(exist_ok=True)
    receipt = dest / f"{lane:02d}.json"
    if receipt.exists():
        if read(receipt)["manifest_sha256"] != binding:
            raise ValueError("foreign exact-stratum receipt")
        return
    sampler = Sampler(root, case)
    raw, probability = sampler.exact()
    raw, probability = raw[lane::EXACT_LANES], probability[lane::EXACT_LANES]
    labels = np.zeros(len(raw), np.int64)
    by_model, work_by_model, hashes = {}, {}, {}
    for model in MODELS:
        decoder = WidthDecoder(root, case, model, selection)
        path = dest / f"{lane:02d}-{model}.npz"
        save_result(path, decoder, raw, labels, binding, lane)
        outcomes, _ = check_block(path, read(path.with_suffix(".json")), raw, labels, decoder, len(raw), True)
        by_model[model] = np.einsum("i,ijk->jk", probability, outcomes).tolist()
        with np.load(path, allow_pickle=False) as ledger:
            work_by_model[model] = sweep_work(decoder, ledger["sweeps"], ledger["inverse"], probability).tolist()
        hashes[model] = digest(path)
    atomic(receipt, dict(case=case, lane=lane, manifest_sha256=binding, signatures=len(raw),
                         mass=float(probability.sum()), errors=by_model, work=work_by_model, events=hashes))
    print("audited exact stratum", case, lane, len(raw), flush=True)


def audit(root, case, lane, checkpoint=None):
    _, binding, selection = ready(root, case)
    dest = folder(root, case)
    output_case = folder(checkpoint, case) if checkpoint is not None else dest
    stop_path = output_case / "stop.json"
    stop, stop_digest = read(stop_path), digest(stop_path)
    if stop["manifest_sha256"] != binding:
        raise ValueError("foreign stopping receipt")
    output = output_case / "audit"
    output.mkdir(exist_ok=True)
    path = output / f"{lane:02d}.json"
    if path.exists():
        if read(path)["stop_sha256"] != stop_digest:
            raise ValueError("foreign audit lane")
        return
    sampler = Sampler(root, case)
    decoders = {model: WidthDecoder(root, case, model, selection) for model in MODELS}
    shape = (len(MODELS), len(WIDTHS), len(METRICS))
    totals = np.zeros(shape, np.int64)
    updates = np.zeros_like(totals)
    model_pairs = np.zeros((len(WIDTHS), 2), np.int64)
    baseline_pairs = np.zeros((len(MODELS), len(WIDTHS), 2), np.int64)
    shots, last, chain = 0, None, []
    for block in range(lane, stop["blocks"], AUDIT_LANES):
        raw, faults = sampler.draw(block)
        take = stop["last_shots"] if block == stop["blocks"] - 1 else SHOTS
        flags, block_hashes = [], []
        for model_index, model in enumerate(MODELS):
            ledger = event(dest, block, model)
            marker = read(ledger.with_suffix(".json"))
            if marker["manifest_sha256"] != binding or marker["block"] != block:
                raise ValueError("foreign event ledger")
            outcomes, audited_sweeps = check_block(
                ledger, marker, raw, faults, decoders[model], take, block % 401 == 0)
            with np.load(ledger, allow_pickle=False) as data:
                work = sweep_work(decoders[model], data["sweeps"], data["inverse"][:take])
                if not np.array_equal(work[:, 0], audited_sweeps):
                    raise ValueError("independent sweep and directed-work checks disagree")
                if take == SHOTS and not np.array_equal(work, marker["work"]):
                    raise ValueError("sealed directed work disagrees")
            totals[model_index] += outcomes.sum(axis=0)
            updates[model_index] += work
            flags.append(outcomes[..., 0])
            block_hashes.append(marker["sha256"])
        binary, mixed = flags
        model_pairs += np.stack(((binary & ~mixed).sum(axis=0), (mixed & ~binary).sum(axis=0)), axis=-1)
        for i, errors in enumerate(flags):
            base = errors[:, :1]
            baseline_pairs[i] += np.stack(((base & ~errors).sum(axis=0),
                                           (errors & ~base).sum(axis=0)), axis=-1)
        shots += take
        chain.append(block_hashes)
        if block == stop["blocks"] - 1:
            last = [errors[-1].astype(int).tolist() for errors in flags]
    atomic(path, dict(case=case, lane=lane, stop_sha256=stop_digest, shots=shots,
                      counts=totals.tolist(), work=updates.tolist(), last=last, events=chain,
                      model_pairs=model_pairs.tolist(), baseline_pairs=baseline_pairs.tolist()))
    print("audited conditional lane", case, lane, shots, flush=True)


def pair_row(first, second, shots, mass, exact_delta):
    a_lo, a_hi = interval(int(first), shots, .025)
    b_lo, b_hi = interval(int(second), shots, .025)
    return dict(first_only=int(first), second_only=int(second),
                difference=exact_delta + mass * (second-first) / shots,
                low95=exact_delta + mass * (b_lo-a_hi), high95=exact_delta + mass * (b_hi-a_lo))


def report(root, checkpoint=None):
    rows, pairs, verified = [], [], {}
    output = root if checkpoint is None else checkpoint
    target = TARGET if checkpoint is None else K256_TARGET
    for case, (basis, p) in enumerate(CASES):
        dest = folder(root, case)
        output_case = folder(output, case)
        stop_path = output_case / "stop.json"
        exact_paths = [dest / "exact" / f"{lane:02d}.json" for lane in range(EXACT_LANES)]
        audit_paths = [output_case / "audit" / f"{lane:02d}.json" for lane in range(AUDIT_LANES)]
        if not stop_path.exists() or not all(path.exists() for path in exact_paths + audit_paths):
            continue
        manifest, binding, selection = ready(root, case)
        gate = read(dest / "qualification.json")
        stop, stop_digest = read(stop_path), digest(stop_path)
        exact_rows = [read(path) for path in exact_paths]
        audited = [read(path) for path in audit_paths]
        if (any(row["case"] != case or row["lane"] != lane or row["manifest_sha256"] != binding
                for lane, row in enumerate(exact_rows))
                or any(row["case"] != case or row["lane"] != lane or row["stop_sha256"] != stop_digest
                       or len(row["events"]) != len(range(lane, stop["blocks"], AUDIT_LANES))
                       for lane, row in enumerate(audited))):
            raise ValueError("audit receipts do not cover the original case and prefix")
        totals = np.sum([r["counts"] for r in audited], axis=0)
        work = np.sum([r["work"] for r in audited], axis=0)
        shots = sum(r["shots"] for r in audited)
        last = np.asarray(next(r["last"] for r in audited if r["last"] is not None))
        target_slice = slice(None) if checkpoint is None else slice(-1, None)
        reached = bool(np.all(totals[:, target_slice, 0] >= target))
        if checkpoint is not None and not reached:
            raise ValueError("K=256 checkpoint needs ten logical errors in both DEMs")
        if (shots != stop["shots"] or totals.tolist() != stop["counts"] or stop["manifest_sha256"] != binding
                or reached != (stop["status"] == "target_reached")
                or (reached and np.all(totals[:, target_slice, 0] - last[:, target_slice] >= target))
                or (not reached and shots != MAX_BLOCKS * SHOTS)):
            raise ValueError("independent audit did not recover the registered stopping prefix")
        mass = gate["multi_fault_mass"]
        if (not np.isclose(sum(r["mass"] for r in exact_rows) + mass, 1, rtol=1e-10)
                or sum(r["signatures"] for r in exact_rows) != gate["exact_signatures"]):
            raise ValueError("exact and sampled fault strata do not close")
        exact_errors = {m: np.sum([r["errors"][m] for r in exact_rows], axis=0) for m in MODELS}
        exact_work = {m: np.sum([r["work"][m] for r in exact_rows], axis=0) for m in MODELS}
        differences = np.sum([r["model_pairs"] for r in audited], axis=0)
        versus_base = np.sum([r["baseline_pairs"] for r in audited], axis=0)
        for j, k in enumerate(WIDTHS):
            pair = differences[j]
            if int(pair[1] - pair[0]) != int(totals[1, j, 0] - totals[0, j, 0]):
                raise ValueError("paired binary and mixed error counts do not reconcile")
            pairs.append(dict(case=case, basis=basis, p=p, k=k, comparison="mixed-minus-binary",
                              shots=shots, **pair_row(*pair, shots, mass,
                                  exact_errors["mixed"][j, 0]-exact_errors["binary"][j, 0])))
            for i, model in enumerate(MODELS):
                settings = selection["controls"][model]
                record = dict(case=case, basis=basis, p=p, dem=model, k=k, shots=shots,
                              status=stop["status"], multi_fault_mass=mass, **settings)
                for m, name in enumerate(METRICS):
                    count = int(totals[i, j, m])
                    low, high = interval(count, shots)
                    contribution = exact_errors[model][j, m]
                    record.update({f"{name}_errors": count, f"{name}_rate": contribution + mass*count/shots,
                                   f"{name}_lo95": contribution+mass*low, f"{name}_hi95": contribution+mass*high})
                    if name == "logical":
                        cycle_low, cycle_high = interval(count, shots, .025)
                        record.update(logical_lo975=contribution+mass*cycle_low,
                                      logical_hi975=contribution+mass*cycle_high)
                for m, name in enumerate(("sweeps", "check_messages", "variable_messages")):
                    record[f"mean_{name}"] = exact_work[model][j, m] + mass*work[i, j, m]/shots
                rows.append(record)
                pair = versus_base[i, j]
                if int(pair[1] - pair[0]) != int(totals[i, j, 0] - totals[i, 0, 0]):
                    raise ValueError("paired width and control error counts do not reconcile")
                pairs.append(dict(case=case, basis=basis, p=p, k=k, comparison=f"{model}-minus-single",
                                  shots=shots, **pair_row(*pair, shots, mass,
                                      exact_errors[model][j, 0]-exact_errors[model][0, 0])))
        verified[str(case)] = dict(stop_sha256=stop_digest, manifest_sha256=binding,
                                   qualification_sha256=digest(dest / "qualification.json"),
                                   exact_sha256=[digest(path) for path in exact_paths],
                                   audit_sha256=[digest(path) for path in audit_paths])
    if not rows:
        return
    table = output / "results.csv"
    write_csv(table, list(rows[0]), rows)
    paired_table = output / "paired.csv"
    write_csv(paired_table, list(pairs[0]), pairs)
    combined_report(output, rows)
    atomic(output / "results-receipt.json", dict(status="passed", target=target,
        target_scope="all_widths" if checkpoint is None else "K256_both_dems",
        rows=len(rows), cases=verified, table_sha256=digest(table), paired_sha256=digest(paired_table),
        combined_sha256=digest(output / "comparison.csv")))
    print(f"Audited {len(verified)}/{len(CASES)} paired BB70 cases", flush=True)


def combined_report(root, rows):
    reference_file = HERE.parents[1] / "priortilt-2611-13373/comparison.csv"
    with reference_file.open(newline="") as stream:
        reference = {(float(row["p"]), row["method"]): row
                     for row in csv.DictReader(stream) if row["code"] == "BB70"}
    lookup = {(r["p"], r["basis"], r["dem"], r["k"]): r for r in rows}
    comparisons = []
    for p in sorted({r["p"] for r in rows}):
        for model in MODELS:
            for k in WIDTHS:
                x, z = (lookup.get((p, basis, model, k)) for basis in ("X", "Z"))
                if x is None or z is None:
                    continue
                entry = dict(p=p, dem=model, k=k, x_shots=x["shots"], z_shots=z["shots"],
                             x_errors=x["logical_errors"], z_errors=z["logical_errors"],
                             x_status=x["status"], z_status=z["status"])
                for field in ("rate", "lo975", "hi975"):
                    entry[f"ler_per_cycle_{field}"] = (x[f"logical_{field}"]+z[f"logical_{field}"])/9
                for name in ("priortilt", "relay", "beam"):
                    point = reference[p, name]
                    entry[f"{name}_local_ler_per_cycle"] = point["ler_per_cycle"]
                    entry[f"{name}_paper_ler_per_cycle"] = point["paper_ler_per_cycle"]
                comparisons.append(entry)
    dest = root / "comparison.csv"
    if comparisons:
        write_csv(dest, list(comparisons[0]), comparisons)
    else:
        dest.write_text("p,dem,k,ler_per_cycle_rate\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("qualify", "exact", "audit", "report"):
        sub = commands.add_parser(action)
        sub.add_argument("root", type=Path)
        if action != "report":
            sub.add_argument("case", type=int, choices=range(len(CASES)))
        if action in ("exact", "audit"):
            sub.add_argument("lane", type=int, choices=range(EXACT_LANES if action == "exact" else AUDIT_LANES))
        if action in ("audit", "report"):
            sub.add_argument("--checkpoint", type=Path)
    args = vars(parser.parse_args())
    {"qualify": qualify, "exact": exact, "audit": audit, "report": report}[args.pop("action")](**args)


if __name__ == "__main__":
    main()
