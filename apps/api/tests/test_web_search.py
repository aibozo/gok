import pytest

from app.config_loader import CONFIG
from app.services.tools import web_search


@pytest.fixture(autouse=True)
def reset_state(monkeypatch):
    web_search._reset_state_for_tests()
    monkeypatch.setattr(CONFIG.tools.web_search, "cache_ttl", 300)
    monkeypatch.setattr(CONFIG.tools.web_search, "cache_maxsize", 128)
    monkeypatch.setattr(CONFIG.tools.web_search, "rate_limit", 15)
    monkeypatch.setattr(CONFIG.tools.web_search, "rate_period", 60)
    yield
    web_search._reset_state_for_tests()


def test_offline_search_uses_cache(monkeypatch):
    calls = []

    def fake_collect(query_l):
        calls.append(query_l)
        return [f"hit-{query_l}"]

    monkeypatch.setattr(web_search, "_collect_snippets", fake_collect)
    monkeypatch.setattr(CONFIG.tools.web_search, "cache_ttl", 300)
    monkeypatch.setattr(CONFIG.tools.web_search, "cache_maxsize", 10)

    result1 = web_search.offline_search_docs("Example", k=1)
    result2 = web_search.offline_search_docs("Example", k=1)

    assert result1 == ["hit-example"]
    assert result2 == ["hit-example"]
    assert calls == ["example"]


def test_offline_search_rate_limited(monkeypatch):
    def fake_collect(query_l):
        return [f"hit-{query_l}"]

    monkeypatch.setattr(web_search, "_collect_snippets", fake_collect)
    monkeypatch.setattr(CONFIG.tools.web_search, "rate_limit", 1)
    monkeypatch.setattr(CONFIG.tools.web_search, "rate_period", 60)
    monkeypatch.setattr(CONFIG.tools.web_search, "cache_ttl", 300)

    first = web_search.offline_search_docs("rate", k=1)
    second = web_search.offline_search_docs("rate", k=1)

    assert first == ["hit-rate"]
    assert second == []


def test_cache_expiry(monkeypatch):
    calls = []

    def fake_collect(query_l):
        calls.append(query_l)
        return [f"hit-{len(calls)}"]

    clock = {"now": 0.0}

    def fake_time():
        return clock["now"]

    monkeypatch.setattr(web_search, "_collect_snippets", fake_collect)
    monkeypatch.setattr(CONFIG.tools.web_search, "cache_ttl", 1)
    monkeypatch.setattr(CONFIG.tools.web_search, "cache_maxsize", 10)
    monkeypatch.setattr(CONFIG.tools.web_search, "rate_limit", 10)
    monkeypatch.setattr(CONFIG.tools.web_search, "rate_period", 60)
    monkeypatch.setattr(web_search.time, "time", fake_time)

    first = web_search.offline_search_docs("ttl", k=1)
    clock["now"] += 1.1
    second = web_search.offline_search_docs("ttl", k=1)

    assert first == ["hit-1"]
    assert second == ["hit-2"]
    assert calls == ["ttl", "ttl"]
