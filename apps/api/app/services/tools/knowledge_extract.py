"""Knowledge extraction tool for LLM function calling."""
import asyncio
import logging
from typing import Any, Dict, List
from datetime import datetime

from ..kg.schemas import KnowledgeExtraction, Artifact, Node, Edge
from .tool_context import get_current_session_id, get_current_graph_id
from ..agents.knowledge_agent import KnowledgeAgent

logger = logging.getLogger(__name__)

# Singleton knowledge agent for processing extractions
_knowledge_agent = None


def _get_knowledge_agent() -> KnowledgeAgent:
    """Get or create the shared knowledge agent instance."""
    global _knowledge_agent
    if _knowledge_agent is None:
        _knowledge_agent = KnowledgeAgent()
    return _knowledge_agent


def _process_extraction_sync(agent: KnowledgeAgent, extraction: Dict[str, Any]) -> Dict[str, List[Any]]:
    """Process extraction synchronously using agent's internal method.

    Handles both sync and async contexts by running async code in a new thread when needed.
    """
    import asyncio
    from concurrent.futures import ThreadPoolExecutor

    def run_async_in_thread(coro):
        """Run coroutine in a new thread with its own event loop."""
        def _run():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                return loop.run_until_complete(coro)
            finally:
                loop.close()

        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(_run)
            return future.result()

    try:
        # Check if we're in an async context
        loop = asyncio.get_running_loop()
        # We're in async context - run in thread to avoid nested loop
        coro = agent._process_extraction(extraction)
        return run_async_in_thread(coro)
    except RuntimeError:
        # No running loop - we can use asyncio.run directly
        return asyncio.run(agent._process_extraction(extraction))


def extract_knowledge(
    source_entity: str,
    target_entity: str,
    source_entity_type: str,
    target_entity_type: str,
    relationship: str,
    relationship_description: str,
    source_name: str,
    confidence: float,
    source_url: str = None,
    confidence_reasoning: str = None,
    context: str = None,
    timestamp: str = None,
    amount: str = None,
    round: str = None,
    event_type: str = None,
    artifacts: List[dict] = None,
) -> dict:
    """Extract and store a knowledge relationship via KnowledgeAgent.

    This function is called by Gemini's function calling mechanism.
    It delegates to KnowledgeAgent for deduplication and storage.

    Example:
        extract_knowledge(
            source_entity="Donald Trump",
            target_entity="Vladimir Putin",
            source_entity_type="Person",
            target_entity_type="Person",
            relationship="met_with",
            relationship_description="Trump met with Putin at Helsinki summit",
            source_name="CNN",
            source_url="https://cnn.com/article",
            confidence=1.0,
            confidence_reasoning="Primary source with video evidence"
        )

    Returns:
        dict: Summary of extracted knowledge with IDs
    """
    try:
        # Build extraction dict for KnowledgeAgent
        graph_id = get_current_graph_id()
        session_id = get_current_session_id()

        if graph_id is None:
            logger.warning("extract_knowledge invoked without an active graph context")
            return {
                "status": "error",
                "message": "No knowledge graph selected for this session. Attach a graph before extracting knowledge.",
            }

        extraction = {
            "source_entity": source_entity,
            "target_entity": target_entity,
            "source_entity_type": source_entity_type,
            "target_entity_type": target_entity_type,
            "relationship": relationship,
            "relationship_description": relationship_description,
            "source_name": source_name,
            "source_url": source_url,
            "confidence": confidence,
            "confidence_reasoning": confidence_reasoning,
            "context": context,
            "timestamp": timestamp,
            "amount": amount,
            "round": round,
            "event_type": event_type,
            "artifacts": artifacts,
            "graph_id": graph_id,
            "session_id": session_id,
        }

        # Process via KnowledgeAgent synchronously
        # Function calling from LLM happens in async context, so we can't use asyncio.run()
        # Instead, directly call the synchronous graph operations
        agent = _get_knowledge_agent()

        # Process extraction synchronously (KnowledgeAgent's _process_extraction is actually sync)
        from ..agents.knowledge_agent import KnowledgeAgent

        try:
            # Extract entities and relationships
            source_entity_clean = extraction.get("source_entity", "")
            target_entity_clean = extraction.get("target_entity", "")

            if not source_entity_clean or not target_entity_clean:
                logger.warning("Skipping extraction with missing entities")
                return {
                    "status": "error",
                    "message": "Missing source or target entity",
                }

            # Directly process extraction (bypass async)
            # This is safe because all graph store operations are synchronous
            result_data = _process_extraction_sync(agent, extraction)

            nodes_count = len(result_data.get("nodes", []))
            edges_count = len(result_data.get("edges", []))
            dedup_count = len(result_data.get("deduped", []))

            logger.info(
                f"Extracted knowledge: {source_entity_clean} --[{extraction.get('relationship')}]--> {target_entity_clean} "
                f"(confidence={confidence}, nodes={nodes_count}, edges={edges_count})"
            )

            return {
                "status": "success",
                "source_entity_id": agent._normalize_id(source_entity_clean),
                "target_entity_id": agent._normalize_id(target_entity_clean),
                "relationship": extraction.get("relationship"),
                "confidence": confidence,
                "message": f"Successfully extracted relationship: {source_entity_clean} --[{extraction.get('relationship')}]--> {target_entity_clean}",
                "nodes_upserted": nodes_count,
                "edges_upserted": edges_count,
                "deduplicated": dedup_count,
            }
        except Exception as process_exc:
            logger.error(f"Failed to process extraction: {process_exc}", exc_info=True)
            return {
                "status": "error",
                "message": f"Failed to process extraction: {str(process_exc)}",
            }

    except Exception as exc:
        logger.error(f"Knowledge extraction failed: {exc}", exc_info=True)
        return {
            "status": "error",
            "message": f"Failed to extract knowledge: {str(exc)}",
        }
