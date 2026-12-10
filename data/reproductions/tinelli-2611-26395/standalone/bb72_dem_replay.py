"""Measure a tuned binary K=256 arm on the audited fresh BB72 mixed stream."""

import argparse
from dataclasses import asdict
from pathlib import Path
import shutil
import subprocess
import sys
import time

import numpy as np
from scipy.stats import binom
import stim

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "circuit-asced/bb70-width"))

from bb70_audit import check_bank, pair_row
from bb70_campaign import WidthDecoder, folder, iids, save_result, sweep_work
from bb144_mixed import affine_forms, proposal_grid, read, score, seal
from bb72_continuation import claim, load_if_present
from bp_registry.canonical.nonbinary import CompiledNonbinaryBP, NonbinaryBpControls
from bp_registry.circuit.nonbinary_dem import NonbinaryDem
from run import atomic, digest, interval
from select_arms import write_csv
from width50 import CAP, SHOTS, WIDTHS, Sampler, event_path, phase, weighted_sweeps
from width50_audit import LANES as MIXED_AUDIT_LANES, check_block

RATES = (.0003, .0005, .001, .002)
TARGET = 10
EXACT_LANES = 8
AUDIT_LANES = 32
SEEDS = {"screen": 2612107201, "train": 2612107202, "select": 2612107203,
         "qualification": 2612107204}


def audited_mixed(reference, case):
    directory = phase(reference, case)
    manifest_path, stop_path = (directory / name for name in ("manifest.json", "complete.json"))
    manifest, stop = read(manifest_path), read(stop_path)
    release, qualification = read(reference / "width50-audited.json"), read(directory / "qualification.json")
    manifest_hash, stop_hash = digest(manifest_path), digest(stop_path)
    if (manifest["code"] != "bb72" or manifest["p"] != RATES[case] or manifest["cap"] != CAP
            or manifest["widths"] != list(WIDTHS) or manifest["block_shots"] != SHOTS
            or stop["status"] != "reached" or stop["manifest_sha256"] != manifest_hash
            or qualification["status"] != "passed" or qualification["manifest_sha256"] != manifest_hash
            or release["status"] != "passed" or manifest["target"] != release["target"]
            or release["csv_sha256"] != digest(reference / "width50-audited.csv")):
        raise ValueError("the mixed reference is missing its bound width audit")
    chain = [None] * stop["blocks"]
    released = release["cases"][str(case)]
    for lane in range(MIXED_AUDIT_LANES):
        path = directory / "audits" / f"{lane:02d}.json"
        lane_audit = read(path)
        slot = slice(lane, None, MIXED_AUDIT_LANES)
        if (digest(path) != released[lane] or lane_audit["stop_sha256"] != stop_hash
                or lane_audit["case"] != case or lane_audit["lane"] != lane
                or len(lane_audit["chain"]) != len(chain[slot])):
            raise ValueError("mixed events differ from their released audit chain")
        chain[slot] = lane_audit["chain"]
    return manifest, stop, qualification, chain


def tune(model, circuit, case, controls, directory):
    screen = iids(circuit, SEEDS["screen"], case, 512)
    ordinary = iids(circuit, SEEDS["train"], case, 96)
    held = iids(circuit, SEEDS["select"], case, 512)
    baseline = CompiledNonbinaryBP(model)
    difficulty = [baseline.decode(s, max_iterations=CAP).iterations for s in screen[0]]
    hard = np.argsort(-np.asarray(difficulty), kind="stable")[:96]
    train = tuple(np.concatenate((regular, difficult[hard]))
                  for regular, difficult in zip(ordinary, screen, strict=True))
    records = []
    evidence = dict(hard_indices=hard, screening_sweeps=difficulty, train_detectors=train[0],
                    train_logicals=train[1], select_detectors=held[0], select_logicals=held[1])

    def rank(settings, samples, stage):
        scores = {}
        for setting in settings:
            states, work, errors = score(model, setting, *samples)
            record = f"candidate_{len(records)}"
            evidence.update({f"{record}_states": states, f"{record}_work": work, f"{record}_errors": errors})
            scores[setting] = (int(errors[:, 2].sum()), int(work[:, 1:].sum()))
            records.append(dict(stage=stage, controls=asdict(setting), rank=scores[setting]))
        return scores

    neutral = NonbinaryBpControls()
    proposals = dict.fromkeys((*proposal_grid(case), NonbinaryBpControls(**controls)))
    training = rank(proposals, train, "train")
    finalists = dict.fromkeys((neutral, *sorted(training, key=training.get)[:4]))
    final = rank(finalists, held, "select")
    seal(directory / "training.npz", **evidence)
    return dict(controls={"binary": asdict(min(final, key=final.get))}, scores=records)


