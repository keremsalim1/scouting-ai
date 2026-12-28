"""`make demo-up` opens a public link, so what it refuses to do matters most."""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from pathlib import Path
from subprocess import CompletedProcess

import demo
import pytest
import yaml

from football_ai.data.db import REPO_ROOT

READY = {
    "status": "ok",
    "corpus_chunks": 54,
    "vectors": 3216,
    "embedder_loaded": True,
    "reranker_loaded": True,
}
LINK = "https://new-one.trycloudflare.com"


def test_the_newest_tunnel_link_wins() -> None:
    logs = f"| https://old-one.trycloudflare.com |\n| {LINK} |"
    assert demo.extract_url(logs) == LINK
    assert demo.extract_url("no link here") is None


def test_cloudflares_own_api_address_is_not_a_link() -> None:
    logs = 'failed to request quick Tunnel: Post "https://api.trycloudflare.com/tunnel"'
    assert demo.extract_url(logs) is None


def test_ready_has_no_problem() -> None:
    assert demo.problem(READY) is None


def test_missing_data_names_the_command_that_loads_it() -> None:
    no_vectors = demo.problem({**READY, "status": "degraded", "vectors": 0})
    no_corpus = demo.problem({**READY, "status": "degraded", "corpus_chunks": 0})
    assert no_vectors is not None
    assert "make build-vectors" in no_vectors
    assert no_corpus is not None
    assert "make ingest-kb" in no_corpus


def test_cold_models_are_a_problem() -> None:
    assert demo.problem({**READY, "reranker_loaded": False}) is not None
    assert demo.problem({**READY, "embedder_loaded": False}) is not None


@pytest.fixture
def docker(monkeypatch: pytest.MonkeyPatch) -> Callable[..., list[str]]:
    """Fake Docker. Returns the list of commands that were run, as strings."""

    def install(
        *,
        health: dict | None = READY,
        logs: str = LINK,
        docker_ok: bool = True,
        ui: bool = True,
    ) -> list[str]:
        commands: list[str] = []

        def run(args: list[str], *, capture: bool = False) -> CompletedProcess[str]:
            line = " ".join(args)
            commands.append(line)
            if args[:2] == ["docker", "info"]:
                return CompletedProcess(args, 0 if docker_ok else 1, "", "pipe not found")
            return CompletedProcess(args, 0, logs if " logs " in line else "", "")

        monkeypatch.setattr(demo, "run", run)
        monkeypatch.setattr(demo, "fetch_health", lambda: health)
        monkeypatch.setattr(demo, "ui_ready", lambda: ui)
        monkeypatch.setattr(demo, "READY_TIMEOUT_S", 0.05)
        monkeypatch.setattr(demo, "LINK_TIMEOUT_S", 0.05)
        monkeypatch.setattr(demo, "POLL_S", 0.01)
        monkeypatch.setenv("DEMO_PASSWORD", "x")
        monkeypatch.setenv("SCOUTING_API_KEY", "x")
        return commands

    return install


def _opened_tunnel(commands: list[str]) -> bool:
    return any(" up " in line and "cloudflared" in line for line in commands)


def test_up_prints_the_link(docker: Callable, capsys: pytest.CaptureFixture[str]) -> None:
    commands = docker()
    assert demo.main(["up"]) == 0
    assert LINK in capsys.readouterr().out
    assert _opened_tunnel(commands)


def test_docker_not_running_is_one_sentence(
    docker: Callable, capsys: pytest.CaptureFixture[str]
) -> None:
    commands = docker(docker_ok=False)
    assert demo.main(["up"]) == 1
    output = capsys.readouterr()
    assert "Docker Desktop" in output.out + output.err
    assert len(commands) == 1


def test_a_missing_password_is_refused_before_anything_starts(
    docker: Callable, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    commands = docker()
    monkeypatch.setenv("DEMO_PASSWORD", "")
    assert demo.main(["up"]) == 1
    output = capsys.readouterr()
    assert "DEMO_PASSWORD" in output.out + output.err
    assert not any(" up " in line for line in commands)


@pytest.mark.parametrize("health", [{**READY, "status": "degraded", "vectors": 0}, None])
def test_the_tunnel_stays_closed_unless_ready(docker: Callable, health: dict | None) -> None:
    commands = docker(health=health)
    assert demo.main(["up"]) == 1
    assert not _opened_tunnel(commands)


def test_the_tunnel_stays_closed_while_the_page_is_down(docker: Callable) -> None:
    commands = docker(ui=False)
    assert demo.main(["up"]) == 1
    assert not _opened_tunnel(commands)


def test_missing_models_name_the_command_that_downloads_them() -> None:
    assert "make models" in (demo.problem({**READY, "reranker_loaded": False}) or "")


def test_the_container_gets_every_llm_setting_the_code_reads() -> None:
    # A setting that works under `make api` and is dropped here fails, or
    # silently runs another model, only after the link is out.
    read: set[str] = set()
    for path in (REPO_ROOT / "src" / "football_ai").rglob("*.py"):
        read |= set(
            re.findall(r'"((?:LLM|AGENT|REPORT)_[A-Z_]+)"', path.read_text(encoding="utf-8"))
        )
    offered = set(
        re.findall(
            r"^#? ?([A-Z]+_API_KEY)=",
            (REPO_ROOT / ".env.example").read_text(encoding="utf-8"),
            re.MULTILINE,
        )
    )
    text = (REPO_ROOT / "infra" / "docker-compose.demo.yml").read_text(encoding="utf-8")
    passed = set(yaml.safe_load(text)["services"]["api"]["environment"])
    assert {"LLM_MODEL", "AGENT_MODEL", "REPORT_MODEL"} <= read
    assert read | offered <= passed


def test_no_link_fails_and_stops_the_tunnel(docker: Callable) -> None:
    commands = docker(logs="connection refused")
    assert demo.main(["up"]) == 1
    assert commands[-1].endswith("stop cloudflared")


def test_down_keeps_the_data(docker: Callable) -> None:
    commands = docker()
    assert demo.main(["down"]) == 0
    assert commands[-1].endswith(" down")
    assert "--profile tunnel" in commands[-1]
    assert "-v" not in commands[-1].split()


def test_the_database_answers_on_both_loopback_addresses() -> None:
    # `.env` says `localhost`, which Windows resolves to ::1 first. With only
    # 127.0.0.1 published, psycopg waited over two minutes before trying it.
    text = (REPO_ROOT / "infra" / "docker-compose.yml").read_text(encoding="utf-8")
    ports = yaml.safe_load(text)["services"]["db"]["ports"]
    assert {port.split("${")[0] for port in ports} == {"127.0.0.1:", "[::1]:"}


def test_down_gives_compose_a_real_mount_path(
    docker: Callable, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Compose reads a bare word as a volume name and rejects the whole file.
    # The first real `demo-down` failed on that and left the link open.
    docker()
    monkeypatch.setenv("HF_CACHE_DIR", "placeholder")
    monkeypatch.delenv("HF_CACHE_DIR")
    assert demo.main(["down"]) == 0
    assert Path(os.environ["HF_CACHE_DIR"]).is_absolute()
