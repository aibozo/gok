# Enhanced Orchestration Architecture

## Overview

Multi-phase agentic system with URL deduplication, iterative refinement, and hierarchical planning using Gemini 2.5 Pro thinking mode.

## Architecture Layers

```
User Query
    ↓
┌─────────────────────────────────────────────┐
│ Gemini 2.5 Pro (Thinking Mode)             │
│ Master Orchestrator / Planner               │
│ - Decomposes complex queries                │
│ - Plans search strategy                     │
│ - Tracks session-wide URL cache            │
│ - Verifies KG comprehensiveness             │
└─────────────────────────────────────────────┘
    ↓
┌─────────────────────────────────────────────┐
│ Search Coordinator                          │
│ - Deduplicates queries                      │
│ - Checks URL cache before fetching         │
│ - Routes to WebSearchAgent                  │
└─────────────────────────────────────────────┘
    ↓
┌─────────────────────────────────────────────┐
│ WebSearchAgent (Tavily/Brave)              │
│ - Returns URLs with metadata                │
│ - Filters against cache                     │
└─────────────────────────────────────────────┘
    ↓
┌─────────────────────────────────────────────┐
│ Content Cache                               │
│ - Session-level URL tracking                │
│ - Stores: URL, content hash, timestamp     │
│ - Returns: "already_ingested" status       │
└─────────────────────────────────────────────┘
    ↓
┌─────────────────────────────────────────────┐
│ KnowledgeAgent                              │
│ - Extracts relationships                    │
│ - Updates knowledge graph                   │
│ - Reports extraction stats                  │
└─────────────────────────────────────────────┘
    ↓
┌─────────────────────────────────────────────┐
│ KG Verifier (Gemini 2.5 Pro)              │
│ - Assesses completeness (0.0-1.0)          │
│ - Identifies gaps                           │
│ - Suggests follow-up queries                │
│ - Decides: iterate or complete              │
└─────────────────────────────────────────────┘
    ↓
   Loop back to Orchestrator OR Respond to User
```

---

## Phase 1: URL Cache System

### Components

**1. URL Cache Store** (`apps/api/app/services/cache/url_cache.py`)
```python
class URLCache:
    """Session-scoped cache to track ingested URLs."""

    def __init__(self, session_id: str):
        self.session_id = session_id
        self.cache_path = Path(f".data/cache/{session_id}/urls.json")

    def add_url(self, url: str, content_hash: str, metadata: dict):
        """Mark URL as ingested."""
        pass

    def is_cached(self, url: str) -> bool:
        """Check if URL already processed."""
        pass

    def get_stats(self) -> dict:
        """Return cache statistics."""
        return {
            "total_urls": len(self.cache),
            "unique_domains": len(set(u.domain for u in self.cache)),
            "oldest_entry": min(u.timestamp for u in self.cache),
        }
```

**2. URL Deduplication in WebSearchAgent**
```python
async def execute(self, session_id: str, messages: List[dict], context: dict):
    # Get URLs from search
    results = await internet_search(query, max_results=k)

    # Filter against cache
    cache = get_url_cache(session_id)
    new_results = [r for r in results if not cache.is_cached(r.url)]
    cached_results = [r for r in results if cache.is_cached(r.url)]

    # Report to orchestrator
    return AgentResult(
        success=True,
        data={
            "new_chunks": [r.format_for_context() for r in new_results],
            "cached_urls": [r.url for r in cached_results],
            "cache_hit_rate": len(cached_results) / len(results)
        }
    )
```

---

## Phase 2: Gemini 2.5 Pro Thinking Mode

### Configuration

**Environment Variables:**
```bash
# In config/local.yaml
LLM_PROVIDER=gemini
GEMINI_API_KEY=your_key_here

# Orchestrator config
ORCHESTRATOR_MODEL=gemini-2.0-flash-thinking-exp  # Extended thinking
ORCHESTRATOR_MAX_ITERATIONS=3

# Worker agent config (faster model for subtasks)
AGENT_MODEL=gemini-2.0-flash-exp
```

