from pathlib import Path
import csv
from bp_registry.research.catalog import _add_wursthorn_results
from bp_registry.research.paper_references import add_paper_references

ROOT = Path(__file__).resolve().parents[2]


def test_wursthorn_retained_rows_and_source_figures():
    catalog = {"papers": [{"paper_id": "wursthorn-2026-asced"}], "codes": [{"code_id": code} for code in ("gb46", "gb126", "toric128")],
               "decoders": [], "datasets": [], "result_series": [], "experiments": [], "paper_figures": []}
    _add_wursthorn_results(catalog, ROOT)
    add_paper_references(catalog, ROOT)
    series = catalog["result_series"]
    points = [p for s in series for p in s["points"]]
    rows = list(csv.DictReader((ROOT / "data/reproductions/wursthorn-2605-06547/comparison.csv").open()))
    assert len(points) == sum(r["status"] == "complete" for r in rows) == 177
    assert len(series) == 22
    assert all(p["failures"] == p["type_i"] + p["type_ii"] for p in points)
    assert sum("strict tie" in s["source_decoder_id"] for s in series) == 2
    figures = {f["source_figure"]: f for f in catalog["paper_figures"]}
    assert [len(figures[i]["reference_curves"]) for i in "2345"] == [8, 6, 4, 5]
    assert any(r["source_kind"] == "digitized_ambiguous_attribution" for r in figures["2"]["reference_curves"])
    assert any(p["y"] == 0 for r in figures["4"]["reference_curves"] for p in r["points"])
