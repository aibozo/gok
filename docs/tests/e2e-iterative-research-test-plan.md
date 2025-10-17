# E2E Iterative Research Test Plan

## Overview

Comprehensive end-to-end test for the enhanced orchestration architecture with:
- Multi-iteration research loops
- URL deduplication across iterations
- KG completeness assessment
- Thinking mode planning (Gemini 2.5 Pro)
- Iterative refinement with gap detection

## Test Scenario: "Climate Tech Funding 2024"

**Why this scenario?**
- Multi-faceted topic requiring multiple searches
- Rich knowledge graph potential (companies, investors, deals, amounts)
- Clear iteration progression (overview → specific deals → key players)
- Natural URL overlap (same sources appear in multiple searches)
- Measurable completeness criteria

### Research Query
```
"What are the major climate tech investments and funding rounds in 2024?
Include key companies, investors, deal sizes, and notable trends."
```

### Expected Knowledge Graph
After 2-3 iterations, the KG should contain:
- **Companies**: Climate tech startups (10-20 entities)
- **Investors**: VCs, corporate investors (8-15 entities)
- **Deals**: FUNDING_ROUND relationships (15-25 edges)
- **People**: Founders, executives (5-10 entities)
- **Trends**: Sector focus areas (3-5 entities)

---

## Test Architecture

### 1. Mock Components

#### MockPlannerLLM
```python
class MockPlannerLLM:
    """Simulates Gemini 2.5 Pro thinking mode for planning."""

    def __init__(self):
        self.iteration_plans = [
            # Iteration 0: Broad overview
            {
                "analysis": "Need overview of climate tech funding landscape 2024",
                "gaps": ["specific companies", "deal sizes", "investor names"],
                "search_queries": [
                    {
                        "query": "climate tech funding rounds 2024",
                        "rationale": "Get broad overview of funding landscape",
                        "expected_value": 0.9
                    },
                    {
                        "query": "major climate tech investments 2024",
                        "rationale": "Identify key deals and companies",
                        "expected_value": 0.85
                    },
                    {
                        "query": "climate tech venture capital 2024",
                        "rationale": "Find investor information",
                        "expected_value": 0.8
                    }
                ],
                "termination_recommendation": False
            },
            # Iteration 1: Fill gaps with specific queries
            {
                "analysis": "Have overview, need specific deal details and key players",
                "gaps": ["deal valuations", "founder backgrounds", "sector breakdown"],
                "search_queries": [
                    {
                        "query": "climate tech Series A funding 2024 amounts",
                        "rationale": "Get specific deal sizes",
                        "expected_value": 0.7
                    },
                    {
                        "query": "top climate tech founders 2024",
                        "rationale": "Identify key people",
                        "expected_value": 0.65
                    }
                ],
                "termination_recommendation": False
            },
            # Iteration 2: Refinement
            {
                "analysis": "Good coverage, final refinement for completeness",
                "gaps": ["regional distribution", "exit events"],
                "search_queries": [
                    {
                        "query": "climate tech IPOs acquisitions 2024",
                        "rationale": "Capture exit events",
                        "expected_value": 0.5
                    }
                ],
                "termination_recommendation": True
            }
        ]

    async def plan(self, iteration: int, kg_summary: dict, cached_urls: list) -> dict:
        """Return pre-scripted plan for this iteration."""
        return self.iteration_plans[min(iteration, len(self.iteration_plans) - 1)]
```

#### MockVerifierLLM
```python
class MockVerifierLLM:
    """Simulates completeness assessment."""

    async def assess_completeness(
        self,
        query: str,
        kg_summary: dict,
        iteration: int
    ) -> dict:
        """Return progressively higher completeness scores."""
        scores = {
            0: {
                "completeness_score": 0.4,
                "covered_aspects": ["funding landscape overview", "some companies"],
                "missing_aspects": ["specific deals", "investors", "amounts"],
                "recommendation": "continue",
                "reasoning": "Basic information gathered, many gaps remain"
            },
            1: {
                "completeness_score": 0.75,
                "covered_aspects": [
                    "major companies", "funding rounds", "some investors", "deal sizes"
                ],
                "missing_aspects": ["founder details", "exits", "trends"],
                "recommendation": "continue",
                "reasoning": "Good coverage of main aspects, some details missing"
            },
            2: {
                "completeness_score": 0.92,
                "covered_aspects": [
                    "companies", "investors", "deals", "amounts",
                    "key people", "exits", "trends"
                ],
                "missing_aspects": ["minor regional details"],
                "recommendation": "sufficient",
                "reasoning": "Comprehensive coverage achieved"
            }
        }
        return scores.get(iteration, scores[2])
```

