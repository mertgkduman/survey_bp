"""Add audited paper inputs retained in standalone aSCED studies."""
import argparse
from pathlib import Path
import sys

import numpy as np

from campaign import bundles, freeze, launch, write
from design import DATA, REPO, digest, key, policy_routes, read
from engine import Point

ASCED = DATA / "wursthorn-2605-06547"
XYZ = DATA / "priortilt-2611-13373-xyz"
PAPER = "wursthorn-2026-asced"


def css_input(code, source, output, reader):
    stem, rows, _, _, _ = reader.CODES[code]
    folder = source / "Codes" / stem
    sources = [folder / f"{stem}_{suffix}.alist" for suffix in (f"H_{rows}", "L")]
    parts = {}
    for name, path in zip(("h", "l"), sources, strict=True):
        matrix = reader.read_alist(path, pauli=True)
        x = np.any(matrix == 1, axis=1)
        z = np.any(matrix == 3, axis=1)
        if not np.all(x ^ z) or not np.isin(matrix, (0, 1, 3)).all():
            raise ValueError(f"Retained matrix contains a non-CSS generator {path}")
        parts[name + "x"] = (matrix[x] == 1).astype(np.uint8).tolist()
        parts[name + "z"] = (matrix[z] == 3).astype(np.uint8).tolist()
    path = output / "inputs" / f"{code}.json"
    write(path, parts)
    return {"path": str(path), "sha256": digest(path), "author_commit": reader.AUTHOR_COMMIT,
            "sources": {str(p.relative_to(source)): digest(p) for p in sources}}


def retained_cases(source, output):
    sys.path.append(str(REPO / ASCED))
    import run as reader

    grid = read(REPO / ASCED / "grid.json")
    design = read(REPO / ASCED / "soft-asced-grid/design.json")
    inputs = {code: css_input(code, source, output, reader) for code in reader.CODES}
    for code, p in design["points"]:
        source_grid = [r for r in grid if r["code"] == code and "comparator" not in r]
        cap = max(r["paths"] * (reader.CODES[code][-1] if r["overcomplete"] else 25) for r in source_grid)
        yield {"id": key((code, "depolarizing", p))[:16], "code": code, "p": p,
               "channel": "depolarizing", "papers": [PAPER], "datasets": ["soft-asced-grid"],
               "figures": [f"asced-fig-{n}" for n in sorted({r["figure"] for r in source_grid})],
               "budget": cap, "budget_status": "source-composition",
               "budget_source": str(ASCED / "grid.json"), "inputs": inputs[code]}
    job = next(r for r in read(REPO / XYZ / "plan.json")["jobs"] if r["method"] == "priortilt")
    code, channel = "priortilt-bb144-xyz-memory", "embedded_circuit"
    inputs = {basis: {"path": str(XYZ / "circuits" / data["file"]), "sha256": data["sha256"]}
              for basis, data in job["bases"].items()}
    yield {"id": key((code, channel, job["p"]))[:16], "code": code, "p": job["p"],
           "channel": channel, "papers": ["priortilt-2611-13373-v1"], "datasets": ["priortilt-xyz", "circuit-asced"],
           "figures": [], "budget": 80 + 600 * 60, "budget_status": "source-composition",
           "budget_source": str(XYZ / "README.md"), "inputs": inputs}


def extend(output, source, samples):
    if (output / "dispatch.json").exists():
        launch(output)
        return
    freeze(output)
    plan = read(output / "plan.json")
    cases, tasks = [], {"cpu": [], "gpu": []}
    for case in retained_cases(source, output):
        routes, excluded = policy_routes(case)
        Point(case)
        for method, lane in routes:
            tasks[lane].append([len(cases), method])
        cases.append(case | {"routes": routes, "excluded": excluded})
    (output / "samples").symlink_to(samples, target_is_directory=True)
    work = {lane: bundles(arms, 8) for lane, arms in tasks.items()}
    work["paired"] = work["gpu"]
    write(output / "plan.json", plan | {"cases": cases, "work": work,
          "source_grid_sha256": digest(REPO / ASCED / "grid.json")})
    launch(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "source", "samples"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    extend(args.output.resolve(), args.source.resolve(), args.samples.resolve())
