"""Real internet search using multiple provider options.

Supports:
- Tavily AI (recommended for AI agents): https://tavily.com
- Brave Search API: https://brave.com/search/api/
- DuckDuckGo (fallback, no API key needed)
"""

import asyncio
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx

from ...config_loader import CONFIG

logger = logging.getLogger(__name__)


class SearchResult:
    """Structured search result."""

    def __init__(
        self,
        title: str,
        url: str,
        snippet: str,
        source: Optional[str] = None,
        published_date: Optional[str] = None,
    ):
        self.title = title
        self.url = url
        self.snippet = snippet
        self.source = source
        self.published_date = published_date

    def to_dict(self) -> Dict[str, Any]:
        return {
            "title": self.title,
            "url": self.url,
            "snippet": self.snippet,
            "source": self.source,
            "published_date": self.published_date,
        }

    def format_for_context(self) -> str:
        """Format result for LLM context."""
        parts = [f"[{self.title}]"]
        if self.source:
            parts.append(f"Source: {self.source}")
        if self.published_date:
            parts.append(f"Date: {self.published_date}")
        parts.append(f"URL: {self.url}")
        parts.append(self.snippet)
        return "\n".join(parts)


def _provider_priority(primary: Optional[str]) -> List[str]:
    """Return providers ordered by priority, always including duckduckgo fallback."""

    order = ["tavily", "brave", "duckduckgo"]
    normalized = (primary or "").strip().lower()
    if normalized in order:
        order.remove(normalized)
        order.insert(0, normalized)
    return order


async def _search_with_providers(query: str, max_results: int) -> List[SearchResult]:
    """Search the internet using available providers.

    Provider order is determined by configuration with automatic fallbacks when
    API keys are missing or a provider fails.
    """

    provider_order = _provider_priority(CONFIG.search.internet_provider)

    for provider_name in provider_order:
        try:
            if provider_name == "tavily":
                api_key = (CONFIG.search.tavily_api_key or "").strip()
                if not api_key:
                    continue
                return await _search_tavily(query, max_results, api_key)
            if provider_name == "brave":
                api_key = (CONFIG.search.brave_api_key or "").strip()
                if not api_key:
                    continue
                return await _search_brave(query, max_results, api_key)
            if provider_name == "duckduckgo":
                return await _search_duckduckgo(query, max_results)
        except Exception as exc:
            logger.warning("%s search failed: %s", provider_name.title(), exc)

    logger.debug("All providers exhausted for query '%s'", query)
    return []


async def internet_search(query: str, max_results: int = 5, max_attempts: int = 3) -> List[SearchResult]:
    """Search the internet with lightweight retry + query adjustment heuristics."""

    if max_attempts <= 0:
        max_attempts = 1

    candidate_queries = [query]
    if query.strip():
        candidate_queries.append(f"{query} latest")
        candidate_queries.append(f"{query} news")

    seen_queries: set[str] = set()
    last_error: Optional[str] = None

    for attempt in range(max_attempts):
        candidate = candidate_queries[attempt] if attempt < len(candidate_queries) else query
        candidate = candidate.strip()
        if not candidate:
            candidate = query

        if candidate in seen_queries:
            continue
        seen_queries.add(candidate)

        results = await _search_with_providers(candidate, max_results)
        if results:
            if candidate != query:
                logger.info("Search succeeded with adjusted query '%s' (original '%s')", candidate, query)
            return results

        last_error = f"No results for attempt {attempt + 1} (query='{candidate}')"
        await asyncio.sleep(0.3 * (attempt + 1))

    if last_error:
        logger.warning("internet_search exhausted retries: %s", last_error)
    return []


