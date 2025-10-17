"""Web search agent for internet and offline document retrieval."""

import logging
import os
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from .base import Agent, AgentResult
from ..tools.web_search import offline_search_docs
from ..tools.internet_search import internet_search, get_search_provider
from ..tool_sandbox import get_sandbox, ToolBlockedError, ToolQuotaExceededError
from ..cache import get_url_cache

if TYPE_CHECKING:
    from ..memory import AgentMemory

logger = logging.getLogger(__name__)


class WebSearchAgent(Agent):
    """Agent for searching the internet and offline documents.

    Searches in priority order:
    1. Internet search (Tavily/Brave/DuckDuckGo) if API keys configured
    2. Offline documents (local markdown files) as fallback

    Integrates with the tool sandbox for quota enforcement.
    """

    def __init__(self, memory: Optional["AgentMemory"] = None):
        super().__init__(name="web_search", memory=memory)
        self.search_provider = get_search_provider()

    async def execute(
        self,
        session_id: str,
        messages: List[Dict[str, Any]],
        context: Optional[Dict[str, Any]] = None,
    ) -> AgentResult:
        """Search documents based on the last user message.

        Args:
            session_id: Session ID for sandbox quota tracking
            messages: Conversation history
            context: Optional context (can specify 'query' and 'k')

        Returns:
            AgentResult with chunks in data['chunks']
        """
        if not messages:
            return AgentResult(
                success=False,
                agent_name=self.name,
                error="No messages provided",
            )

        # Extract query from last user message or context
        query = None
        if context and "query" in context:
            query = context["query"]
        else:
            for msg in reversed(messages):
                if msg.get("role") == "user":
                    query = msg.get("content", "")
                    break

        if not query:
            return AgentResult(
                success=False,
                agent_name=self.name,
                error="No query found in messages or context",
            )

        k = context.get("k", 3) if context else 3

        # Get memory context for this task
        memory_context = self.get_memory_context(
            f"Search for documents matching query: '{query[:100]}...'"
        )
        if memory_context:
            logger.info(f"WebSearchAgent: using memory context ({len(memory_context)} chars)")

        try:
            chunks = []
            search_method = "none"
            cache = get_url_cache(session_id)
            cached_urls = []
            new_urls = []

            # Try internet search first if API keys are configured
            if self.search_provider != "offline":
                try:
                    logger.info(f"WebSearchAgent: trying internet search via {self.search_provider}")
                    results = await internet_search(query, max_results=k)

                    if results:
                        # Filter results against cache
                        for result in results:
                            if cache.is_cached(result.url):
                                cached_urls.append(result.url)
                                logger.debug(f"Cache hit: {result.url}")
                            else:
                                # New URL - add to cache and use it
                                cache.add_url(
                                    result.url,
                                    content=result.snippet,
                                    metadata={
                                        "provider": self.search_provider,
                                        "query": query,
                                        "title": result.title,
                                    }
                                )
                                chunks.append(result.format_for_context())
                                new_urls.append(result.url)

                        search_method = self.search_provider
                        logger.info(
                            f"WebSearchAgent: internet search ({self.search_provider}) "
                            f"returned {len(results)} results "
                            f"({len(new_urls)} new, {len(cached_urls)} cached)"
                        )
                except Exception as exc:
                    logger.warning(
                        f"Internet search failed ({self.search_provider}): {exc}, "
                        f"falling back to offline search"
                    )

            # Fall back to offline search if internet search failed or returned nothing
            if not chunks:
                logger.info("WebSearchAgent: using offline document search")
                sandbox = get_sandbox()
                chunks = sandbox.execute(
                    session_id=session_id,
                    tool_name="web_search",
                    func=offline_search_docs,
                    args=(query,),
                    kwargs={"k": k},
                )
                search_method = "offline"

            logger.info(
                f"WebSearchAgent: found {len(chunks)} chunks via {search_method} "
                f"for query='{query[:50]}...'"
            )

            # Get cache statistics
            cache_stats = cache.get_stats()

            return AgentResult(
                success=True,
                agent_name=self.name,
                data={
                    "chunks": chunks,
                    "query": query,
                    "count": len(chunks),
                    "cached_urls": cached_urls,
                    "new_urls": new_urls,
                },
                metadata={
                    "k": k,
                    "search_method": search_method,
                    "provider": self.search_provider,
                    "cache_stats": cache_stats,
                    "cache_hits": len(cached_urls),
                    "cache_misses": len(new_urls),
                },
            )

        except ToolBlockedError as exc:
            logger.warning(f"WebSearchAgent: tool blocked - {exc}")
            return AgentResult(
                success=False,
                agent_name=self.name,
                error=f"Tool blocked: {exc}",
                metadata={"blocked": True},
            )

        except ToolQuotaExceededError as exc:
            logger.warning(f"WebSearchAgent: quota exceeded - {exc}")
            return AgentResult(
                success=False,
                agent_name=self.name,
                error=f"Quota exceeded: {exc}",
                metadata={"quota_exceeded": True},
            )

        except Exception as exc:
            logger.error(f"WebSearchAgent: execution failed - {exc}", exc_info=True)
            return AgentResult(
                success=False,
                agent_name=self.name,
                error=str(exc),
            )
