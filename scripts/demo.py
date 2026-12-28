"""Open and close the public demo (day 22, D-051).

    make demo-up      start everything, then print a public link
    make demo-down    close the link and stop the containers, keep the data

The tunnel starts last, after `/health` says the data and both models are
there: a link that exists is a link somebody may open.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx

from football_ai.console import force_utf8
from football_ai.data.db import REPO_ROOT, load_env

HEALTH_URL = "http://127.0.0.1:8000/health"
UI_HEALTH_URL = "http://127.0.0.1:8501/_stcore/health"
READY_TIMEOUT_S = 300.0
LINK_TIMEOUT_S = 60.0
POLL_S = 2.0

COMPOSE = [
    "docker",
    "compose",
    "-f",
    "infra/docker-compose.yml",
    "-f",
    "infra/docker-compose.demo.yml",
    "--env-file",
    ".env",
    "--profile",
    "tunnel",
]
REQUIRED = ("DEMO_PASSWORD", "SCOUTING_API_KEY")


class DemoError(RuntimeError):
    """A failure already phrased for the person at the terminal."""


def run(args: list[str], *, capture: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=REPO_ROOT,
        check=False,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=capture,
    )


def fetch_health() -> dict | None:
    """The API's own answer, or None while it is not answering yet."""
    try:
        response = httpx.get(HEALTH_URL, timeout=5.0)
    except httpx.HTTPError:
        return None
    return response.json() if response.status_code == 200 else None


def ui_ready() -> bool:
    """Whether Streamlit, the page the link points at, is answering."""
    try:
        return httpx.get(UI_HEALTH_URL, timeout=5.0).status_code == 200
    except httpx.HTTPError:
        return False


def extract_url(logs: str) -> str | None:
    """The last quick-tunnel link in cloudflared's log.

    `api.trycloudflare.com` is where cloudflared asks for a tunnel; it shows
    up in the log exactly when that request failed.
    """
    links = re.findall(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com", logs)
    return links[-1] if links else None


def problem(health: dict) -> str | None:
    """Why this system must not be shown to a visitor, or None."""
    if not health.get("vectors"):
        return "Veritabanında oyuncu vektörleri yok. Önce çalıştır: make setup, make build-vectors"
    if not health.get("corpus_chunks"):
        return "Metodoloji notları yüklenmemiş. Önce çalıştır: make ingest-kb"
    if not (health.get("embedder_loaded") and health.get("reranker_loaded")):
        return (
            "Modeller belleğe yüklenemedi. Hiç indirilmediyse önce çalıştır: make models. "
            "Sebep için: docker logs football_api"
        )
    if health.get("status") != "ok":
        return f"API hazır değil: {health.get('status')}"
    return None


def _compose(*args: str, capture: bool = False) -> str:
    result = run([*COMPOSE, *args], capture=capture)
    if result.returncode != 0:
        raise DemoError(f"Docker komutu başarısız oldu: {' '.join(args)}")
    return (result.stdout or "") + (result.stderr or "")


def _exited(service: str) -> bool:
    return bool(_compose("ps", "-a", "--status", "exited", "-q", service, capture=True).strip())


def _wait_ready() -> None:
    deadline = time.monotonic() + READY_TIMEOUT_S
    while time.monotonic() < deadline:
        health = fetch_health()
        if health is not None:
            # Warm-up runs before the API answers at all, so the first answer
            # is already the final state.
            found = problem(health)
            if found:
                raise DemoError(found)
            if ui_ready():
                return
            if _exited("ui"):
                raise DemoError("Sayfa kapandı. Sebep için: docker logs football_ui")
        elif _exited("api"):
            raise DemoError(
                "API kapandı; bellek yetmemiş olabilir. Sebep için: docker logs football_api"
            )
        time.sleep(POLL_S)
    raise DemoError(
        f"Sistem {READY_TIMEOUT_S:.0f} saniyede hazır olmadı. "
        "Sebep için: docker logs football_api, docker logs football_ui"
    )


def _wait_link() -> str:
    deadline = time.monotonic() + LINK_TIMEOUT_S
    while time.monotonic() < deadline:
        link = extract_url(_compose("logs", "--no-color", "cloudflared", capture=True))
        if link:
            return link
        time.sleep(POLL_S)
    _compose("stop", "cloudflared")
    raise DemoError("Cloudflare bir link vermedi; tünel kapatıldı. İnternet bağlantını kontrol et.")


def _default_model_cache() -> None:
    os.environ.setdefault("HF_CACHE_DIR", (Path.home() / ".cache" / "huggingface").as_posix())


def up() -> None:
    load_env()
    if run(["docker", "info"], capture=True).returncode != 0:
        raise DemoError("Docker çalışmıyor. Docker Desktop'ı aç ve tekrar dene.")
    missing = [name for name in REQUIRED if not os.environ.get(name)]
    if missing:
        raise DemoError(f".env dosyasında eksik: {', '.join(missing)}")
    _default_model_cache()

    # A tunnel left from an earlier run would expose the API while it restarts.
    _compose("rm", "-sf", "cloudflared")
    started = time.monotonic()
    _compose("up", "-d", "--build", "db", "api", "ui")
    built = time.monotonic()
    print("Servisler başladı, modeller yükleniyor...")
    _wait_ready()
    ready = time.monotonic()
    _compose("up", "-d", "--no-deps", "cloudflared")
    link = _wait_link()

    print(f"\nHazır: {link}")
    print(f"Başlatma {built - started:.0f} sn, modeller {ready - built:.0f} sn sürdü.")
    print("Parola .env dosyandaki DEMO_PASSWORD. Kapatmak için: make demo-down")


def down() -> None:
    # Compose resolves the whole file even to stop it, so the required names
    # need some value here.
    for name in REQUIRED:
        os.environ.setdefault(name, "unused")
    _default_model_cache()
    _compose("down")
    print("Demo kapandı, link artık çalışmıyor. Veriler duruyor.")


def main(argv: list[str] | None = None) -> int:
    force_utf8()
    parser = argparse.ArgumentParser(description="Open or close the public demo.")
    parser.add_argument("command", choices=("up", "down"))
    command = parser.parse_args(argv).command
    try:
        (up if command == "up" else down)()
    except DemoError as exc:
        print(f"HATA: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
