"""Memory schema templates for each agent type.

Based on Figure 2 from arXiv:2508.08997v1.
Each agent maintains role-specific structured memory.
"""

from typing import Any, Dict

# WebSearchAgent Memory Template
WEBSEARCH_AGENT_MEMORY: Dict[str, Any] = {
    "agent_role": "WebSearchAgent",
    "domain_expertise": "offline document retrieval and query optimization",
    "search_patterns": {
        "successful_queries": [],
        "failed_queries": [],
        "query_reformulations": {},
    },
    "document_signals": {
        "high_relevance_docs": [],
        "low_relevance_docs": [],
        "relevance_patterns": {},
    },
    "performance_history": {
        "average_chunks_returned": 0.0,
        "empty_result_count": 0,
        "quota_exceeded_count": 0,
    },
    "learned_strategies": [],
}

# KnowledgeAgent Memory Template
KNOWLEDGE_AGENT_MEMORY: Dict[str, Any] = {
    "agent_role": "KnowledgeAgent",
    "domain_expertise": "entity extraction, deduplication, and knowledge graph construction",
    "entity_disambiguation": {
        "known_aliases": {},  # e.g., {"Donald Trump": ["Trump", "DJT", "45th President"]}
        "disambiguation_rules": [],
        "common_mistakes": [],
    },
    "extraction_patterns": {
        "high_confidence_extractions": [],
        "low_confidence_extractions": [],
        "extraction_failures": [],
    },
    "deduplication_history": {
        "merged_entities": [],
        "similarity_threshold_adjustments": [],
        "false_positive_merges": [],
    },
    "graph_statistics": {
        "total_nodes": 0,
        "total_edges": 0,
        "average_node_degree": 0.0,
        "densely_connected_clusters": [],
    },
    "learned_strategies": [],
}

# Orchestrator Memory Template
ORCHESTRATOR_MEMORY: Dict[str, Any] = {
    "agent_role": "Orchestrator",
    "domain_expertise": "task routing, agent coordination, and context management",
    "routing_decisions": {
        "successful_routes": [],
        "failed_routes": [],
        "routing_patterns": {},
    },
    "agent_performance": {
        "web_search_stats": {
            "success_rate": 0.0,
            "average_latency_ms": 0,
            "quota_exhaustions": 0,
        },
        "knowledge_stats": {
            "success_rate": 0.0,
            "average_latency_ms": 0,
            "dedup_ratio": 0.0,
        },
    },
    "conversation_patterns": {
        "common_intents": [],
        "multi_turn_sequences": [],
        "user_preferences": {},
    },
    "policy_enforcement": {
        "blocked_patterns": [],
        "edge_cases": [],
    },
    "learned_strategies": [],
}

# WebSearchResearchAgent Memory Template (Autonomous with LLM)
WEBSEARCH_RESEARCH_AGENT_MEMORY: Dict[str, Any] = {
    "agent_role": "Web Search Research Agent",
    "domain_expertise": "Business intelligence, technology news, funding research, internet search",
    "successful_search_patterns": [
        # Example: {"query": "Tesla funding 2024", "results_quality": 0.9, "sources_found": 5}
    ],
    "reliable_sources": [
        # Example: {"domain": "techcrunch.com", "credibility": 0.9, "topics": ["funding", "startups"]}
    ],
    "extraction_quality": {
        "precision": 0.0,  # % of extractions that were accurate
        "recall": 0.0,  # % of relevant info that was extracted
        "duplicates_created": 0,  # Entities extracted that were duplicates
    },
    "learned_heuristics": [
        # Example: "Always check cache before searching to avoid duplicates"
        # Example: "Company funding rounds are usually in TechCrunch or Bloomberg"
    ],
    "cache_awareness": {
        "cache_hit_rate": 0.0,
        "duplicate_url_attempts": 0,
        "learned_cache_strategies": [],
    },
    "research_effectiveness": {
        "avg_entities_per_search": 0.0,
        "high_confidence_extractions": 0,
        "low_confidence_extractions": 0,
    },
}
