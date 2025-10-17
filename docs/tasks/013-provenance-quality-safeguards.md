# Task 013: Provenance-Rich Extraction & Quality Safeguards

**Status**: 🟡 Planned  
**Priority**: MEDIUM  
**Estimated Effort**: Medium (3-4 days)

## Goal
Upgrade extraction, reconciliation, and ranking pipelines to produce defensible knowledge graph deltas with strong provenance and drift guards.

## Motivation
- Current extraction relies on embeddings + light heuristics; provenance metadata is inconsistent.
- Duplicate/conflicting edges can slip through without staged review.
- Search prioritization lacks recency/quality weighting, contributing to noisy results.

## Scope
1. **Structured Extraction Schema**
   - Extend `extract_knowledge` outputs to require `source_url`, `snippet`, `line_span`, `confidence`.
   - Enforce via Pydantic models + validation (reject partial payloads).
2. **Reconciliation Enhancements**
   - Add alias normalization (case/diacritics), type-aware keys, n-gram/LSH fingerprints.
   - Produce `GraphDelta` that separates `new_entities`, `merged_entities`, `relationships`, with provenance attached.
   - Run duplicate/conflict pre-check before writing to KG; on conflict, keep in staged delta.
3. **Quality Scoring**
   - Introduce composite `source_quality` metric: domain whitelist/blacklist, recency, topical similarity.
   - Filter or downgrade edges from low-quality sources unless explicitly allowed.
4. **Drift & Novelty Guards**
   - Track rolling novelty score (novel facts vs. existing KG). If < threshold for 3 steps, signal planner (Task 012) to broaden search.
   - Abort extraction loop if repeated low-signal results occur; surface warning via event stream.
5. **Testing**
   - Unit tests for reconciliation fingerprints + conflict handling.
   - Golden fixture verifying provenance output structure.
   - Integration test ensuring low-quality sources are filtered and novelty guard triggers plan revision.

## Deliverables
- Updated extraction/reconciliation modules with provenance enforcement.
- Quality scoring utilities with configuration knobs in YAML (`search.min_source_quality`, etc.).
- Tests + fixtures covering provenance, dedup, and guardrail logic.
- Documentation updates describing provenance, staging behavior, and operator-facing warnings.

## Dependencies / Notes
- Relies on Task 012 for step taxonomy hooks (e.g., `extract`, `reconcile`).
- Coordinate with Task 011 to surface provenance + warnings in live UI.
- Ensure Neo4j + in-memory backends handle extended metadata.
