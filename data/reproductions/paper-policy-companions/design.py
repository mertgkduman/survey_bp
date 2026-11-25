"""Freeze displayed paper points, source-bound budgets and admitted policy routes."""
from collections import defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path

REPO = Path(os.environ.get("PAPER_COMPANION_REPO", Path(__file__).resolve().parents[3]))
DATA = Path("data/reproductions")
PARENT = DATA / "priortilt-2611-13373"
CATALOG = Path("web/research/catalog.json")
POLICIES = Path("research/catalog/policies.json")
VERSION = "paper-policy-companion-v1"
EXACT_DISTANCE = {"bb72": 6, "double-gross": 18, "c2": 16, "toric9": 9, "toric11": 11,
                  "toric13": 13, "toric15": 15}

FAST_BINARY = ("spa", "min-sum", "damped", "scaled", "offset", "joint-min-sum",
               "resolution", "bpgd", "tuned-bpgd", "priortilt", "tuned-priortilt", "relay", "tuned-relay", "beam", "bpsf")
PAULI = ("bp4-spa", "bp4-min-sum", "bp4-resolution", "qbpgd", "tuned-qbpgd", "mbp4", "bp4-variable-serial", "mbp4-variable-serial")
SHARED = ("uniform-memory", "layered", "check-serial", "variable-serial", "group-shuffled",
          "residual", "pdbp", "pdprime", "momentum", "impulse", "freezing", "sign-flip", "restart", "mbbp")
PRIMARY_GPU = set(FAST_BINARY + PAULI + ("unicycle",)) - {"tuned-bpgd", "tuned-qbpgd", "tuned-priortilt", "tuned-relay", "bpsf", "beam", "bp4-variable-serial", "mbp4-variable-serial"}


