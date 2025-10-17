"""URL cache to prevent duplicate content fetching across sessions."""

import hashlib
import json
import logging
import os
from datetime import datetime
from pathlib import Path
from threading import RLock
from typing import Dict, List, Optional, Set
from urllib.parse import urlparse

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class URLCacheEntry(BaseModel):
    """A single URL cache entry."""

    url: str
    content_hash: Optional[str] = None
    domain: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    access_count: int = 1
    metadata: Dict = Field(default_factory=dict)

    @classmethod
    def from_url(cls, url: str, content: Optional[str] = None, metadata: Optional[Dict] = None):
        """Create cache entry from URL and optional content."""
        parsed = urlparse(url)
        domain = parsed.netloc or "unknown"

        content_hash = None
        if content:
            content_hash = hashlib.sha256(content.encode()).hexdigest()[:16]

        return cls(
            url=url,
            content_hash=content_hash,
            domain=domain,
            metadata=metadata or {},
        )


class URLCache:
    """Session-scoped cache to track ingested URLs and avoid duplicates.

    Features:
    - Tracks URLs processed in a session
    - Prevents duplicate fetches
    - Provides cache statistics
    - Persists to disk for session continuity
    """

    def __init__(self, session_id: str, storage_path: Optional[str] = None):
        self.session_id = session_id
        self.storage_path = Path(storage_path) if storage_path else Path(".data/cache")
        self.cache_file = self.storage_path / session_id / "urls.json"

        # In-memory cache for fast lookups
        self._cache: Dict[str, URLCacheEntry] = {}
        self._url_set: Set[str] = set()  # Fast URL existence check
        self._lock = RLock()

        # Load existing cache if available
        self._load()

    def add_url(
        self,
        url: str,
        content: Optional[str] = None,
        metadata: Optional[Dict] = None
    ) -> URLCacheEntry:
        """Add URL to cache or increment access count if exists.

        Args:
            url: The URL to cache
            content: Optional content for hash generation
            metadata: Optional metadata (search provider, timestamp, etc.)

        Returns:
            The cache entry
        """
        # Normalize URL (remove fragments, trailing slashes)
        normalized_url = self._normalize_url(url)

        with self._lock:
            if normalized_url in self._cache:
                # URL already exists, increment access count
                entry = self._cache[normalized_url]
                entry.access_count += 1
                logger.debug(f"URL cache hit: {normalized_url} (count: {entry.access_count})")
            else:
                # New URL, create entry
                entry = URLCacheEntry.from_url(normalized_url, content, metadata)
                self._cache[normalized_url] = entry
                self._url_set.add(normalized_url)
                logger.info(f"URL cached: {normalized_url} (domain: {entry.domain})")

            # Persist to disk
            self._save()
            return entry

    def is_cached(self, url: str) -> bool:
        """Check if URL has been cached.

        Args:
            url: The URL to check

        Returns:
            True if URL is in cache
        """
        normalized_url = self._normalize_url(url)
        with self._lock:
            return normalized_url in self._url_set

    def get_entry(self, url: str) -> Optional[URLCacheEntry]:
        """Get cache entry for a URL.

        Args:
            url: The URL to lookup

        Returns:
            Cache entry if found, None otherwise
        """
        normalized_url = self._normalize_url(url)
        with self._lock:
            return self._cache.get(normalized_url)

    def get_stats(self) -> Dict:
        """Get cache statistics.

        Returns:
            Dictionary with cache stats
        """
        with self._lock:
            if not self._cache:
                return {
                    "total_urls": 0,
                    "unique_domains": 0,
                    "total_accesses": 0,
                    "cache_hit_rate": 0.0,
                    "oldest_entry": None,
                    "newest_entry": None,
                }

            total_accesses = sum(entry.access_count for entry in self._cache.values())
            cache_hits = total_accesses - len(self._cache)  # Total - unique = hits
            cache_hit_rate = cache_hits / total_accesses if total_accesses > 0 else 0.0

            timestamps = [entry.timestamp for entry in self._cache.values()]

            return {
                "total_urls": len(self._cache),
                "unique_domains": len(set(entry.domain for entry in self._cache.values())),
                "total_accesses": total_accesses,
                "cache_hits": cache_hits,
                "cache_hit_rate": round(cache_hit_rate, 3),
                "oldest_entry": min(timestamps).isoformat() if timestamps else None,
                "newest_entry": max(timestamps).isoformat() if timestamps else None,
            }

    def get_cached_urls(self) -> List[str]:
        """Get list of all cached URLs.

        Returns:
            List of URLs
        """
        with self._lock:
            return list(self._cache.keys())

    def get_domains(self) -> Dict[str, int]:
        """Get count of URLs per domain.

        Returns:
            Dictionary mapping domain to URL count
        """
        with self._lock:
            domain_counts: Dict[str, int] = {}
            for entry in self._cache.values():
                domain_counts[entry.domain] = domain_counts.get(entry.domain, 0) + 1
            return domain_counts

    def clear(self):
        """Clear the cache (useful for testing)."""
        with self._lock:
            self._cache.clear()
            self._url_set.clear()
            if self.cache_file.exists():
                self.cache_file.unlink()
            logger.info(f"Cache cleared for session {self.session_id}")

    def _normalize_url(self, url: str) -> str:
        """Normalize URL for consistent caching.

        Removes:
        - URL fragments (#section)
        - Trailing slashes
        - Query parameters that don't affect content (utm_*, fbclid, etc.)

        Args:
            url: Raw URL

        Returns:
            Normalized URL
        """
        parsed = urlparse(url)

        # Remove fragment
        normalized = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"

        # Remove trailing slash (except for root)
        if normalized.endswith("/") and len(parsed.path) > 1:
            normalized = normalized[:-1]

        # TODO: Optionally filter tracking query params
        # For now, we keep all query params as they might affect content

        return normalized

    def _save(self):
        """Persist cache to disk."""
        with self._lock:
            try:
                self.cache_file.parent.mkdir(parents=True, exist_ok=True)

                cache_data = {
                    "session_id": self.session_id,
                    "entries": [entry.model_dump() for entry in self._cache.values()],
                }

                tmp_path = self.cache_file.with_suffix(".tmp")
                tmp_path.write_text(
                    json.dumps(cache_data, indent=2, default=str),
                    encoding="utf-8",
                )
                os.replace(tmp_path, self.cache_file)

            except Exception as e:
                logger.error(f"Failed to save URL cache: {e}")

    def _load(self):
        """Load cache from disk if it exists."""
        if not self.cache_file.exists():
            logger.debug(f"No existing cache for session {self.session_id}")
            return

        try:
            with open(self.cache_file, "r") as f:
                cache_data = json.load(f)

            with self._lock:
                for entry_dict in cache_data.get("entries", []):
                    # Convert timestamp string back to datetime
                    if isinstance(entry_dict.get("timestamp"), str):
                        entry_dict["timestamp"] = datetime.fromisoformat(
                            entry_dict["timestamp"].replace("Z", "+00:00")
                        )

                    entry = URLCacheEntry(**entry_dict)
                    self._cache[entry.url] = entry
                    self._url_set.add(entry.url)

                logger.info(
                    f"Loaded URL cache for session {self.session_id}: "
                    f"{len(self._cache)} URLs"
                )

        except Exception as e:
            logger.error(f"Failed to load URL cache: {e}")
            # Continue with empty cache


# Global cache registry (session_id -> URLCache)
_cache_registry: Dict[str, URLCache] = {}


def get_url_cache(session_id: str) -> URLCache:
    """Get or create URL cache for a session.

    Args:
        session_id: Session identifier

    Returns:
        URLCache instance for the session
    """
    if session_id not in _cache_registry:
        _cache_registry[session_id] = URLCache(session_id)

    return _cache_registry[session_id]
