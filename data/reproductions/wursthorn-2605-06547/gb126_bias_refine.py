"""Paired GB126 finite-bias refinement and GPU convergence replay."""

from argparse import ArgumentParser
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.stats import binom, binomtest

from all_zero_grid import (
    CAPACITY, Ensemble, WIDTH, audit_material, digest, point_records, recipe, write_block,
)
from bias_grid import write_csv
from report import interval
from run import CODES, atomic_json
from soft_asced_curves import read


CODE = "gb126"
BIAS = (4.5, 5., 5.5, 6., 6.25, 6.5, 6.75, 7., 7.5, 8., 9., 10., 14., None)
COUNTS = (1, 512, 512, 1024, 2048, 2048, 2048, 2048, 4096,
          6144, 6144, 4096, 3072, 1536, 1024, 512, 256, 256)
INCUMBENT = 6.5
HOLDOUT_SHOTS = 262_144
REPEATS = 3


def engine_for(root, bias):
    return Ensemble(root, CODE, "cuda", "zero" if bias is None else "bias", bias)


def stratified(n):
    samples = []
    for w, count in enumerate(COUNTS):
        rng = np.random.default_rng(np.random.SeedSequence([261126903, w]))
        shot = np.zeros((count, n), np.uint8)
        if w:
            support = np.argpartition(rng.random((count, n)), w - 1, axis=1)[:, :w]
            shot[np.arange(count)[:, None], support] = rng.integers(1, 4, (count, w), np.uint8)
        samples.append(shot)
    return np.concatenate(samples), np.repeat(np.arange(len(COUNTS), dtype=np.uint8), COUNTS)


def sample(n, count, seed, block, rate):
    rng = np.random.default_rng(np.random.SeedSequence([seed, block]))
    return rng.integers(1, 4, (count, n), np.uint8) * (rng.random((count, n)) < rate)


def warm(engine):
    # Compile every GPU kernel using data disjoint from both experimental sets.
    shots = sample(engine.n, 64, 261126905, 0, .06)
    engine.decode(shots)
    engine.cache.clear()


def save_event(stem, record, fields):
    atomic_json(stem.with_suffix(".json"),
                {**fields, "sha256": write_block(stem.with_suffix(".npz"), record)})


def load_event(stem):
    receipt = read(stem.with_suffix(".json"))
    if receipt["sha256"] != digest(stem.with_suffix(".npz")):
        raise ValueError(f"changed evidence at {stem}")
    with np.load(stem.with_suffix(".npz"), allow_pickle=False) as saved:
        return receipt, dict(saved)


def screen(root, index):
    bias = BIAS[index]
    engine = engine_for(root, bias)
    truth, weight = stratified(engine.n)
    warm(engine)
    parts, actual = [], 0
    start = perf_counter()
    for offset in range(0, len(truth), CAPACITY):
        part, paths = engine.decode(truth[offset:offset + CAPACITY])
        actual += paths
        parts.append(part)
    seconds = perf_counter() - start
    record = {key: np.concatenate([part[key] for part in parts]) for key in parts[0]}
    save_event(root / "screen" / f"arm-{index:02}", dict(**record, stratum=weight),
               dict(index=index, bias=bias, shots=len(truth), actual_paths=actual, seconds=seconds,
                    bank_sha256=engine.meta["sha256"]))
    print(index, bias, len(truth), int((record["outcome"] != 0).sum()), seconds, flush=True)


