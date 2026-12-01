import hashlib
import importlib.util
import json
from pathlib import Path
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("evidence_dataverse", SCRIPTS / "evidence_dataverse.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_pinned_catalog_has_all_release_ids_and_unique_index_ids():
    rows = module.pinned_catalog()["releases"]
    assert len(rows) == 29
    assert len({x["release"] for x in rows}) == len(rows)
    assert len({x["transport_index"]["file_id"] for x in rows}) == len(rows)


def test_release_checks_index_and_manifest_then_fetches_selected(monkeypatch, tmp_path):
    payload = b"evidence"
    sha = hashlib.sha256(payload).hexdigest()
    index = {"schema": "survey-bp-dataverse-transport-v1", "dataset": module.DATASET,
             "release": "trial", "objects": [
                 {"path": "manifest.json", "sha256": sha, "bytes": len(payload), "parts": []},
                 {"path": "bundle", "sha256": sha, "bytes": len(payload), "parts": []}]}
    encoded = json.dumps(index).encode()
    catalog = {"releases": [{"release": "trial", "original_manifest_sha256": sha,
               "transport_index": {"file_id": 1, "bytes": len(encoded),
                                   "sha256": hashlib.sha256(encoded).hexdigest()}}]}
    monkeypatch.setattr(module, "pinned_catalog", lambda: catalog)
    calls = []
    def fetch(record, root, token):
        calls.append(record["path"])
        if record["path"] == "transport.json":
            (root / "transport.json").write_bytes(encoded)
    monkeypatch.setattr(module, "fetch_object", fetch)
    monkeypatch.setattr(sys, "argv", ["fetch", "--release", "trial", str(tmp_path), "--object", "bundle"])
    module.main()
    assert calls == ["transport.json", "bundle"]
    catalog["releases"][0]["original_manifest_sha256"] = "0" * 64
    with pytest.raises(SystemExit):
        module.main()


def test_catalog_tampering_fails(monkeypatch, tmp_path):
    catalog = tmp_path / "catalog.json"
    catalog.write_text("{}")
    monkeypatch.setattr(module, "CATALOG", catalog)
    with pytest.raises(ValueError, match="SHA-256"):
        module.pinned_catalog()


def test_campaign_fetches_manifest_and_all_its_shards(monkeypatch, tmp_path):
    manifest = {"archives": [
        {"campaign": "one", "object": "first.tar.zst"},
        {"campaign": "two", "object": "other.tar.zst"},
        {"campaign": "one", "object": "last.tar.zst"},
    ]}
    index = {"schema": "survey-bp-dataverse-transport-v1", "objects": [
        {"path": path} for path in ("manifest.json", "first.tar.zst", "other.tar.zst", "last.tar.zst")
    ]}
    index_path = tmp_path / "index.json"
    index_path.write_text(json.dumps(index))
    fetched = []

    def fetch(record, root, token):
        fetched.append(record["path"])
        if record["path"] == "manifest.json":
            (root / "manifest.json").write_text(json.dumps(manifest))

    monkeypatch.setattr(module, "fetch_object", fetch)
    argv = ["fetch", str(index_path), str(tmp_path), "--campaign", "one"]
    monkeypatch.setattr(sys, "argv", argv)
    module.main()
    assert fetched == ["manifest.json", "first.tar.zst", "last.tar.zst"]
    fetched.clear()
    argv[-1] = "absent"
    with pytest.raises(SystemExit):
        module.main()
    assert fetched == ["manifest.json"]
