"""Audit the first ten-error BB70 prefix at K=256 for both DEMs."""

import argparse
from pathlib import Path
import subprocess
import sys
import time

import numpy as np

from bb70_audit import K256_TARGET, report
from bb70_campaign import (AUDIT_LANES, CASES, EXACT_LANES, MODELS, SHOTS, WIDTHS, atomic,
                           claim, digest, event, folder, load_if_present, read)

HERE = Path(__file__).resolve().parent


def seal_prefix(root, checkpoint, case, summary):
    """Select the first shared shot where both widest arms have ten errors."""
    source_case = folder(root, case)
    output_case = folder(checkpoint, case)
    stop = output_case / "stop.json"
    binding = digest(source_case / "manifest.json")
    if stop.exists():
        frozen = read(stop)
        if frozen["manifest_sha256"] != binding or frozen["target"] != K256_TARGET:
            raise ValueError("foreign K=256 milestone prefix")
        return frozen
    if summary is None or not np.all(np.asarray(summary["counts"])[:, -1, 0] >= K256_TARGET):
        return None
    if summary["manifest_sha256"] != binding:
        raise ValueError("BB70 checkpoint belongs to another experiment")

    totals = np.zeros((len(MODELS), len(WIDTHS), 3), np.int64)
    for block in range(summary["blocks"]):
        paths = [event(source_case, block, model) for model in MODELS]
        marks = [read(path.with_suffix(".json")) for path in paths]
        if any(row["block"] != block or row["manifest_sha256"] != binding for row in marks):
            raise ValueError("block is outside the original BB70 prefix")
        counts = np.asarray([row["counts"] for row in marks], dtype=np.int64)
        if not np.all((totals + counts)[:, -1, 0] >= K256_TARGET):
            totals += counts
            continue
        flags = []
        for path, marker in zip(paths, marks, strict=True):
            if marker["sha256"] != digest(path):
                raise ValueError("K=256 checkpoint block hash changed")
            with np.load(path, allow_pickle=False) as ledger:
                flags.append(ledger["outcomes"])
        outcomes = np.stack(flags, axis=1)
        if (outcomes.shape != (SHOTS, len(MODELS), len(WIDTHS), 3)
                or not np.array_equal(outcomes.sum(axis=0), counts)):
            raise ValueError("K=256 checkpoint block counts changed")
        prefixes = outcomes.cumsum(axis=0) + totals
        end = int(np.flatnonzero(np.all(prefixes[:, :, -1, 0] >= K256_TARGET, axis=1))[0])
        shots = block * SHOTS + end + 1
        if shots > summary["shots"]:
            raise ValueError("K=256 checkpoint was outside the source's retained shots")
        frozen = dict(manifest_sha256=binding, target=K256_TARGET, target_width=WIDTHS[-1],
                      blocks=block+1, shots=shots, last_shots=end+1,
                      counts=prefixes[end].tolist(), status="target_reached")
        output_case.mkdir(parents=True, exist_ok=True)
        atomic(stop, frozen)
        print(f"Sealed K=256 case {case} on shot {shots:,}.", flush=True)
        return frozen
    raise ValueError("source totals reach the goal but the prefix does not")


def submit(root, checkpoint, case, lanes, python):
    args = ["sbatch", "--parsable", "--account=pfisterlab", "--partition=common,scavenger",
            "--cpus-per-task=1", "--mem=5G", "--time=10:00:00", "--job-name=bb70-k256-ten-audit",
            "--output", str(checkpoint / "logs" / f"audit-{case:02d}-%A_%a.log"),
            "--array", ",".join(map(str, lanes)) + "%8",
            str(HERE / "checkpoint-worker.sh"), str(root), str(checkpoint), str(python), "audit", str(case)]
    return subprocess.check_output(args, text=True).strip().split(";")[0]


def snapshot(checkpoint, states):
    lines = [
        "# BB70 ten-error checkpoints at K=256", "",
        "| Basis | Physical p | Shared conditional draws | Binary K=256 errors | Mixed K=256 errors | Status |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for (basis, p), (counts, status) in zip(CASES, states, strict=True):
        shots = counts["shots"] if counts else 0
        errors = [model[-1][0] for model in counts["counts"]] if counts else ["—"] * len(MODELS)
        lines.append(f"| {basis} | {p:g} | {shots:,} | {errors[0]} | {errors[1]} | {status} |")
    lines += ["", "The milestone uses the first common prefix with ten logical errors at K=256 in both DEMs. "
              "Rates enter the result table after independent audit."]
    path = checkpoint / "PROGRESS.md"
    temporary = path.with_suffix(".tmp")
    temporary.write_text("\n".join(lines) + "\n")
    temporary.replace(path)


def monitor(root, checkpoint, once=False):
    (checkpoint / "logs").mkdir(parents=True, exist_ok=True)
    lock = claim(checkpoint / "monitor.lock")
    if lock is None:
        raise ValueError("a checkpoint monitor already owns this run")
    with lock:
        jobfile = checkpoint / "jobs.json"
        jobs = load_if_present(jobfile, {})
        while True:
            active = set(subprocess.check_output(["squeue", "--me", "-h", "-o", "%F"], text=True).split())
            checked = load_if_present(checkpoint / "results-receipt.json", {"cases": {}})["cases"]
            states, ready_to_report, unreached = [], False, 0
            for case in range(len(CASES)):
                source_case = folder(root, case)
                final = load_if_present(source_case / "stop.json", None)
                current = final or load_if_present(source_case / "progress.json", None)
                sealed = seal_prefix(root, checkpoint, case, current)
                if sealed is None:
                    state = "waiting for K=256 counts" if current else "waiting for production sampling"
                    if final:
                        state = "source shot cap before ten errors"
                        unreached += 1
                    states.append((current, state))
                    continue
                output = folder(checkpoint, case)
                missing = [i for i in range(AUDIT_LANES) if not (output / "audit" / f"{i:02d}.json").exists()]
                exact = sum((source_case / "exact" / f"{i:02d}.json").exists() for i in range(EXACT_LANES))
                state = f"audit {AUDIT_LANES-len(missing)}/{AUDIT_LANES}, exact strata {exact}/{EXACT_LANES}"
                if str(case) in checked:
                    state = "audited"
                elif not missing and exact == EXACT_LANES:
                    ready_to_report = True
                elif missing and exact == EXACT_LANES:
                    record = jobs.setdefault(str(case), [])
                    previous = record[-1] if record else {}
                    if previous.get("job") not in active:
                        stalls = previous.get("stalls", -1) + 1 if previous.get("missing") == len(missing) else 0
                        if stalls < 3:
                            job = submit(root, checkpoint, case, missing, Path(sys.executable))
                            record.append(dict(job=job, missing=len(missing), stalls=stalls))
                            atomic(jobfile, jobs)
                            print("submitted K=256 audit", case, job, flush=True)
                        else:
                            state += ", audit retries stalled"
                states.append((sealed, state))
            if ready_to_report:
                report(root, checkpoint)
                checked = read(checkpoint / "results-receipt.json")["cases"]
                subprocess.run([sys.executable, str(HERE / "plot.py"), str(checkpoint)], check=True)
                states = [(counts, "audited" if str(case) in checked else status)
                          for case, (counts, status) in enumerate(states)]
            snapshot(checkpoint, states)
            if once or len(checked) == len(CASES):
                return
            if len(checked) + unreached == len(CASES):
                raise SystemExit("Remaining BB70 cases capped below ten K=256 errors.")
            time.sleep(45)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    monitor(args.root, args.checkpoint, args.once)
