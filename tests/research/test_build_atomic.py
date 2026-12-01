"""Build publication preserves old artifacts on failure and skips unchanged files."""
import os
from pathlib import Path

import pytest

from bp_registry.research import campaign_summaries, catalog, cli, contracts, export


def test_build_skips_unchanged_and_rolls_back_publish_failure(tmp_path, monkeypatch):
    (tmp_path / 'pyproject.toml').touch()
    (tmp_path / 'src/bp_registry').mkdir(parents=True)
    version = {'value': 1}
    monkeypatch.setattr(catalog, 'build_catalog', lambda root: {'papers': [], 'datasets': [], 'experiments': [], 'version': version['value']})
    monkeypatch.setattr(contracts, 'interface_contract', lambda: {'version': version['value']})
    monkeypatch.setattr(export, 'package_template', lambda: {'version': version['value']})
    monkeypatch.setattr(campaign_summaries, 'build_campaign_summaries', lambda root: {'version': version['value']})
    monkeypatch.setattr(cli, '_write_code_matrix_previews', lambda root, destination, data: None)
    cli.build_interface(tmp_path)
    dest = tmp_path / 'web/research'
    files = sorted(dest.glob('*.json'))
    original = {path.name: (path.read_bytes(), path.stat().st_mtime_ns) for path in files}
    cli.build_interface(tmp_path)
    assert {path.name: (path.read_bytes(), path.stat().st_mtime_ns) for path in files} == original

    version['value'] = 2
    replace = os.replace
    calls = []
    def fail_second_stage(source, target):
        if 'stage' in Path(source).parts:
            calls.append(source)
            if len(calls) == 2:
                raise OSError('injected publication failure')
        return replace(source, target)
    monkeypatch.setattr(cli.os, 'replace', fail_second_stage)
    with pytest.raises(OSError, match='injected'):
        cli.build_interface(tmp_path)
    assert {path.name: path.read_bytes() for path in files} == {name: value[0] for name, value in original.items()}
