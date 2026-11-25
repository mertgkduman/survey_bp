"""Queue additional compatible schedules and correct serial-work accounting."""
import argparse
from pathlib import Path

from campaign import bundles, freeze, launch, write
from design import EXACT_DISTANCE, digest, policy_routes, read, split_scopes


def extend(base, output, samples):
    if (output / "parent.json").exists():
        launch(output)
        return
    source = read(base / "plan.json")
    freeze(output)
    new = read(output / "plan.json")
    tasks, cases = [], []
    for i, c in enumerate(source["cases"]):
        current = {m for m, _ in c["routes"]}
        methods = ["mbbp"] if "mbbp" in current else []
        if c["channel"] != "embedded_circuit":
            methods.extend(("bp4-variable-serial", "mbp4-variable-serial"))
        if c["code"] in EXACT_DISTANCE and "restart" not in current:
            methods.append("restart")
        budget = min(c["budget"], 19220) if c["code"] == "c2" else c["budget"]
        cases.append(c | {"routes": [[m, "cpu"] for m in methods], "budget": budget})
        tasks.extend([i, m] for m in methods)
    (output / "samples").symlink_to(samples, target_is_directory=True)
    write(output / "plan.json", new | {"cases": cases, "work": {"cpu": bundles(tasks, 8), "gpu": [], "paired": []},
          "parent_plan_sha256": digest(base / "plan.json")})
    write(output / "parent.json", {"routes": len(tasks), "scope": ["matched Pauli serial", "exact distance restart",
                                                               "MBBP source iteration accounting"]})
    print(f"Added {len(tasks)} CPU arms and corrected MBBP measurements.", flush=True)
    launch(output)


def extend_scopes(base, output, samples):
    if (output / "parent.json").exists():
        launch(output)
        return
    source = read(base / "plan.json")
    catalog = read(base / "frozen" / "catalog.json")
    datasets = {d["dataset_id"]: d for d in catalog["datasets"]}
    freeze(output)
    snapshot = read(output / "plan.json")
    cases, tasks = [], {"cpu": [], "gpu": []}
    for case in source["cases"]:
        scopes = split_scopes(case, datasets)
        if len(scopes) == 1:
            continue
        for scope in scopes:
            if scope["id"] == case["id"]:
                cases.append(scope | {"routes": [], "scope_override": True})
                continue
            routes, excluded = policy_routes(scope)
            tasks_for_scope = len(cases)
            cases.append(scope | {"routes": routes, "excluded": excluded})
            for method, lane in routes:
                tasks[lane].append([tasks_for_scope, method])
    (output / "samples").symlink_to(samples, target_is_directory=True)
    work = {lane: bundles(arms, 8) for lane, arms in tasks.items()}
    work["paired"] = work["gpu"]
    write(output / "plan.json", snapshot | {"cases": cases, "work": work,
          "parent_plan_sha256": digest(base / "plan.json")})
    write(output / "parent.json", {"routes": sum(len(v) for v in tasks.values()),
                                  "scope": "distinct paper ceilings on shared B1 inputs"})
    launch(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "output", "samples"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--split-paper-budgets", action="store_true")
    args = parser.parse_args()
    operation = extend_scopes if args.split_paper_budgets else extend
    operation(args.base.resolve(), args.output.resolve(), args.samples.resolve())
