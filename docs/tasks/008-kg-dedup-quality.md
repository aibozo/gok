# Task 008: KG Deduplication Quality

## Summary
- Improve entity dedup accuracy when storing nodes/edges in the graph.

## Current State
- `KnowledgeAgent._process_extraction` uses `search_similar_nodes` with hash embeddings.
- High chance of both false positives (different entities merged) and misses (same entity duplicated).

## Tasks
1. Store canonical embeddings for nodes using higher quality embedding model.
2. Introduce configurable thresholds per entity type (organization/person events, etc.).
3. Add tests verifying duplicates merge correctly when names differ slightly.
4. Consider incremental merges when Neo4j backend is active (Cypher-based dedup).
