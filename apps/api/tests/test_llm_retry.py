import json

import httpx
import pytest

from app.config_loader import CONFIG
from app.services import llm


@pytest.mark.asyncio
async def test_llm_complete_retries_on_429(monkeypatch):
    monkeypatch.setattr(CONFIG.llm, "provider", "openai")
    monkeypatch.setattr(CONFIG.llm, "openai_api_key", "sk-test")
    monkeypatch.setattr(CONFIG.llm, "openai_max_retries", 3)
    monkeypatch.setattr(CONFIG.llm, "openai_retry_delay", 0.0)
    monkeypatch.setattr(CONFIG.llm, "openai_retry_jitter", 0.0)

    post_calls = []

    class FakeClient:
        def __init__(self, *_, **__):
            self._entered = False

        async def __aenter__(self):
            self._entered = True
            return self

        async def __aexit__(self, exc_type, exc, tb):
            self._entered = False
            return False

        async def post(self, url, **kwargs):
            post_calls.append(1)
            if len(post_calls) == 1:
                return httpx.Response(429, request=httpx.Request("POST", url))
            payload = {"choices": [{"message": {"content": "retried"}}]}
            return httpx.Response(200, request=httpx.Request("POST", url), json=payload)

    async def fake_sleep(_):
        return None

    monkeypatch.setattr(llm.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(llm.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(llm.random, "uniform", lambda a, b: 0)

    result = await llm.llm_complete("hello")

    assert result == "retried"
    assert len(post_calls) == 2


@pytest.mark.asyncio
async def test_llm_stream_retries_on_429(monkeypatch):
    monkeypatch.setattr(CONFIG.llm, "provider", "openai")
    monkeypatch.setattr(CONFIG.llm, "openai_api_key", "sk-test")
    monkeypatch.setattr(CONFIG.llm, "openai_max_retries", 2)
    monkeypatch.setattr(CONFIG.llm, "openai_retry_delay", 0.0)
    monkeypatch.setattr(CONFIG.llm, "openai_retry_jitter", 0.0)

    stream_calls = []

    class FakeStream:
        def __init__(self, status: int, url: str):
            self._status = status
            self._response = httpx.Response(status, request=httpx.Request("POST", url))

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        def raise_for_status(self):
            self._response.raise_for_status()

        async def aiter_lines(self):
            if self._status != 200:
                return
            yield "data: " + json.dumps({"choices": [{"delta": {"content": "hi"}}]})
            yield "data: [DONE]"

    class FakeClient:
        def __init__(self, *_, **__):
            self.calls = 0

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        def stream(self, method, url, **kwargs):
            self.calls += 1
            stream_calls.append(self.calls)
            status = 429 if self.calls == 1 else 200
            return FakeStream(status, url)

        async def post(self, url, **kwargs):
            # Called when fallback path kicks in
            payload = {"choices": [{"message": {"content": "fallback"}}]}
            return httpx.Response(200, request=httpx.Request("POST", url), json=payload)

    async def fake_sleep(_):
        return None

    monkeypatch.setattr(llm.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(llm.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(llm.random, "uniform", lambda a, b: 0)

    chunks = []
    async for chunk in llm.llm_stream("hello"):
        chunks.append(chunk)

    assert "".join(chunks) == "hi"
    assert stream_calls == [1, 2]
