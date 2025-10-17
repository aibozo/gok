# E2E Iterative Research Test Flow

## Visual Flow Diagram

```
┌─────────────────────────────────────────────────────────────────────┐
│                         USER QUERY                                   │
│  "What are the major climate tech investments in 2024?"             │
└─────────────────────────────────────────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────────┐
│                   ITERATION 0 START                                  │
│  Event: { type: "iteration", status: "start", iteration: 0 }        │
└─────────────────────────────────────────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────────┐
│                    PLANNING PHASE                                    │
│  MockPlannerLLM.plan(iteration=0, kg_summary={}, cached_urls=[])   │
│                                                                       │
│  Returns:                                                            │
│  - analysis: "Need overview of climate tech funding landscape"      │
│  - gaps: ["companies", "investors", "amounts"]                      │
│  - queries: [                                                        │
│      "climate tech funding rounds 2024",                            │
│      "major climate tech investments 2024",                         │
│      "climate tech venture capital 2024"                            │
│    ]                                                                 │
│                                                                       │
│  Event: { type: "planning", iteration: 0, data: {...} }            │
└─────────────────────────────────────────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────────┐
│                    SEARCH EXECUTION                                  │
│  For each query in plan:                                             │
│    1. Check URL cache: is_cached(url)?                              │
│    2. If not cached: fetch from MockSearchProvider                  │
│    3. Add to cache: cache.add_url(url)                              │
│                                                                       │
│  Results:                                                            │
│  - Total URLs returned: 8                                            │
│  - New URLs: 8 (cached: 0)                                           │
│  - Cache hit rate: 0%                                                │
│                                                                       │
│  Event: { type: "cache", iteration: 0, data: {                      │
│    total_urls: 8, new_urls: 8, cache_hit_rate: 0.0                 │
│  }}                                                                  │
└─────────────────────────────────────────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────────┐
│                  KNOWLEDGE EXTRACTION                                │
│  WebSearchAgent returns chunks                                       │
│  LLM extracts relationships via function calling                     │
│  KnowledgeAgent:                                                     │
│    - Validates extractions                                           │
│    - Deduplicates entities                                           │
│    - Upserts to graph store                                          │
│                                                                       │
│  Results:                                                            │
│  - Nodes upserted: 12                                                │
│  - Edges upserted: 8                                                 │
│  - Entity types: [Company, Investor]                                 │
│  - Relationship types: [RECEIVED_FUNDING_FROM]                       │
└─────────────────────────────────────────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────────┐
│                   VERIFICATION PHASE                                 │
│  MockVerifierLLM.assess_completeness(                               │
│    query=user_query,                                                 │
│    kg_summary={nodes: 12, edges: 8, types: [...]},                  │
│    iteration=0                                                       │
│  )                                                                   │
│                                                                       │
│  Returns:                                                            │
│  - completeness_score: 0.4                                           │
│  - covered_aspects: ["overview", "some companies"]                  │
│  - missing_aspects: ["specific deals", "investors", "amounts"]      │
│  - recommendation: "continue"                                        │
│                                                                       │
│  Event: { type: "verification", iteration: 0, data: {...} }        │
│                                                                       │
│  Decision: 0.4 < 0.85 threshold → CONTINUE                          │
└─────────────────────────────────────────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────────┐
│                   ITERATION 1 START                                  │
│  Event: { type: "iteration", status: "start", iteration: 1 }        │
└─────────────────────────────────────────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────────┐
│                    PLANNING PHASE                                    │
│  MockPlannerLLM.plan(                                               │
│    iteration=1,                                                      │
│    kg_summary={nodes: 12, edges: 8},                                │
│    cached_urls=[8 URLs from iteration 0]                            │
│  )                                                                   │
│                                                                       │
│  Returns:                                                            │
│  - analysis: "Have overview, need specific details"                 │
│  - gaps: ["deal valuations", "founder info"]                        │
│  - queries: [                                                        │
│      "climate tech Series A funding 2024 amounts",                  │
│      "top climate tech founders 2024"                               │
│    ]                                                                 │
│                                                                       │
│  Event: { type: "planning", iteration: 1, data: {...} }            │
└─────────────────────────────────────────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────────┐
│                    SEARCH EXECUTION                                  │
│  Query 1: "climate tech Series A funding 2024 amounts"              │
│    - Returns: [crunchbase.com/2024-climate-deals*, pitchbook.com]  │
│    - *Already cached from iteration 0!                               │
│    - New: 1, Cached: 1                                               │
│                                                                       │
│  Query 2: "top climate tech founders 2024"                           │
│    - Returns: [forbes.com/founders, linkedin.com/profiles]          │
│    - New: 2, Cached: 0                                               │
│                                                                       │
│  Results:                                                            │
│  - Total URLs returned: 4                                            │
│  - New URLs: 3                                                       │
│  - Cached URLs: 1                                                    │
│  - Cache hit rate: 25%                                               │
│  - Cumulative unique URLs: 11 (8 + 3)                                │
│                                                                       │
│  Event: { type: "cache", iteration: 1, data: {                      │
│    total_urls: 11, new_urls: 3, cache_hit_rate: 0.25               │
│  }}                                                                  │
│                                                                       │
│  ✅ ASSERTION: cache_hit_rate improved (0% → 25%)                   │
└─────────────────────────────────────────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────────┐
│                  KNOWLEDGE EXTRACTION                                │
│  Process new chunks, extract more relationships                      │
│                                                                       │
│  Results:                                                            │
│  - Total nodes: 25 (+13 from iter 0)                                 │
│  - Total edges: 18 (+10 from iter 0)                                 │
│  - New entity types: [Person, FundingRound]                          │
│  - New relationship types: [FOUNDED_BY, LED_BY]                      │
└─────────────────────────────────────────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────────┐
│                   VERIFICATION PHASE                                 │
│  MockVerifierLLM.assess_completeness(                               │
│    kg_summary={nodes: 25, edges: 18},                               │
│    iteration=1                                                       │
│  )                                                                   │
│                                                                       │
│  Returns:                                                            │
│  - completeness_score: 0.75                                          │
│  - covered_aspects: ["companies", "investors", "deals", "amounts"]  │
│  - missing_aspects: ["founder details", "exits", "trends"]          │
│  - recommendation: "continue"                                        │
│                                                                       │
│  Event: { type: "verification", iteration: 1, data: {...} }        │
│                                                                       │
│  ✅ ASSERTION: score improved (0.4 → 0.75)                          │
│  Decision: 0.75 < 0.85 threshold → CONTINUE                          │
└─────────────────────────────────────────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────────┐
│                   ITERATION 2 START                                  │
│  Event: { type: "iteration", status: "start", iteration: 2 }        │
└─────────────────────────────────────────────────────────────────────┘
                                ↓
                              [...]
                                ↓
┌─────────────────────────────────────────────────────────────────────┐
│                   VERIFICATION PHASE                                 │
│  MockVerifierLLM.assess_completeness(                               │
│    kg_summary={nodes: 32, edges: 26},                               │
│    iteration=2                                                       │
│  )                                                                   │
│                                                                       │
│  Returns:                                                            │
│  - completeness_score: 0.92                                          │
│  - covered_aspects: [all major aspects]                             │
│  - missing_aspects: ["minor details"]                               │
│  - recommendation: "sufficient"                                      │
│                                                                       │
│  Event: { type: "verification", iteration: 2, data: {...} }        │
│                                                                       │
│  ✅ ASSERTION: score improved (0.75 → 0.92)                         │
│  Decision: 0.92 >= 0.85 threshold → TERMINATE                        │
└─────────────────────────────────────────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────────┐
│                    FINAL RESPONSE                                    │
│  Synthesize answer based on accumulated knowledge                    │
│                                                                       │
│  Response: "In 2024, major climate tech investments included..."     │
│                                                                       │
│  Event: { type: "message.complete", data: {                         │
│    content: "...",                                                   │
│    session_id: "...",                                                │
│    metadata: {                                                       │
│      total_iterations: 3,                                            │
│      completeness_progression: [0.4, 0.75, 0.92],                   │
│      url_cache_stats: {                                              │
│        total_urls: 14,                                               │
│        cache_hits: 5,                                                │
│        cache_hit_rate: 0.36                                          │
│      },                                                              │
│      kg_stats: {                                                     │
│        total_nodes: 32,                                              │
│        total_edges: 26                                               │
│      }                                                                │
│    }                                                                 │
│  }}                                                                  │
└─────────────────────────────────────────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────────┐
│                        TEST ASSERTIONS                               │
│                                                                       │
│  ✅ 1. total_iterations in [2, 3]                                   │
│  ✅ 2. cache_hit_rate > 0.2                                          │
│  ✅ 3. cache_hits >= 2                                               │
│  ✅ 4. cache hit rate improved across iterations                     │
│  ✅ 5. completeness scores monotonically increasing                  │
│  ✅ 6. final completeness >= 0.85                                    │
│  ✅ 7. total_nodes >= 20                                             │
│  ✅ 8. total_edges >= 15                                             │
│  ✅ 9. expected entity types present                                 │
│  ✅ 10. planning events = iteration count                            │
│  ✅ 11. verification events = iteration count                        │
│  ✅ 12. no duplicate queries across iterations                       │
│                                                                       │
│                      ALL ASSERTIONS PASS ✅                          │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Key Metrics Progression

```
Iteration  │ Completeness │ Cache Hit │ New URLs │ Total URLs │ Nodes │ Edges
───────────┼──────────────┼───────────┼──────────┼────────────┼───────┼──────
    0      │     0.40     │    0%     │    8     │     8      │  12   │   8
    1      │     0.75     │   25%     │    3     │    11      │  25   │  18
    2      │     0.92     │   40%     │    3     │    14      │  32   │  26
