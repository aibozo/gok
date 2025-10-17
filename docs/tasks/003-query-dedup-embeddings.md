# Task 003: Query Deduplication Embedding Quality

## Summary
- Improve semantic quality of query deduplication to avoid false positives from hash embeddings.

## Current State
- `SearchCoordinator` uses `embed_text()` which defaults to deterministic hash vectors.
- Without OpenAI embeddings, cosine similarity is effectively random.
- Dedup may skip unrelated queries or miss near-duplicates.

## Tasks
1. Introduce a lightweight local semantic model (e.g., MiniLM) or require OpenAI embeddings when dedup is enabled.
2. Add configurable fallback: if high-quality embeddings unavailable, disable dedup and emit warning telemetry.
3. Add tests verifying duplicates are detected with real embeddings and not skipped with poor vectors.
4. Document behavior in AGENTS.md and environment configuration.
