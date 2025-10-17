"""Tests for URL cache system."""

import pytest
from pathlib import Path
import tempfile
import shutil
from concurrent.futures import ThreadPoolExecutor

from app.services.cache import URLCache, URLCacheEntry, get_url_cache


@pytest.fixture
def temp_cache_dir():
    """Create temporary cache directory for testing."""
    temp_dir = tempfile.mkdtemp()
    yield temp_dir
    shutil.rmtree(temp_dir)


@pytest.fixture
def cache(temp_cache_dir):
    """Create a URLCache instance for testing."""
    return URLCache("test-session", storage_path=temp_cache_dir)


def test_url_cache_entry_creation():
    """Test creating a URL cache entry."""
    entry = URLCacheEntry.from_url(
        "https://example.com/page",
        content="Test content",
        metadata={"source": "test"}
    )

    assert entry.url == "https://example.com/page"
    assert entry.domain == "example.com"
    assert entry.content_hash is not None
    assert entry.access_count == 1
    assert entry.metadata["source"] == "test"


def test_add_url(cache):
    """Test adding URLs to cache."""
    url = "https://example.com/page1"

    # Add URL first time
    entry = cache.add_url(url, content="Test content")
    assert entry.url == url
    assert entry.access_count == 1

    # Add same URL again - should increment count
    entry2 = cache.add_url(url)
    assert entry2.access_count == 2
    assert cache.is_cached(url)


def test_is_cached(cache):
    """Test checking if URL is cached."""
    url = "https://example.com/test"

    assert not cache.is_cached(url)

    cache.add_url(url)
    assert cache.is_cached(url)


def test_url_normalization(cache):
    """Test URL normalization removes fragments and trailing slashes."""
    urls = [
        "https://example.com/page",
        "https://example.com/page/",
        "https://example.com/page#section",
    ]

    # All should normalize to the same URL
    for url in urls:
        cache.add_url(url)

    # Should only have 1 unique entry
    assert len(cache.get_cached_urls()) == 1
    assert cache.get_stats()["total_urls"] == 1


def test_get_entry(cache):
    """Test retrieving cache entries."""
    url = "https://example.com/test"
    metadata = {"title": "Test Page"}

    cache.add_url(url, metadata=metadata)

    entry = cache.get_entry(url)
    assert entry is not None
    assert entry.url == url
    assert entry.metadata["title"] == "Test Page"

    # Non-existent URL
    assert cache.get_entry("https://notfound.com") is None


def test_get_stats(cache):
    """Test cache statistics."""
    # Empty cache
    stats = cache.get_stats()
    assert stats["total_urls"] == 0
    assert stats["cache_hit_rate"] == 0.0

    # Add some URLs
    cache.add_url("https://example.com/page1")
    cache.add_url("https://example.com/page2")
    cache.add_url("https://other.com/page1")

    # Access one URL again
    cache.add_url("https://example.com/page1")

    stats = cache.get_stats()
    assert stats["total_urls"] == 3
    assert stats["unique_domains"] == 2
    assert stats["total_accesses"] == 4  # 3 unique + 1 repeat
    assert stats["cache_hits"] == 1
    assert stats["cache_hit_rate"] == 0.25  # 1/4


def test_get_cached_urls(cache):
    """Test getting list of cached URLs."""
    urls = [
        "https://example.com/page1",
        "https://example.com/page2",
        "https://other.com/page1",
    ]

    for url in urls:
        cache.add_url(url)

    cached = cache.get_cached_urls()
    assert len(cached) == 3
    for url in urls:
        assert url in cached


def test_get_domains(cache):
    """Test getting domain counts."""
    cache.add_url("https://example.com/page1")
    cache.add_url("https://example.com/page2")
    cache.add_url("https://other.com/page1")
    cache.add_url("https://other.com/page2")

    domains = cache.get_domains()
    assert domains["example.com"] == 2
    assert domains["other.com"] == 2


