#!/usr/bin/env python3
"""Test Brave search integration with Brave as the configured provider."""

import asyncio
import os
import sys

import pytest

pytestmark = pytest.mark.skip(reason="Manual integration script for Brave search")

# Add apps/api to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "apps", "api"))

from config import CONFIG
from app.services.tools.internet_search import internet_search, get_search_provider


async def test_brave_search():
    """Test Brave search."""
    provider = get_search_provider()
    print(f"🔍 Current search provider: {provider}")
    print()

    # Check API keys
    tavily_key = CONFIG.search.tavily_api_key
    brave_key = CONFIG.search.brave_api_key

    print("API Key Status:")
    print(f"  TAVILY_API_KEY: {'✅ Set' if tavily_key else '❌ Not set (disabled for test)'}")
    print(f"  BRAVE_API_KEY:  {'✅ Set' if brave_key else '❌ Not set'}")
    print()

    preferred = (CONFIG.search.internet_provider or "").strip().lower()
    if provider != "brave":
        print(f"⚠️  Expected 'brave' but got '{provider}' (configured provider: '{preferred}')")
        print("Update config/search settings to prefer Brave or remove Tavily API key.")
        return

    # Test search
    query = "Anthropic Claude AI models"
    print(f"Testing search: '{query}'")
    print()

    try:
        results = await internet_search(query, max_results=3)

        if not results:
            print("❌ No results returned")
            return

        print(f"✅ Found {len(results)} results from Brave:\n")

        for i, result in enumerate(results, 1):
            print(f"{i}. {result.title}")
            print(f"   URL: {result.url}")
            if result.source:
                print(f"   Source: {result.source}")
            if result.published_date:
                print(f"   Date: {result.published_date}")
            print(f"   Snippet: {result.snippet[:150]}...")
            print()

        # Show formatted context
        print("=" * 80)
        print("FORMATTED FOR LLM CONTEXT:")
        print("=" * 80)
        print(results[0].format_for_context())

    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(test_brave_search())
