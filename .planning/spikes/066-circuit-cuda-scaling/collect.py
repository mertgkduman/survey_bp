"""Verify the paired ledgers and summarize completed circuit timing trials."""
import argparse
import csv
import json
from pathlib import Path
from statistics import median

import numpy as np
from numba import njit

from bp_registry.circuit.memory_benchmark import source_masks
from study import CASES, HARD, METHODS, PLAN, SIZES, case_data, run


def read(path):
    return json.loads(path.read_text())


def write_csv(path, rows):
    with path.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


@njit
def original_dem(candidate, detector_masks, observable_masks):
    detectors = np.zeros((len(candidate), detector_masks.shape[1]), np.uint8)
    observables = np.zeros((len(candidate), observable_masks.shape[1]), np.uint8)
    for i in range(len(candidate)):
        for j in range(candidate.shape[1]):
            if candidate[i, j]:
                detectors[i] ^= detector_masks[j]
                observables[i] ^= observable_masks[j]
    return detectors, observables



def audit_input_binding(receipt, inputs, baseline, basis, model):
    batch = PLAN["protocol"]["batch"]
    rate = round(receipt["p"] * 1e6)
    directory = Path("results/noise") / f'{receipt["code"]}-p{rate:06d}-{basis}'
    covered = np.zeros(len(inputs["ids"]), dtype=bool)
    for chunk in receipt["chunks"]:
        start = chunk["chunk"] * batch
        local = Path(directory) / f'{chunk["chunk"]:08d}.npz'
        source = run.verify_noise_binding(
            PLAN, baseline, basis, start,
            {"noise_path": str(local), "noise_offset": 0, "noise_sha256": chunk["sha256"]},
        )
        selected = (inputs["ids"] >= start) & (inputs["ids"] < start + batch)
        offsets = inputs["ids"][selected] - start
        stop = chunk["screened"] + (max(SIZES) if start == 0 else 0)
        if np.any(offsets >= stop):
            raise ValueError(f"Shot selected outside the sealed screening prefix {source}")
        with np.load(source, allow_pickle=False) as saved:
            det = np.unpackbits(saved["detectors"][offsets], axis=1,
                                count=model.table.check_count, bitorder="little")
            obs = np.unpackbits(saved["observables"][offsets], axis=1,
                                count=len(model.observable_bias), bitorder="little")
        if (not np.array_equal(det ^ model.syndrome_bias, inputs["syndromes"][selected]) or
            not np.array_equal(obs, inputs["observed"][selected])):
            raise ValueError(f"Selected shots disagree with their sealed source {source}")
        covered |= selected
    if not covered.all():
        raise ValueError(f'Shot IDs exceed the sealed chunks for {receipt["case"]}')