def prepare(root, case):
    reference = Path(read(root / "run.json")["reference"])
    directory = folder(root, case)
    directory.mkdir(parents=True, exist_ok=True)
    gate = directory / "qualification.json"
    if gate.exists():
        return
    mixed, stop, qualification, chain = audited_mixed(reference, case)
    p = mixed["p"]
    source = reference / f"{case:02d}-bb72-p{p:.7f}" / "circuit.stim"
    mixed_bank = reference / f"bank-{case}.json"
    if digest(source) != mixed["identity"]["circuit_sha256"] or digest(mixed_bank) != mixed["bank_sha256"]:
        raise ValueError("reference circuit or graph bank changed after audit")
    shutil.copyfile(source, directory / "circuit.stim")
    circuit = stim.Circuit.from_file(source)
    if (circuit.num_detectors, circuit.num_observables) != (432, 12):
        raise ValueError("expected BB72 Z-memory with six syndrome rounds")
    model = NonbinaryDem.from_binary_dem(circuit.detector_error_model())
    atomic(directory / "binary.json", asdict(model))
    atomic(directory / "binary-affine.json", affine_forms(model))
    atomic(directory / "mixed-event-sha256.json", chain)
    selected = tune(model, circuit, case, read(mixed_bank)["controls"], directory)
    atomic(directory / "selection.json", selected)
    manifest = directory / "manifest.json"
    atomic(manifest, dict(case=case, p=p, rounds=6, paths=256, cap=CAP, seed=SEEDS, target=TARGET,
                          max_shots=stop["new_shots"], max_blocks=stop["blocks"], final_take=stop["last_shots"],
                          mixed=mixed, mixed_exact_errors=qualification["exact_weighted_errors"][-1][0],
                          mixed_exact_sweeps=qualification["exact_weighted_sweeps"][-1],
                          mixed_release_sha256=digest(reference / "width50-audited.json"),
                          mixed_qualified_sha256=digest(phase(reference, case) / "qualification.json"),
                          graph=model.graph_statistics(),
                          library_sha256=digest(root / "bin/likelihood.so"),
                          inputs={name: digest(directory / name) for name in (
                              "circuit.stim", "binary.json", "binary-affine.json", "selection.json",
                              "training.npz", "mixed-event-sha256.json")}))
    decoder = WidthDecoder(root, case, "binary", selected)
    check_bank(decoder)
    pilot, _ = iids(circuit, SEEDS["qualification"], case, 96)
    cases = np.flatnonzero(pilot.any(axis=1))[:8]
    if len(cases) != 8:
        raise ValueError("too few nonzero qualification syndromes")
    for syndrome in pilot[cases]:
        trace, winners, _, _ = decoder.decode_widths(syndrome)
        full, full_winners, _, _ = decoder.decode_widths(syndrome, use_certificate=False)
        live = trace["sweeps"] >= 0
        if (not np.array_equal(trace[winners][["valid", "logical"]], full[full_winners][["valid", "logical"]])
                or not np.array_equal(trace["sweeps"][live], full["sweeps"][live])):
            raise ValueError("the binary likelihood certificate changed a decoder outcome")
    atomic(gate, dict(status="passed", manifest_sha256=digest(manifest), replayed=len(cases)))
    print(case, p, selected["controls"], model.graph_statistics(), flush=True)