#### MockSearchProvider
```python
class MockSearchProvider:
    """Simulates web search with controlled URL overlap."""

    def __init__(self):
        # Pre-define search results with overlapping URLs
        self.results_db = {
            "climate tech funding rounds 2024": [
                {"url": "https://techcrunch.com/2024/climate-funding", "title": "Climate Tech Funding Overview"},
                {"url": "https://crunchbase.com/2024-climate-deals", "title": "2024 Climate Deals Database"},
                {"url": "https://greentech.com/funding-report", "title": "Green Tech Funding Report"},
            ],
            "major climate tech investments 2024": [
                {"url": "https://techcrunch.com/2024/climate-funding", "title": "..."}, # Duplicate!
                {"url": "https://bloomberg.com/climate-investments", "title": "Major Climate Investments"},
                {"url": "https://forbes.com/climate-deals-2024", "title": "Forbes Climate Deals"},
            ],
            "climate tech venture capital 2024": [
                {"url": "https://crunchbase.com/2024-climate-deals", "title": "..."}, # Duplicate!
                {"url": "https://venturebeat.com/climate-vc", "title": "Climate VC Trends"},
            ],
            # Iteration 1 queries...
            "climate tech Series A funding 2024 amounts": [
                {"url": "https://crunchbase.com/2024-climate-deals", "title": "..."}, # Duplicate!
                {"url": "https://pitchbook.com/series-a-climate", "title": "Series A Climate Deals"},
            ],
            # etc...
        }

    async def search(self, query: str, max_results: int = 5) -> list:
        """Return mock results for query."""
        return self.results_db.get(query, [])[:max_results]
```

---

## 2. Test Implementation

### Test Structure

