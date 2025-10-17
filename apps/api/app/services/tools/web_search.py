from __future__ import annotations

import glob
import logging
import os
import threading
import time
from collections import OrderedDict, deque
from typing import Deque, List, Tuple

from ...config_loader import CONFIG

logger = logging.getLogger(__name__)


class _SearchSettings:
    def __init__(self):
        cfg = CONFIG.tools.web_search
        self.cache_ttl = max(0, int(cfg.cache_ttl))
        self.cache_maxsize = max(1, int(cfg.cache_maxsize))
        self.rate_limit = max(1, int(cfg.rate_limit))
        self.rate_period = max(1, int(cfg.rate_period))


_CACHE: "OrderedDict[str, Tuple[float, List[str]]]" = OrderedDict()
_CALL_HISTORY: Deque[float] = deque()
_LOCK = threading.Lock()


def _reset_state_for_tests():  # pragma: no cover - used by unit tests
    with _LOCK:
        _CACHE.clear()
        _CALL_HISTORY.clear()


def offline_search_docs(query: str, k: int = 3) -> List[str]:
    """Offline doc search with in-memory caching & naive rate limiting."""

    normalized = query.strip().lower()
    if not normalized:
        return []

    now = time.time()
    settings = _SearchSettings()

    with _LOCK:
        _prune_cache(now, settings.cache_ttl, settings.cache_maxsize)
        allowed = _consume_quota(now, settings.rate_limit, settings.rate_period)
        if not allowed:
            logger.info("web_search throttled (rate limit reached)")
            return []

        cached = _CACHE.get(normalized)
        if cached and settings.cache_ttl >= 0:
            cached_at, hits = cached
            if settings.cache_ttl == 0 or now - cached_at <= settings.cache_ttl:
                _CACHE.move_to_end(normalized, last=True)
                return hits[:k]

    hits = _collect_snippets(normalized)

    with _LOCK:
        _CACHE[normalized] = (now, hits)
        _prune_cache(now, settings.cache_ttl, settings.cache_maxsize)

    return hits[:k]


def _collect_snippets(query_l: str) -> List[str]:
    paths = glob.glob("docs/*.md") + glob.glob("README.md")
    hits: List[str] = []
    for path in paths:
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as handle:
                text = handle.read()
        except OSError as exc:
            logger.debug("Skipping doc %s due to read error: %s", path, exc)
            continue
        lower = text.lower()
        if query_l in lower:
            idx = lower.find(query_l)
            start = max(0, idx - 120)
            end = min(len(text), idx + 120)
            snippet = text[start:end].replace("\n", " ")
            hits.append(f"[{os.path.basename(path)}] ... {snippet} ...")
    return hits


def _prune_cache(now: float, ttl: int, maxsize: int) -> None:
    if ttl <= 0:
        _CACHE.clear()
        return

    expired = [key for key, (ts, _) in _CACHE.items() if now - ts > ttl]
    for key in expired:
        _CACHE.pop(key, None)

    while len(_CACHE) > maxsize:
        _CACHE.popitem(last=False)


def _consume_quota(now: float, limit: int, period: int) -> bool:
    cutoff = now - period
    while _CALL_HISTORY and _CALL_HISTORY[0] < cutoff:
        _CALL_HISTORY.popleft()

    if len(_CALL_HISTORY) >= limit:
        return False

    _CALL_HISTORY.append(now)
    return True
