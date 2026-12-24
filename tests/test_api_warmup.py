"""`*_loaded` means weights in memory, and warm-up makes it true at startup."""

from __future__ import annotations

import logging
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient
from test_api import FakeConn

from football_ai.api import deps
from football_ai.api.app import create_app
from football_ai.api.deps import ModelCache


@pytest.fixture
def built(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace sentence-transformers; returns the names of models constructed."""
    names: list[str] = []

    class SlowModel:
        def __init__(self, name: str) -> None:
            time.sleep(0.05)
            names.append(name)

        def encode(self, texts: list[str], normalize_embeddings: bool = True) -> np.ndarray:
            return np.zeros((len(texts), 1024), dtype=np.float32)

        def predict(self, pairs: list[tuple[str, str]]) -> np.ndarray:
            return np.full(len(pairs), 0.5, dtype=np.float32)

    monkeypatch.setitem(
        sys.modules,
        "sentence_transformers",
        SimpleNamespace(SentenceTransformer=SlowModel, CrossEncoder=SlowModel),
    )
    return names


def _cache() -> ModelCache:
    return ModelCache(rag_config=SimpleNamespace(rerank_model="reranker"))


def test_loaded_is_false_until_weights_exist(built: list[str]) -> None:
    cache = _cache()
    embed, rerank = cache.embed_fn(), cache.rerank_fn()
    assert (cache.embedder_loaded, cache.reranker_loaded) == (False, False)
    embed(["x"])
    assert (cache.embedder_loaded, cache.reranker_loaded) == (True, False)
    rerank("q", ["p"])
    assert (cache.embedder_loaded, cache.reranker_loaded) == (True, True)


def test_two_first_requests_load_the_weights_once(built: list[str]) -> None:
    cache = _cache()
    with ThreadPoolExecutor(4) as pool:
        embeds = [pool.submit(lambda: cache.embed_fn()(["x"])) for _ in range(2)]
        reranks = [pool.submit(lambda: cache.rerank_fn()("q", ["p"])) for _ in range(2)]
        for future in embeds + reranks:
            future.result()
    assert sorted(built) == ["BAAI/bge-m3", "reranker"]


def test_warm_runs_both_models(built: list[str]) -> None:
    cache = _cache()
    cache.warm()
    assert cache.embedder_loaded
    assert cache.reranker_loaded


def _health() -> dict:
    app = create_app()
    app.dependency_overrides[deps.readonly_conn] = lambda: FakeConn([54, 3216])
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    return response.json()


def test_api_starts_when_warmup_fails(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(self: ModelCache) -> None:
        raise OSError("weights are not in the cache")

    monkeypatch.setenv("API_WARM_MODELS", "1")
    monkeypatch.setattr(ModelCache, "warm", broken)
    with caplog.at_level(logging.ERROR):
        body = _health()
    assert (body["embedder_loaded"], body["reranker_loaded"]) == (False, False)
    assert "weights are not in the cache" in caplog.text


def test_warmup_is_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_WARM_MODELS", "")
    monkeypatch.setattr(ModelCache, "warm", lambda self: pytest.fail("warmed unasked"))
    assert _health()["embedder_loaded"] is False


def test_warmup_reports_loaded_models(built: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_WARM_MODELS", "1")
    body = _health()
    assert (body["embedder_loaded"], body["reranker_loaded"]) == (True, True)