def collect(output, partial):
    batches, latencies, missing = [], [], []
    for case in range(len(CASES)):
        name, basis, files, model = case_data(case)
        circuit, _ = run.case_model(files["priortilt"], basis)
        masks = source_masks(circuit.detector_error_model())
        path = output / "inputs" / f"{name}.npz"
        receipt = read(path.with_suffix(".json"))
        if receipt["hard"] != HARD or run.sha(path) != receipt["input_sha256"]:
            raise ValueError(f"Invalid input receipt {name}")
        with np.load(path, allow_pickle=False) as data:
            inputs = {key: data[key] for key in data.files}
        if not np.array_equal(inputs["ids"][:max(SIZES)], np.arange(max(SIZES))):
            raise ValueError(f"Incorrect unfiltered prefix {name}")
        if len(inputs["ids"]) != max(SIZES) + HARD or np.any(np.diff(inputs["ids"]) <= 0):
            raise ValueError(f"Repeated or missing shot ID {name}")
        audit_input_binding(receipt, inputs, files["priortilt"], basis, model)
        for method in METHODS:
            task = output / "tasks" / f"{name}-{method}.json"
            if not task.exists():
                missing.append(task.stem)
                continue
            result = read(task)
            ledger = task.with_suffix(".npz")
            if result["inputs"] != receipt or run.sha(ledger) != result["ledger_sha256"]:
                raise ValueError(f"Incorrect task provenance {task}")
            if result["device"] != "NVIDIA H200":
                raise ValueError(f"Unexpected GPU {result['device']}")
            conditions = {"prefix": np.arange(max(SIZES)),
                          "hard": np.arange(max(SIZES), max(SIZES) + HARD)}
            attrs = {key: receipt[key] for key in ("code", "basis", "p")} | {
                "method": method, "device": result["device"], "cpu_model": result["cpu_model"],
                "node": result["node"], "slurm_job": result["slurm_job"],
            } | receipt["geometry"]
            with np.load(ledger, allow_pickle=False) as saved:
                for cohort, indices in conditions.items():
                    sizes = SIZES if cohort == "prefix" else (HARD,)
                    reference = {}
                    for size in reversed(sizes):
                        label = f"{cohort}-{size}"
                        take = indices[:size]
                        row = result["batches"][label]
                        def get(key):
                            return saved[f"{label}_{key}"]

                        if not np.array_equal(inputs["ids"][take], get("ids")):
                            raise ValueError(f"Unexpected shots {task} {label}")
                        detected = inputs["syndromes"][take] ^ model.syndrome_bias
                        zero = ~np.any(inputs["syndromes"][take], axis=1)
                        matched, failures, longest = {}, {}, {}
                        for backend in ("cpu", "gpu"):
                            candidate = get(f"{backend}_candidate")
                            work = get(f"{backend}_work")
                            if np.any(zero) and (not result.get("zero_syndrome_shortcut") or
                                                 np.any(candidate[zero]) or
                                                 np.any(work[zero] != np.array([1, 0, 0]))):
                                raise ValueError(f"Zero-syndrome path did BP work {task} {label}")
                            longest[backend] = int(work[:, 1].max())
                            if not np.all((candidate == 0) | (candidate == 1)):
                                raise ValueError(f"Invalid candidate alphabet {task} {label}")
                            if backend in reference:
                                c, w = reference[backend]
                                if not np.array_equal(candidate, c[:size]) or not np.array_equal(work, w[:size]):
                                    raise ValueError(f"Batch-dependent {backend} decision {task}")
                            else:
                                reference[backend] = (candidate, work)
                            actual, predicted = original_dem(candidate, *masks)
                            actual = np.unpackbits(actual, axis=1, count=detected.shape[1], bitorder="little")
                            predicted = np.unpackbits(predicted, axis=1, count=inputs["observed"].shape[1],
                                                      bitorder="little")
                            matched[backend] = np.all(actual == detected, axis=1)
                            failures[backend] = np.any(predicted != inputs["observed"][take], axis=1)
                            if (not np.array_equal(matched[backend], get(f"{backend}_syndrome_valid")) or
                                not np.array_equal(predicted, get(f"{backend}_prediction")) or
                                not np.array_equal(failures[backend], get(f"{backend}_failure")) or
                                np.any((work[:, 0] == 1) & ~matched[backend])):
                                raise ValueError(f"Original DEM disagreement {task} {label}")
                            reported = {
                                "failures": failures[backend].sum(),
                                "nonconverged": np.count_nonzero(work[:, 0] == 0),
                                "sweeps": work[:, 1].sum(), "updates": work[:, 2].sum(),
                            }
                            for field, count in reported.items():
                                if count != row[f"{backend}_{field}"]:
                                    raise ValueError(f"Invalid {field} count {task} {label}")
                        compared = {
                            "candidate_diffs": np.any(get("cpu_candidate") != get("gpu_candidate"), axis=1).sum(),
                            "work_diffs": np.any(get("cpu_work") != get("gpu_work"), axis=1).sum(),
                            "prediction_diffs": np.any(get("cpu_prediction") != get("gpu_prediction"), axis=1).sum(),
                            "outcome_diffs": (failures["cpu"] != failures["gpu"]).sum(),
                        }
                        if any(row[field] != count for field, count in compared.items()):
                            raise ValueError(f"Incorrect comparison counts {task} {label}")
                        med = {f"{key}_ms": 1000 * median(values)
                               for key, values in row["timing_seconds"].items()}
                        batches.append(attrs | {k: v for k, v in row.items() if k != "timing_seconds"} |
                                       med | {"zero_syndrome": int(zero.sum()),
                                              "max_sweeps": longest["cpu"],
                                              "gpu_shots_s": size * 1000 / med["gpu_ms"],
                                              "cpu4_shots_s": size * 1000 / med["cpu4_ms"]})
                    timing = result["latency"][cohort]
                    cap = 32 if cohort == "prefix" else 16
                    if not np.array_equal(inputs["ids"][indices[:cap]], timing["ids"]):
                        raise ValueError(f"Invalid isolated shot list {task}")
                    host, gpu = (np.asarray(timing[key]) * 1000 for key in ("cpu1", "gpu"))
                    latencies.append(attrs | {"cohort": cohort, "shots": len(host), "cpu1_median_ms": median(host),
                                              "gpu_median_ms": median(gpu), "cpu1_p90_ms": np.quantile(host, .9),
                                              "gpu_p90_ms": np.quantile(gpu, .9),
                                              "speedup_cpu1": median(host) / median(gpu),
                                              "gpu_faster_shots": int(np.count_nonzero(gpu < host))})
    if missing and not partial:
        raise ValueError(f"Missing {len(missing)} task receipts: {', '.join(missing)}")
    if batches:
        suffix = "-partial" if missing else ""
        write_csv(output / f"comparison{suffix}.csv", batches)
        write_csv(output / f"latency{suffix}.csv", latencies)
    print(f"{len(batches)} batch rows, {len(latencies)} latency rows, {len(missing)} missing tasks")
    return batches, latencies


