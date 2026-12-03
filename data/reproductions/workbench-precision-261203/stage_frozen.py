#!/usr/bin/env python3
"""Recreate the historical execution trees required by the repeat workers."""

import argparse
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryFile

from code_capacity import HISTORICAL_KERNEL, STUDIES, read, sha
from priortilt import SOURCE as PRIOR_SOURCE


BASE = "315d83d5"
PRIOR_KERNEL = "433ae6da536024f7cd567b2e4780433ca0108579"
BB72 = {
    "fair": ("0460d0fb", "fair-beam-relay-css-v2", (
        "scripts/run_fair_beam_relay_campaign.py", "scripts/run_fair_beam_relay_css.py",
    )),
    "bpsf": ("0398c702", "bb72-bpsf-factorial-v2", ("scripts/run_bb72_bpsf_factorial_v2.py",)),
}


def git(repository, *args):
    return subprocess.check_output(["git", "-C", str(repository), *args])


def extract(repository, revision, destination, paths):
    with TemporaryFile() as archive:
        subprocess.run(["git", "-C", str(repository), "archive", revision, "--", *paths],
                       stdout=archive, check=True)
        archive.seek(0)
        with tarfile.open(fileobj=archive) as files:
            files.extractall(destination, filter="data")


def list_paths(repository, *directories):
    return git(repository, "ls-tree", "-r", "--name-only", BASE, "--", *directories).decode().splitlines()


def bind_sources(repository, destination, plans, kernel):
    for path in plans:
        plan = read(destination / path)
        for relative, digest in plan["implementation_sha256"].items():
            target = destination / relative
            if not target.exists() or sha(target) != digest:
                revision = kernel if relative in (
                    "src/bp_registry/canonical/compiled.py", "src/bp_registry/quaternary/compiled.py"
                ) else BASE
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(git(repository, "show", f"{revision}:{relative}"))
            if sha(target) != digest:
                raise ValueError(f"could not restore exact source at {relative}")


def stage(repository, root):
    if any((root / name).exists() for name in ("frozen", "prior-frozen", "fair-frozen", "bpsf-frozen")):
        raise ValueError("use a fresh output directory for frozen source snapshots")
    families = ["data/reproductions/" + slug for slug in STUDIES.values()]
    paths = list_paths(repository, "src", "data/artifacts", "data/manifests", *families,
                       "data/reproductions/bp_study_runtime.py",
                       "data/reproductions/mackay-0304161-unicycle",
                       "data/reproductions/yao-2312-10950-non-osd",
                       "data/reproductions/yao-2312-10950-cross-code")
    keep_suffixes = (".py", ".json", ".npz", ".npy", ".alist", "verified.json.gz")
    extract(repository, BASE, root / "frozen",
            [path for path in paths if "/results/" not in path and path.endswith(keep_suffixes)])
    bind_sources(repository, root / "frozen", [directory + "/plan.json" for directory in families], HISTORICAL_KERNEL)

    prior_paths = [path for path in list_paths(repository, "src", PRIOR_SOURCE) if "/results/" not in path]
    extract(repository, BASE, root / "prior-frozen", prior_paths)
    bind_sources(repository, root / "prior-frozen", [PRIOR_SOURCE + "/plan.json"], PRIOR_KERNEL)
    for study, (revision, name, scripts) in BB72.items():
        destination = root / (study + "-frozen")
        extract(repository, revision, destination,
                ("src", "pyproject.toml", "data/artifacts", "data/manifests", f"data/studies/{name}.json", *scripts))
        reference = destination / "reference"
        reference.mkdir(parents=True)
        filenames = ["seal.json", "result.json", "publication-manifest.json"]
        if study == "fair":
            filenames.append("selection-lock.json")
        for filename in filenames:
            (reference / filename).write_bytes(git(repository, "show", f"{BASE}:data/results/{name}/{filename}"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    args.root.mkdir(parents=True, exist_ok=True)
    stage(args.repository.resolve(), args.root.resolve())
