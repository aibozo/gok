"""Knowledge graph query tool for discussion mode."""
import logging
from typing import List, Dict, Any, Optional

from ..kg.graph_store import get_graph_store

logger = logging.getLogger(__name__)


def query_knowledge_graph(
    entity: str,
    relationship_types: Optional[List[str]] = None,
    max_hops: int = 2,
    include_properties: bool = True,
    graph_id: Optional[str] = None,
) -> dict:
    """Query the knowledge graph for entities and their relationships.

    Use this tool to retrieve what we already know from the knowledge graph.
    Perfect for answering questions about entities, relationships, and timelines.

    Args:
        entity: Entity to query (e.g., "Microsoft", "OpenAI", "Elon Musk")
        relationship_types: Optional filter for relationship types (e.g., ["INVESTED_IN", "PARTNERED_WITH"])
        max_hops: How many relationship hops to traverse (1-3, default 2)
        include_properties: Include edge properties like timestamps, amounts, confidence

    Returns:
        dict: Contains nodes, edges, and summary of what was found

    Example:
        query_knowledge_graph(
            entity="OpenAI",
            relationship_types=["RECEIVED_FUNDING_FROM"],
            max_hops=1,
            include_properties=True
        )
        # Returns all investors who funded OpenAI with amounts/dates
    """
    try:
        if graph_id is None:
            return {
                "status": "not_found",
                "message": "No knowledge graph connected to this session.",
                "nodes": [],
                "edges": [],
            }

        store = get_graph_store()

        # Normalize entity name
        entity_clean = entity.strip().lower()

        # Search for matching nodes
        similar_nodes = store.search_similar_nodes(query=entity, top_k=5, graph_id=graph_id)

        if not similar_nodes:
            return {
                "status": "not_found",
                "message": f"No entities found matching '{entity}' in the knowledge graph.",
                "nodes": [],
                "edges": [],
            }

        # Get full graph snapshot to find relationships
        snapshot = store.snapshot(limit_nodes=500, limit_edges=1000, graph_id=graph_id)
        all_nodes = snapshot.get("nodes", [])
        all_edges = snapshot.get("edges", [])

        # Find the best matching node
        target_node_id = similar_nodes[0]["id"]
        target_node = next((n for n in all_nodes if n["id"] == target_node_id), None)

        if not target_node:
            return {
                "status": "not_found",
                "message": f"Entity '{entity}' not found in knowledge graph.",
                "nodes": [],
                "edges": [],
            }

        # Find connected edges (1-hop and optionally 2-hop)
        connected_edges = []
        connected_node_ids = {target_node_id}

        # 1-hop: Direct connections
        for edge in all_edges:
            source_match = edge["source"] == target_node_id
            target_match = edge["target"] == target_node_id

            # Filter by relationship type if specified
            if relationship_types:
                if edge["type"] not in relationship_types:
                    continue

            if source_match or target_match:
                connected_edges.append(edge)
                # Track connected nodes
                if source_match:
                    connected_node_ids.add(edge["target"])
                if target_match:
                    connected_node_ids.add(edge["source"])

        # 2-hop (optional): Connections of connections
        if max_hops >= 2:
            first_hop_node_ids = connected_node_ids.copy()
            for edge in all_edges:
                if edge["source"] in first_hop_node_ids or edge["target"] in first_hop_node_ids:
                    if relationship_types and edge["type"] not in relationship_types:
                        continue
                    if edge not in connected_edges:
                        connected_edges.append(edge)
                        connected_node_ids.add(edge["source"])
                        connected_node_ids.add(edge["target"])

        # Get all connected nodes
        connected_nodes = [n for n in all_nodes if n["id"] in connected_node_ids]

        # Build summary
        summary_parts = [
            f"Found entity: {target_node['id']} ({target_node.get('label', 'Unknown')})",
            f"Connected nodes: {len(connected_nodes) - 1}",  # -1 to exclude target itself
            f"Relationships: {len(connected_edges)}",
        ]

        # Group edges by type
        edges_by_type = {}
        for edge in connected_edges:
            edge_type = edge["type"]
            if edge_type not in edges_by_type:
                edges_by_type[edge_type] = []
            edges_by_type[edge_type].append(edge)

        summary_parts.append(f"Relationship types: {', '.join(edges_by_type.keys())}")

        # Format edges for readability
        formatted_edges = []
        for edge in connected_edges:
            edge_info = {
                "source": edge["source"],
                "target": edge["target"],
                "type": edge["type"],
            }

            if include_properties and edge.get("properties"):
                props = edge["properties"]
                # Include key properties
                if "timestamp" in props:
                    edge_info["timestamp"] = props["timestamp"]
                if "amount" in props:
                    edge_info["amount"] = props["amount"]
                if "round" in props:
                    edge_info["round"] = props["round"]
                if "confidence" in props:
                    edge_info["confidence"] = props["confidence"]
                if "source_name" in props:
                    edge_info["source"] = props["source_name"]

            formatted_edges.append(edge_info)

        # Sort temporal edges by timestamp
        formatted_edges.sort(
            key=lambda e: e.get("timestamp", "9999"),
            reverse=False
        )

        logger.info(
            f"KG Query: entity='{entity}' → found {len(connected_nodes)} nodes, "
            f"{len(connected_edges)} edges"
        )

        return {
            "status": "success",
            "entity": target_node["id"],
            "entity_label": target_node.get("label", "Unknown"),
            "summary": " | ".join(summary_parts),
            "nodes": connected_nodes,
            "edges": formatted_edges,
            "edges_by_type": {k: len(v) for k, v in edges_by_type.items()},
            "total_nodes": len(connected_nodes),
            "total_edges": len(connected_edges),
        }

    except Exception as e:
        logger.error(f"KG query failed: {e}", exc_info=True)
        return {
            "status": "error",
            "message": f"Knowledge graph query failed: {str(e)}",
            "nodes": [],
            "edges": [],
        }


