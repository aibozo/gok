import httpx
import numpy as np
import pytest

from app.config_loader import CONFIG
from app.services.embeddings import embed_text


@pytest.fixture(autouse=True)
def reset_config(monkeypatch):
    monkeypatch.setattr(CONFIG.embeddings, "provider", "auto")
    monkeypatch.setattr(CONFIG.embeddings, "google_embed_model", "text-embedding-005")
    monkeypatch.setattr(CONFIG.embeddings, "openai_embedding_model", "text-embedding-3-large")
    monkeypatch.setattr(CONFIG.llm, "openai_api_key", "")
    monkeypatch.setattr(CONFIG.llm, "openai_base_url", "https://api.openai.com/v1")
    yield


def test_embed_text_stub_default():
    vec = embed_text("hello")
    assert vec.shape[0] == 768
    assert np.isclose(np.linalg.norm(vec), 1.0)


def test_embed_text_openai(monkeypatch):
    class DummyResponse:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self):
            return None

        def json(self):  # noqa: D401 - simple payload passthrough
            return self._payload

    class DummyClient:
        def __init__(self, *args, **kwargs):
            self.requests = []

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def post(self, url, json=None, headers=None):
            self.requests.append((url, json, headers))
            return DummyResponse({"data": [{"embedding": [0.1, 0.2, 0.3]}]})

    monkeypatch.setattr(CONFIG.embeddings, "provider", "openai")
    monkeypatch.setattr(CONFIG.llm, "openai_api_key", "sk-test")
    monkeypatch.setattr(CONFIG.llm, "openai_base_url", "https://example.com/v1")
    monkeypatch.setattr(CONFIG.embeddings, "openai_embedding_model", "test-model")

    dummy = DummyClient()
    monkeypatch.setattr(httpx, "Client", lambda *a, **k: dummy)

    vec = embed_text("hello")
    assert vec.shape == (3,)
    assert np.allclose(vec, np.array([0.1, 0.2, 0.3], dtype=np.float32))
    assert dummy.requests[0][0] == "https://example.com/v1/embeddings"


def test_embed_text_openai_failure_fallback(monkeypatch):
    class DummyClient:
        def __enter__(self):
            raise httpx.HTTPError("boom")

        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr(CONFIG.embeddings, "provider", "openai")
    monkeypatch.setattr(CONFIG.llm, "openai_api_key", "sk-test")
    monkeypatch.setattr(httpx, "Client", lambda *a, **k: DummyClient())

    vec = embed_text("hello")
    assert vec.shape[0] == 256
