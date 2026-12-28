"""The commands a stranger runs first: `make env` and `make data`."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import download_data
import httpx
import init_env
import pytest

from football_ai.data import db
from football_ai.data.db import REPO_ROOT


def _values(text: str) -> dict[str, str]:
    lines = [line for line in text.splitlines() if "=" in line and not line.startswith("#")]
    return dict(line.split("=", 1) for line in lines)


def test_env_gets_distinct_secrets_and_keeps_the_rest(tmp_path: Path) -> None:
    template = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    (tmp_path / ".env.example").write_text(template, encoding="utf-8")
    assert init_env.main(tmp_path) == 0
    before = _values(template)
    after = _values((tmp_path / ".env").read_text(encoding="utf-8"))
    changed = {name for name in before if before[name] != after[name]}
    assert changed == set(init_env.GENERATED)
    assert len({after[name] for name in init_env.GENERATED}) == len(init_env.GENERATED)


def test_an_existing_env_is_never_overwritten(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("MINE=1", encoding="utf-8")
    assert init_env.main(tmp_path) == 0
    assert (tmp_path / ".env").read_text(encoding="utf-8") == "MINE=1"


@pytest.fixture
def release(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    files = {name: name.encode() for name in download_data.REQUIRED}
    sums = {name: {"sha256": hashlib.sha256(body).hexdigest()} for name, body in files.items()}
    files["checksums.json"] = json.dumps(sums).encode()
    monkeypatch.setattr(
        download_data,
        "CHECKSUM_FILE_SHA256",
        hashlib.sha256(files["checksums.json"]).hexdigest(),
    )
    return files


def _client(files: dict[str, bytes], asked: list[str]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        asked.append(name)
        return httpx.Response(200, content=files[name])

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_a_second_run_downloads_nothing(release: dict[str, bytes], tmp_path: Path) -> None:
    asked: list[str] = []
    client = _client(release, asked)
    download_data.download(client, tmp_path)
    assert len(asked) == 14
    download_data.download(client, tmp_path)
    assert len(asked) == 14


def test_a_truncated_file_is_not_kept_and_is_fetched_again(
    release: dict[str, bytes], tmp_path: Path
) -> None:
    broken = {**release, "shots.parquet": release["shots.parquet"][:5]}
    with pytest.raises(ValueError, match=r"shots\.parquet"):
        download_data.download(_client(broken, []), tmp_path)
    assert not (tmp_path / "shots.parquet").exists()
    assert not list(tmp_path.glob("*.part"))
    download_data.download(_client(release, []), tmp_path)
    assert (tmp_path / "shots.parquet").read_bytes() == release["shots.parquet"]


def _archive(root: Path) -> Path:
    directory = root / "data" / "openplay"
    directory.mkdir(parents=True)
    (directory / "checksums.json").write_text("{}", encoding="utf-8")
    return directory


def test_downloaded_archive_is_used_when_env_does_not_name_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An .env older than day 23 has no OPENPLAY_DATA_DIR, and upstream is a 404."""
    monkeypatch.setenv("OPENPLAY_DATA_DIR", "placeholder")  # restores the value afterwards
    monkeypatch.delenv("OPENPLAY_DATA_DIR")
    directory = _archive(tmp_path)
    db.use_local_archive(tmp_path)
    assert os.environ["OPENPLAY_DATA_DIR"] == str(directory)


def test_an_explicit_data_dir_wins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENPLAY_DATA_DIR", "elsewhere")
    _archive(tmp_path)
    db.use_local_archive(tmp_path)
    assert os.environ["OPENPLAY_DATA_DIR"] == "elsewhere"


def test_nothing_is_set_without_an_archive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENPLAY_DATA_DIR", "placeholder")
    monkeypatch.delenv("OPENPLAY_DATA_DIR")
    db.use_local_archive(tmp_path)
    assert "OPENPLAY_DATA_DIR" not in os.environ
