"""Screen and confirm BB144 ensemble controls and affine row banks."""
import argparse
import csv
from dataclasses import asdict
from pathlib import Path
import os

import numpy as np
from scipy.stats import binomtest

import bb144_mixed as original
import bb144_opt_geometry as geometry
import bb144_opt_ensemble as ensemble
from bp_registry.canonical import nonbinary
from bp_registry.circuit import asced_nonbinary
from run import atomic, digest

CASES = (2, 4)
CAP = 60
WIDTHS = (16, 64)
BLOCK = 32
ORDINARY = HARD = 32
PROBE = 192
SELECTION_BLOCKS = 4
CONFIRMATION_BLOCKS = 64
SEEDS = dict(probe=2612047101, development=2612047102, selection=2612047103,
             confirmation=2612047104, smoke=2612047105)
STAGES = ("development", "selection", "confirmation")
REFERENCE_FILES = ("manifest.json", "circuit.stim", "model.json", "selection.json",
                   "training.npz", "affine.json", "qualification.json")
CONTROLS = {
    "spa-default": nonbinary.NonbinaryBpControls(),
    "spa-d25": nonbinary.NonbinaryBpControls("sum-product", .25),
    "spa-d50": nonbinary.NonbinaryBpControls("sum-product", .50),
    "ms-norm": nonbinary.NonbinaryBpControls("min-sum", .18, .78),
    "ms-offset": nonbinary.NonbinaryBpControls("min-sum", .32, .9, .16),
    "ms-damped": nonbinary.NonbinaryBpControls("min-sum", .55, 1., .1),
}


def sources():
    paths = (Path(__file__), Path(geometry.__file__), Path(ensemble.__file__),
             Path(original.__file__), Path(nonbinary.__file__), Path(asced_nonbinary.__file__))
    return {p.name: digest(p) for p in paths}


def sample(circuit, channel, case, block, shots):
    seed = np.random.SeedSequence([SEEDS[channel], case, block]).generate_state(1, dtype=np.uint64)[0]
    return circuit.compile_detector_sampler(seed=int(seed)).sample(shots, separate_observables=True)


def load_plan(root):
    plan = original.read(root / "plan.json")
    if plan["sources"] != sources():
        raise ValueError("the optimization code differs from the frozen plan")
    return plan


def pinned_parent(plan, case):
    parent = Path(plan["parent"])
    directory = original.phase(parent, case)
    signatures = {name: digest(directory / name) for name in REFERENCE_FILES}
    if signatures != plan["cases"][str(case)]["parent"]:
        raise ValueError("a frozen parent input changed")
    return parent


def freeze(root, parent):
    root.mkdir(parents=True)
    cases = {}
    for case in CASES:
        directory = original.phase(parent, case)
        circuit, model, _ = original.case_inputs(parent, case)
        frozen = original.read(directory / "selection.json")["winner"]
        controls = {"frozen": frozen}
        for name, config in CONTROLS.items():
            row = asdict(config)
            if row not in controls.values():
                controls[name] = row
        bank = geometry.build_banks(model, original.read(directory / "affine.json"),
                                    seed=26120471 + case, k_max=max(WIDTHS))
        diagnostics = geometry.bank_diagnostics(model, bank)
        kernels = nonbinary.CompiledNonbinaryBP(model, controls=nonbinary.NonbinaryBpControls(**frozen))
        detectors, truth = sample(circuit, "probe", case, 0, PROBE)
        difficulty = np.array([kernels.decode(s, max_iterations=CAP).iterations for s in detectors])
        hard = np.argsort(-difficulty, kind="stable")[:HARD]
        ordinary, ordinary_truth = sample(circuit, "development", case, 0, ORDINARY)
        dev = root / f"development-{case}.npz"
        original.seal(dev, detectors=np.concatenate((ordinary, detectors[hard])),
                      truth=np.concatenate((ordinary_truth, truth[hard])),
                      hard_indices=hard, probe_iterations=difficulty)
        cases[str(case)] = dict(p=original.RATES[case], controls=controls, banks=bank,
                                diagnostics=diagnostics, development_sha256=digest(dev),
                                parent={name: digest(directory / name) for name in REFERENCE_FILES})
        print(f"Frozen p={original.RATES[case]} with {len(controls)} kernels and {len(bank)} banks", flush=True)
    atomic(root / "plan.json", dict(parent=str(parent.resolve()), cases=cases, sources=sources(),
           cap=CAP, widths=WIDTHS, block=BLOCK, seeds=SEEDS,
           development_shots=ORDINARY + HARD, selection_blocks=SELECTION_BLOCKS,
           confirmation_blocks=CONFIRMATION_BLOCKS,
           selection_order=["logical_errors", "detector_mismatches", "logical_bits", "directed_messages"]))


def checkpoint(root, previous):
    report = original.read(root / f"{previous}.json")
    if report["plan_sha256"] != digest(root / "plan.json"):
        raise ValueError(f"{previous} belongs to another plan")
    return report


