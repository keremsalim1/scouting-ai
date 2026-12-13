"""Verify a local OpenPlay data directory against upstream's own checksums.

    make verify-data
    uv run python scripts/verify_openplay_data.py --dir data/openplay

Why this exists, measured rather than assumed: an interrupted
`gh release download` leaves **truncated files on disk with no error marker**.
One observed run produced shots.parquet at 1,327,104 bytes instead of
24,195,178 and player_match_stats.parquet at 8,484,845 instead of 26,893,798,
while every filename was present. Pointing OPENPLAY_DATA_DIR at that directory
does not fail loudly - openplay's fetch() only checks that the path exists
(the checksum branch is skipped entirely for a data dir), so ETL would read a
half-written parquet and either crash somewhere confusing or, worse, load
fewer rows and look successful. The project's whole posture is that a silent
wrong number is worse than a crash, so the download gets a gate.

`checksums.json` ships inside the archive, so this needs no network. It lists
140 files from the full upstream release; only the 13 this project reads are
required, and anything else present is verified if upstream knows its hash.

Exit codes: 0 all good, 1 something is missing or corrupt, 2 the directory or
its checksums.json is not there at all.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from football_ai.console import force_utf8
from football_ai.data.db import REPO_ROOT

CHECKSUM_FILE = "checksums.json"

# The 13 the project actually reads. Upstream's release had 140; the other 127
# were never fetched and are not recoverable (the data repo is gone - D-046).
# Listing them explicitly means a future archive that quietly drops one fails
# here rather than inside ETL.
REQUIRED: tuple[str, ...] = (
    "competitions.parquet",
    "coverage.csv",
    "data_issues.csv",
    "events_eng_2526.parquet",
    "events_esp_2526.parquet",
    "events_ita_2526.parquet",
    "known_gaps.csv",
    "lineups.parquet",
    "matches.parquet",
    "player_match_stats.parquet",
    "players.parquet",
    "shots.parquet",
    "teams.parquet",
)

_READ_CHUNK = 1024 * 1024


def _sha256(path: Path) -> str:
    """Hashed in chunks: player_match_stats.parquet is 27 MB."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_READ_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def verify(directory: Path) -> tuple[int, list[str]]:
    """Return (files verified, problems). Empty problems means usable."""
    problems: list[str] = []
    sums_path = directory / CHECKSUM_FILE
    sums = json.loads(sums_path.read_text(encoding="utf-8"))

    verified = 0
    for name in REQUIRED:
        path = directory / name
        if not path.exists():
            problems.append(f"missing: {name}")
            continue
        if name not in sums:
            problems.append(f"{name}: not listed in {CHECKSUM_FILE}, cannot verify")
            continue
        expected = sums[name]["sha256"]
        actual = _sha256(path)
        if actual != expected:
            # Size is printed because truncation is the failure actually seen,
            # and "3 MB instead of 24 MB" names the cause faster than a hash.
            problems.append(
                f"{name}: checksum mismatch ({path.stat().st_size:,} bytes on disk); "
                "a truncated or partial download looks exactly like this - "
                "delete it and fetch again"
            )
            continue
        verified += 1

    # Anything extra upstream knows about is checked too, but its absence is
    # not an error: this archive is deliberately a 13-file subset.
    for path in sorted(directory.iterdir()):
        if path.name in REQUIRED or path.name == CHECKSUM_FILE or not path.is_file():
            continue
        if path.name in sums and _sha256(path) != sums[path.name]["sha256"]:
            problems.append(f"{path.name}: checksum mismatch (not required, but corrupt)")

    return verified, problems


def main(argv: list[str] | None = None) -> int:
    force_utf8()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dir",
        default=str(REPO_ROOT / "data" / "openplay"),
        help="the OPENPLAY_DATA_DIR to check (default data/openplay)",
    )
    args = parser.parse_args(argv)

    directory = Path(args.dir)
    if not directory.is_dir():
        print(f"{directory} yok. Önce arşivi indirin (README'deki `gh release download`).")
        return 2
    if not (directory / CHECKSUM_FILE).is_file():
        print(f"{directory / CHECKSUM_FILE} yok; doğrulama yapılamaz.")
        return 2

    verified, problems = verify(directory)
    if problems:
        print(f"{len(problems)} sorun bulundu:")
        for problem in problems:
            print(f"  - {problem}")
        print(f"\n{verified}/{len(REQUIRED)} zorunlu dosya doğrulandı.")
        return 1

    print(f"{verified}/{len(REQUIRED)} zorunlu dosya sha256 ile doğrulandı, sorun yok.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
