"""Install a complete, audited Tinelli width sweep in the workbench checkout."""

import argparse
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from shutil import copyfile
import subprocess

from bp_registry.research.catalog_model import extend_catalog, validate_catalog


BASE = Path("data/reproductions/tinelli-2611-26395/standalone")
CSV = BASE / "width50-audited.csv"
RECEIPT = CSV.with_suffix(".json")
EXTENSION = BASE / "width50-catalog.json"
PROTOCOL = BASE / "WIDTH50-PROTOCOL.md"
FIGURES = Path("research/catalog/paper-figures.json")
SOURCES = FIGURES.with_name("sources.json")
STATIC = Path("web/research/catalog.json")
PAPER = "tinelli-2611-26395-v1"
DATASET = "tinelli-width50"
D5_DATASET = "tinelli-d5-width50"
D5_CSV = BASE / "width50-d5-audited.csv"
D5_EXTENSION = BASE / "width50-d5-catalog.json"
D5_PROTOCOL = BASE / "D5-WIDTH50.md"
D5_TITLE = "Color and surface d=5 · Tuned BP and aSCED through K=256"
BLOCK_DATASET = "tinelli-bb72-block50"
BLOCK_CSV = BASE / "bb72-block50.csv"
BLOCK_RECEIPT = BLOCK_CSV.with_suffix(".json")
BLOCK_EXTENSION = BASE / "bb72-block50-catalog.json"
BLOCK_PROTOCOL = BASE / "BB72-BLOCK50.md"
TITLE = "Tuned BP and aSCED through K=256 · 50 logical errors"
TARGET = 50
WIDTHS = (1, 4, 8, 16, 32, 64, 128, 256)
RATES = {
    "bb72": (.0003, .0005, .001, .002),
    "color": (.00025, .0005, .001, .002, .004),
    "surface": (.00025, .0005, .001, .002, .004),
}
LABELS = {"bb72": "BB72", "color": "Color d=5", "surface": "Surface d=5"}
METRIC = "Logical observation error rate"
REPLAY = ("bb144_mixed.py", "bb144_native.py", "bb144_support.py", "width50.py",
          "width50_audit.py", "width50_worker.sh", "width50_supervise.py")


def read(path):
    return json.loads(path.read_text())


