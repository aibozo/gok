"""Search coordination utilities for query deduplication."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import List, Sequence

import numpy as np

from .embeddings import embed_text

logger = logging.getLogger(__name__)


@dataclass
class TrackedQuery:
    text: str
    vector: np.ndarray = field(repr=False)


class SearchCoordinator:
    """Track search queries and provide semantic deduplication."""

    def __init__(self, threshold: float = 0.88):
        self.threshold = threshold
        self._history: List[TrackedQuery] = []

    @property
    def history(self) -> Sequence[TrackedQuery]:
        return tuple(self._history)

    def is_duplicate(self, query: str) -> bool:
        if not self._history:
            return False

        vector = embed_text(query)
        for item in self._history:
            score = float(np.dot(vector, item.vector))
            if score >= self.threshold:
                logger.info(
                    "SearchCoordinator: skipping duplicate query (score=%.3f): %s ~ %s",
                    score,
                    query,
                    item.text,
                )
                return True
        return False

    def register(self, query: str) -> None:
        vector = embed_text(query)
        self._history.append(TrackedQuery(text=query, vector=vector))

    def reset(self) -> None:
        self._history.clear()
