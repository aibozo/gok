"""Embedding utilities with optional OpenAI support.

The module defaults to deterministic hash-based embeddings so tests/dev are
fully offline. When `EMBEDDINGS_PROVIDER=openai` (or `auto` with
`OPENAI_API_KEY` present), it calls the OpenAI embeddings API and falls back to
the stub on failure.
"""

from __future__ import annotations

import hashlib
import logging
from typing import Optional

import httpx
import numpy as np

from ..config_loader import CONFIG


logger = logging.getLogger(__name__)


def embed_text(text: str) -> np.ndarray:
    """Return a float32 embedding for *text*.

    The function inspects environment toggles at call time so tests can switch
    providers via monkeypatching.
    """

    provider = (CONFIG.embeddings.provider or "auto").strip().lower()
    api_key = CONFIG.llm.openai_api_key

    should_try_openai = False
    should_try_google = False
    if provider == "openai":
        should_try_openai = True
    elif provider == "auto" and api_key:
        should_try_openai = True
    elif provider == "google":
        should_try_google = True
    elif provider == "auto" and CONFIG.llm.gemini_api_key:
        should_try_google = True
    elif provider not in {"auto", "stub", "openai"}:
        logger.warning("Unknown EMBEDDINGS_PROVIDER '%s'; using stub", provider)

    if should_try_openai:
        embedding = _openai_embed(text, api_key=api_key)
        if embedding is not None:
            return embedding

    if should_try_google:
        embedding = _google_embed(text)
        if embedding is not None:
            return embedding

    return _deterministic_embed(text)


def _openai_embed(text: str, api_key: Optional[str]) -> Optional[np.ndarray]:
    if not api_key:
        return None

    model = CONFIG.embeddings.openai_embedding_model or "text-embedding-3-small"
    base = (CONFIG.llm.openai_base_url or "https://api.openai.com/v1").rstrip("/")
    headers = {"Authorization": f"Bearer {api_key}"}
    payload = {
        "model": model,
        "input": text,
        "encoding_format": "float",
    }

    try:
        with httpx.Client(timeout=60) as client:
            response = client.post(f"{base}/embeddings", json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()
            vector = data["data"][0]["embedding"]
    except Exception as exc:  # pragma: no cover - exercised via tests with monkeypatch
        logger.warning("OpenAI embeddings failed (%s); falling back to stub", exc)
        return None

    return np.asarray(vector, dtype=np.float32)


def _google_embed(text: str) -> Optional[np.ndarray]:
    api_key = CONFIG.llm.gemini_api_key
    if not api_key:
        return None

    model = CONFIG.embeddings.google_embed_model or "text-embedding-005"
    try:
        from .llm import _gemini_client  # Lazy import to avoid circular dependency

        client, _ = _gemini_client()
        response = client.models.embed_content(
            model=model,
            contents=[text],
        )
        vector: Optional[List[float]] = None

        # SDK compatibility: newer versions expose embeddings via response.embeddings[0].values,
        # older ones used response.embedding.values.
        if hasattr(response, "embeddings") and response.embeddings:
            first = response.embeddings[0]
            if hasattr(first, "values"):
                vector = list(first.values)
        if vector is None and hasattr(response, "embedding") and getattr(response.embedding, "values", None):
            vector = list(response.embedding.values)

        if not vector:
            raise ValueError("Gemini embed_content response missing embedding values")
    except Exception as exc:  # pragma: no cover - best effort
        logger.warning("Google embeddings failed (%s); falling back to stub", exc)
        return _deterministic_embed(text, dim=768)

    arr = np.asarray(vector, dtype=np.float32)
    norm = np.linalg.norm(arr)
    if norm:
        arr /= norm
    return arr


def _deterministic_embed(text: str, dim: int = 256) -> np.ndarray:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    repeat = (dim // len(digest)) + 1
    arr = np.frombuffer(digest * repeat, dtype=np.uint8, count=dim).astype(np.float32)
    norm = np.linalg.norm(arr)
    if norm:
        arr /= norm
    return arr
