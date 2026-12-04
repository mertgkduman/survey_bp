"""Tune live auxiliary-bit bias and row depth on the BB144 mixed DEM."""

import argparse
from collections import defaultdict
import csv
import json
import os
from pathlib import Path

import numba
import numpy as np
import scipy
from scipy.stats import beta as beta_dist, binomtest
import stim

import bb144_mixed as original
import bb144_opt_ensemble as hard
import bb144_opt_geometry as geometry
import bb144_optimize as shared
import bb144_soft_banks as banks
import bb144_soft_ensemble as soft
import run as artifact_io
from bp_registry import check_numerics, compiled_contracts
from bp_registry.canonical import nonbinary
from bp_registry.circuit import asced_nonbinary, asced_quaternary, nonbinary_dem
from run import atomic, digest

CASES = (2, 4)
CAP = 60
DEPTHS = (2, 8, 32, 64)
BIASES = (0.5, 2.0, 4.0, 8.0)
WIDTH = 256
BLOCK = 32
SELECTION_BLOCKS = 4
CONFIRMATION_LOOKS = (32, 64, 128, 256, 512)
SEEDS = dict(probe=2612049151, screen=2612049152, selection=2612049153,
             confirmation=2612049154, geometry=2612049155)
ARMS = ("bp", "exhaustive", "soft", "zero")


def source_identity():
    modules = (original, hard, geometry, shared, banks, soft, nonbinary,
               asced_nonbinary, asced_quaternary, nonbinary_dem,
               check_numerics, compiled_contracts, artifact_io)
    paths = [Path(__file__), *(Path(mod.__file__) for mod in modules),
             Path(original.__file__).with_name("bb144_support.py")]
    return dict(files={p.name: digest(p) for p in paths},
                packages={m.__name__: m.__version__ for m in (np, scipy, numba, stim)})


def sample(circuit, channel, case, block, shots):
    seed = np.random.SeedSequence([SEEDS[channel], case, block]).generate_state(1, dtype=np.uint64)[0]
    return circuit.compile_detector_sampler(seed=int(seed)).sample(shots, separate_observables=True)