```python
@pytest.mark.asyncio
async def test_iterative_research_e2e(monkeypatch):
    """
    Comprehensive E2E test for iterative research with URL deduplication,
    planning, KG building, and completeness assessment.
    """

    # Setup
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("ORCHESTRATOR_MODEL", "mock-thinking")
    monkeypatch.setenv("ORCHESTRATOR_MAX_ITERATIONS", "3")

    session_id = "e2e-iterative-research"
    session_store.configure_for_tests(":memory:")

    # Initialize mocks
    planner = MockPlannerLLM()
    verifier = MockVerifierLLM()
    search_provider = MockSearchProvider()

    # Inject mocks (requires implementation of iterative orchestrator)
    # orchestrator = IterativeOrchestrator(
    #     planner_llm=planner,
    #     verifier_llm=verifier,
    #     search_provider=search_provider
    # )

    # Execute iterative research
    query = (
        "What are the major climate tech investments and funding rounds in 2024? "
        "Include key companies, investors, deal sizes, and notable trends."
    )

    results = await orchestrator.research(session_id, query)

    # ASSERTIONS

    # 1. Iteration Metrics
    assert results["total_iterations"] >= 2, "Should run at least 2 iterations"
    assert results["total_iterations"] <= 3, "Should terminate by iteration 3"

    # 2. URL Deduplication
    url_cache = get_url_cache(session_id)
    stats = url_cache.get_stats()

    assert stats["total_urls"] >= 8, "Should discover multiple unique URLs"
    assert stats["cache_hit_rate"] > 0.2, "Should have >20% cache hit rate"
    assert stats["cache_hits"] >= 2, "Should have at least 2 duplicate URL hits"

    # 3. Search Efficiency
    iteration_metrics = results["iteration_metrics"]

    # First iteration should fetch more URLs
    assert iteration_metrics[0]["new_urls"] >= 5

    # Later iterations should have higher cache hit rates
    if len(iteration_metrics) > 1:
        iter0_hit_rate = iteration_metrics[0].get("cache_hit_rate", 0)
        iter1_hit_rate = iteration_metrics[1].get("cache_hit_rate", 0)
        assert iter1_hit_rate >= iter0_hit_rate, "Cache hit rate should improve"

    # 4. KG Completeness Progression
    completeness_scores = results["completeness_progression"]

    assert len(completeness_scores) == results["total_iterations"]
    assert completeness_scores[0] < 0.6, "First iteration should be incomplete"
    assert completeness_scores[-1] >= 0.85, "Final score should meet threshold"

    # Scores should be monotonically increasing
    for i in range(len(completeness_scores) - 1):
        assert completeness_scores[i] <= completeness_scores[i + 1], \
            f"Completeness should increase: {completeness_scores}"

    # 5. Knowledge Graph Quality
    store = get_graph_store()
    snapshot = store.snapshot(limit_nodes=1000, limit_edges=1000)

    total_nodes = snapshot["counts"]["total_nodes"]
    total_edges = snapshot["counts"]["total_edges"]

    assert total_nodes >= 20, f"Should extract 20+ entities, got {total_nodes}"
    assert total_edges >= 15, f"Should extract 15+ relationships, got {total_edges}"

    # Check for expected entity types
    nodes = snapshot.get("nodes", [])
    entity_types = set(n.get("type") for n in nodes)

    assert "Company" in entity_types, "Should have Company entities"
    assert "Investor" in entity_types, "Should have Investor entities"

    # Check for funding relationships
    edges = snapshot.get("edges", [])
    relationship_types = set(e.get("type") for e in edges)

    assert any(
        "FUND" in rt.upper() for rt in relationship_types
    ), "Should have funding relationships"

    # 6. Planning Events
    planning_events = [
        e for e in results["events"]
        if e.get("type") == "planning"
    ]

    assert len(planning_events) == results["total_iterations"], \
        "Should have planning event per iteration"

    # First iteration should generate more queries
    first_plan = planning_events[0]["data"]
    assert len(first_plan["search_queries"]) >= 3, \
        "First iteration should plan 3+ searches"

    # 7. Verification Events
    verification_events = [
        e for e in results["events"]
        if e.get("type") == "verification"
    ]

    assert len(verification_events) == results["total_iterations"], \
        "Should have verification event per iteration"

    # 8. Early Termination
    final_verification = verification_events[-1]["data"]
    assert final_verification["recommendation"] in ["sufficient", "terminate"], \
        "Should recommend termination on final iteration"

    # 9. Search Query Deduplication
    all_queries = []
    for plan_event in planning_events:
        queries = [q["query"] for q in plan_event["data"]["search_queries"]]
        all_queries.extend(queries)

    # Should not execute identical queries
    assert len(all_queries) == len(set(all_queries)), \
        f"Should not have duplicate queries: {all_queries}"

    # 10. Timing Constraints
    total_duration_ms = results["total_duration_ms"]

    # With mocks, should be relatively fast
    assert total_duration_ms < 10000, \
        "E2E test with mocks should complete in <10s"

    # 11. Response Quality
    final_response = results["response"]

    assert len(final_response) > 200, "Should generate substantial response"
    assert "climate" in final_response.lower(), "Response should mention climate"
    assert "funding" in final_response.lower() or "investment" in final_response.lower()

    # 12. Session Persistence
    # Verify that URL cache and memories persist
    cache_reloaded = get_url_cache(session_id)
    assert cache_reloaded.get_stats()["total_urls"] == stats["total_urls"], \
        "URL cache should persist"
```

---

## 3. Test Assertions Summary

### Core Functionality
- ✅ Multi-iteration execution (2-3 iterations)
- ✅ URL deduplication (>20% cache hit rate)
- ✅ Search efficiency improves across iterations
- ✅ Completeness scores increase monotonically
- ✅ Reaches >85% completeness threshold

### Knowledge Graph Quality
- ✅ Extracts 20+ entities, 15+ relationships
- ✅ Contains expected entity types (Company, Investor)
- ✅ Contains funding relationships
- ✅ Graph state persists in store

### Orchestration
- ✅ Planning event per iteration
- ✅ Verification event per iteration
- ✅ First iteration generates 3+ queries
- ✅ No duplicate queries across iterations
- ✅ Recommends termination when complete