───────────┴──────────────┴───────────┴──────────┴────────────┴───────┴──────

Trend:     ↗ Increasing    ↗ Improving  ↘ Fewer   ↗ Growing   ↗ Growing
```

---

## Event Timeline

```
Time    Event Type          Data Summary
───────────────────────────────────────────────────────────────────────
0ms     iteration.start     iteration: 0, max: 3
50ms    planning            3 queries planned, gaps identified
100ms   agent.web_search    query 1: 3 results fetched
150ms   agent.web_search    query 2: 3 results fetched (1 duplicate!)
200ms   agent.web_search    query 3: 2 results fetched (1 duplicate!)
250ms   cache               8 total URLs, 0% hit rate
300ms   agent.knowledge     12 nodes, 8 edges upserted
350ms   verification        score: 0.4, continue
400ms   iteration.complete  iteration 0 done

450ms   iteration.start     iteration: 1, max: 3
500ms   planning            2 queries planned based on gaps
550ms   agent.web_search    query 1: 2 results (1 cached!)
600ms   agent.web_search    query 2: 2 results
650ms   cache               11 total URLs, 25% hit rate
700ms   agent.knowledge     25 nodes, 18 edges total
750ms   verification        score: 0.75, continue
800ms   iteration.complete  iteration 1 done