def freeze(root, parent, fixture=False):
    root.mkdir(parents=True)
    depths = (2, 8) if fixture else DEPTHS
    width = 4 if fixture else WIDTH
    block = 2 if fixture else BLOCK
    cases = {}
    configurations = {"d2-b0": dict(depth=2, bias=0.)}
    for depth in depths:
        for bias in BIASES:
            configurations[f"d{depth}-b{bias:g}"] = dict(depth=depth, bias=bias)
    for case in CASES:
        pos = original.phase(parent, case)
        held = original.Decoder(parent, case)
        legacy = held.forms[:width // 4]
        bank = banks.build_bank(held.model, legacy, seed=SEEDS["geometry"] + case,
                                count=width, depth=max(depths))
        checks = banks.validate_bank(held.model, bank, legacy)
        bank_path = root / f"bank-{case}.json"
        atomic(bank_path, bank)
        ordinary = block // 2
        probe_det, probe_truth = sample(held.circuit, "probe", case, 0, 4 * block)
        effort = np.asarray([held.tuned.decode(s, max_iterations=CAP).iterations for s in probe_det])
        chosen = np.argsort(-effort, kind="stable")[:block - ordinary]
        det, truth = sample(held.circuit, "screen", case, 0, ordinary)
        development = root / f"screen-{case}.npz"
        original.seal(development, detectors=np.concatenate((det, probe_det[chosen])),
                      truth=np.concatenate((truth, probe_truth[chosen])),
                      probe_indices=chosen, probe_sweeps=effort)
        cases[str(case)] = dict(p=original.RATES[case], bank_sha256=digest(bank_path),
                                screen_sha256=digest(development), bank_checks=checks,
                                parent={name: digest(pos / name) for name in shared.REFERENCE_FILES})
        print(f"Frozen p={original.RATES[case]} with L={width}, depths {depths}", flush=True)
    atomic(root / "plan.json", dict(parent=str(parent.resolve()), cases=cases, cap=CAP,
           width=width, block=block, seeds=SEEDS, configurations=configurations,
           source=source_identity(), selection_blocks=1 if fixture else SELECTION_BLOCKS,
           confirmation_looks=(1, 2) if fixture else CONFIRMATION_LOOKS,
           failures_required=10, selection_order=("logical_errors", "detector_mismatches",
                                                  "logical_bits", "directed_messages")))


def load(root):
    plan = original.read(root / "plan.json")
    if plan["source"] != source_identity() or plan["cap"] != CAP or plan["seeds"] != SEEDS:
        raise ValueError("soft BB144 code or environment differs from the frozen plan")
    return plan


def checkpoint(root, stage):
    saved = original.read(root / f"{stage}.json")
    if saved["plan_sha256"] != digest(root / "plan.json"):
        raise ValueError(f"{stage} decision belongs to another frozen plan")
    return saved


def tasks(root, plan, stage, *, cases=CASES, start=0, stop=None):
    if stage == "screen":
        for case in cases:
            for arm in plan["configurations"]:
                yield case, arm, 0
    elif stage == "selection":
        prior = checkpoint(root, "screen")["next"]
        for case in cases:
            for arm in prior[str(case)]:
                for block in range(plan["selection_blocks"]):
                    yield case, arm, block
    else:
        for case in cases:
            for arm in ARMS:
                for block in range(start, stop):
                    yield case, arm, block


def get_inputs(root, plan, ref, stage, case, block):
    if stage == "screen":
        path = root / f"screen-{case}.npz"
        if digest(path) != plan["cases"][str(case)]["screen_sha256"]:
            raise ValueError("the fixed screen cohort changed")
        with np.load(path, allow_pickle=False) as data:
            return data["detectors"], data["truth"]
    return sample(ref.circuit, stage, case, block, plan["block"])


class PlainBp:
    def __init__(self, ref):
        self.ref = ref

    def decode(self, detectors, widths, cap):
        if widths != (1,):
            raise ValueError("plain BP has one path")
        result = self.ref.tuned.decode(detectors, max_iterations=cap)
        valid, logical, cost = self.ref.choice(result.candidate, original.packed(detectors))
        work = (result.iterations, result.check_messages, result.variable_messages)
        trace = np.array([(*work, valid, logical, cost)], dtype=original.TRACE)
        return result.candidate[None, :], np.array([0]), trace, np.array([work])


def decoder(root, plan, ref, stage, case, arm):
    width = plan["width"]
    if arm == "bp":
        return PlainBp(ref), (1,)
    if arm == "exhaustive":
        return hard.Ensemble(ref, ref.forms, ref.controls), (width,)
    chosen = checkpoint(root, "selection")["next"][str(case)] if stage == "confirmation" else arm
    setting = plan["configurations"][chosen]
    bank = root / f"bank-{case}.json"
    if digest(bank) != plan["cases"][str(case)]["bank_sha256"]:
        raise ValueError("the fixed soft graph bank changed")
    graphs = [graph[:setting["depth"]] for graph in original.read(bank)]
    if arm == "zero":
        return soft.ZeroEnsemble(ref, graphs, ref.controls), (width,)
    return soft.SoftEnsemble(ref, graphs, ref.controls, setting["bias"]), (width,)


def event_path(root, stage, case, arm, block):
    return root / stage / f"{case}-{arm}-{block:05}.npz"


def receipt(root, stage, case, arm, block, plan_hash, event):
    previous = {"selection": "screen", "confirmation": "selection"}.get(stage)
    return dict(task=[case, arm, block], stage=stage, plan_sha256=plan_hash,
                upstream_sha256=digest(root / f"{previous}.json") if previous else None,
                event_sha256=digest(event))


def run(root, stage, index, case_ids, start, stop):
    plan = load(root)
    case, arm, block = list(tasks(root, plan, stage, cases=case_ids, start=start, stop=stop))[index]
    parent = shared.pinned_parent(plan, case)
    plan_hash = digest(root / "plan.json")
    path = event_path(root, stage, case, arm, block)
    path.parent.mkdir(exist_ok=True)
    record = path.with_suffix(".json")
    if record.exists():
        if original.read(record) != receipt(root, stage, case, arm, block, plan_hash, path):
            raise ValueError("a completed soft-BB144 task changed")
        return
    ref = original.Decoder(parent, case)
    det, truth = get_inputs(root, plan, ref, stage, case, block)
    kernel, widths = decoder(root, plan, ref, stage, case, arm)
    data = shared.evaluate(kernel, det, truth, widths)
    bits, invalid = shared.check_events(ref, data, det, truth, widths)
    original.seal(path, **data)
    atomic(record, receipt(root, stage, case, arm, block, plan_hash, path))
    print(stage, case, arm, block, "failures", int(bits.any(axis=-1).sum()),
          "detector mismatches", int(invalid.sum()), flush=True)


def aggregate(root, plan, stage, indices):
    plan_hash = digest(root / "plan.json")
    grouped = defaultdict(list)
    refs = {}
    for case, arm, block in indices:
        path = event_path(root, stage, case, arm, block)
        if original.read(path.with_suffix(".json")) != receipt(root, stage, case, arm, block, plan_hash, path):
            raise ValueError(f"{path.name} differs from its committed task")
        if case not in refs:
            refs[case] = original.Decoder(shared.pinned_parent(plan, case), case)
        ref = refs[case]
        det, truth = get_inputs(root, plan, ref, stage, case, block)
        widths = (1 if arm == "bp" else plan["width"],)
        with np.load(path, allow_pickle=False) as data:
            bits, invalid = shared.check_events(ref, data, det, truth, widths)
            grouped[case, arm].append((bits[:, 0], invalid[:, 0], data["work"][:, 0]))
    trials = {key: tuple(np.concatenate(col) for col in zip(*values, strict=True))
              for key, values in grouped.items()}
    rows = {key: shared.quantities(*trial) for key, trial in trials.items()}
    return trials, rows


def fixed_interval(errors, shots, alpha):
    low = beta_dist.ppf(alpha / 2, errors, shots - errors + 1) if errors else 0.
    high = beta_dist.ppf(1 - alpha / 2, errors + 1, shots - errors) if errors < shots else 1.
    return float(low), float(high)


def collect_tuning(root, plan, stage):
    _, counts = aggregate(root, plan, stage, tasks(root, plan, stage))
    next_set = {}
    for case in CASES:
        labels = [arm for c, arm in counts if c == case]
        ranked = sorted(labels, key=lambda arm: (
            tuple(counts[case, arm][col] for col in plan["selection_order"]), arm))
        next_set[str(case)] = ranked[:4] if stage == "screen" else ranked[0]
    rows = [dict(case=case, rate=plan["cases"][str(case)]["p"], arm=arm,
                 **plan["configurations"][arm], **v) for (case, arm), v in counts.items()]
    atomic(root / f"{stage}.json", dict(plan_sha256=digest(root / "plan.json"),
           rows=rows, next=next_set))
    print(stage, next_set, flush=True)


def collect_confirmation(root, plan, stops):
    if set(stops) != set(CASES) or not set(stops.values()) <= set(plan["confirmation_looks"]):
        raise ValueError("all BB144 rates need their cumulative prespecified look")
    indices = (index for case, stop in sorted(stops.items())
               for index in tasks(root, plan, "confirmation", cases=(case,), stop=stop))
    trials, counts = aggregate(root, plan, "confirmation", indices)
    tuning = checkpoint(root, "selection")["next"]
    alpha = .05 / len(plan["confirmation_looks"])
    rows = []
    for (case, arm), value in counts.items():
        bits, invalid, _ = trials[case, arm]
        failed = bits.any(axis=-1)
        baseline = trials[case, "exhaustive"][0].any(axis=-1)
        fixed, broken = int((baseline & ~failed).sum()), int((~baseline & failed).sum())
        paired_p = binomtest(fixed, fixed + broken).pvalue if fixed + broken else 1.
        n, e = value["shots"], value["logical_errors"]
        lower, upper = fixed_interval(e, n, alpha)
        fit = plan["configurations"][tuning[str(case)]]
        depth = fit["depth"] if arm in ("soft", "zero") else {"bp": 0, "exhaustive": 2}[arm]
        width = 1 if arm == "bp" else plan["width"]
        rows.append(dict(case=case, rate=plan["cases"][str(case)]["p"], arm=arm, paths=width,
                         graphs=width // 4 if arm == "exhaustive" else width, depth=depth,
                         bias=fit["bias"] if arm == "soft" else None, cap=CAP,
                         **value, block_ler=e / n, block_ler_lo=lower, block_ler_hi=upper,
                         logical_bits_per_qubit_per_shot=int(bits.sum()) / bits.size,
                         detector_valid_logical_block_errors=int((failed & ~invalid).sum()),
                         directed_messages_per_shot=value["directed_messages"] / n,
                         baseline_only_errors=fixed, candidate_only_errors=broken,
                         paired_p_adjusted_for_looks=min(1., paired_p * len(plan["confirmation_looks"])),
                         meets_ten_errors=e >= plan["failures_required"]))
    next_look = {}
    for case in CASES:
        if any(row["case"] == case and not row["meets_ten_errors"] for row in rows):
            additional = [size for size in plan["confirmation_looks"] if size > stops[case]]
            if additional:
                next_look[str(case)] = [stops[case], additional[0]]
    table = root / "confirmation.csv"
    partial = table.with_suffix(f".{os.getpid()}.tmp")
    with partial.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    partial.replace(table)
    report = dict(plan_sha256=digest(root / "plan.json"), rows=rows, nblocks=stops,
                  next=next_look, table_sha256=digest(table))
    atomic(root / "confirmation.json", report)
    stops_label = "-".join(f"{case}_{stop}" for case, stop in sorted(stops.items()))
    atomic(root / f"look-{stops_label}.json", report)
    print("Confirmation", stops, "additional looks", next_look, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    freeze_parser = sub.add_parser("freeze")
    freeze_parser.add_argument("root", type=Path)
    freeze_parser.add_argument("parent", type=Path)
    freeze_parser.add_argument("--fixture", action="store_true")
    for command in ("run", "count", "collect"):
        tool = sub.add_parser(command)
        tool.add_argument("root", type=Path)
        tool.add_argument("stage", choices=("screen", "selection", "confirmation"))
        if command == "run":
            tool.add_argument("index", type=int)
        if command != "collect":
            tool.add_argument("--cases", type=int, nargs="+", default=CASES, choices=CASES)
            tool.add_argument("--start", type=int, default=0)
            tool.add_argument("--stop", type=int)
        else:
            tool.add_argument("--stops", type=int, nargs=len(CASES))
    args = parser.parse_args()
    if args.command == "freeze":
        freeze(args.root, args.parent, args.fixture)
    elif args.command == "run":
        run(args.root, args.stage, args.index, args.cases, args.start, args.stop)
    elif args.command == "count":
        plan = load(args.root)
        print(len(list(tasks(args.root, plan, args.stage, cases=args.cases,
                             start=args.start, stop=args.stop))))
    else:
        plan = load(args.root)
        if args.stage == "confirmation":
            collect_confirmation(args.root, plan, dict(zip(CASES, args.stops, strict=True)))
        else:
            collect_tuning(args.root, plan, args.stage)


if __name__ == "__main__":
    main()
