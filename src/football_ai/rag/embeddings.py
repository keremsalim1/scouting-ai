"""bge-m3 dense embedding wrapper.

bge-m3 also produces sparse and multi-vector output (useful for day 10's
hybrid search), but this day only persists the dense vector, so only the
dense call is wired here.

Tests inject a fake model (anything with an `.encode()` method); the real
`sentence_transformers.SentenceTransformer("BAAI/bge-m3")` is imported lazily
on first use, so importing this module never requires a model download.
"""

from __future__ import annotations

from threading import Lock
from typing import Any

import numpy as np

DENSE_DIM = 1024
MODEL_NAME = "BAAI/bge-m3"


class Embedder:
    def __init__(self, model: Any | None = None) -> None:
        self._model = model
        self._lock = Lock()

    @property
    def loaded(self) -> bool:
        """Whether the weights are in memory, not whether this wrapper exists."""
        return self._model is not None

    def _load_model(self) -> Any:
        # uvicorn serves sync endpoints from a thread pool, so two first
        # requests can arrive here together; each load is ~2.3 GB.
        with self._lock:
            if self._model is None:
                from sentence_transformers import SentenceTransformer

                self._model = SentenceTransformer(MODEL_NAME)
        return self._model

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, DENSE_DIM), dtype=np.float32)
        model = self._load_model()
        vectors = model.encode(texts, normalize_embeddings=True)
        return np.asarray(vectors, dtype=np.float32)