def audit(root, data, truth, bias):
    _, detectors, observables, affine, bound, _ = audit_material(root, CODE)
    syndrome = detectors(truth)
    packed = np.packbits(syndrome, axis=1)
    lower = np.array([bound.get(row.tobytes()) for row in packed], np.uint8)
    selected, winner, examined = (data[key] for key in ("selected", "winner", "examined"))
    ok = winner >= 0
    outcome = np.where(ok, 2*np.any(observables(selected) != observables(truth), axis=1), 1)
    width = WIDTH[CODE]
    if (not np.array_equal(data["truth"], truth) or not np.array_equal(data["syndrome"], syndrome)
            or not np.array_equal(data["lower"], lower) or not np.array_equal(data["outcome"], outcome)
            or not np.array_equal(detectors(selected[ok]), syndrome[ok])
            or np.any(winner < -1) or np.any(examined < 1) or np.any(examined > width)
            or np.any(winner >= examined)
            or np.any((examined < width) & (~ok | (np.count_nonzero(selected, axis=1) != lower)))):
        raise ValueError("sample, original parity, or pruning certificate failed audit")
    nonzero = np.zeros(len(truth), dtype=bool)
    for i in np.unique(winner[ok]):
        same = winner == i
        nonzero[same] = np.any(affine[i](selected[same]), axis=1)
    if bias is None and np.any(nonzero):
        raise ValueError("hard-zero path has nonzero affine parity")
    return outcome, nonzero


def select(root):
    n, *_, bank_sha = audit_material(root, CODE)
    truth, weight = stratified(n)
    draws = np.array(COUNTS)
    mass = binom.pmf(np.arange(len(draws)), n, .03)
    rows, outcomes = [], []
    for index, bias in enumerate(BIAS):
        receipt, data = load_event(root / "screen" / f"arm-{index:02}")
        if ((receipt["index"], receipt["bias"], receipt["bank_sha256"]) != (index, bias, bank_sha)
                or not np.array_equal(data["stratum"], weight)):
            raise ValueError("tuning arm differs from its frozen specification")
        outcome, nonzero = audit(root, data, truth, bias)
        rates = [float(mass @ (np.bincount(weight[outcome == v], minlength=len(draws))/draws))
                 for v in (1, 2)]
        rows.append(dict(bias=bias, estimated_ler=sum(rates), estimated_type_i=rates[0],
                         estimated_type_ii=rates[1], weighted_nonzero_affine=float(
                             mass @ (np.bincount(weight[nonzero], minlength=len(draws))/draws)),
                         shots=len(truth), actual_paths=receipt["actual_paths"], seconds=receipt["seconds"]))
        outcomes.append(outcome)
    incumbent = outcomes[BIAS.index(INCUMBENT)] != 0
    by_weight = []
    for row, outcome in zip(rows, outcomes, strict=True):
        failed = outcome != 0
        saved = np.bincount(weight[incumbent & ~failed], minlength=len(draws))
        lost = np.bincount(weight[~incumbent & failed], minlength=len(draws))
        row.update(rescued_vs_incumbent=int(saved.sum()), lost_vs_incumbent=int(lost.sum()),
                   weighted_delta_vs_incumbent=float(mass @ ((lost - saved) / draws)))
        for w, count in enumerate(draws):
            counts = np.bincount(outcome[weight == w], minlength=3)
            by_weight.append(dict(bias=row["bias"], weight=w, shots=int(count), binomial_mass=mass[w],
                                  type_i=counts[1], type_ii=counts[2],
                                  rescued_vs_incumbent=saved[w], lost_vs_incumbent=lost[w]))
    best = min(rows[:-1], key=lambda r: (r["estimated_ler"], r["estimated_type_i"],
                                          abs(r["bias"] - INCUMBENT), r["bias"]))
    write_csv(root / "screen.csv", rows)
    write_csv(root / "screen-strata.csv", by_weight)
    selection = dict(best=best, omitted_mass=float(binom.sf(len(draws)-1, n, .03)),
                     arms=dict(tuned=best["bias"], incumbent=INCUMBENT, zero=None))
    atomic_json(root / "selection.json", selection)
    print(selection, flush=True)


def holdout(root, task):
    arms = read(root / "selection.json")["arms"]
    arm = ("tuned", "incumbent", "zero")[task]
    bias = arms[arm]
    if arm == "incumbent" and bias == arms["tuned"]:
        return
    engine = engine_for(root, bias)
    warm(engine)
    folder = root / "holdout" / arm
    folder.mkdir(parents=True, exist_ok=True)
    for block, offset in enumerate(range(0, HOLDOUT_SHOTS, CAPACITY)):
        stem = folder / f"block-{block:07}"
        if stem.with_suffix(".json").exists():
            continue
        truth = sample(engine.n, min(CAPACITY, HOLDOUT_SHOTS-offset), 261126933, block, .03)
        start = perf_counter()
        data, paths = engine.decode(truth)
        elapsed = perf_counter() - start
        save_event(stem, data, dict(block=block, shots=len(truth), bias=bias, seconds=elapsed,
                                    actual_paths=paths, bank_sha256=engine.meta["sha256"]))
        print(arm, offset + len(truth), np.bincount(data["outcome"], minlength=3), elapsed, flush=True)