### Two-Tier LLM Strategy

1. **Orchestrator/Planner**: Gemini 2.5 Pro Thinking
   - Complex reasoning
   - Multi-step planning
   - KG comprehensiveness assessment
   - Slower but more thorough

2. **Worker Agents**: Gemini Flash
   - Knowledge extraction
   - Quick summarization
   - Fast execution
   - Cost-effective for simple tasks

---

## Phase 3: Iterative Enhancement Loop

### Flow

```python
class IterativeOrchestrator:
    def __init__(self):
        self.planner_llm = get_llm_client("gemini-2.0-flash-thinking-exp")
        self.worker_llm = get_llm_client("gemini-2.0-flash-exp")
        self.max_iterations = 3

    async def handle(self, session_id: str, query: str):
        iteration = 0
        kg_complete = False

        while not kg_complete and iteration < self.max_iterations:
            # 1. Planning phase (Gemini 2.5 Pro Thinking)
            plan = await self._plan_search_strategy(
                query,
                iteration,
                previous_findings=self._get_kg_summary(session_id)
            )

            # 2. Execution phase (agents with Flash)
            search_results = await self._execute_searches(
                session_id,
                plan.search_queries
            )

            # 3. Knowledge extraction
            extracted_relationships = await self._extract_knowledge(
                session_id,
                search_results
            )

            # 4. Verification phase (Gemini 2.5 Pro)
            assessment = await self._assess_completeness(
                query,
                extracted_relationships,
                session_id
            )

            # 5. Decision: iterate or complete?
            kg_complete = (
                assessment.completeness_score > 0.85 or
                iteration >= self.max_iterations - 1
            )

            iteration += 1

        return self._generate_final_response(session_id, query)
```

### Planning Prompt (Gemini 2.5 Pro Thinking)

```python
PLANNING_PROMPT = """
You are a master research orchestrator planning a comprehensive knowledge graph construction.

**User Query:** {query}

**Current Iteration:** {iteration}/{max_iterations}

**Previously Ingested Sources:**
{cached_urls}

**Current Knowledge Graph Summary:**
- Entities: {entity_count}
- Relationships: {relationship_count}
- Coverage areas: {topics}

**Your Task:**
1. Analyze what information is still missing
2. Identify knowledge gaps
3. Plan 3-5 search queries that will fill gaps WITHOUT duplicating existing sources
4. Prioritize queries by expected information gain

**Output Format:**
{
  "analysis": "What we know and what's missing",
  "gaps": ["gap1", "gap2"],
  "search_queries": [
    {"query": "...", "rationale": "...", "expected_value": 0.0-1.0}
  ],
  "termination_recommendation": true/false
}

Think step by step about the most efficient search strategy.
"""
```

### Verification Prompt (Gemini 2.5 Pro)

```python
VERIFICATION_PROMPT = """
Assess the comprehensiveness of the knowledge graph for answering the user's query.

**User Query:** {query}

**Knowledge Graph Summary:**
- Total entities: {entity_count}
- Total relationships: {relationship_count}
- Key entities: {top_entities}
- Relationship types: {relationship_types}

**Sources Consulted:** {source_count} unique URLs

**Your Task:**
Rate the completeness on a scale of 0.0 (no information) to 1.0 (comprehensive).

**Criteria:**
- 1.0: All aspects of query fully answered with multiple authoritative sources
- 0.8: Main aspects covered, minor gaps remain
- 0.6: Core information present, significant gaps
- 0.4: Partial information, many gaps
- 0.2: Minimal information

**Output Format:**
{
  "completeness_score": 0.0-1.0,
  "covered_aspects": ["aspect1", "aspect2"],
  "missing_aspects": ["aspect3", "aspect4"],
  "recommendation": "continue" | "sufficient",
  "reasoning": "Detailed explanation"
}
"""
```

---

