"""Fetch the project's OpenPlay archive into data/openplay.

    make data

Plain HTTPS from this repository's public release, so no GitHub account or
`gh` login is needed. Each file is checked against upstream's sha256 before it
gets its final name: an interrupted download cannot leave a truncated file
that looks complete (D-046), and running it again fetches only what is missing.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

import httpx
from verify_openplay_data import CHECKSUM_FILE, REQUIRED, _sha256

from football_ai.console import force_utf8
from football_ai.data.db import REPO_ROOT

RELEASE_URL = "https://github.com/keremsalim1/scouting-ai/releases/download/openplay-data-v0.1.0"
# checksums.json cannot vouch for itself. This is the archived copy's own hash.
CHECKSUM_FILE_SHA256 = "5d185a3687dc6661a79b0ee9bb4363ed113ecf758142577812ebb9b88c8d0a27"


def fetch(client: httpx.Client, name: str, expected: str, directory: Path) -> bool:
    """Download one file unless a verified copy is there. True if it was fetched."""
    target = directory / name
    if target.is_file() and _sha256(target) == expected:
        return False
    part = target.with_name(f"{name}.part")
    digest = hashlib.sha256()
    try:
        with client.stream("GET", f"{RELEASE_URL}/{name}") as response, part.open("wb") as out:
            response.raise_for_status()
            for chunk in response.iter_bytes(1024 * 1024):
                digest.update(chunk)
                out.write(chunk)
        if digest.hexdigest() != expected:
            raise ValueError(f"{name}: checksum mismatch, nothing was kept")
        shutil.move(part, target)
    finally:
        part.unlink(missing_ok=True)
    return True


def download(client: httpx.Client, directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    fetch(client, CHECKSUM_FILE, CHECKSUM_FILE_SHA256, directory)
    sums = json.loads((directory / CHECKSUM_FILE).read_text(encoding="utf-8"))
    for position, name in enumerate(REQUIRED, start=1):
        fetched = fetch(client, name, sums[name]["sha256"], directory)
        size = (directory / name).stat().st_size / 1_000_000
        state = "downloaded" if fetched else "already there"
        print(f"[{position}/{len(REQUIRED)}] {name} ({size:.1f} MB) {state}", flush=True)


def main(argv: list[str] | None = None) -> int:
    force_utf8()
    parser = argparse.ArgumentParser(description="Download the OpenPlay archive.")
    parser.add_argument("--dir", type=Path, default=REPO_ROOT / "data" / "openplay")
    directory = parser.parse_args(argv).dir
    try:
        with httpx.Client(follow_redirects=True, timeout=60.0) as client:
            download(client, directory)
    except (httpx.HTTPError, ValueError) as exc:
        print(f"ERROR: {exc}\nRun `make data` again; finished files are kept.", file=sys.stderr)
        return 1
    print(f"All {len(REQUIRED)} files verified in {directory}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
