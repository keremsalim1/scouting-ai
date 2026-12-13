# Day 20: builds the FastAPI image CI validates on every PR. Not deployed
# anywhere yet (D-045) - the point right now is "does the image still build",
# the same reason the gold job applies migrations without ETL: a broken build
# is cheap to catch here and expensive to discover at deploy time.
#
# slim, not alpine: sentence-transformers pulls torch, and torch has no
# manylinux wheel for musl libc, so alpine would compile it from source.
FROM python:3.12-slim

# libpq for psycopg[binary]'s C extension; both compose's db image and this
# one speak the same wire protocol so no client-side build tools are needed.
RUN apt-get update && apt-get install -y --no-install-recommends libpq5 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.9.9 /uv /usr/local/bin/uv

WORKDIR /app

# Dependencies before source: the lockfile changes far less often than the
# code does, so this layer stays cached across most rebuilds. The uv cache
# mount matters specifically here - sentence-transformers pulls torch, and on
# Linux that pulls PyPI's CUDA build (~2.5 GB across torch + the nvidia-*
# packages) even though this image only ever runs on CPU. There is no CPU-only
# override in pyproject.toml (D-045: changing torch's source would touch the
# whole project's lockfile, not just this image), so the mount is what keeps
# a second build from re-downloading those gigabytes; CI's cache-from/cache-to
# type=gha on the build step gives the same mount a place to persist between
# workflow runs, same mechanism setup-uv's enable-cache already relies on.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-install-project --no-dev

COPY src/ src/
COPY config/ config/
COPY kb/ kb/
# README.md is not documentation here, it is a build input: pyproject.toml
# declares `readme = "README.md"`, so the second `uv sync` (which installs the
# project itself, not just its dependencies) fails with "failed to open file
# /app/README.md" without it. The first CI run caught this; the local build
# never reached this layer, because it died downloading torch.
COPY README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000

# No .env is copied in: every setting (POSTGRES_*, GEMINI_API_KEY,
# SCOUTING_API_KEY, ...) comes from the container's environment at run time,
# same as docker-compose.yml's db service.
CMD ["uvicorn", "football_ai.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