def test_clear(cache):
    """Test clearing the cache."""
    cache.add_url("https://example.com/page1")
    cache.add_url("https://example.com/page2")

    assert len(cache.get_cached_urls()) == 2

    cache.clear()

    assert len(cache.get_cached_urls()) == 0
    assert cache.get_stats()["total_urls"] == 0


def test_persistence(temp_cache_dir):
    """Test that cache persists to disk and loads correctly."""
    session_id = "test-persist"

    # Create cache and add URLs
    cache1 = URLCache(session_id, storage_path=temp_cache_dir)
    cache1.add_url("https://example.com/page1", content="Test1")
    cache1.add_url("https://example.com/page2", content="Test2")

    # Create new cache instance for same session
    cache2 = URLCache(session_id, storage_path=temp_cache_dir)

    # Should load previous data
    assert cache2.is_cached("https://example.com/page1")
    assert cache2.is_cached("https://example.com/page2")
    assert cache2.get_stats()["total_urls"] == 2


def test_cache_file_creation(temp_cache_dir):
    """Test that cache file is created in correct location."""
    session_id = "test-file"
    cache = URLCache(session_id, storage_path=temp_cache_dir)

    cache.add_url("https://example.com/test")

    cache_file = Path(temp_cache_dir) / session_id / "urls.json"
    assert cache_file.exists()


def test_get_url_cache_singleton():
    """Test global cache registry."""
    # Should return same instance for same session
    cache1 = get_url_cache("session1")
    cache2 = get_url_cache("session1")
    assert cache1 is cache2

    # Different sessions should get different instances
    cache3 = get_url_cache("session2")
    assert cache1 is not cache3


def test_concurrent_add_url_persistence(temp_cache_dir):
    """Concurrent writes should not corrupt cache or lose updates."""

    session_id = "concurrent-session"
    cache = URLCache(session_id, storage_path=temp_cache_dir)

    base_urls = [f"https://example.com/page{i}" for i in range(10)]
    repeated_urls = base_urls * 5  # total of 50 writes

    def worker(u):
        cache.add_url(u)

    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(worker, repeated_urls))

    stats = cache.get_stats()
    assert stats["total_urls"] == len(base_urls)
    assert stats["total_accesses"] == len(repeated_urls)

    # Reload cache from disk to ensure persistence is intact
    cache_reloaded = URLCache(session_id, storage_path=temp_cache_dir)
    reloaded_stats = cache_reloaded.get_stats()
    assert reloaded_stats["total_urls"] == len(base_urls)
    assert reloaded_stats["total_accesses"] == len(repeated_urls)


def test_cache_with_search_results(cache):
    """Test caching search results with metadata."""
    # Simulate search results
    results = [
        {
            "url": "https://example.com/article1",
            "title": "Article 1",
            "snippet": "Content preview 1",
            "provider": "tavily",
        },
        {
            "url": "https://example.com/article2",
            "title": "Article 2",
            "snippet": "Content preview 2",
            "provider": "tavily",
        },
    ]

    # Cache first set
    for result in results:
        cache.add_url(
            result["url"],
            content=result["snippet"],
            metadata={
                "title": result["title"],
                "provider": result["provider"],
            }
        )

    # Check cache
    assert cache.is_cached(results[0]["url"])
    assert cache.is_cached(results[1]["url"])

    # Simulate second search with overlapping results
    new_results = [
        results[0],  # Duplicate
        {
            "url": "https://example.com/article3",
            "title": "Article 3",
            "snippet": "Content preview 3",
            "provider": "tavily",
        }
    ]

    cached_count = 0
    new_count = 0

    for result in new_results:
        if cache.is_cached(result["url"]):
            cached_count += 1
        else:
            cache.add_url(
                result["url"],
                content=result["snippet"],
                metadata={"title": result["title"]}
            )
            new_count += 1

    assert cached_count == 1  # First result was cached
    assert new_count == 1  # Only third result was new
    assert cache.get_stats()["total_urls"] == 3


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
