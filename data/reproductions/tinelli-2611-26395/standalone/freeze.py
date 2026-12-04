"""Freeze the implementation and verified Tinelli inputs before executing a campaign."""

import argparse
import hashlib
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze(destination, inputs):
    study = Path(__file__).resolve().parent
    repo = study.parents[3]
    inputs = inputs.resolve()
    expected = {}
    for line in (study.parent / "followup/inputs.sha256").read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        if name.startswith(("bin/", "circuits/")):
            expected[name] = digest
    if len(expected) != 4:
        raise ValueError("expected the pinned producer and three circuits")
    files = {name: inputs / name for name in expected}
    for name, path in files.items():
        if checksum(path) != expected[name]:
            raise ValueError(f"source digest changed for {name}")
    files["selection.csv"] = study.parent / "followup/selection.csv"
    for path in (repo / "src/bp_registry").rglob("*.py"):
        if "research" not in path.relative_to(repo / "src/bp_registry").parts:
            files["frozen/" + path.relative_to(repo).as_posix()] = path
    for path in [study.parent / "run.py", study.parent / "paper-figure-3.csv",
                 study.parent / "followup/campaign.py", *sorted(study.glob("*.py")),
                 *sorted(study.glob("*.sh")), study / "README.md"]:
        files["frozen/" + path.relative_to(repo).as_posix()] = path
    if destination.exists():
        raise FileExistsError(f"campaign directory already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent, prefix=".standalone-setup-") as temporary:
        root = Path(temporary) / "study"
        root.mkdir()
        for name, path in files.items():
            target = root / name
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copy2(path, target)
        (root / "inputs.sha256").write_text("".join(
            f"{checksum(root / name)}  {name}\n" for name in sorted(files)))
        for directory in ("logs", "numba"):
            (root / directory).mkdir()
        root.rename(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("inputs", type=Path, help="qualified source directory containing circuits/ and bin/")
    args = parser.parse_args()
    freeze(args.destination, args.inputs)