def get_entity_timeline(
    entity: str,
    relationship_type: Optional[str] = None,
    graph_id: Optional[str] = None,
) -> dict:
    """Get temporal timeline for an entity's relationships.

    Retrieves all temporal edges (with timestamps) for an entity,
    sorted chronologically. Perfect for investment timelines, acquisition history, etc.

    Args:
        entity: Entity to query (e.g., "OpenAI", "Microsoft")
        relationship_type: Optional filter (e.g., "RECEIVED_FUNDING_FROM")

    Returns:
        dict: Timeline events sorted by date

    Example:
        get_entity_timeline(
            entity="OpenAI",
            relationship_type="RECEIVED_FUNDING_FROM"
        )
        # Returns: 2019-07: Microsoft invested $1B, 2023-01: Microsoft invested $10B, etc.
    """
    try:
        # Use the main query function
        result = query_knowledge_graph(
            entity=entity,
            relationship_types=[relationship_type] if relationship_type else None,
            max_hops=1,
            include_properties=True,
            graph_id=graph_id,
        )

        if result["status"] != "success":
            return result

        # Filter to only temporal edges
        temporal_edges = [
            e for e in result["edges"]
            if "timestamp" in e
        ]

        if not temporal_edges:
            return {
                "status": "success",
                "entity": result["entity"],
                "message": f"No temporal events found for {entity}",
                "timeline": [],
                "total_events": 0,
            }

        # Format timeline
        timeline = []
        for edge in temporal_edges:
            event = {
                "date": edge.get("timestamp"),
                "event": f"{edge['source']} → {edge['target']}",
                "relationship": edge["type"],
            }

            # Add details
            if "amount" in edge:
                event["amount"] = edge["amount"]
            if "round" in edge:
                event["round"] = edge["round"]
            if "confidence" in edge:
                event["confidence"] = edge["confidence"]

            timeline.append(event)

        return {
            "status": "success",
            "entity": result["entity"],
            "timeline": timeline,
            "total_events": len(timeline),
            "date_range": f"{timeline[0]['date']} to {timeline[-1]['date']}" if len(timeline) > 1 else timeline[0]['date'],
        }

    except Exception as e:
        logger.error(f"Timeline query failed: {e}", exc_info=True)
        return {
            "status": "error",
            "message": f"Timeline query failed: {str(e)}",
            "timeline": [],
        }
