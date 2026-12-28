"""Download both retrieval models into the local Hugging Face cache.

    make models

About 4.5 GB the first time, seconds afterwards. The demo container runs
offline on this cache, and `make ingest-kb` alone fetches only the embedder.
Both models are loaded and used once, so a truncated download fails here.
"""

from __future__ import annotations

from football_ai.api.deps import build_model_cache
from football_ai.console import force_utf8


def main() -> None:
    force_utf8()
    build_model_cache().warm()
    print("Both models are in the local cache and work.")


if __name__ == "__main__":
    main()
