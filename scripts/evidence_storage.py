#!/usr/bin/env python3
"""Seal research evidence and prepare checksum-verified Globus transfers."""

import argparse
from collections import Counter
from hashlib import file_digest
import json
import os
from pathlib import Path, PurePosixPath
import shlex
import stat
import subprocess
from tempfile import TemporaryDirectory


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def sha256(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def relative(value):
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or not path.parts or str(path) != value:
        raise ValueError(f"expected a normalized relative path: {value!r}")
    if any(ord(c) < 32 for c in value):
        raise ValueError(f"control character in path: {value!r}")
    return path


def entry(path, key, digest=None):
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"expected a regular file: {path}")
    return {"path": key, "bytes": path.stat().st_size, "sha256": digest or sha256(path)}


def verify_file(path, record):
    if (not path.is_file() or path.is_symlink()
            or path.stat().st_size != record["bytes"] or sha256(path) != record["sha256"]):
        raise ValueError(f"size or SHA-256 differs: {path}")


def catalog(path):
    doc = read_json(path)
    if doc.get("schema") != "survey-bp-evidence-v1" or not doc["archives"]:
        raise ValueError("invalid evidence manifest")
    if len(relative(doc["release"]).parts) != 1:
        raise ValueError("release ID must be one path component")
    paths = {obj["path"] for obj in doc["objects"]}
    if len(paths) != len(doc["objects"]) or "manifest.json" in paths:
        raise ValueError("duplicate object or reserved object path")
    for obj in doc["objects"]:
        relative(obj["path"])
        digest = obj["sha256"]
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest) or obj["bytes"] < 0:
            raise ValueError("invalid object checksum or file size")
    for archive in doc["archives"]:
        relative(archive["campaign"])
        relative(archive["restore_root"])
        if archive["object"] not in paths:
            raise ValueError("missing archive object")
    return doc


def create_release(dest, release_id, archives, objects, sources):
    if len(relative(release_id).parts) != 1:
        raise ValueError("release ID must be one path component")
    doc = {"schema": "survey-bp-evidence-v1", "release": release_id,
           "archives": archives, "objects": objects}
    write_json(dest / "local-sources.json", sources)
    write_json(dest / "manifest.json", doc)
    catalog(dest / "manifest.json")


def inventory(args):
    repo = args.repo.resolve()
    roots = sorted({relative(p) for p in args.paths}, key=str)
    device = repo.stat().st_dev
    counted_links = set()
    for root in roots:
        if any(other in root.parents for other in roots):
            raise ValueError(f"inventory roots overlap: {root}")
        if (repo / root).parent.resolve() != (repo / root).parent:
            raise ValueError(f"inventory root traverses a link: {root}")
        paths = [repo / root]
        totals = Counter()
        while paths:
            path = paths.pop()
            info = path.lstat()
            if info.st_dev != device:
                totals["other_mounts"] += 1
                continue
            if stat.S_ISDIR(info.st_mode):
                totals["directories"] += 1
                with os.scandir(path) as children:
                    paths.extend(Path(child.path) for child in children)
            elif stat.S_ISREG(info.st_mode):
                totals["file_paths"] += 1
                if info.st_nlink > 1:
                    if info.st_ino in counted_links:
                        continue
                    counted_links.add(info.st_ino)
                totals["unique_file_bytes"] += info.st_size
            elif stat.S_ISLNK(info.st_mode):
                totals["symlinks"] += 1
            else:
                totals["special_entries"] += 1
            totals["allocated_bytes"] += info.st_blocks * 512
        print(json.dumps({"root": str(root), **totals}, sort_keys=True))