def write(path, value, **formatting):
    path.write_text(json.dumps(value, allow_nan=False, indent=2, **formatting) + "\n")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def audited_width_sweep(directory, codes):
    path = directory / CSV.name
    receipt = read(directory / RECEIPT.name)
    source = path.read_bytes()
    cases = [(code, p) for code, rates in RATES.items() for p in rates]
    selected = {case for case, (code, _) in enumerate(cases) if code in codes}
    expected = {(case, code, p, k) for case, (code, p) in enumerate(cases) if case in selected for k in WIDTHS}
    lanes = receipt["cases"]
    if (receipt["status"] != "passed" or receipt["target"] != TARGET or receipt["rows"] != len(expected)
            or receipt["csv_sha256"] != sha256(source).hexdigest() or set(lanes) != {str(case) for case in selected}):
        raise ValueError(f"publication needs all {len(selected)} audited rates and the matching table")
    for case in selected:
        audit = directory / "width50" / f"{case:02}" / "audits"
        if [digest(audit / f"{lane:02}.json") for lane in range(32)] != lanes[str(case)]:
            raise ValueError(f"case {case} changed after the independent audit")
    with StringIO(source.decode("utf-8"), newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != len(expected) or {(int(r["case"]), r["code"], float(r["p"]), int(r["k"])) for r in rows} != expected:
        raise ValueError(f"publication needs all {len(expected)} distinct width and rate points")
    denominators = {}
    for row in rows:
        case, n, fresh = (int(row[field]) for field in ("case", "conditional_shots", "new_representative_shots"))
        different = denominators.setdefault(case, (n, fresh)) != (n, fresh)
        logical, detector, block = (int(row[f"{metric}_errors"]) for metric in ("logical", "detector", "block"))
        if (row["status"] != "audited" or int(row["target"]) != TARGET or different or not 0 < fresh <= n
                or not TARGET <= logical <= block <= n or not 0 <= block - detector <= logical
                or not 0 < float(row["mean_sweeps"]) <= 32 * int(row["k"])
                or not 0 < int(row["conditional_sweeps"]) <= 32 * int(row["k"]) * n):
            raise ValueError(f"invalid counts or sweep work for case {case}, K={row['k']}")
        for metric in ("logical", "detector", "block"):
            lo, mean, hi = (float(row[f"{metric}_{key}"]) for key in ("lo95", "rate", "hi95"))
            if not 0 <= lo <= mean <= hi <= 1:
                raise ValueError(f"invalid {metric} interval for case {case}, K={row['k']}")
    return rows, source, receipt


def point(row, dataset_id=DATASET, csv_path=CSV):
    logical, detector, block = (int(row[f"{metric}_errors"]) for metric in ("logical", "detector", "block"))
    type_ii = block - detector
    return dict(x=float(row["p"]), y=float(row["logical_rate"]), n=int(row["conditional_shots"]),
                failures=logical, ci_low=float(row["logical_lo95"]), ci_high=float(row["logical_hi95"]),
                status="complete", metric=METRIC, type_i=logical-type_ii, type_ii=type_ii,
                mean_iterations=float(row["mean_sweeps"]), metadata={
                    "source_evidence_path": csv_path.as_posix(), "metric": METRIC, "logical_errors": logical,
                    "logical_target": "reached", "cohort_kind": dataset_id,
                    "denominator_definition": "representative shots conditioned on at least two faults",
                    "uncertainty_method": "pointwise 95% confidence sequences with exact zero- and one-fault contributions",
                    "block_observation": dict(y=float(row["block_rate"]), ci_low=float(row["block_lo95"]),
                        ci_high=float(row["block_hi95"]), failures=block, type_i=detector, type_ii=type_ii),
                })


def extension(rows, dataset_id=DATASET, csv_path=CSV, protocol=PROTOCOL, title=TITLE):
    decoders, series = [], []
    codes = {row["code"] for row in rows}
    for k in WIDTHS:
        arm = f"k{k}"
        decoder_id = f"{dataset_id}-{arm}"
        label = "Tuned mixed BP K=1 · 32 sweeps" if k == 1 else f"Tuned aSCED K={k} · 32 sweeps/path"
        decoders.append(dict(decoder_id=decoder_id, label=label, evidence_status="controlled_comparison",
            configuration=dict(source=protocol.as_posix(), k=k, max_sweeps=32, postprocessing="none")))
        for code in RATES:
            if code not in codes:
                continue
            circuit_id = f"tinelli-{code}-memory-z"
            points = sorted((point(r, dataset_id, csv_path) for r in rows if r["code"] == code and int(r["k"]) == k), key=lambda p: p["x"])
            series.append(dict(dataset_id=dataset_id, code_id=circuit_id, circuit_id=circuit_id, decoder_id=decoder_id,
                source_decoder_id=arm, label=label, channel_kind="embedded_circuit", points=points))
    assets = [dict(path=path.as_posix(), label=label, kind=kind) for path, label, kind in (
        (csv_path, "Audited results", "csv"), (csv_path.with_suffix(".json"), "Audit receipt", "receipt"), (protocol, "Replay protocol", "report"),
    )]
    dataset = dict(dataset_id=dataset_id, label=title, paper_id=PAPER, evidence_status="controlled_comparison",
        source_path=csv_path.as_posix(), assets=assets, points=[p for s in series for p in s["points"]],
        caveat="Paired representative draws with exact zero- and one-fault contributions.")
    return dict(schema="research-catalog-extension-v1", decoders=decoders, datasets=[dataset], result_series=series)


def revise_figures(figures, d5=False):
    dataset, table, title = (D5_DATASET, D5_CSV, D5_TITLE) if d5 else (DATASET, CSV, TITLE)
    rule = dict(dataset_id=dataset, source_decoder_ids=[f"k{k}" for k in WIDTHS])
    figure3 = next(figure for figure in figures if figure["figure_id"] == "tinelli-figure-3")
    previous = set() if d5 else {"tinelli-bb72-ten", BLOCK_DATASET, D5_DATASET}
    if not d5:
        figures[:] = [figure for figure in figures if figure["figure_id"] != D5_DATASET]
    figure3["block_failure_datasets"] = [ds for ds in figure3["block_failure_datasets"] if ds not in previous] + [dataset]
    figure3["guest_rules"] = [r for r in figure3["guest_rules"] if r["dataset_id"] not in previous] + [rule]
    resolution = "All color and surface points" if d5 else "Every BB72, color and surface point"
    figure3["note"] = ("Block failure includes detector mismatch or a wrong logical prediction. Type I counts detector "
        "mismatches and Type II counts wrong predictions with matched detectors. Enable Additional curves to include "
        f"tuned BP and aSCED through K=256. {resolution} reached at least 50 logical errors on shared draws. "
        "At the lowest surface rate the paper omits both OSD reference points.")
    if d5 and any(r["dataset_id"] == BLOCK_DATASET for r in figure3["guest_rules"]):
        figure3["note"] += " The BB72 K=256 curve has 50 observed block failures at each of its four rates."
    panels = [dict(input_id=f"tinelli-{code}-memory-z", label=f"{label} · Z memory")
              for code, label in LABELS.items() if not d5 or code != "bb72"]
    logical = dict(figure_id=dataset, paper_id=PAPER, label=title, panels=panels, show_additional_by_default=True,
        code_ids=[p["input_id"] for p in panels], source_figure=None, source_path=table.as_posix(),
        note="Tuned BP and aSCED use 32 sweeps per path. Every point has at least 50 logical errors on shared draws "
             "conditioned on two or more faults. Type I logical errors have a detector mismatch and Type II logical "
             "errors match the detectors. Rates and mean sweeps include the exact zero- and one-fault contributions. "
             "Error bars show pointwise 95% confidence sequences.",
        reproduction_rules=[], guest_rules=[rule], guest_paper_id=PAPER)
    figures.insert(figures.index(figure3) + 1, logical)


def refresh_catalog(checkout, registry, figures, static, extension_path):
    registry["normalized_catalogs"].append(extension_path.as_posix())
    write(checkout / SOURCES, registry)
    write(checkout / FIGURES, figures, ensure_ascii=False)
    static = extend_catalog(static, {"normalized_catalogs": [extension_path.as_posix()]}, checkout)
    saved_figures = next(s for s in static["extension_sources"] if s["path"] == FIGURES.as_posix())
    saved_figures["sha256"] = digest(checkout / FIGURES)
    write(checkout / STATIC, validate_catalog(static), sort_keys=True)


def assemble(directory, checkout, frozen, d5=False):
    registry = read(checkout / SOURCES)
    if d5 and EXTENSION.as_posix() in registry["normalized_catalogs"]:
        print("The full audited width sweep is already registered")
        return
    dataset, csv_path, ext, protocol, title = ((D5_DATASET, D5_CSV, D5_EXTENSION, D5_PROTOCOL, D5_TITLE) if d5 else
                                                (DATASET, CSV, EXTENSION, PROTOCOL, TITLE))
    rows, source, receipt = audited_width_sweep(directory, ("color", "surface") if d5 else tuple(RATES))
    receipt_path = csv_path.with_suffix(".json")
    if ext.as_posix() in registry["normalized_catalogs"]:
        if digest(checkout / csv_path) != receipt["csv_sha256"]:
            raise ValueError("the workbench already contains a different audited width table")
        print("The audited fifty-error width table is already registered")
        return
    figures = read(checkout / FIGURES)
    static = read(checkout / STATIC)
    revise_figures(figures["figures"], d5)
    revise_figures(static["paper_figures"], d5)
    (checkout / csv_path).write_bytes(source)
    write(checkout / receipt_path, receipt, sort_keys=True)
    for name in (*REPLAY, protocol.name, Path(__file__).name):
        copyfile(frozen / name, checkout / BASE / name)
    write(checkout / ext, extension(rows, dataset, csv_path, protocol, title))
    subprocess.run(["git", "add", str(csv_path), str(receipt_path), str(protocol), str(ext)], cwd=checkout, check=True)
    refresh_catalog(checkout, registry, figures, static, ext)
    print(f"Registered {len(rows)} audited measurements in Figure 3")


def audited_block_points(directory):
    path = directory / BLOCK_CSV.name
    receipt = read(directory / BLOCK_RECEIPT.name)
    rates = dict(enumerate(RATES["bb72"]))
    if (receipt["status"] != "passed" or receipt["target"] != TARGET or receipt["metric"] != "block"
            or receipt["rows"] != len(rates) or receipt["csv_sha256"] != digest(path)
            or set(receipt["cases"]) != {str(case) for case in rates}):
        raise ValueError("the Figure 3 BB72 release needs four audited 50-block-failure points")
    for case in rates:
        prefix = directory / "width50" / f"{case:02}"
        proof = receipt["cases"][str(case)]
        if (digest(prefix / "complete.json") != proof["stop_sha256"]
                or [digest(prefix / "audits" / f"{lane:02}.json") for lane in range(32)] != proof["audits"]):
            raise ValueError(f"the BB72 review evidence for case {case} changed")
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != len(rates) or {int(row["case"]): float(row["p"]) for row in rows} != rates:
        raise ValueError("BB72 K=256 needs all four distinct rates")
    points = []
    for row in rows:
        result = point(row)
        block = result["metadata"]["block_observation"]
        if (row["code"] != "bb72" or row["k"] != "256" or row["status"] != "audited" or int(row["target"]) != TARGET
                or not 0 <= block["type_ii"] <= result["failures"] <= block["failures"] == TARGET <= result["n"]
                or not 0 <= block["type_i"] <= block["failures"]
                or not 0 <= block["ci_low"] <= block["y"] <= block["ci_high"] <= 1
                or not 0 < result["mean_iterations"] <= 32 * 256):
            raise ValueError(f"invalid audited BB72 block point at p={row['p']}")
        result.update(block, metric="Block failure rate")
        result["metadata"].pop("logical_target")
        result["metadata"].update(source_evidence_path=BLOCK_CSV.as_posix(), metric=result["metric"], cohort_kind=BLOCK_DATASET)
        points.append(result)
    return sorted(points, key=lambda p: p["x"])


def assemble_block(directory, checkout, frozen):
    registry = read(checkout / SOURCES)
    if EXTENSION.as_posix() in registry["normalized_catalogs"]:
        print("The 50-logical-error comparison is already registered in Figure 3")
        return
    points = audited_block_points(directory)
    if BLOCK_EXTENSION.as_posix() in registry["normalized_catalogs"]:
        if digest(checkout / BLOCK_CSV) != digest(directory / BLOCK_CSV.name):
            raise ValueError("Figure 3 already has a different audited BB72 block table")
        return
    label = "Tuned aSCED K=256 · 32 sweeps/path"
    decoder_id = f"{BLOCK_DATASET}-k256"
    circuit_id = "tinelli-bb72-memory-z"
    decoders = [dict(decoder_id=decoder_id, label=label, evidence_status="controlled_comparison",
        configuration=dict(source=BLOCK_PROTOCOL.as_posix(), k=256, max_sweeps=32, postprocessing="none"))]
    table = dict(dataset_id=BLOCK_DATASET, label="BB72 aSCED K=256 · 50 block failures", paper_id=PAPER,
        evidence_status="controlled_comparison", source_path=BLOCK_CSV.as_posix(), points=points,
        caveat="Each rate uses the first prefix with 50 block failures and exact zero- and one-fault contributions.",
        assets=[dict(path=path.as_posix(), label=label, kind=kind) for path, label, kind in (
            (BLOCK_CSV, "Audited results", "csv"), (BLOCK_RECEIPT, "Audit receipt", "receipt"),
            (BLOCK_PROTOCOL, "Replay protocol", "report"),
        )])
    series = [dict(dataset_id=BLOCK_DATASET, code_id=circuit_id, circuit_id=circuit_id, decoder_id=decoder_id,
        source_decoder_id="k256", label=label, channel_kind="embedded_circuit", points=points)]
    figures, static = read(checkout / FIGURES), read(checkout / STATIC)
    for entries in (figures["figures"], static["paper_figures"]):
        figure = next(entry for entry in entries if entry["figure_id"] == "tinelli-figure-3")
        previous = next(rule for rule in figure["guest_rules"] if rule["dataset_id"] == "tinelli-bb72-ten")
        previous["source_decoder_ids"].remove("k256")
        figure["guest_rules"].append(dict(dataset_id=BLOCK_DATASET, source_decoder_ids=["k256"]))
        figure["note"] += " The BB72 K=256 curve has 50 observed block failures at each of its four rates."
    for path in (BLOCK_CSV, BLOCK_RECEIPT):
        copyfile(directory / path.name, checkout / path)
    for name in (*REPLAY, BLOCK_PROTOCOL.name, "bb72_block50.py", Path(__file__).name):
        copyfile(frozen / name, checkout / BASE / name)
    write(checkout / BLOCK_EXTENSION, dict(schema="research-catalog-extension-v1", decoders=decoders,
         datasets=[table], result_series=series))
    subprocess.run(["git", "add", str(BLOCK_CSV), str(BLOCK_RECEIPT), str(BLOCK_PROTOCOL), str(BLOCK_EXTENSION)],
                   cwd=checkout, check=True)
    refresh_catalog(checkout, registry, figures, static, BLOCK_EXTENSION)
    print("Registered the four audited BB72 K=256 block-failure points in Figure 3")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("directory", "checkout", "frozen"):
        parser.add_argument(argument, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--block", action="store_true")
    mode.add_argument("--d5", action="store_true")
    options = vars(parser.parse_args())
    if options.pop("block"):
        options.pop("d5")
        assemble_block(**options)
    else:
        assemble(**options)