def tasks(root, stage, plan):
    if stage == "development":
        for case in CASES:
            data = plan["cases"][str(case)]
            for control in data["controls"]:
                yield case, control, "legacy", 0
            for bank in data["banks"]:
                if bank != "legacy":
                    yield case, "frozen", bank, 0
        return
    prior = checkpoint(root, STAGES[STAGES.index(stage)-1])["next"]
    nblocks = SELECTION_BLOCKS if stage == "selection" else CONFIRMATION_BLOCKS
    for case in CASES:
        for control, bank in prior[str(case)].values():
            for block in range(nblocks):
                yield case, control, bank, block


def inputs(root, ref, stage, case, block, plan):
    if stage == "development":
        path = root / f"development-{case}.npz"
        if digest(path) != plan["cases"][str(case)]["development_sha256"]:
            raise ValueError("the development sample changed")
        with np.load(path, allow_pickle=False) as saved:
            return saved["detectors"], saved["truth"]
    return sample(ref.circuit, stage, case, block, BLOCK)


def geometry_spec(plan, case, control, bank):
    data = plan["cases"][str(case)]
    return data["banks"][bank], nonbinary.NonbinaryBpControls(**data["controls"][control])


def check_events(ref, data, detectors, truth, widths):
    if not np.array_equal(data["detectors"], detectors) or not np.array_equal(data["truth"], truth):
        raise ValueError("paired simulation input changed")
    repaired, predictions = original.projections(ref.model, data["states"])
    mismatched = predictions != truth[:, None, :]
    invalid = np.any(repaired != detectors[:, None, :], axis=-1)
    traces = data["traces"]
    for col, width in enumerate(widths):
        prefix = traces[:, :width]
        selected = data["winners"][:, col]
        for shot, winner in enumerate(selected):
            row = prefix[shot]
            eligible = np.flatnonzero(row["valid"])
            best = eligible[np.argmin(row["cost"][eligible])] if len(eligible) else 0
            if winner != best or np.any(row["sweeps"] < 0) or np.any(row["sweeps"] > CAP):
                raise ValueError("the path scores do not prove the retained prefix decision")
            logical = original.packed(predictions[shot, col])
            if logical != row[winner]["logical"] or invalid[shot, col] == row[winner]["valid"]:
                raise ValueError("the independent original-space prediction differs")
        work = np.stack([prefix[k].sum(axis=1, dtype=np.int64) for k in ("sweeps", "checks", "variables")], axis=-1)
        if not np.array_equal(work, data["work"][:, col]):
            raise ValueError("aggregate path work differs from the retained ledger")
    return mismatched, invalid


def evaluate(decoder, detectors, truth, widths):
    results = [decoder.decode(s, widths, CAP) for s in detectors]
    fields = {name: np.stack(values) for name, values in
              zip(("states", "winners", "traces", "work"), zip(*results, strict=True), strict=True)}
    return fields | dict(detectors=detectors, truth=truth)


def run(root, stage, index):
    plan = load_plan(root)
    case, control, bank, block = list(tasks(root, stage, plan))[index]
    parent = pinned_parent(plan, case)
    stage_dir = root / stage
    stage_dir.mkdir(exist_ok=True)
    ledger = stage_dir / f"{index:05}.npz"
    receipt = ledger.with_suffix(".json")
    design = dict(task=[case, control, bank, block], plan_sha256=digest(root / "plan.json"))
    if receipt.is_file():
        if original.read(receipt) != design | {"event_sha256": digest(ledger)}:
            raise ValueError("a completed task changed")
        return
    ref = original.Decoder(parent, case)
    forms, controls = geometry_spec(plan, case, control, bank)
    detectors, truth = inputs(root, ref, stage, case, block, plan)
    widths = WIDTHS if stage == "confirmation" else WIDTHS[:1]
    data = evaluate(ensemble.Ensemble(ref, forms, controls), detectors, truth, widths)
    bits, invalid = check_events(ref, data, detectors, truth, widths)
    original.seal(ledger, **data)
    atomic(receipt, design | {"event_sha256": digest(ledger)})
    print(stage, index, case, control, bank, "errors", bits.any(axis=-1).sum(axis=0).tolist(),
          "detector_mismatches", invalid.sum(axis=0).tolist(), flush=True)


def quantities(bits, invalid, work):
    mistakes = bits.any(axis=-1)
    return dict(shots=len(bits), logical_errors=int(mistakes.sum()), logical_bits=int(bits.sum()),
                detector_mismatches=int(invalid.sum()), directed_messages=int(work[:, 1:].sum()),
                sweeps=int(work[:, 0].sum()), detector_valid_shots=int((~invalid).sum()),
                detector_valid_logical_bits=int(bits[~invalid].sum()))