def audited_holdout(root):
    n, *_, bank_sha = audit_material(root, CODE)
    selection = read(root / "selection.json")["arms"]
    rows, all_outcomes = [], {}
    for arm, bias in selection.items():
        source = "tuned" if arm == "incumbent" and bias == selection["tuned"] else arm
        folder = root / "holdout" / source
        outcomes, nonzero, seconds, actual = [], 0, 0., 0
        receipts = point_records(folder)
        if len(receipts) != (HOLDOUT_SHOTS + CAPACITY - 1) // CAPACITY:
            raise ValueError(f"holdout for {arm} is incomplete")
        for receipt in receipts:
            block = receipt["block"]
            _, arrays = load_event(folder / f"block-{block:07}")
            count = min(CAPACITY, HOLDOUT_SHOTS - block * CAPACITY)
            if (receipt["bias"], receipt["bank_sha256"], receipt["shots"]) != (bias, bank_sha, count):
                raise ValueError("holdout specification changed")
            outcome, active = audit(root, arrays, sample(n, count, 261126933, block, .03), bias)
            outcomes.append(outcome)
            nonzero += int(active.sum())
            seconds += receipt["seconds"]
            actual += receipt["actual_paths"]
        outcome = np.concatenate(outcomes)
        all_outcomes[arm] = outcome
        _, one, two = map(int, np.bincount(outcome, minlength=3))
        errors = one + two
        low, high = interval(errors, len(outcome), stopped_at_target=False)
        rows.append(dict(arm=arm, bias=bias, shots=len(outcome), errors=errors, type_i=one, type_ii=two,
                         ler=errors/len(outcome), ci95_low=low, ci95_high=high, seconds=seconds,
                         actual_paths=actual, nonzero_affine_winners=nonzero))
    tuned = all_outcomes["tuned"] != 0
    for row in rows:
        control = all_outcomes[row["arm"]] != 0
        rescued = int(np.count_nonzero(control & ~tuned))
        lost = int(np.count_nonzero(tuned & ~control))
        row.update(tuned_rescued_vs_arm=rescued, tuned_lost_vs_arm=lost,
                   paired_exact_p=binomtest(lost, lost+rescued).pvalue if lost+rescued else 1.)
    write_csv(root / "holdout.csv", rows)


def archives(folder):
    records = [load_event(path.with_suffix(""))[1] for path in sorted(folder.glob("block-*.json"))]
    return {key: np.concatenate([row[key] for row in records]) for key in records[0]}


def replay_material(root, rate):
    if rate == .03:
        data = {mode: load_event(root / "holdout" / arm / "block-0000000")[1]
                for mode, arm in (("zero", "zero"), ("finite", "tuned"))}
        bias = read(root / "selection.json")["arms"]["tuned"]
        return bias, {"holdout-prefix": data}, "convergence-030"
    data = {arm: archives(root / f"previous-{arm}") for arm in ("zero", "finite")}
    if len(data["zero"]["truth"]) != 282:
        raise ValueError("historical shot count changed")
    return 14., {"original": data}, "convergence"


def replay_samples(rate, saved, n):
    for cohort, data in saved.items():
        truth = data["zero"]["truth"]
        if not np.array_equal(truth, data["finite"]["truth"]):
            raise ValueError("archived shots are misaligned")
        if rate == .03 and not np.array_equal(truth, sample(n, CAPACITY, 261126933, 0, rate)):
            raise ValueError("timing sample differs from the declared holdout prefix")
        yield cohort, truth
    if rate == .06:
        yield "fresh", sample(n, 1024, 261126906, 0, rate)