### Performance
- ✅ Completes in reasonable time (<10s with mocks)
- ✅ Cache hit rate improves over iterations
- ✅ Later iterations fetch fewer new URLs

### Data Integrity
- ✅ URL cache persists across iterations
- ✅ Agent memories persist
- ✅ Session state maintains consistency

---

## 4. Integration with Existing Test Suite

### Add to `app/evals/run.py`

```python
async def scenario_iterative_research(
    client: httpx.AsyncClient
) -> Tuple[bool, str, Sequence[Event]]:
    """Test multi-iteration research with URL deduplication."""

    payload = {
        "session_id": "eval-iterative",
        "messages": [{
            "role": "user",
            "content": (
                "What are the major climate tech investments in 2024? "
                "Include companies, investors, and deal sizes."
            )
        }],
        "tools": ["web_search"],
        "mode": "iterative_research",  # New mode flag
    }

    events = await collect_sse(client, payload)

    # Check for iteration events
    iteration_events = [
        data for name, data in events
        if name == "orchestrator.event" and data.get("type") == "iteration"
    ]

    if not iteration_events:
        return False, "No iteration events found", events

    if len(iteration_events) < 2:
        return False, f"Only {len(iteration_events)} iterations", events

    # Check for URL cache events
    cache_events = [
        data for name, data in events
        if name == "orchestrator.event"
        and data.get("type") == "cache"
        and "cache_hit_rate" in data.get("data", {})
    ]

    if not cache_events:
        return False, "No cache metrics found", events

    # Final cache hit rate should be >0
    final_cache = cache_events[-1]["data"]
    if final_cache.get("cache_hit_rate", 0) <= 0:
        return False, "No URL cache hits detected", events

    # Check completeness progression
    verification_events = [
        data for name, data in events
        if name == "orchestrator.event" and data.get("type") == "verification"
    ]

    if len(verification_events) != len(iteration_events):
        return False, "Missing verification events", events

    scores = [
        e["data"].get("completeness_score", 0)
        for e in verification_events
    ]

    if scores[-1] < 0.85:
        return False, f"Final completeness only {scores[-1]}", events

    return True, (
        f"{len(iteration_events)} iterations, "
        f"completeness {scores[0]:.2f}→{scores[-1]:.2f}, "
        f"cache hit rate {final_cache['cache_hit_rate']:.1%}"
    ), events

# Add to SCENARIOS tuple
SCENARIOS = (
    Scenario("basic_chat", "LLM stub responds to a simple prompt", scenario_basic_chat),
    Scenario("policy_block", "Policy blocks unsafe input", scenario_policy_block),
    Scenario("web_search", "Offline search tool augments responses", scenario_web_search),
    Scenario(
        "iterative_research",
        "Multi-iteration research with URL deduplication",
        scenario_iterative_research
    ),
)
```

---

## 5. Mock Data Fixtures

### Climate Tech Funding Sample Data

```python
# apps/api/tests/fixtures/climate_tech_funding.py

MOCK_KNOWLEDGE_EXTRACTIONS = [
    # Iteration 0 extractions
    {
        "source_entity": "Rivian",
        "target_entity": "Amazon",
        "source_entity_type": "Company",
        "target_entity_type": "Investor",
        "relationship": "RECEIVED_FUNDING_FROM",
        "relationship_description": "Amazon invested $1.3B in Rivian in 2024",
        "source_name": "TechCrunch Climate Funding Report",
        "confidence": 0.95,
        "properties": {
            "amount_usd": 1300000000,
            "round_type": "Series F",
            "date": "2024-03-15"
        }
    },
    {
        "source_entity": "Carbon Capture Inc",
        "target_entity": "Breakthrough Energy",
        "source_entity_type": "Company",
        "target_entity_type": "Investor",
        "relationship": "RECEIVED_FUNDING_FROM",
        "relationship_description": "Breakthrough Energy led $100M Series B",
        "source_name": "Crunchbase 2024 Climate Deals",
        "confidence": 0.92,
        "properties": {
            "amount_usd": 100000000,
            "round_type": "Series B",
            "date": "2024-05-20"
        }
    },
    # ... more extractions
]

MOCK_SEARCH_RESULTS = {
    "techcrunch.com/2024/climate-funding": """
    Climate tech funding reached record levels in 2024...
    Major deals include:
    - Rivian: $1.3B from Amazon
    - Sunrun: $500M Series E
    - Carbon Capture Inc: $100M from Breakthrough Energy
    Top investors: Amazon, Breakthrough Energy, Sequoia...
    """,

    "crunchbase.com/2024-climate-deals": """
    2024 Climate Tech Funding Database:
    Q1: 45 deals, $3.2B total
    Q2: 52 deals, $4.1B total
    Notable Series A rounds:
    - AeroFarms: $30M led by Kleiner Perkins
    - WattBridge: $25M led by Andreessen Horowitz
    ...
    """,
    # ... more content
}
```

