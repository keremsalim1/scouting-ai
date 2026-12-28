"""Create .env from .env.example with random local secrets.

    make env

Never touches an existing .env.
"""

from __future__ import annotations

import re
import secrets
import sys
from pathlib import Path

from football_ai.console import force_utf8
from football_ai.data.db import REPO_ROOT

# URL-safe values: the two passwords end up inside a postgresql:// address.
GENERATED = ("POSTGRES_PASSWORD", "POSTGRES_RO_PASSWORD", "SCOUTING_API_KEY")


def render(template: str) -> str:
    for name in GENERATED:
        template, count = re.subn(
            rf"^{name}=.*$", f"{name}={secrets.token_urlsafe(24)}", template, flags=re.MULTILINE
        )
        if count != 1:
            raise ValueError(f"{name} must appear exactly once in .env.example")
    return template


def main(root: Path = REPO_ROOT) -> int:
    force_utf8()
    target = root / ".env"
    if target.exists():
        print(f"{target} already exists; left as it is.")
        return 0
    target.write_text(render((root / ".env.example").read_text(encoding="utf-8")), encoding="utf-8")
    print(f"Created {target} with random passwords. Add GEMINI_API_KEY for model questions.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