850ms   iteration.start     iteration: 2, max: 3
900ms   planning            1 query planned (refinement)
950ms   agent.web_search    query 1: 3 results (1 cached!)
1000ms  cache               14 total URLs, 36% hit rate
1050ms  agent.knowledge     32 nodes, 26 edges total
1100ms  verification        score: 0.92, sufficient → TERMINATE
1150ms  iteration.complete  iteration 2 done

1200ms  message.synthesis   generating final response
1250ms  message.delta       streaming response chunks...
1300ms  message.complete    done

Total Duration: 1.3 seconds (with mocks)
```

---

## Mock Data Example

### MockPlannerLLM Response (Iteration 0)
```json
{
  "analysis": "User wants comprehensive climate tech funding info for 2024. Starting with broad queries to establish baseline knowledge.",
  "gaps": [
    "specific company names",
    "investor identities",
    "deal amounts and valuations",
    "founder backgrounds",
    "sector trends"
  ],
  "search_queries": [
    {
      "query": "climate tech funding rounds 2024",
      "rationale": "Establish broad landscape of funding activity",
      "expected_value": 0.9
    },
    {
      "query": "major climate tech investments 2024",
      "rationale": "Identify key deals and prominent companies",
      "expected_value": 0.85
    },
    {
      "query": "climate tech venture capital 2024",
      "rationale": "Discover investor information and VC activity",
      "expected_value": 0.8
    }
  ],
  "termination_recommendation": false
}
```

### MockSearchProvider Response
```python
{
  "query": "climate tech funding rounds 2024",
  "results": [
    {
      "url": "https://techcrunch.com/2024/climate-funding",
      "title": "Climate Tech Funding Reaches Record $50B in 2024",
      "snippet": "Climate technology companies raised a record $50 billion...",
      "domain": "techcrunch.com",
      "provider": "mock"
    },
    {
      "url": "https://crunchbase.com/2024-climate-deals",
      "title": "2024 Climate Tech Deal Database",
      "snippet": "Comprehensive database of all climate tech funding rounds...",
      "domain": "crunchbase.com",
      "provider": "mock"
    },
    # ... more results
  ]
}
```

### URL Cache State (After Iteration 1)
```json
{
  "session_id": "e2e-test",
  "urls": {
    "https://techcrunch.com/2024/climate-funding": {
      "access_count": 2,
      "first_seen": "2024-01-15T10:00:00Z",
      "last_accessed": "2024-01-15T10:05:00Z",
      "domain": "techcrunch.com",
      "content_hash": "abc123..."
    },
    "https://crunchbase.com/2024-climate-deals": {
      "access_count": 2,
      "first_seen": "2024-01-15T10:00:00Z",
      "last_accessed": "2024-01-15T10:06:00Z",
      "domain": "crunchbase.com",
      "content_hash": "def456..."
    },
    # ... 9 more URLs with access_count: 1
  },
  "stats": {
    "total_urls": 11,
    "unique_domains": 7,
    "total_accesses": 13,
    "cache_hits": 2,
    "cache_hit_rate": 0.154
  }
}
```

---

## Test Execution Example

```bash
$ pytest apps/api/tests/test_iterative_research_e2e.py -v

