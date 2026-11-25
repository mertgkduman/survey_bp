"""Requeue incomplete paired or single-device arms without rewriting sealed results."""
import argparse
from pathlib import Path

from campaign import bundles, freeze, launch, write
from design import digest, read


def prepare(original, followup, samples):
    if (followup / "parent.json").exists():
        return
    parent = read(original / "plan.json")
    freeze(followup)
    built = read(followup / "plan.json")
    cases = []
    cpu, gpu = [], []
    for index, c in enumerate(parent["cases"]):
        routes = []
        for arm, lane in c["routes"]:
            old = original / "results" / c["id"] / arm
            kinds = ("cpu", "gpu") if lane == "gpu" else ("cpu",)
            if all((old / f"{b}-complete.json").exists() for b in kinds):
                continue
            routes.append([arm, lane])
            (gpu if lane == "gpu" else cpu).append([index, arm])
        cases.append(c | {"routes": routes})
    if not cpu and not gpu:
        write(followup / "parent.json", {"empty": True, "plan_sha256": digest(original / "plan.json")})
        return
    (followup / "samples").symlink_to(samples, target_is_directory=True)
    priority = ("bpgd", "qbpgd", "tuned-bpgd", "tuned-qbpgd", "priortilt",
                "tuned-priortilt", "relay", "tuned-relay", "joint-min-sum")
    for queue in (cpu, gpu):
        queue.sort(key=lambda x: (priority.index(x[1]) if x[1] in priority else len(priority),
                    cases[x[0]]["channel"] != "embedded_circuit", x[0]))
    work = {"cpu": bundles(cpu, 8), "gpu": bundles(gpu, 8)}
    work["paired"] = work["gpu"]
    write(followup / "plan.json", built | {"cases": cases, "work": work,
          "parent_plan_sha256": digest(original / "plan.json")})
    write(followup / "parent.json", {"empty": False, "plan_sha256": digest(original / "plan.json"),
                                   "routes": {"cpu": len(cpu), "gpu": len(gpu)}})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--original", type=Path, required=True)
    p.add_argument("--followup", type=Path, required=True)
    p.add_argument("--samples", type=Path)
    a = p.parse_args()
    sample_path = (a.samples or a.original / "samples").resolve()
    prepare(a.original.resolve(), a.followup.resolve(), sample_path)
    print(read(a.followup / "parent.json"), flush=True)
    if not read(a.followup / "parent.json")["empty"]:
        launch(a.followup.resolve())