---

## 6. Success Metrics

### Must Pass
- ✅ All 12 core assertions pass
- ✅ No exceptions or errors
- ✅ Completes in <10s (with mocks)

### Quality Metrics
- 🎯 Target: 2-3 iterations to reach 0.85+ completeness
- 🎯 Target: 30-40% cache hit rate by final iteration
- 🎯 Target: 20+ entities, 15+ relationships extracted
- 🎯 Target: 8+ unique URLs discovered

### Stretch Goals
- 🌟 Handle edge cases (no results, API failures)
- 🌟 Test with real Gemini API (integration test)
- 🌟 Validate provenance tracking (source URLs)
- 🌟 Test parallel search execution

---

## 7. Implementation Checklist

### Phase 1: Mock Infrastructure (Week 1)
- [ ] Implement MockPlannerLLM
- [ ] Implement MockVerifierLLM
- [ ] Implement MockSearchProvider
- [ ] Create climate tech fixture data
- [ ] Add mock injection points to orchestrator

### Phase 2: Test Implementation (Week 1)
- [ ] Write core test function
- [ ] Implement 12 core assertions
- [ ] Add test to pytest suite
- [ ] Verify test passes with mocks

### Phase 3: Eval Integration (Week 2)
- [ ] Add `scenario_iterative_research` to evals
- [ ] Add mode flag to chat endpoint
- [ ] Test with `make evals`
- [ ] Add to CI pipeline

### Phase 4: Real API Testing (Week 2)
- [ ] Create integration test variant with real Gemini
- [ ] Add to optional test suite (requires API key)
- [ ] Benchmark real vs mock performance
- [ ] Document API cost per test run

---

## 8. Future Enhancements

### Test Variations
1. **Different Domains**: Test with finance, healthcare, tech queries
2. **Depth vs Breadth**: Test deep dive on single topic vs broad survey
3. **Adversarial**: Test with ambiguous or contradictory sources
4. **Scale**: Test with 100+ URLs, 500+ entities

### Additional Assertions
- Source diversity (multiple domains per topic)
- Temporal consistency (dates, timelines)
- Confidence calibration (high confidence = accurate)
- Relationship symmetry (bidirectional edges)

### Performance Testing
- Benchmark with real APIs
- Load test with concurrent sessions
- Memory profiling for large graphs
- Cache eviction strategies

---

## Appendix: Event Schema

### Iteration Event
```json
{
  "type": "iteration",
  "iteration": 0,
  "status": "start",
  "data": {
    "query": "original user query",
    "iteration_number": 0,
    "max_iterations": 3
  }
}
```

### Planning Event
```json
{
  "type": "planning",
  "iteration": 0,
  "data": {
    "analysis": "What we know and what's missing",
    "gaps": ["gap1", "gap2"],
    "search_queries": [
      {
        "query": "...",
        "rationale": "...",
        "expected_value": 0.85
      }
    ],
    "termination_recommendation": false
  }
}
```

### Verification Event
```json
{
  "type": "verification",
  "iteration": 0,
  "data": {
    "completeness_score": 0.75,
    "covered_aspects": ["aspect1", "aspect2"],
    "missing_aspects": ["aspect3"],
    "recommendation": "continue",
    "reasoning": "..."
  }
}
```

### Cache Event
```json
{
  "type": "cache",
  "iteration": 0,
  "data": {
    "total_urls": 8,
    "new_urls": 5,
    "cached_urls": 3,
    "cache_hit_rate": 0.375,
    "unique_domains": 4
  }
}
```