def plot(output, batches):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    names = ("PriorTilt", "Relay-BP", "BeamSearch", "Bounded BP-SF")
    colors = {"BB144": "#3865A3", "BB70": "#11765B", "GB102": "#B34E28"}
    fig, axes = plt.subplots(2, 2, sharex=True, sharey=True, figsize=(9, 6))
    for method, name, ax in zip(METHODS, names, axes.flat, strict=True):
        rows = [r for r in batches if r["method"] == method and r["cohort"] == "prefix"]
        for code, basis, p in CASES:
            subset = sorted((r for r in rows if (r["code"], r["basis"], r["p"]) == (code, basis, p)),
                            key=lambda r: r["shots"])
            ax.plot([r["shots"] for r in subset], [r["speedup_cpu4"] for r in subset],
                    color=colors[code], alpha=.32 if p == .001 else .7, lw=.9,
                    linestyle="-" if basis == "x" else "--")
        medians = [median(r["speedup_cpu4"] for r in rows if r["shots"] == size) for size in SIZES]
        ax.plot(SIZES, medians, "o-", color="#181818", lw=1.8, ms=4, zorder=3)
        ax.axhline(1, color="#606060", lw=.8, ls=":")
        ax.set_title(name)
        ax.set_xscale("log", base=2)
        ax.set_yscale("log", base=2)
        ax.set_xticks(SIZES, [f"{x:,}" for x in SIZES])
        ticks = (1, 2, 4, 8, 16, 32)
        ax.set_yticks(ticks, [f"{x}×" for x in ticks])
        ax.grid(axis="y", alpha=.2)
    fig.supxlabel("Shots per call")
    fig.supylabel("Speedup over four CPU workers")
    tags = [Line2D([0], [0], color=color, label=code) for code, color in colors.items()]
    tags.extend([Line2D([0], [0], color="#181818", marker="o", label="Median"),
                 Line2D([0], [0], color="#5b5b5b", label="X memory"),
                 Line2D([0], [0], color="#5b5b5b", ls="--", label="Z memory"),
                 Line2D([0], [0], color="#5b5b5b", alpha=.32, label="p = 0.001"),
                 Line2D([0], [0], color="#5b5b5b", alpha=.7, label="p = 0.002")])
    fig.legend(handles=tags, loc="upper center", bbox_to_anchor=(.5, .955), ncols=4, frameon=False)
    fig.suptitle("H200 circuit decoder throughput on retained unfiltered shots")
    fig.tight_layout(rect=(.02, .02, .99, .89))
    fig.savefig(output / "batch-speedups.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    batch, _ = collect(args.output, args.partial)
    if not args.partial:
        plot(args.output, batch)
