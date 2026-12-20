#!/usr/bin/env python3
"""Check or explicitly synchronize the shared series CSS copies."""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "css" / "series-common.css"
DEFAULT_REPOS = {
    "babok": "babok-zine",
    "dmbok": "dmbok-zine",
    "cissp": "cissp-zine",
    "togaf": "togaf-zine",
}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_repo(value: str) -> tuple[str, Path]:
    if "=" not in value:
        raise argparse.ArgumentTypeError("expected SERIES=PATH")
    key, path = value.split("=", 1)
    return key.strip(), Path(path).expanduser().resolve()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", action="append", type=parse_repo, default=[], metavar="SERIES=PATH")
    parser.add_argument("--write", action="store_true", help="write mismatched CSS copies")
    args = parser.parse_args()
    if not SOURCE.is_file():
        print(f"ERROR: source CSS is missing: {SOURCE}")
        return 2

    repos = dict(args.repo)
    for series, folder in DEFAULT_REPOS.items():
        repos.setdefault(series, Path("/workspace") / folder)
    source = SOURCE.read_bytes()
    source_hash = digest(source)
    failures = 0
    for series, repo in repos.items():
        target = repo / "blog" / "css" / "blogger-dialogue.css"
        if not target.parent.is_dir():
            print(f"NOT_TESTED {series}: repo or CSS directory unavailable ({target.parent})")
            failures += 1
            continue
        if not target.exists():
            if args.write:
                target.write_bytes(source)
                print(f"SYNCED {series}: {target}")
            else:
                print(f"DIFF {series}: missing {target}")
                failures += 1
            continue
        current = target.read_bytes()
        if current == source:
            print(f"PASS {series}: sha256={source_hash}")
        elif args.write:
            target.write_bytes(source)
            print(f"SYNCED {series}: {digest(current)} -> {source_hash}")
        else:
            print(f"DIFF {series}: sha256={digest(current)} expected={source_hash}")
            failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
