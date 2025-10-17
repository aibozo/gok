"""Knowledge Graph Discussion Agent - discusses existing knowledge."""
import logging
from typing import Dict, Any, Optional, List

from .base import Agent, AgentResult
from ..tools.kg_query import query_knowledge_graph, get_entity_timeline

logger = logging.getLogger(__name__)


class KGDiscussionAgent(Agent):
    """Agent for discussing and querying existing knowledge graph.

    This agent focuses on:
    - Answering questions about what we already know
    - Querying the knowledge graph for entities and relationships
    - Explaining timelines and connections
    - Summarizing knowledge without doing new research

    It does NOT:
    - Search the internet
    - Extract new knowledge
    - Build the knowledge graph

    For research and building knowledge, use WebSearchResearchAgent instead.
    """

    agent_name = "kg_discussion"

    def __init__(self, enable_memory: bool = False):
        super().__init__(name=self.agent_name)

    async def execute(
        self,
        session_id: str,
        messages: List[Dict[str, str]],
        context: Optional[Dict[str, Any]] = None,
    ) -> AgentResult:
        """Execute KG discussion by querying graph and answering based on existing knowledge.

        Args:
            session_id: Session identifier (also identifies the KG to query)
            messages: Conversation messages
            context: Optional context (kg_stats, etc.)

        Returns:
            AgentResult with discussion/answer based on KG knowledge
        """
        context = context or {}
        graph_id = context.get("graph_id")

        # Get user's question
        user_message = next(
            (m["content"] for m in reversed(messages) if m.get("role") == "user"),
            ""
        )

        logger.info(f"KGDiscussionAgent: Discussing question: '{user_message[:100]}...'")

        if not graph_id:
            response = (
                "No knowledge graph is connected to this conversation yet. "
                "Attach or create a graph to discuss existing knowledge."
            )
            return AgentResult(
                agent_name=self.agent_name,
                success=True,
                data={
                    "answer": response,
                    "kg_context": [],
                    "entities_queried": [],
                },
                metadata={
                    "mode": "discuss",
                    "kg_queries": 0,
                    "session_id": session_id,
                    "graph_id": None,
                },
            )

        # Simple entity extraction (naive approach for now)
        # In a full implementation, this would use NER or the LLM to extract entities
        entities_mentioned = self._extract_mentioned_entities(user_message)

        # Query KG for mentioned entities
        kg_context = []
        for entity in entities_mentioned:
            query_result = query_knowledge_graph(
                entity=entity,
                max_hops=2,
                include_properties=True,
                graph_id=graph_id,
            )

            if query_result["status"] == "success":
                kg_context.append({
                    "entity": entity,
                    "summary": query_result["summary"],
                    "nodes": len(query_result["nodes"]),
                    "edges": len(query_result["edges"]),
                    "relationships": query_result.get("edges_by_type", {}),
                })

        # Build context for LLM (if we were using one for discussion)
        # For now, return structured summary
        if not kg_context:
            response = (
                "I don't have specific knowledge about the entities you mentioned in my knowledge graph. "
                "You might want to switch to research mode to learn more about this topic."
            )
        else:
            # Build response from KG data
            response_parts = ["Based on what I know from the knowledge graph:\n"]

            for ctx in kg_context:
                response_parts.append(f"\n**{ctx['entity']}:**")
                response_parts.append(f"- {ctx['summary']}")

                if ctx['relationships']:
                    response_parts.append(f"- Relationships: {', '.join(f'{k} ({v})' for k, v in ctx['relationships'].items())}")

            response = "\n".join(response_parts)

        return AgentResult(
            agent_name=self.agent_name,
            success=True,
            data={
                "answer": response,
                "kg_context": kg_context,
                "entities_queried": entities_mentioned,
            },
            metadata={
                "mode": "discuss",
                "kg_queries": len(kg_context),
                "session_id": session_id,
                "graph_id": graph_id,
            },
        )

    def _extract_mentioned_entities(self, text: str) -> List[str]:
        """Extract potential entity names from text (naive approach).

        In production, this should use:
        - NER (spaCy, transformers)
        - LLM entity extraction
        - Proper noun detection

        For now, just look for capitalized words and common entities.
        """
        import re

        # Common entities to look for (can be expanded)
        common_entities = {
            "microsoft", "openai", "google", "apple", "amazon",
            "tesla", "spacex", "meta", "facebook", "twitter",
        }

        # Find capitalized words (naive NER)
        capitalized = re.findall(r'\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*', text)

        # Also check for lowercase common entities
        text_lower = text.lower()
        found_entities = []

        for entity in common_entities:
            if entity in text_lower:
                found_entities.append(entity.title())

        # Add capitalized words
        found_entities.extend(capitalized)

        # Deduplicate
        return list(set(found_entities))[:5]  # Limit to 5 entities