def convergence(root, rate):
    bias, saved, scheme = replay_material(root, rate)
    engines = {"zero": engine_for(root, None), "finite": engine_for(root, bias)}
    for engine in engines.values():
        warm(engine)
    n, detectors, *_ = audit_material(root, CODE)
    folder = root / scheme
    folder.mkdir(parents=True, exist_ok=True)
    for cohort, truth in replay_samples(rate, saved, n):
        syndrome = detectors(truth)
        for repeat in range(REPEATS):
            arms = list(engines) if repeat % 2 == 0 else list(reversed(engines))
            for arm in arms:
                engine = engines[arm]
                start = perf_counter()
                selected, winner, _, sweeps, path_weight, valid = engine.scan(
                    syndrome, 0, engine.width, diagnostics=True)
                full = perf_counter() - start
                engine.cache.clear()
                start = perf_counter()
                record, paths = engine.decode(truth)
                elapsed = perf_counter() - start
                if (not np.array_equal(selected, record["selected"])
                        or not np.array_equal(winner, record["winner"])):
                    raise ValueError("complete and pruned GPU scan disagree")
                if cohort in saved and any(not np.array_equal(record[k], saved[cohort][arm][k])
                                           for k in ("selected", "winner", "outcome", "examined")):
                    raise ValueError("archived GPU result changed")
                save_event(folder / f"{cohort}-{arm}-{repeat}",
                           dict(**record, sweeps=sweeps, path_weight=path_weight, valid=valid),
                           dict(arm=arm, cohort=cohort, repeat=repeat, full_seconds=full,
                                pruned_seconds=elapsed, actual_paths=paths,
                                bank_sha256=engine.meta["sha256"]))
                print(cohort, repeat, arm, full, elapsed, flush=True)