def ready(root, case):
    directory = folder(root, case)
    path = directory / "manifest.json"
    manifest, binding = read(path), digest(path)
    if (read(directory / "qualification.json") != dict(status="passed", manifest_sha256=binding, replayed=8)
            or digest(root / "bin/likelihood.so") != manifest["library_sha256"]
            or any(digest(directory / name) != expected for name, expected in manifest["inputs"].items())):
        raise ValueError("binary replay does not match the frozen qualification")
    reference = Path(read(root / "run.json")["reference"])
    source = phase(reference, case)
    chain = read(directory / "mixed-event-sha256.json")
    decoder = WidthDecoder(root, case, "binary", read(directory / "selection.json"))
    return manifest, binding, source, chain, decoder


def archived(source, block, expected):
    path = event_path(source, block)
    if digest(path) != expected:
        raise ValueError(f"mixed block {block} differs from its audit")
    with np.load(path, allow_pickle=False) as data:
        return (data["raw"], data["faults"], data["outcomes"][:, -1, 0],
                data["sweeps"], data["inverse"])


def advance(directory, manifest, binding):
    lock = claim(directory / "progress.lock")
    if lock is None:
        return
    with lock:
        stop, progress = directory / "stop.json", directory / "progress.json"
        if stop.exists():
            return
        saved = load_if_present(progress, {"blocks": 0, "counts": [0, 0]})
        counts = np.asarray(saved["counts"], np.int64)
        for block in range(saved["blocks"], manifest["max_blocks"]):
            path = event_path(directory, block).with_suffix(".paired.json")
            marker = load_if_present(path, None)
            if marker is None:
                return
            if marker["manifest_sha256"] != binding or marker["block"] != block:
                raise ValueError("foreign paired block")
            paired = event_path(directory, block).with_suffix(".paired.npz")
            if digest(paired) != marker["sha256"]:
                raise ValueError("paired block changed before the stop")
            with np.load(paired, allow_pickle=False) as pair:
                flags = pair["flags"]
            end = block + 1 == manifest["max_blocks"]
            take = manifest["final_take"] if end else SHOTS
            prefixes = counts + flags[:take].cumsum(axis=0)
            eligible = np.flatnonzero((prefixes >= TARGET).all(axis=1))
            if eligible.size:
                take = int(eligible[0]) + 1
            counts = prefixes[take - 1]
            summary = dict(manifest_sha256=binding, blocks=block + 1, shots=block * SHOTS + take,
                           last_shots=take, counts=counts.tolist())
            if eligible.size or end:
                status = "target_reached" if eligible.size else "archive_exhausted"
                atomic(stop, summary | {"status": status})
                return
            atomic(progress, summary)


def work(root, case):
    directory = folder(root, case)
    manifest, binding, source, chain, decoder = ready(root, case)
    while not (directory / "stop.json").exists():
        advance(directory, manifest, binding)
        if (directory / "stop.json").exists():
            return
        head = load_if_present(directory / "progress.json", {"blocks": 0})["blocks"]
        for block in range(head, min(manifest["max_blocks"], head + 256)):
            path = event_path(directory, block)
            done = path.with_suffix(".paired.json")
            if done.exists():
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            lock = claim(path.with_suffix(".lock"))
            if lock is None:
                continue
            with lock:
                if done.exists() or (directory / "stop.json").exists():
                    continue
                raw, faults, mixed, _, _ = archived(source, block, chain[block])
                if not path.with_suffix(".json").exists():
                    save_result(path, decoder, raw, faults, binding, block)
                with np.load(path, allow_pickle=False) as data:
                    flags = np.column_stack((data["outcomes"][:, -1, 0], mixed))
                pair = path.with_suffix(".paired.npz")
                seal(pair, flags=flags)
                atomic(done, dict(block=block, manifest_sha256=binding, sha256=digest(pair)))
            break
        else:
            time.sleep(.5)