def read(path):
    return json.loads(Path(path).read_text())


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def key(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def paper_budget(paper, code, channel, width, local_cap, references):
    if paper == "priortilt-2611-13373-v1":
        beam_sweeps = 40 + 30 * sum(2 * min(32, 2**d) for d in range(10))
        return max(18060, 18080, beam_sweeps), "source-composition", str(PARENT / "plan.json")
    if paper == "yao-2312-10950-v2":
        cap = {"b1": 100 * width, "c2": 10 * width, "a5": 10 * width, "b2": 10 * width}[code]
        return max(cap, 100), "source-composition", str(DATA / "yao-2312-10950-non-osd/run_point.py")
    if paper == "mackay-0304161-v3":
        return 88200, "source-composition", str(DATA / "mackay-0304161-paper-rates/plan.json")
    if paper == "roffe-2005-07016-v2":
        return width, "source-bp-stage", str(DATA / "roffe-2005-07016-bp/plan.json")
    if paper == "panteleev-2012-04068-v2":
        return 32, "local-comparison", str(DATA / "panteleev-2012-04068-lifted-product/source.json")
    if paper == "bpsf-2507-00254-v1":
        return 40, "local-comparison", "data/studies/bb72-bpsf-factorial-v2.json"
    if channel == "embedded_circuit" and local_cap:
        return local_cap, "local-profile", references[0]
    if paper in {"relaybp-2506-01779-v2", "beamsearch-2512-07057-v2", "bravyi-2308-07915"} and code == "bb72":
        return 40, "local-comparison", "data/studies/fair-beam-relay-css-v2.json"
    if local_cap:
        return local_cap, "local-comparison", references[0]
    return None, "unresolved", None


def source_path(config):
    return config.get("source_path") or config.get("source")


def declared_limit(config, point):
    v = config.get("effective_configuration") or config.get("effective_policy") or {}
    vals = [v.get("max_iterations"), v.get("iterations_per_branch"),
            v.get("shared_work", {}).get("max_bp_sweeps_per_shot"),
            point.get("metadata", {}).get("maximum_iterations"),
            point.get("metadata", {}).get("max_iterations")]
    return max((n for n in vals if type(n) is int and n > 0), default=0)


def policy_routes(case):
    arms = [(m, "cpu") for m in FAST_BINARY + SHARED]
    if case["channel"] != "embedded_circuit":
        arms += [(m, "cpu") for m in PAULI]
        if case["code"] in {"unicycle74", "unicycle274"} and case["channel"] == "x_only":
            arms.append(("unicycle", "cpu"))
    # Fixed operand requirements for the separate CPU/GPU realizations.
    excluded = {}
    if case["channel"] == "embedded_circuit":
        excluded.update({m: "requires explicit joint-Pauli variable graph" for m in PAULI})
    if case["code"] != "b1" and case["code"] not in EXACT_DISTANCE:
        excluded["restart"] = "no pinned exact-distance operand or B1 preset in this launch"
    if case["code"] not in {"unicycle74", "unicycle274"} or case["channel"] != "x_only":
        excluded["unicycle"] = "Construction U on the source X-only channel"
    if case["budget"] is None:
        return [], {m: "reference budget unresolved" for m, _ in arms} | excluded
    arms = [(m, b) for m, b in arms if m not in excluded]
    # Match the CPU and GPU on the same sealed settings where a corresponding
    # route has already been hardware-qualified. CUDA profiles remain explicit.
    accelerated = PRIMARY_GPU & {m for m, _ in arms}
    if case["channel"] == "embedded_circuit":
        accelerated &= {"bpgd", "priortilt", "relay", "min-sum", "joint-min-sum"}
    else:
        accelerated -= {"priortilt", "relay", "beam"}
    return [(m, "gpu" if m in accelerated else b) for m, b in arms], excluded


def split_scopes(case, datasets):
    """Keep separate Yao and Pfister budgets for their shared B1 inputs."""
    yao, pfister = "yao-2312-10950-v2", "pfister-presentation-excerpt"
    if case["code"] != "b1" or not {yao, pfister} <= set(case["papers"]):
        return [case]
    root_id = case["id"]
    scopes = []
    for paper, cap, status, source in (
        (yao, 88200, "source-composition", str(DATA / "yao-2312-10950-non-osd/run_point.py")),
        (pfister, 1000, "local-comparison", "from_dr_pfister_presentetations/run_full_v2_curve.py"),
    ):
        scope = case | {
            "id": root_id if case["budget"] == cap else key((root_id, paper, cap))[:16],
            "papers": [paper], "budget": cap, "budget_status": status, "budget_source": source,
            "datasets": [d for d in case["datasets"] if datasets[d]["paper_id"] == paper],
            "figures": case["figures"] if paper == yao else [],
        }
        scopes.append(scope)
    return scopes


def merge_cases(known, updates):
    for update in updates:
        if update["id"] not in known:
            known[update["id"]] = update
            continue
        case = known[update["id"]]
        routes = dict(case["routes"])
        routes.update(update["routes"])
        case["routes"] = sorted(routes.items())
        case["budget"] = min(case["budget"], update["budget"])
        for arm, _ in update["routes"]:
            case["excluded"].pop(arm, None)
        if update.get("scope_override"):
            for field in ("papers", "datasets", "figures", "budget_source", "budget_status"):
                case[field] = update[field]


def make_plan():
    catalog = read(REPO / CATALOG)
    points = defaultdict(lambda: {"datasets": set(), "figures": set(), "source_settings": set(), "local_cap": 0})
    datasets = {d["dataset_id"]: d for d in catalog["datasets"]}
    configs = {d["decoder_id"]: d["configuration"] for d in catalog["decoders"]}
    codes = {c["code_id"]: c for c in catalog["codes"]}
    circuits = {c["circuit_id"]: c for c in catalog["circuits"]}
    figures = catalog["paper_figures"]
    source = read(REPO / PARENT / "plan.json")
    paired = {(j["code"].lower(), round(j["p"], 12)): j for j in source["jobs"] if j["method"] == "priortilt"}
    experiment_papers = defaultdict(set)
    for e in catalog["experiments"]:
        for dataset in e.get("dataset_ids", [e.get("dataset_id")]):
            experiment_papers[dataset].update(e.get("paper_ids", [e.get("paper_id")]) or [])
    for s in catalog["result_series"]:
        d = datasets[s["dataset_id"]]
        pids = {d["paper_id"]} | experiment_papers[s["dataset_id"]]
        pids.discard(None)
        pids |= {f["paper_id"] for f in figures if f.get("guest_paper_id") == d["paper_id"]
                 and s["code_id"] in f["code_ids"]}
        for p in s["points"]:
            if p.get("x") is None or p.get("y") is None:
                continue
            config = configs[s["decoder_id"]]
            point = points[s["code_id"], s["channel_kind"], round(float(p["x"]), 12)]
            point["datasets"].add(s["dataset_id"])
            point.setdefault("papers", set()).update(pids)
            point["local_cap"] = max(point["local_cap"], declared_limit(config, p))
            if source_path(config):
                point["source_settings"].add(source_path(config))
            for f in figures:
                if s["code_id"] not in f["code_ids"]:
                    continue
                if f.get("guest_paper_id") in pids or f["paper_id"] in pids:
                    known_figure = s.get("series_scope", {}).get("figure")
                    if known_figure is None or str(f["source_figure"]) == str(known_figure):
                        point["figures"].add(f["figure_id"])
    result = []
    for (code, channel, p), info in sorted(points.items()):
        paper = datasets[sorted(info["datasets"])[0]]["paper_id"]
        refs = sorted(info["source_settings"])
        width = None
        if channel == "embedded_circuit":
            if code.startswith("priortilt-"):
                name = code.split("-")[1]
                original = paired[name, p]
                bindings = original["bases"]
                paper = "priortilt-2611-13373-v1"
            else:
                circuit = circuits[code]
                basis = "x" if "surface" in code else "z"
                bindings = {basis: {"path": circuit["path"], "sha256": circuit["asset"]["sha256"]}}
            inputs = bindings
        else:
            path = codes[code]["matrix_asset"]["path"]
            width = len(read(REPO / path)["hx"][0])
            inputs = {"path": path, "sha256": digest(REPO / path)}
        budget, status, budget_source = paper_budget(paper, code, channel, width, info["local_cap"],
                                                   refs or [str(CATALOG)])
        case = {"id": key((code, channel, p))[:16], "code": code, "channel": channel, "p": p,
                "datasets": sorted(info["datasets"]), "figures": sorted(info["figures"]),
                "papers": sorted(info["papers"]), "budget": budget, "budget_status": status,
                "budget_source": budget_source, "inputs": inputs}
        for scope in split_scopes(case, datasets):
            policy, exclusions = policy_routes(scope)
            result.append(scope | {"routes": policy, "excluded": exclusions})
    return {"schema": VERSION, "catalog_sha256": digest(REPO / CATALOG),
            "policy_sha256": digest(REPO / POLICIES), "cases": result,
            "timing": "end-to-end decode wall time including launches/transfers; timed batches separately by device",
            "operation": "one C2V scalar or V2C message coordinate update",
            "study": {"training_stages": [8, 16, 24], "selection_shots": 32,
                      "confirmation_block": 64, "confirmation_minimum": 128, "confirmation_maximum": 512,
                      "confirmation_error_target": 20}}
