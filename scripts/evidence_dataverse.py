#!/usr/bin/env python3
"""Fetch and verify Survey BP evidence objects from Harvard Dataverse."""

import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from evidence_storage import relative, verify_file


DATAVERSE = "https://dataverse.harvard.edu"
CATALOG = Path(__file__).resolve().parent.parent / "docs/evidence/harvard-release-catalog.json"
CATALOG_SHA256 = "402a6cca3ed79b465d3cbbe5d3b44dd2d256bf2ea4064c83b4a6ddc360d10b01"
CATALOG_FILE_ID = 14497277
DATASET = "doi:10.7910/DVN/PORHKZ"
CHUNK_BYTES = 8 * 1024**2
REDIRECT_STATUSES = {301, 302, 303, 307, 308}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


@contextmanager
def read_file(file_id, token):
    if type(file_id) is not int or file_id <= 0:
        raise ValueError("Dataverse file ID must be a positive integer")
    opener = build_opener(NoRedirect)
    headers = {"User-Agent": "SurveyBP-Evidence/1.0"}
    authenticated_headers = headers | ({"X-Dataverse-key": token} if token else {})
    request = Request(
        f"{DATAVERSE}/api/access/datafile/{file_id}?format=original",
        headers=authenticated_headers,
    )
    try:
        response = opener.open(request, timeout=90)
    except HTTPError as error:
        with error:
            if error.code not in REDIRECT_STATUSES:
                raise ValueError(f"Dataverse file {file_id} returned HTTP {error.code}") from None
            location = error.headers.get("Location", "")
        storage = urlsplit(location)
        if (storage.scheme != "https" or not storage.hostname
                or not storage.hostname.endswith(".amazonaws.com")
                or storage.username is not None):
            raise ValueError(f"Unexpected storage endpoint for Dataverse file {file_id}")
        try:
            response = opener.open(Request(location, headers=headers), timeout=90)
        except HTTPError as error:
            with error:
                raise ValueError(f"Read-back of file {file_id} returned HTTP {error.code}") from None
    with response:
        yield response


def fetch_object(record, root, token):
    label = relative(record["path"])
    dest = root / label
    if dest.resolve() != dest:
        raise ValueError(f"Destination traverses a symbolic link: {label}")
    if dest.exists():
        verify_file(dest, record)
        return

    parts = record["parts"]
    if not parts or sum(part["bytes"] for part in parts) != record["bytes"]:
        raise ValueError(f"Part lengths do not cover {label}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    whole_digest = hashlib.sha256()
    with NamedTemporaryFile(dir=dest.parent, prefix=".download-", delete=False) as temporary:
        temp_path = Path(temporary.name)
        try:
            for part in parts:
                file_id = part["file_id"]
                part_digest = hashlib.sha256()
                size = 0
                with read_file(file_id, token) as response:
                    while block := response.read(CHUNK_BYTES):
                        size += len(block)
                        if size > part["bytes"]:
                            raise ValueError(f"Dataverse file {file_id} exceeds expected length")
                        part_digest.update(block)
                        whole_digest.update(block)
                        temporary.write(block)
                if (size, part_digest.hexdigest()) != (part["bytes"], part["sha256"]):
                    raise ValueError(f"Size or SHA-256 differs for Dataverse file {file_id}")
            if whole_digest.hexdigest() != record["sha256"]:
                raise ValueError(f"Assembled SHA-256 differs for {label}")
            temporary.close()
            dest.hardlink_to(temp_path)
        finally:
            temp_path.unlink()


def pinned_catalog():
    data = CATALOG.read_bytes()
    if hashlib.sha256(data).hexdigest() != CATALOG_SHA256:
        raise ValueError("Pinned release catalog SHA-256 differs")
    catalog = json.loads(data)
    if catalog["schema"] != "survey-bp-dataverse-release-catalog-v1" or catalog["dataset"] != DATASET:
        raise ValueError("Invalid pinned release catalog")
    return catalog


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transport_index", nargs="?", type=Path,
                        help="Existing transport index (omit with --release)")
    parser.add_argument("destination", nargs="?", type=Path)
    parser.add_argument("--release", help="Fetch a named release from the pinned catalog")
    parser.add_argument("--list-releases", action="store_true")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--object", action="append", help="Fetch this original object path")
    selection.add_argument("--campaign", help="Fetch the manifest and every archive required to restore this campaign")
    parser.add_argument("--token-file", type=Path, help="Read a draft-access key from a private file")
    args = parser.parse_args()
    try:
        if args.list_releases:
            for row in pinned_catalog()["releases"]:
                print(f"{row['release']}\t{row['original_bytes']} bytes")
            return
        # With --release the first positional is the destination.
        if args.release:
            if args.destination is not None or args.transport_index is None:
                raise ValueError("Use --release NAME DESTINATION")
            destination = args.transport_index
        else:
            if args.transport_index is None or args.destination is None:
                raise ValueError("Supply TRANSPORT_INDEX DESTINATION, or --release NAME DESTINATION")
            destination = args.destination
        token = ""
        if args.token_file:
            if args.token_file.is_symlink() or args.token_file.stat().st_mode & 0o077:
                raise ValueError("Token file must be private")
            token = args.token_file.read_text(encoding="utf-8").strip()
        with TemporaryDirectory() as tmp:
            if args.release:
                rows = [row for row in pinned_catalog()["releases"] if row["release"] == args.release]
                if len(rows) != 1:
                    raise ValueError(f"Release absent or duplicated in pinned catalog: {args.release}")
                release = rows[0]
                item = release["transport_index"]
                record = {"path": "transport.json", "bytes": item["bytes"], "sha256": item["sha256"],
                          "parts": [{"file_id": item["file_id"], "bytes": item["bytes"], "sha256": item["sha256"]}]}
                fetch_object(record, Path(tmp).resolve(), token)
                index = json.loads((Path(tmp) / "transport.json").read_text(encoding="utf-8"))
                if index.get("release") != args.release or index.get("dataset") != DATASET:
                    raise ValueError("Transport index release or dataset differs")
            else:
                index = json.loads(args.transport_index.read_text(encoding="utf-8"))
            if index["schema"] != "survey-bp-dataverse-transport-v1":
                raise ValueError("Invalid Dataverse transport index")
            records = {row["path"]: row for row in index["objects"]}
            if len(records) != len(index["objects"]):
                raise ValueError("Duplicate object path in transport index")
            if args.release and records["manifest.json"]["sha256"] != release["original_manifest_sha256"]:
                raise ValueError("Original manifest does not match pinned catalog")
            root = destination.resolve()
            paths = args.object or records
            if args.campaign:
                fetch_object(records["manifest.json"], root, token)
                manifest = json.loads((root / "manifest.json").read_bytes())
                paths = [a["object"] for a in manifest["archives"] if a["campaign"] == args.campaign]
                if not paths:
                    raise ValueError(f"Campaign absent from release: {args.campaign}")
            for path in paths:
                if path not in records:
                    raise ValueError(f"Object is absent from transport index: {path}")
                fetch_object(records[path], root, token)
                print(f"Verified {path}")
    except URLError:
        parser.exit(1, "Transport connection failed\n")
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
