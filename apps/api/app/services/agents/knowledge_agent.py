"""Knowledge agent for extraction, deduplication, and storage."""

import logging
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from .base import Agent, AgentResult
from ..kg.graph_store import get_graph_store
from ..kg.schemas import Node, Edge

if TYPE_CHECKING:
    from ..memory import AgentMemory

logger = logging.getLogger(__name__)


class KnowledgeAgent(Agent):
    """Agent for knowledge graph operations.

    Responsibilities:
    - Validate knowledge extractions from LLM function calls
    - Deduplicate entities against existing graph
    - Upsert nodes and edges to graph store
    - Track provenance and confidence
    """

    def __init__(self, memory: Optional["AgentMemory"] = None):
        super().__init__(name="knowledge", memory=memory)
        self.store = get_graph_store()

    async def execute(
        self,
        session_id: str,
        messages: List[Dict[str, Any]],
        context: Optional[Dict[str, Any]] = None,
    ) -> AgentResult:
        """Process knowledge extractions.

        Args:
            session_id: Session ID
            messages: Conversation history (not used directly)
            context: Must contain 'extractions' list from function calls

        Returns:
            AgentResult with upserted nodes/edges and dedup info
        """
        if not context or "extractions" not in context:
            return AgentResult(
                success=False,
                agent_name=self.name,
                error="No extractions provided in context",
            )

        extractions = context["extractions"]
        if not extractions:
            return AgentResult(
                success=True,
                agent_name=self.name,
                data={"nodes": [], "edges": [], "deduplicated": []},
                metadata={"extraction_count": 0},
            )

        upserted_nodes = []
        upserted_edges = []
        deduplicated = []

        for extraction in extractions:
            try:
                result = await self._process_extraction(extraction)
                if result["deduped"]:
                    deduplicated.extend(result["deduped"])
                if result["nodes"]:
                    upserted_nodes.extend(result["nodes"])
                if result["edges"]:
                    upserted_edges.extend(result["edges"])
            except Exception as exc:
                logger.error(
                    f"KnowledgeAgent: failed to process extraction - {exc}",
                    exc_info=True,
                )
                # Continue processing other extractions

        logger.info(
            f"KnowledgeAgent: upserted {len(upserted_nodes)} nodes, "
            f"{len(upserted_edges)} edges, deduplicated {len(deduplicated)}"
        )

        return AgentResult(
            success=True,
            agent_name=self.name,
            data={
                "nodes": upserted_nodes,
                "edges": upserted_edges,
                "deduplicated": deduplicated,
            },
            metadata={
                "extraction_count": len(extractions),
                "node_count": len(upserted_nodes),
                "edge_count": len(upserted_edges),
                "dedup_count": len(deduplicated),
            },
        )

    async def _process_extraction(
        self, extraction: Dict[str, Any]
    ) -> Dict[str, List[Any]]:
        """Process a single knowledge extraction.

        Returns dict with keys: nodes, edges, deduped
        """
        result: Dict[str, List[Any]] = {"nodes": [], "edges": [], "deduped": []}

        # Extract required fields
        source_entity = extraction.get("source_entity")
        target_entity = extraction.get("target_entity")
        source_type = extraction.get("source_entity_type", "Concept")
        target_type = extraction.get("target_entity_type", "Concept")
        relationship = extraction.get("relationship", "RELATES_TO")
        graph_id = extraction.get("graph_id")

        if not source_entity or not target_entity:
            logger.warning("KnowledgeAgent: skipping extraction with missing entities")
            return result

        # Normalize entity IDs
        source_id = self._normalize_id(source_entity)
        target_id = self._normalize_id(target_entity)

        # Create source node
        source_node = Node(
            id=source_id,
            label=source_type,
            properties={
                "name": source_entity,
                "type": source_type,
            },
            graph_id=graph_id,
        )

        # Check for duplicates before upserting
        similar_sources = self.store.search_similar_nodes(
            source_entity, top_k=1, threshold=0.93, graph_id=graph_id
        )
        if similar_sources and similar_sources[0].get("score", 0) > 0.93:
            result["deduped"].append(
                {
                    "dropped": source_node.model_dump(),
                    "kept": similar_sources[0],
                    "reason": "similar_entity",
                }
            )
            # Use existing node ID
            source_id = similar_sources[0]["id"]
        else:
            self.store.upsert_node(source_node)
            result["nodes"].append(source_node.model_dump())

        # Create target node
        target_node = Node(
            id=target_id,
            label=target_type,
            properties={
                "name": target_entity,
                "type": target_type,
            },
            graph_id=graph_id,
        )

        similar_targets = self.store.search_similar_nodes(
            target_entity, top_k=1, threshold=0.93, graph_id=graph_id
        )
        if similar_targets and similar_targets[0].get("score", 0) > 0.93:
            result["deduped"].append(
                {
                    "dropped": target_node.model_dump(),
                    "kept": similar_targets[0],
                    "reason": "similar_entity",
                }
            )
            target_id = similar_targets[0]["id"]
        else:
            self.store.upsert_node(target_node)
            result["nodes"].append(target_node.model_dump())

        # Create edge with full metadata
        edge = Edge(
            source=source_id,
            target=target_id,
            type=relationship.upper(),
            properties={
                "description": extraction.get("relationship_description", ""),
                "source_name": extraction.get("source_name", "unknown"),
                "source_url": extraction.get("source_url"),
                "confidence": extraction.get("confidence", 0.5),
                "confidence_reasoning": extraction.get("confidence_reasoning"),
                "context": extraction.get("context"),
                "timestamp": extraction.get("timestamp"),
            },
            graph_id=graph_id,
        )

        self.store.upsert_edge(edge)
        result["edges"].append(edge.model_dump())

        return result

    @staticmethod
    def _normalize_id(entity_name: str) -> str:
        """Normalize entity name to consistent ID."""
        return entity_name.lower().replace(" ", "_").replace("'", "")
