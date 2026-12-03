"""Apply separately audited fixed-shot measurements to their original curves."""

from hashlib import sha256
import json
import math
from pathlib import Path


BUNDLE = "data/reproductions/workbench-precision-261203"
MEASUREMENTS = f"{BUNDLE}/measurements.json"
AUDITS = f"{BUNDLE}/audits.json.gz"

REPLACED_METADATA = (
    "raw_asset", "ledger_sha256", "audit_sha256", "summary_sha256",
    "seed", "max_shots", "target_failures", "latency_quantiles_seconds",
)


def key(dataset, point, series):
    metadata = point.get("metadata", {})
    yield dataset, "series", series.get("circuit_id") or series["code_id"], series.get("source_decoder_id"), point["x"]
    if metadata.get("point_id") is not None:
        yield dataset, "point_id", metadata["point_id"], point["x"]
    if metadata.get("source_evidence_path"):
        yield dataset, "source_evidence_path", metadata["source_evidence_path"], point["x"]


def selector_key(record):
    selector = record["selector"]
    dataset, x = selector["dataset_id"], record["x"]
    if "point_id" in selector:
        return dataset, "point_id", selector["point_id"], x
    if "source_evidence_path" in selector:
        return dataset, "source_evidence_path", selector["source_evidence_path"], x
    return dataset, "series", selector["input_id"], selector["source_decoder_id"], x


def apply_measurement(point, repeated):
    metadata = dict(point.get("metadata", {}))
    before = repeated["original"]
    for field, value in before.items():
        actual = point.get(field, metadata.get(field))
        matches = (math.isclose(actual, value, rel_tol=1e-12)
                   if isinstance(actual, float) and value is not None else actual == value)
        if not matches:
            raise ValueError(f"fixed-shot repeat binds different original evidence: {repeated['selector']}, {field}")

    result = repeated["measurement"]
    n, k = result["n"], result["failures"]
    if n is not None and (type(n) is not int or type(k) is not int or n < 1
                          or not 0 <= k <= n or not math.isclose(result["y"], k / n)):
        raise ValueError(f"invalid fixed-shot terminal counts: {repeated['repeat_id']}")
    if not 0 <= result["ci_low"] <= result["y"] <= result["ci_high"] <= 1:
        raise ValueError(f"invalid fixed-shot confidence interval: {repeated['repeat_id']}")

    # Keep the study's curve identity when some of its rates have fresh estimates.
    role = next((metadata[field] for field in ("cohort_kind", "sampling_method", "estimator", "source_point_type")
                 if metadata.get(field)), "fixed_iid")
    original_asset = metadata.get("raw_asset")
    original_path = metadata.get("source_evidence_path") or (original_asset or {}).get("path")
    precision = {"id": repeated["repeat_id"], "curve_role": role,
                 "original_evidence_path": original_path, "original": before}
    if original_asset:
        precision["original_raw_asset"] = {**original_asset, "label": f"Original {original_asset['label']}"}
    for field in REPLACED_METADATA:
        metadata.pop(field, None)
    metadata.update(repeated["metadata"])
    metadata.update(
        precision_repeat=precision,
        source_evidence_path=MEASUREMENTS,
        sampling_method="independent_fixed_shot_repeat",
        stop_reason="fixed_shot_budget_reached",
        confidence_level=0.95,
        uncertainty_method=("two_sided_exact_binomial_95_percent" if n is not None
                            else "separate_exact_97_5_percent_X_Z_bounds_summed_per_cycle"),
    )
    means = {field: result.get(field) for field in
             ("mean_work", "mean_iterations", "mean_directed_edge_updates", "mean_seconds")}
    if means["mean_directed_edge_updates"] is None and n is not None and point.get("mean_iterations"):
        old_edges = point.get("mean_directed_edge_updates")
        if old_edges is not None and means["mean_iterations"] is not None:
            means["mean_directed_edge_updates"] = old_edges / point["mean_iterations"] * means["mean_iterations"]
    status = "upper_bound" if result["y"] == 0 else point["status"]
    return {**point, **means, **result, "status": status, "metadata": metadata}


def apply_precision_repeats(catalog: dict, root: Path, asset) -> None:
    measurements = root / MEASUREMENTS
    if not measurements.is_file():
        return
    bundle = json.loads(measurements.read_text())
    if (bundle["schema"] != "workbench-fixed-shot-repeats-v1"
            or bundle["audit_sha256"] != sha256((root / AUDITS).read_bytes()).hexdigest()):
        raise ValueError("fixed-shot repeats are missing their matching audit bundle")

    records = {selector_key(row): row for row in bundle["points"]}
    if len(records) != len(bundle["points"]):
        raise ValueError("fixed-shot repeats have ambiguous selectors")
    applied = set()
    dataset_replacements: dict[str, dict[str, dict]] = {}
    for series in catalog["result_series"]:
        dataset = series["dataset_id"]
        for index, point in enumerate(series["points"]):
            matches = [identity for identity in key(dataset, point, series) if identity in records]
            if not matches:
                continue
            if len(matches) != 1 or matches[0] in applied:
                raise ValueError(f"ambiguous workbench point for fixed-shot repeat: {matches}")
            updated = apply_measurement(point, records[matches[0]])
            point_bytes = json.dumps(point, sort_keys=True)
            replacements = dataset_replacements.setdefault(dataset, {})
            if point_bytes in replacements:
                raise ValueError(f"duplicate original point in fixed-shot repeats: {matches}")
            replacements[point_bytes] = updated
            series["points"][index] = updated
            applied.add(matches[0])
    if applied != records.keys():
        raise ValueError(f"fixed-shot repeats have unresolved originals: {records.keys() - applied}")

    for dataset in catalog["datasets"]:
        replacements = dataset_replacements.get(dataset["dataset_id"])
        if not replacements:
            continue
        for index, point in enumerate(dataset["points"]):
            serialized = json.dumps(point, sort_keys=True)
            if serialized in replacements:
                dataset["points"][index] = replacements.pop(serialized)
        if replacements:
            raise ValueError(f"dataset and curve points disagree for {dataset['dataset_id']}")
        dataset["assets"].extend((
            asset(root, MEASUREMENTS, label="Fixed-shot repeat measurements", kind="json"),
            asset(root, f"{BUNDLE}/README.md", label="Repeat methodology", kind="report"),
        ))