def adopt_cold(args):
    """Index a prior byte-verified migration in place."""
    cold = args.cold.resolve()
    proof = read_json(cold / "migration-receipt.json")
    index = read_json(cold / "archive-index.json")
    if (len(index) != proof["totals"]["views"]
            or sum(row["verified_files"] for row in index) != proof["totals"]["verified_files"]):
        raise ValueError("archive index and completed migration disagree")
    objects, archives, sources = [], [], {}
    for row in index:
        name, campaign = row["name"], row["campaign"]
        if len(relative(name).parts) != 1 or len(relative(campaign).parts) != 1:
            raise ValueError("invalid existing archive name")
        archive_key = f"bundles/{name}.tar.zst"
        manifest_key = f"manifests/{name}.jsonl"
        receipt_key = f"receipts/{name}.json"
        source = cold / archive_key
        if not source.is_file() or source.stat().st_size != row["archive_bytes"]:
            raise ValueError(f"missing or incomplete bundle: {name}")
        if sha256(cold / manifest_key) != row["manifest_sha256"]:
            raise ValueError(f"changed original inventory: {name}")
        receipt = read_json(cold / receipt_key)
        if (receipt | {"campaign": campaign}) != row:
            raise ValueError(f"individual archive receipt disagrees: {name}")
        objects.append(entry(source, archive_key, row["archive_sha256"]))
        objects.append(entry(cold / manifest_key, manifest_key, row["manifest_sha256"]))
        objects.append(entry(cold / receipt_key, receipt_key))
        sources.update({key: str(cold / key) for key in (archive_key, manifest_key, receipt_key)})
        archives.append({"campaign": campaign, "object": archive_key,
                         "restore_root": f"data/reproductions/{campaign}/results"})
    for key in ("archive-index.json", "migration-receipt.json"):
        objects.append(entry(cold / key, key))
        sources[key] = str(cold / key)
    args.output.mkdir()
    create_release(args.output, args.release, archives, objects, sources)


def pack(args):
    repo = args.repo.resolve()
    paths = sorted({relative(p) for p in args.paths}, key=str)
    for p in paths:
        if len(p.parts) < 2 or p.parts[0] != "data":
            raise ValueError(f"select a campaign path under data/: {p}")
        source = repo / p
        if not source.exists() or source != source.resolve():
            raise ValueError(f"source is absent or traverses a link: {p}")
        if any(other in p.parents for other in paths):
            raise ValueError(f"selected sources overlap: {p}")
    tracked = subprocess.check_output(
        ["git", "--literal-pathspecs", "-C", str(repo), "ls-files", "-z", "--", *map(str, paths)]
    )
    if tracked:
        raise ValueError("selected source includes Git-tracked files")
    if args.output.exists() or args.output.is_symlink():
        raise ValueError("select a fresh output directory")
    if args.output.resolve().is_relative_to(repo):
        raise ValueError("put the archive staging directory outside the checkout")
    with TemporaryDirectory(dir=args.output.parent) as tmp:
        staging = Path(tmp) / "sealed"
        staging.mkdir()
        (staging / "bundles").mkdir()
        key = "bundles/evidence.tar.zst"
        archive = staging / key
        common = ["--use-compress-program=zstd", "--file", str(archive.resolve()),
                  "--directory", str(repo)]
        subprocess.run(["tar", "--create", *common, "--", *map(str, paths)], check=True)
        subprocess.run(["tar", "--compare", *common], check=True)
        records = [{"campaign": args.campaign, "object": key, "restore_root": "repository"}]
        create_release(staging, args.release, records, [entry(archive, key)],
                       {key: str(args.output.resolve() / key)})
        staging.rename(args.output)


def combine(args):
    archives, objects, sources = [], [], {}
    labels = set()
    for path in args.manifests:
        doc = catalog(path)
        label = doc["release"]
        if label in labels:
            raise ValueError(f"duplicate release ID: {label}")
        labels.add(label)
        local = read_json(path.with_name("local-sources.json"))
        for obj in doc["objects"]:
            key = obj["path"]
            qualified = f"{label}/{key}"
            sources[qualified] = local[key]
            objects.append(obj | {"path": qualified})
        for archive in doc["archives"]:
            archives.append(archive | {"object": f"{label}/{archive['object']}"})
    args.output.mkdir()
    create_release(args.output, args.release, archives, objects, sources)


