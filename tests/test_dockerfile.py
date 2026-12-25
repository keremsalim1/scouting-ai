"""The image installs the CPU build of torch beside a lockfile that names the
GPU one. These tests are what keeps the two in step when torch is upgraded."""

from __future__ import annotations

import re
import tomllib

from football_ai.data.db import REPO_ROOT

DOCKERFILE = (REPO_ROOT / "infra" / "Dockerfile").read_text(encoding="utf-8")
LOCKED = {
    package["name"]: package["version"]
    for package in tomllib.loads((REPO_ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]
}


def test_the_cpu_wheel_is_the_locked_torch_version() -> None:
    assert f"torch=={LOCKED['torch']}+cpu" in DOCKERFILE


def test_every_gpu_package_is_left_out() -> None:
    gpu = {name for name in LOCKED if name in {"torch", "triton"} or name[:5] in {"cuda-", "nvidi"}}
    assert set(re.findall(r"--no-install-package (\S+?)[\"\s]", DOCKERFILE)) == gpu


def test_both_installs_use_the_exclusions() -> None:
    syncs = re.findall(r"uv sync .*", DOCKERFILE.replace("\\\n", " "))
    commands = [line for line in syncs if "--locked" in line]
    assert len(commands) == 2
    assert all("$NO_GPU" in line for line in commands)