test_iterative_research_e2e.py::test_iterative_research_e2e
  Setup: initializing mocks...
  Iteration 0: planning → search (3 queries) → extract (12 nodes) → verify (0.40)
  Iteration 1: planning → search (2 queries, 1 cache hit) → extract (25 nodes) → verify (0.75)
  Iteration 2: planning → search (1 query, 1 cache hit) → extract (32 nodes) → verify (0.92)
  Terminating: completeness threshold met (0.92 >= 0.85)

  ✅ Assertion 1: total_iterations = 3 (expected 2-3)
  ✅ Assertion 2: cache_hit_rate = 0.36 (expected >0.2)
  ✅ Assertion 3: cache_hits = 5 (expected >=2)
  ✅ Assertion 4: cache hit rate improved (0% → 25% → 40%)
  ✅ Assertion 5: completeness monotonic ([0.4, 0.75, 0.92])
  ✅ Assertion 6: final completeness = 0.92 (expected >=0.85)
  ✅ Assertion 7: total_nodes = 32 (expected >=20)
  ✅ Assertion 8: total_edges = 26 (expected >=15)
  ✅ Assertion 9: entity types include [Company, Investor, Person]
  ✅ Assertion 10: planning events = 3 (matches iterations)
  ✅ Assertion 11: verification events = 3 (matches iterations)
  ✅ Assertion 12: no duplicate queries

PASSED [100%] (1.23s)

1 passed in 1.23s
```

---

## Quick Reference: Files to Create

1. **Test Implementation**
   - `apps/api/tests/test_iterative_research_e2e.py`

2. **Mock Components**
   - `apps/api/tests/mocks/planner.py` (MockPlannerLLM)
   - `apps/api/tests/mocks/verifier.py` (MockVerifierLLM)
   - `apps/api/tests/mocks/search_provider.py` (MockSearchProvider)

3. **Fixtures**
   - `apps/api/tests/fixtures/climate_tech_funding.py`

4. **Orchestrator**
   - `apps/api/app/services/iterative_orchestrator.py`

5. **Eval Integration**
   - Update `apps/api/app/evals/run.py` (add scenario)

6. **Documentation**
   - ✅ `docs/tests/e2e-iterative-research-test-plan.md`
   - ✅ `docs/tests/TESTING_ROADMAP.md`
   - ✅ `docs/tests/TEST_FLOW_DIAGRAM.md`
