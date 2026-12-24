# One image for the API and the Streamlit page. CI builds it on every PR
# (day 20); `make demo-up` runs it (day 22, infra/docker-compose.demo.yml).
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

# Every package the locked GPU build of torch brings (~2.5 GB). This image only
# ever runs on CPU, and the first local build died downloading them (D-045).
# The lockfile is left alone; tests/test_dockerfile.py fails when a torch
# upgrade makes this list or the version below wrong.
ARG NO_GPU="--no-install-package cuda-bindings \
    --no-install-package cuda-pathfinder \
    --no-install-package cuda-toolkit \
    --no-install-package nvidia-cublas \
    --no-install-package nvidia-cuda-cccl \
    --no-install-package nvidia-cuda-cupti \
    --no-install-package nvidia-cuda-nvrtc \
    --no-install-package nvidia-cuda-runtime \
    --no-install-package nvidia-cudnn-cu13 \
    --no-install-package nvidia-cufft \
    --no-install-package nvidia-cufile \
    --no-install-package nvidia-cusolver \
    --no-install-package nvidia-cusparse \
    --no-install-package nvidia-cusparselt-cu13 \
    --no-install-package nvidia-nccl-cu13 \
    --no-install-package nvidia-nvjitlink \
    --no-install-package nvidia-nvshmem-cu13 \
    --no-install-package nvidia-nvtx \
    --no-install-package torch \
    --no-install-package triton "

# Dependencies before source: the lockfile changes far less often than the
# code does, so these layers stay cached across most rebuilds.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-install-project --no-dev $NO_GPU
RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install --no-deps --index-url https://download.pytorch.org/whl/cpu \
    "torch==2.15.0+cpu"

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
    uv sync --locked --no-dev --inexact $NO_GPU

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000

# No .env is copied in: every setting (POSTGRES_*, GEMINI_API_KEY,
# SCOUTING_API_KEY, ...) comes from the container's environment at run time,
# same as docker-compose.yml's db service.
CMD ["uvicorn", "football_ai.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
