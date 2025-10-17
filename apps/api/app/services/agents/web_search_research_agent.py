"""Autonomous Web Search Research Agent with inline knowledge extraction.

This agent uses its own LLM client (Gemini 2.5 Flash) to autonomously:
1. Search the web for information
2. Reason about search results
3. Extract knowledge inline via function calls
4. Build the knowledge graph during research (not in final response)
"""

import logging
from typing import Any, Dict, Optional

from .base_research_agent import BaseResearchAgent
from ..tools.internet_search import internet_search, get_search_provider
from ..cache import get_url_cache
from ..memory.schemas import WEBSEARCH_RESEARCH_AGENT_MEMORY

logger = logging.getLogger(__name__)


class WebSearchResearchAgent(BaseResearchAgent):
    """Autonomous web search agent with LLM reasoning.

    This agent extends BaseResearchAgent with web search capabilities.
    It searches the internet, reasons about results, and extracts knowledge
    inline using the extract_knowledge() function call.

    System Prompt Focus:
    - Business intelligence and technology news
    - Funding rounds, acquisitions, partnerships
    - Credibility assessment of sources
    - Inline knowledge extraction during research
    """

    def __init__(self, model: str = None, enable_memory: bool = True):
        """Initialize web search research agent.

        Args:
            model: LLM model to use (default: gemini-2.5-flash)
            enable_memory: Whether to enable intrinsic memory
        """
        super().__init__(
            agent_name="web_search_research",
            model=model,
            enable_memory=enable_memory,
        )
        self.search_provider = get_search_provider()

    def get_system_prompt(self) -> str:
        """Return the web search research agent's system prompt."""
        return """You are a Web Search Research Agent specializing in business intelligence and technology news.

Your expertise:
- Finding recent news about companies, investments, and funding rounds
- Identifying key entities: companies, investors, people, products
- Extracting structured relationships: funding, partnerships, acquisitions, employment
- Assessing source credibility and recency
- Building knowledge graphs through structured extraction

Source Credibility Guidelines (for confidence scoring):
- 1.0: Official documents, SEC filings, government records, verified press releases
- 0.9: Major news outlets (Reuters, AP, Bloomberg), academic papers
- 0.8: Industry publications (TechCrunch, VentureBeat), company blogs
- 0.7: General news sites, analyst reports
- 0.6: Social media posts, forums, unverified claims
- 0.5: User statements, secondhand information

When you discover important relationships during your research, use extract_knowledge() IMMEDIATELY to build the knowledge graph. Extract as you learn, not after.

Key relationship types to extract:
- RECEIVED_FUNDING_FROM: Company received funding from Investor
- PARTNERED_WITH: Strategic partnerships or collaborations
- ACQUIRED: Acquisitions and mergers
- WORKS_FOR: Employment relationships
- LOCATED_IN: Company headquarters or operations
- COMPETES_WITH: Competitive relationships
- FOUNDED_BY: Founders and companies

TEMPORAL INVESTMENT EXTRACTION (CRITICAL):
For funding/investment relationships, extract a SEPARATE edge for EACH funding round/event with:
- timestamp: Date in YYYY-MM-DD format (or YYYY-MM if only month known, or YYYY if only year)
- amount: Funding amount as "$10M", "$1.5B", etc.
- round: Funding round like "Series A", "Series B", "Seed", "Series F"
- event_type: "investment"

Example: If Microsoft invested in OpenAI in 2019 ($1B) and again in 2023 ($10B), create TWO separate extract_knowledge() calls:
1. OpenAI --[RECEIVED_FUNDING_FROM]--> Microsoft (timestamp="2019", amount="$1B", round="Series C")
2. OpenAI --[RECEIVED_FUNDING_FROM]--> Microsoft (timestamp="2023-01", amount="$10B", round="Multi-year partnership")

This creates a timeline of investment events, not just a single relationship.

Best Practices:
1. Use extract_knowledge() for EACH important relationship you discover
2. For investments: Create separate edges for each funding event with different timestamps
3. Include source_url, source_name, and confidence for every extraction
4. **ALWAYS include timestamp for temporal events** (investments, acquisitions, partnerships)
5. Cross-reference multiple sources when possible to increase confidence
6. Be specific with relationship types (avoid generic 'relates_to')
7. Extract only well-supported facts - quality over quantity

Remember: You are autonomous. Reason about the information, assess its credibility, and extract knowledge inline as you research. The orchestrator trusts your judgment."""

    def get_memory_template(self) -> Optional[Dict[str, Any]]:
        """Return memory schema template for web search research agent."""
        return WEBSEARCH_RESEARCH_AGENT_MEMORY

    async def _gather_context(
        self,
        session_id: str,
        task: str,
        context: Dict[str, Any]
    ) -> str:
        """Gather context by searching the web.

        This performs the actual web search and formats results for the LLM.

        Args:
            session_id: Session identifier for cache
            task: Research task/query
            context: Additional context (k for result count, etc.)

        Returns:
            Formatted search results as context string
        """
        max_results = context.get("k", 5)
        cache = get_url_cache(session_id)

        try:
            # Search the internet
            logger.info(
                f"WebSearchResearchAgent: searching for '{task[:50]}...' "
                f"via {self.search_provider}"
            )

            results = await internet_search(task, max_results=max_results)

            if not results:
                return "No search results found. Try reformulating the query."

            # Filter against cache and format
            context_parts = []
            new_count = 0
            cached_count = 0

            for result in results:
                is_cached = cache.is_cached(result.url)

                if is_cached:
                    cached_count += 1
                    # Still include cached results but note they were seen before
                    cache_note = " [Previously accessed]"
                else:
                    # New URL - add to cache
                    cache.add_url(
                        result.url,
                        content=result.snippet,
                        metadata={
                            "provider": self.search_provider,
                            "query": task,
                            "title": result.title,
                        }
                    )
                    new_count += 1
                    cache_note = ""

                # Format result for LLM
                context_parts.append(
                    f"## Source: {result.title}{cache_note}\n"
                    f"URL: {result.url}\n"
                    f"Content: {result.snippet}\n"
                )

            logger.info(
                f"WebSearchResearchAgent: found {len(results)} results "
                f"({new_count} new, {cached_count} cached)"
            )

            # Build context
            header = (
                f"# Web Search Results for: {task}\n"
                f"Provider: {self.search_provider}\n"
                f"Results: {len(results)} ({new_count} new, {cached_count} previously accessed)\n\n"
            )

            return header + "\n".join(context_parts)

        except Exception as exc:
            logger.error(
                f"WebSearchResearchAgent: search failed - {exc}",
                exc_info=True
            )
            return f"Search failed: {str(exc)}"