def exact(root, case, lane):
    manifest, binding, source, _, decoder = ready(root, case)
    sampler = Sampler(source, manifest["mixed"])
    sizes = sampler.sizes.astype(np.int64)
    slots = np.arange(sampler.signatures.shape[1] - 1)
    single = sampler.signatures[:, 1:][slots < sizes[:, None]]
    w0, w1 = binom.pmf((0, 1), len(sizes), sampler.p)
    raw = np.concatenate((np.zeros_like(single[:1]), single))
    probability = np.r_[w0, np.repeat((w1 / len(sizes)) / sizes, sizes)]
    if np.any(probability < 0) or not np.isclose(probability.sum(), w0 + w1, atol=1e-12, rtol=0):
        raise ValueError("exact physical fault masses do not reconcile")
    unique, location = np.unique(raw, axis=0, return_inverse=True)
    weights = np.bincount(location.reshape(-1), weights=probability)[lane::EXACT_LANES]
    raw = unique[lane::EXACT_LANES]
    directory = folder(root, case) / "exact"
    directory.mkdir(exist_ok=True)
    path = directory / f"{lane:02d}.npz"
    labels = np.zeros(len(raw), np.int64)
    marker_path = path.with_suffix(".json")
    if not marker_path.exists():
        save_result(path, decoder, raw, labels, binding, lane)
    marker = read(marker_path)
    if marker["block"] != lane or marker["manifest_sha256"] != binding:
        raise ValueError("exact-stratum witnesses belong to another campaign")
    outcomes, _ = check_block(path, marker, raw, labels, decoder, len(raw), True)
    with np.load(path, allow_pickle=False) as data:
        sweeps = sweep_work(decoder, data["sweeps"], data["inverse"], weights)
    atomic(directory / f"{lane:02d}-receipt.json", dict(binding=binding, lane=lane,
           mass=float(weights.sum()), errors=float(weights @ outcomes[:, -1, 0]),
           sweeps=float(sweeps[-1, 0]), ledger_sha256=marker["sha256"]))


def audit(root, case, lane):
    directory = folder(root, case)
    manifest, binding, source, chain, decoder = ready(root, case)
    sampler = Sampler(source, manifest["mixed"])
    path = directory / "stop.json"
    stop, stop_hash = read(path), digest(path)
    if stop["manifest_sha256"] != binding:
        raise ValueError("foreign paired stopping receipt")
    shots, last = 0, None
    counts, discordant, work = (np.zeros(2, np.int64) for _ in range(3))
    hashes = []
    for block in range(lane, stop["blocks"], AUDIT_LANES):
        ledger = event_path(directory, block)
        marker, paired = read(ledger.with_suffix(".json")), read(ledger.with_suffix(".paired.json"))
        pair = ledger.with_suffix(".paired.npz")
        if any(m["manifest_sha256"] != binding or m["block"] != block for m in (marker, paired)):
            raise ValueError("binary block belongs to a different measurement")
        raw, faults, mixed, sweeps, inverse = archived(source, block, chain[block])
        check_raw, check_faults = sampler.draw(block)
        if not np.array_equal(raw, check_raw) or not np.array_equal(faults, check_faults):
            raise ValueError("audited mixed event cannot be regenerated")
        take = stop["last_shots"] if block + 1 == stop["blocks"] else SHOTS
        flags, binary_work = check_block(ledger, marker, raw, faults, decoder, take, block % 401 == 0)
        pair_flags = np.column_stack((flags[:, -1, 0], mixed[:take]))
        with np.load(pair, allow_pickle=False) as data:
            if digest(pair) != paired["sha256"] or not np.array_equal(pair_flags, data["flags"][:take]):
                raise ValueError("paired outcome stream changed")
        counts += pair_flags.sum(axis=0)
        discordant += (pair_flags & ~pair_flags[:, ::-1]).sum(axis=0)
        work += (binary_work[-1], weighted_sweeps(sweeps, inverse[:take])[-1])
        hashes.append(marker["sha256"])
        shots += take
        if block + 1 == stop["blocks"]:
            last = pair_flags[-1].astype(int).tolist()
    out = directory / "audit"
    out.mkdir(exist_ok=True)
    atomic(out / f"{lane:02d}.json", dict(case=case, lane=lane, stop_sha256=stop_hash, shots=shots,
           counts=counts.tolist(), discordant=discordant.tolist(), sweeps=work.tolist(),
           last=last, ledger_sha256=hashes))