def audited_convergence(root, rate):
    mats, maps, *_, bank = recipe(root, CODE)
    physical_edges = np.count_nonzero(mats, axis=(1, 2))
    auxiliary_edges = np.count_nonzero(maps[:, :, -2:], axis=(1, 2))
    bias_finite, saved, scheme = replay_material(root, rate)
    base = root / scheme
    rows, pair = [], []
    cap = CODES[CODE][-1]
    for cohort, truth in replay_samples(rate, saved, mats.shape[-1]):
        by_arm = {}
        for arm, bias in (("zero", None), ("finite", bias_finite)):
            timings = []
            for repeat in range(REPEATS):
                receipt, record = load_event(base / f"{cohort}-{arm}-{repeat}")
                if (receipt["arm"], receipt["cohort"], receipt["repeat"], receipt["bank_sha256"]) != (
                        arm, cohort, repeat, bank["sha256"]):
                    raise ValueError("wrong convergence replay arm")
                if repeat == 0:
                    first = record
                elif any(not np.array_equal(record[k], first[k]) for k in first):
                    raise ValueError("repeated GPU traces disagree")
                timings.append(receipt)
            outcome, nonzero = audit(root, first, truth, bias)
            sweep, valid, winner = (first[k] for k in ("sweeps", "valid", "winner"))
            physical = first["path_weight"]
            effective = np.where(valid, physical, mats.shape[-1]+1)
            best = np.where(valid.any(axis=1), effective.argmin(axis=1), -1)
            shots = np.arange(len(truth))
            ok = winner >= 0
            if (not np.array_equal(best, winner) or np.any((sweep < 1) | (sweep > cap))
                    or np.any(sweep[~valid] != cap)
                    or not np.array_equal(effective[shots[ok], winner[ok]],
                                          np.count_nonzero(first["selected"][ok], axis=1))):
                raise ValueError("per-path sweep, weight, or selection ledger disagrees")
            executed = np.arange(WIDTH[CODE])[None, :] < first["examined"][:, None]
            _, unique = np.unique(first["syndrome"], axis=0, return_index=True)
            actual = int(executed[unique].sum())
            if any(row["actual_paths"] != actual for row in timings):
                raise ValueError("deduplicated path counts disagree")
            work = sweep * (physical_edges if bias is None else physical_edges + auxiliary_edges)
            full_times = [row["full_seconds"] for row in timings]
            pruned_times = [row["pruned_seconds"] for row in timings]
            rows.append(dict(cohort=cohort, arm=arm, bias=bias, shots=len(truth), paths=valid.size,
                             converged=int(valid.sum()), shots_converged=int(ok.sum()),
                             type_i=int((outcome == 1).sum()), type_ii=int((outcome == 2).sum()),
                             nonzero_affine_winners=int(nonzero.sum()), full_sweeps=int(sweep.sum()),
                             full_edge_updates=int(2*work.sum()), actual_executed_paths=actual,
                             pruned_sweeps=int((sweep[unique]*executed[unique]).sum()),
                             pruned_edge_updates=int(2*(work[unique]*executed[unique]).sum()),
                             winner_median_sweeps=float(np.median(sweep[shots[ok], winner[ok]])),
                             full_ms_per_shot=1000 * np.median(full_times) / len(truth),
                             pruned_ms_per_shot=1000 * np.median(pruned_times) / len(truth)))
            by_arm[arm] = first, nonzero
        zero, _ = by_arm["zero"]
        finite, nonzero = by_arm["finite"]
        both = zero["valid"] & finite["valid"]
        gap = finite["sweeps"].astype(int) - zero["sweeps"]
        shot = np.arange(len(truth))
        finite_winner = finite["winner"][nonzero]
        zero_same_valid = zero["valid"][shot[nonzero], finite_winner]
        nonzero_gap = gap[shot[nonzero], finite_winner][zero_same_valid]
        fastest_zero, fastest_finite = (
            np.where(record["valid"], record["sweeps"], cap+1).min(axis=1)
            for record in (zero, finite))
        zero_failed, finite_failed = (record["outcome"] != 0 for record in (zero, finite))
        pair.append(dict(cohort=cohort, both_valid=int(both.sum()), finite_only=int((finite["valid"] & ~zero["valid"]).sum()),
                         zero_only=int((zero["valid"] & ~finite["valid"]).sum()),
                         finite_faster=int((gap[both] < 0).sum()), equal=int((gap[both] == 0).sum()),
                         zero_faster=int((gap[both] > 0).sum()), mean_sweep_delta=float(gap[both].mean()),
                         zero_mean_sweeps=float(zero["sweeps"][both].mean()),
                         finite_mean_sweeps=float(finite["sweeps"][both].mean()),
                         finite_nonzero_winner_paths=int(nonzero.sum()),
                         nonzero_winner_zero_capped=int((~zero_same_valid).sum()),
                         nonzero_common_finite_faster=int((nonzero_gap < 0).sum()),
                         nonzero_common_equal=int((nonzero_gap == 0).sum()),
                         nonzero_common_zero_faster=int((nonzero_gap > 0).sum()),
                         same_physical_correction=int(np.all(zero["selected"] == finite["selected"], axis=1).sum()),
                         finite_rescued=int((zero_failed & ~finite_failed).sum()),
                         finite_lost=int((finite_failed & ~zero_failed).sum()),
                         fastest_path_finite=int((fastest_finite < fastest_zero).sum()),
                         fastest_path_equal=int((fastest_finite == fastest_zero).sum()),
                         fastest_path_zero=int((fastest_finite > fastest_zero).sum())))
    write_csv(base.with_suffix(".csv"), rows)
    write_csv(base.with_name(f"{scheme}-pairs.csv"), pair)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("stage", choices=("screen", "select", "holdout", "convergence",
                                          "audit-convergence", "audit-holdout"))
    parser.add_argument("--task", type=int, default=0)
    parser.add_argument("--rate", type=float, choices=(.03, .06), default=.06)
    args = parser.parse_args()
    if args.stage in {"screen", "holdout"}:
        {"screen": screen, "holdout": holdout}[args.stage](args.root, args.task)
    elif args.stage in {"convergence", "audit-convergence"}:
        {"convergence": convergence, "audit-convergence": audited_convergence}[args.stage](args.root, args.rate)
    else:
        {"select": select, "audit-holdout": audited_holdout}[args.stage](args.root)


if __name__ == "__main__":
    main()