async def _search_tavily(query: str, max_results: int, api_key: str) -> List[SearchResult]:
    """Search using Tavily AI.

    Tavily is specifically designed for AI agents and provides:
    - High-quality, relevant results
    - Automatic content extraction
    - Source citations
    """
    if not api_key:
        raise ValueError("Tavily API key not provided")

    url = "https://api.tavily.com/search"
    payload = {
        "api_key": api_key,
        "query": query,
        "max_results": max_results,
        "search_depth": "basic",  # or "advanced" for deeper search
        "include_answer": False,  # We just want search results
        "include_raw_content": False,
    }

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(url, json=payload)
        response.raise_for_status()
        data = response.json()

    results = []
    for item in data.get("results", []):
        results.append(
            SearchResult(
                title=item.get("title", ""),
                url=item.get("url", ""),
                snippet=item.get("content", ""),
                source=item.get("source", ""),
                published_date=item.get("published_date"),
            )
        )

    logger.info("Tavily search returned %s results for: %s", len(results), query[:50])
    return results


async def _search_brave(query: str, max_results: int, api_key: str) -> List[SearchResult]:
    """Search using Brave Search API.

    Brave provides privacy-focused search with a generous free tier.
    """
    if not api_key:
        raise ValueError("Brave API key not provided")

    url = "https://api.search.brave.com/res/v1/web/search"
    headers = {
        "Accept": "application/json",
        "X-Subscription-Token": api_key,
    }
    params = {
        "q": query,
        "count": max_results,
        "text_decorations": False,
    }

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(url, headers=headers, params=params)
        response.raise_for_status()
        data = response.json()

    results = []
    for item in data.get("web", {}).get("results", []):
        results.append(
            SearchResult(
                title=item.get("title", ""),
                url=item.get("url", ""),
                snippet=item.get("description", ""),
                source=item.get("meta_url", {}).get("hostname"),
                published_date=item.get("age"),
            )
        )

    logger.info("Brave search returned %s results for: %s", len(results), query[:50])
    return results


async def _search_duckduckgo(query: str, max_results: int) -> List[SearchResult]:
    """Search using DuckDuckGo's HTML API.

    Note: This is a simple fallback. DuckDuckGo's API is rate-limited
    and may not be as reliable as paid services.
    """
    url = "https://html.duckduckgo.com/html/"
    params = {"q": query}
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(url, data=params, headers=headers)
        response.raise_for_status()
        html = response.text

    # Parse HTML results (simple extraction)
    results = _parse_ddg_html(html, max_results)

    logger.info(f"DuckDuckGo search returned {len(results)} results for: {query[:50]}")
    return results


def _parse_ddg_html(html: str, max_results: int) -> List[SearchResult]:
    """Parse DuckDuckGo HTML results.

    This is a simple parser. For production, consider using BeautifulSoup.
    """
    results = []

    # Simple regex-based extraction (good enough for fallback)
    import re

    # Find result blocks
    result_pattern = r'<a rel="nofollow" class="result__a" href="([^"]+)">([^<]+)</a>'
    snippet_pattern = r'<a class="result__snippet"[^>]*>([^<]+)</a>'

    urls_titles = re.findall(result_pattern, html)
    snippets = re.findall(snippet_pattern, html)

    for i, ((url, title), snippet) in enumerate(zip(urls_titles, snippets)):
        if i >= max_results:
            break

        # Clean up URL (DuckDuckGo uses redirect URLs)
        if url.startswith("//duckduckgo.com/l/?"):
            # Extract actual URL from redirect
            match = re.search(r"uddg=([^&]+)", url)
            if match:
                from urllib.parse import unquote
                url = unquote(match.group(1))

        results.append(
            SearchResult(
                title=title.strip(),
                url=url,
                snippet=snippet.strip(),
                source=None,
                published_date=None,
            )
        )

    return results


def _has_key(value: Optional[str]) -> bool:
    return bool(value and value.strip())


def get_search_provider() -> str:
    """Get the current search provider based on configuration and available API keys."""

    preferred = (CONFIG.search.internet_provider or "").strip().lower()
    tavily_available = _has_key(CONFIG.search.tavily_api_key)
    brave_available = _has_key(CONFIG.search.brave_api_key)

    if preferred == "tavily" and tavily_available:
        return "tavily"
    if preferred == "brave" and brave_available:
        return "brave"
    if preferred == "duckduckgo":
        return "duckduckgo"

    if tavily_available:
        return "tavily"
    if brave_available:
        return "brave"
    return "duckduckgo"
