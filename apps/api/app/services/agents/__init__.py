"""Agent abstraction for subagent pattern."""

from .base import Agent, AgentResult
from .web_search_agent import WebSearchAgent
from .knowledge_agent import KnowledgeAgent
from .base_research_agent import BaseResearchAgent
from .web_search_research_agent import WebSearchResearchAgent
from .kg_discussion_agent import KGDiscussionAgent

__all__ = [
    "Agent",
    "AgentResult",
    "WebSearchAgent",
    "KnowledgeAgent",
    "BaseResearchAgent",
    "WebSearchResearchAgent",
    "KGDiscussionAgent",
]