def collect(root, stage):
    plan = load_plan(root)
    plan_hash = digest(root / "plan.json")
    widths = WIDTHS if stage == "confirmation" else WIDTHS[:1]
    decisions = {}
    refs = {}
    for index, (case, control, bank, block) in enumerate(tasks(root, stage, plan)):
        ledger = root / stage / f"{index:05}.npz"
        receipt = original.read(ledger.with_suffix(".json"))
        expected = dict(task=[case, control, bank, block], plan_sha256=plan_hash, event_sha256=digest(ledger))
        if receipt != expected:
            raise ValueError("the trial ledger differs from its committed task")
        if case not in refs:
            refs[case] = original.Decoder(pinned_parent(plan, case), case)
        ref = refs[case]
        detectors, truth = inputs(root, ref, stage, case, block, plan)
        with np.load(ledger, allow_pickle=False) as data:
            bits, invalid = check_events(ref, data, detectors, truth, widths)
            for col, width in enumerate(widths):
                decisions.setdefault((case, control, bank, width), []).append(
                    (bits[:, col], invalid[:, col], data["work"][:, col]))
    decisions = {key: tuple(np.concatenate(v) for v in zip(*blocks, strict=True))
                 for key, blocks in decisions.items()}
    rows = {key: quantities(*val) for key, val in decisions.items()}

    def ranked(case, predicate):
        return sorted((key for key in rows if key[0] == case and predicate(key[1:3])),
                      key=lambda key: (tuple(rows[key][name] for name in plan["selection_order"]), key[1:3]))

    result = dict(stage=stage, plan_sha256=plan_hash,
                  rows=[dict(case=k[0], control=k[1], bank=k[2], width=k[3], **r) for k, r in rows.items()])
    if stage == "development":
        result["next"] = {}
        for case in CASES:
            controls = ["frozen", *(k[1] for k in ranked(case, lambda x: x[0] != "frozen")[:2])]
            banks = ["legacy", *(k[2] for k in ranked(case, lambda x: x[1] != "legacy")[:2])]
            result["next"][str(case)] = {f"{c}/{b}": [c, b] for c in controls for b in banks}
    elif stage == "selection":
        result["next"] = {}
        for case in CASES:
            _, control, bank, _ = ranked(case, lambda x: x[0] != "frozen" and x[1] != "legacy")[0]
            result["next"][str(case)] = {"baseline": ["frozen", "legacy"],
                                        "control": [control, "legacy"],
                                        "rows": ["frozen", bank], "joint": [control, bank]}
    else:
        frozen = checkpoint(root, "selection")["next"]
        for row in result["rows"]:
            case, control, bank, width = (row[k] for k in ("case", "control", "bank", "width"))
            sham = decisions[(case, "frozen", "legacy", width)][0].any(axis=-1)
            experiment = decisions[(case, control, bank, width)][0].any(axis=-1)
            improved = int((sham & ~experiment).sum())
            worsened = int((~sham & experiment).sum())
            row.update(rate=plan["cases"][str(case)]["p"], per_path_cap=CAP,
                       max_total_sweeps=width * CAP,
                       arm=next(name for name, pair in frozen[str(case)].items() if pair == [control, bank]),
                       block_ler=row["logical_errors"] / row["shots"],
                       per_logical_qubit=row["logical_bits"] / (12 * row["shots"]),
                       directed_messages_per_shot=row["directed_messages"] / row["shots"],
                       baseline_only_errors=improved, candidate_only_errors=worsened,
                       paired_exact_p=binomtest(worsened, n=improved + worsened).pvalue if improved + worsened else 1.,
                       meets_ten_errors=row["logical_errors"] >= 10)
        csv_path = root / "confirmation.csv"
        temp = csv_path.with_suffix(f".{os.getpid()}.tmp")
        with temp.open("w", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(result["rows"][0]))
            writer.writeheader()
            writer.writerows(result["rows"])
        temp.replace(csv_path)
        result["table_sha256"] = digest(csv_path)
    atomic(root / f"{stage}.json", result)
    print(stage, len(result["rows"]), "audited settings", result.get("next", ""), flush=True)


def smoke(root):
    plan = load_plan(root)
    for case in CASES:
        ref = original.Decoder(pinned_parent(plan, case), case)
        det, truth = sample(ref.circuit, "smoke", case, 0, 2)
        for bank in ("legacy", "separated-w4-d1", "separated-w4-d3"):
            forms, controls = geometry_spec(plan, case, "frozen", bank)
            decoder = ensemble.Ensemble(ref, forms, controls)
            data = evaluate(decoder, det, truth, (8, 16))
            check_events(ref, data, det, truth, (8, 16))
    print("Smoke check passed both BB144 rates and affine depths one through three")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("freeze", "smoke", "count", "run", "collect"):
        command = sub.add_parser(name)
        command.add_argument("root", type=Path)
        if name == "freeze":
            command.add_argument("parent", type=Path)
        if name in ("count", "run", "collect"):
            command.add_argument("stage", choices=STAGES)
        if name == "run":
            command.add_argument("index", type=int)
    args = parser.parse_args()
    root = args.root.resolve()
    if args.command == "freeze":
        freeze(root, args.parent.resolve())
    elif args.command == "count":
        print(sum(1 for _ in tasks(root, args.stage, load_plan(root))))
    elif args.command == "run":
        run(root, args.stage, args.index)
    elif args.command == "collect":
        collect(root, args.stage)
    else:
        smoke(root)


if __name__ == "__main__":
    main()