## Phase 4: Search Coordination Layer

### Intelligent Query Deduplication

```python
class SearchCoordinator:
    """Coordinates search queries to avoid redundancy."""

    def __init__(self, session_id: str):
        self.session_id = session_id
        self.query_history = []
        self.url_cache = get_url_cache(session_id)

    async def plan_searches(
        self,
        queries: List[str],
        semantic_threshold: float = 0.85
    ) -> List[str]:
        """
        Deduplicate and prioritize search queries.

        - Remove semantically similar to previous queries
        - Prioritize by expected information gain
        - Check query history to avoid repeats
        """
        # Semantic deduplication using embeddings
        unique_queries = self._deduplicate_semantically(
            queries,
            self.query_history,
            threshold=semantic_threshold
        )

        # Filter queries that are likely to return cached URLs
        promising_queries = self._filter_low_value_queries(unique_queries)

        return promising_queries

    def _deduplicate_semantically(self, new_queries, history, threshold):
        """Use embeddings to detect similar queries."""
        # Compare embeddings, filter if similarity > threshold
        pass
```

---

## Implementation Phases

### Phase 1: URL Caching (Week 1)
- [ ] Implement URLCache class
- [ ] Add cache checking to WebSearchAgent
- [ ] Add cache stats to telemetry
- [ ] Test cache hit rates

### Phase 2: Gemini 2.5 Pro Integration (Week 1)
- [ ] Add thinking mode LLM client
- [ ] Create two-tier LLM configuration
- [ ] Test planning prompts
- [ ] Benchmark thinking vs flash performance

### Phase 3: Iterative Loop (Week 2)
- [ ] Implement IterativeOrchestrator
- [ ] Add planning phase with thinking mode
- [ ] Add verification phase
- [ ] Add iteration limits and early termination
- [ ] Test multi-iteration scenarios

### Phase 4: Search Coordination (Week 2)
- [ ] Implement SearchCoordinator
- [ ] Add semantic query deduplication
- [ ] Add query-to-cache prediction
- [ ] Test search efficiency improvements

### Phase 5: KG Comprehensiveness Scoring (Week 3)
- [ ] Design scoring metrics
- [ ] Implement verifier prompts
- [ ] Add gap detection
- [ ] Test on diverse queries

---

## Expected Improvements

### Efficiency Gains
- **50-70% reduction** in duplicate URL fetches
- **30-40% fewer** search API calls
- **Better breadth** through gap-aware iteration

### Quality Improvements
- **Higher completeness** scores through verification
- **Deeper coverage** through iterative refinement
- **Smarter search** through planning

### Cost Optimization
- **Thinking mode** only for complex decisions (orchestrator)
- **Flash mode** for fast execution (agents)
- **Caching** reduces redundant API calls

---

## Monitoring & Metrics

### Cache Metrics
```python
{
  "session_id": "abc123",
  "cache_stats": {
    "total_urls": 45,
    "unique_domains": 12,
    "cache_hit_rate": 0.32,
    "avg_hits_per_url": 1.8
  }
}
```

### Iteration Metrics
```python
{
  "session_id": "abc123",
  "iterations": 2,
  "completeness_progression": [0.4, 0.7, 0.92],
  "search_queries_per_iteration": [5, 3, 2],
  "new_urls_per_iteration": [15, 8, 4]
}
```

### Planning Metrics
```python
{
  "session_id": "abc123",
  "planning_time_ms": 3200,
  "thinking_tokens": 1200,
  "queries_generated": 5,
  "queries_deduplicated": 2,
  "queries_executed": 3
}
```

---

## Next Steps

1. **Review this architecture** - Does this address your concerns?
2. **Prioritize phases** - Which should we implement first?
3. **Gemini API setup** - Add Gemini API key to `config/local.yaml`
4. **Start with Phase 1** - URL caching is foundational

Would you like me to start implementing Phase 1 (URL caching), or would you prefer to refine the architecture first?