def report(root):
    rows, verified = [], {}
    for case, p in enumerate(RATES):
        directory = folder(root, case)
        path = directory / "stop.json"
        exact_paths = [directory / "exact" / f"{lane:02d}-receipt.json" for lane in range(EXACT_LANES)]
        audit_paths = [directory / "audit" / f"{lane:02d}.json" for lane in range(AUDIT_LANES)]
        if not all(item.is_file() for item in [path, *exact_paths, *audit_paths]):
            continue
        stop, manifest = read(path), read(directory / "manifest.json")
        binding, stop_hash = digest(directory / "manifest.json"), digest(path)
        low, lanes = list(map(read, exact_paths)), list(map(read, audit_paths))
        n = sum(row["shots"] for row in lanes)
        counts = np.sum([row["counts"] for row in lanes], axis=0)
        pairs = np.sum([row["discordant"] for row in lanes], axis=0)
        last, = (row["last"] for row in lanes if row["last"] is not None)
        mass = binom.sf(1, manifest["mixed"]["sites"], p)
        if (stop["manifest_sha256"] != binding
                or any(r["binding"] != binding or r["lane"] != i or min(r["mass"], r["errors"], r["sweeps"]) < 0
                       or r["errors"] > r["mass"] for i, r in enumerate(low))
                or any(r["case"] != case or r["lane"] != i or r["stop_sha256"] != stop_hash
                       or len(r["ledger_sha256"]) != len(range(i, stop["blocks"], AUDIT_LANES))
                       for i, r in enumerate(lanes))
                or n != stop["shots"] or not np.array_equal(counts, stop["counts"])
                or counts[1] - counts[0] != pairs[1] - pairs[0]
                or not np.isclose(mass + sum(r["mass"] for r in low), 1, atol=1e-12, rtol=0)
                or (stop["status"] == "target_reached" and (min(counts) < TARGET or min(counts - last) >= TARGET))
                or (stop["status"] == "archive_exhausted" and (n != manifest["max_shots"] or min(counts) >= TARGET))):
            raise ValueError("independent paired audit did not recover the stop")
        exact_error = (sum(r["errors"] for r in low), manifest["mixed_exact_errors"])
        exact_sweeps = (sum(r["sweeps"] for r in low), manifest["mixed_exact_sweeps"])
        sweeps = np.sum([row["sweeps"] for row in lanes], axis=0)
        result = dict(case=case, basis="Z", p=p, k=256, shots=n, status=stop["status"], multi_fault_mass=mass)
        for i, model in enumerate(("binary", "mixed")):
            lcl, ucl = interval(int(counts[i]), n)
            result.update({f"{model}_errors": int(counts[i]), f"{model}_exact_errors": exact_error[i],
                           f"{model}_rate": exact_error[i] + mass * counts[i] / n,
                           f"{model}_lo95": exact_error[i] + mass * lcl,
                           f"{model}_hi95": exact_error[i] + mass * ucl,
                           f"{model}_mean_sweeps": exact_sweeps[i] + mass * sweeps[i] / n})
        rows.append(result | pair_row(*pairs, n, mass, exact_error[1] - exact_error[0]))
        verified[str(case)] = dict(manifest_sha256=binding, stop_sha256=stop_hash,
                                   exact_sha256=list(map(digest, exact_paths)), audit_sha256=list(map(digest, audit_paths)))
    if rows:
        table = root / "results.csv"
        write_csv(table, list(rows[0]), rows)
        atomic(root / "results-receipt.json", dict(status="passed", target=TARGET, cases=verified,
                                                  table_sha256=digest(table)))
    return len(rows)