def batch(args):
    manifest = args.manifest.resolve()
    doc = catalog(manifest)
    objects = [record["path"] for record in doc["objects"]] + ["manifest.json"]
    remote = PurePosixPath(args.remote)
    if not remote.is_absolute() or ".." in remote.parts:
        raise ValueError("use an absolute path on the storage collection")
    if args.direction == "upload":
        local = read_json(manifest.with_name("local-sources.json"))
        for record in doc["objects"]:
            path = Path(local[record["path"]])
            if not path.is_absolute() or not path.is_file() or path.stat().st_size != record["bytes"]:
                raise ValueError(f"local transfer source is missing or changed: {path}")
        local["manifest.json"] = str(manifest)
        for key in objects:
            print(shlex.join([local[key], str(remote / key)]))
    else:
        if args.destination is None or not args.destination.is_absolute():
            raise ValueError("an absolute local --destination is required for download")
        for key in objects:
            print(shlex.join([str(remote / key), str(args.destination / key)]))


def verify(args):
    manifest = args.manifest.resolve()
    doc = catalog(manifest)
    expected = entry(manifest, "manifest.json")
    verify_file(args.destination / "manifest.json", expected)
    for record in doc["objects"]:
        verify_file(args.destination / record["path"], record)
    print(f"{len(doc['objects'])} objects verified for {doc['release']} ({expected['sha256']})")


def restore(args):
    doc = catalog(args.manifest)
    index = {x["path"]: x for x in doc["objects"]}
    selected = [x for x in doc["archives"] if x["campaign"] == args.campaign]
    if not selected:
        raise ValueError("campaign is absent from this release")
    if args.output.exists() or args.output.is_symlink():
        raise ValueError("select a fresh restoration directory")
    with TemporaryDirectory(dir=args.output.parent) as tmp:
        staging = Path(tmp) / "restored"
        staging.mkdir()
        for archive in selected:
            key = archive["object"]
            source = args.objects / key
            verify_file(source, index[key])
            root = archive["restore_root"]
            dest = staging if root == "repository" else staging / root
            dest.mkdir(exist_ok=True, parents=True)
            subprocess.run(["tar", "--extract", "--use-compress-program=zstd", "--file",
                            str(source.resolve()), "--directory", str(dest), "--no-same-owner",
                            "--touch", "--keep-old-files"], check=True)
        staging.rename(args.output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True)
    measure = sub.add_parser("inventory")
    measure.add_argument("repo", type=Path)
    measure.add_argument("paths", nargs="+")
    measure.set_defaults(run=inventory)
    adopt = sub.add_parser("adopt-cold")
    adopt.add_argument("cold", type=Path)
    adopt.add_argument("output", type=Path)
    adopt.add_argument("--release", required=True)
    adopt.set_defaults(run=adopt_cold)
    create = sub.add_parser("pack")
    create.add_argument("repo", type=Path)
    create.add_argument("output", type=Path)
    create.add_argument("--release", required=True)
    create.add_argument("--campaign", required=True)
    create.add_argument("paths", nargs="+")
    create.set_defaults(run=pack)
    bundle = sub.add_parser("combine")
    bundle.add_argument("output", type=Path)
    bundle.add_argument("--release", required=True)
    bundle.add_argument("manifests", type=Path, nargs="+")
    bundle.set_defaults(run=combine)
    pairs = sub.add_parser("batch")
    pairs.add_argument("direction", choices=("upload", "download"))
    pairs.add_argument("manifest", type=Path)
    pairs.add_argument("remote")
    pairs.add_argument("--destination", type=Path)
    pairs.set_defaults(run=batch)
    check = sub.add_parser("verify")
    check.add_argument("manifest", type=Path)
    check.add_argument("destination", type=Path)
    check.set_defaults(run=verify)
    unpack = sub.add_parser("restore")
    unpack.add_argument("manifest", type=Path)
    unpack.add_argument("objects", type=Path)
    unpack.add_argument("campaign")
    unpack.add_argument("output", type=Path)
    unpack.set_defaults(run=restore)
    args = parser.parse_args()
    try:
        args.run(args)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