def supervise(root, python):
    lock = claim(root / "supervisor.lock")
    if lock is None:
        raise ValueError("another BB72 supervisor is running")
    with lock:
        jobfile = root / "jobs.json"
        jobs = load_if_present(jobfile, {})
        timing = {"prepare": "00:45:00", "work": "04:00:00", "exact": "02:00:00", "audit": "08:00:00"}
        workers = (40, 40, 64, 64)
        while True:
            active = set(subprocess.check_output(["squeue", "--me", "-h", "-o", "%F"], text=True).split())
            completed = report(root)
            verified = load_if_present(root / "results-receipt.json", {"cases": {}})["cases"]
            lines = ["# BB72 paired DEM comparison at K=256", "",
                     "| Physical p | Shared conditional draws | Binary errors | Mixed errors | Status |",
                     "| ---: | ---: | ---: | ---: | --- |"]
            for case in reversed(range(len(RATES))):
                dest = folder(root, case)
                gate = (dest / "qualification.json").exists()
                stop = load_if_present(dest / "stop.json", None)
                progress = stop or load_if_present(dest / "progress.json", {"blocks": 0, "shots": 0, "counts": [0, 0]})
                exact = [i for i in range(EXACT_LANES) if not (dest / "exact" / f"{i:02d}-receipt.json").exists()]
                audit = [i for i in range(AUDIT_LANES) if not (dest / "audit" / f"{i:02d}.json").exists()]
                pending = []
                state = "qualifying"
                if gate:
                    state = f"sampling, exact {EXACT_LANES - len(exact)}/{EXACT_LANES}"
                    if exact:
                        pending.append(("exact", ",".join(map(str, exact)), EXACT_LANES - len(exact)))
                    if not stop:
                        pending.append(("work", f"0-{workers[case] - 1}", progress["blocks"]))
                    elif audit:
                        pending.append(("audit", ",".join(map(str, audit)), AUDIT_LANES - len(audit)))
                else:
                    pending.append(("prepare", None, 0))
                if stop:
                    state = f"{stop['status']}, audit {AUDIT_LANES - len(audit)}/{AUDIT_LANES}"
                    if str(case) in verified:
                        state = f"audited {stop['status']}"
                record = jobs.setdefault(str(case), {})
                for mode, array, head in pending:
                    history = record.setdefault(mode, [])
                    last = history[-1] if history else {}
                    if last.get("job") in active:
                        continue
                    stalls = last.get("stalls", -1) + 1 if last.get("head", 0) == head else 0
                    if stalls >= 3:
                        state += f", {mode} needs scheduler review"
                        continue
                    args = ["sbatch", "--parsable", "--account=pfisterlab", "--partition=common,scavenger",
                            "--cpus-per-task=1", "--mem=4G", f"--time={timing[mode]}",
                            f"--job-name=bb72-dem-{mode}", "--output", str(root / "logs" / f"{mode}-{case}-%A_%a.log")]
                    if array is not None:
                        args.append(f"--array={array}")
                    args.extend((str(HERE / "bb72_dem_replay.sh"), "worker", str(root), str(python), mode, str(case)))
                    job = subprocess.check_output(args, text=True).strip().split(";")[0]
                    history.append(dict(job=job, head=head, stalls=stalls))
                    atomic(jobfile, jobs)
                    print("submitted", case, mode, job, flush=True)
                b, m = progress["counts"]
                lines.append(f"| {RATES[case]:g} | {progress['shots']:,} | {b:,} | {m:,} | {state} |")
            tmp = root / "PROGRESS.tmp"
            tmp.write_text("\n".join(lines[:4] + list(reversed(lines[4:]))) + "\n")
            tmp.replace(root / "PROGRESS.md")
            if completed == len(RATES):
                return
            time.sleep(30)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("prepare", "work", "exact", "audit", "report", "supervise"):
        command = modes.add_parser(mode)
        command.add_argument("root", type=Path)
        if mode == "supervise":
            command.add_argument("python", type=Path)
        elif mode != "report":
            command.add_argument("case", type=int, choices=range(len(RATES)))
        if mode in ("exact", "audit"):
            command.add_argument("lane", type=int, choices=range(EXACT_LANES if mode == "exact" else AUDIT_LANES))
    args = vars(parser.parse_args())
    mode = args.pop("mode")
    {"prepare": prepare, "work": work, "exact": exact, "audit": audit,
     "report": report, "supervise": supervise}[mode](**args)


if __name__ == "__main__":
    main()
