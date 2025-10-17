# Testing Roadmap for Enhanced Orchestration

## Overview

This document provides a roadmap for testing the enhanced orchestration architecture with iterative research, URL deduplication, and thinking mode planning.

## Current Test Coverage

### Existing Tests ✅
- **Unit Tests**: Individual components (embeddings, policy, tool sandbox, graph store)
- **Integration Tests**: Multi-agent coordination, chat streaming, sessions
- **URL Cache Tests**: Cache operations, persistence, deduplication
- **Eval Scenarios**: Basic chat, policy blocking, web search

### Coverage Gaps 🔴
- No E2E iterative research test
- No URL deduplication across iterations test
- No KG completeness assessment test
- No thinking mode planning test
- No multi-iteration flow test

---

## Test Hierarchy

```
┌─────────────────────────────────────────────────────────┐
│ E2E Iterative Research Test (NEW)                      │
│ - Multi-iteration flow                                  │
│ - URL deduplication across iterations                   │
│ - KG completeness progression                           │
│ - Planning & verification events                        │
└─────────────────────────────────────────────────────────┘
                        ↓
┌─────────────────────────────────────────────────────────┐
│ Integration Tests (EXISTING)                            │
│ - Multi-agent coordination                              │
│ - WebSearchAgent + KnowledgeAgent                       │
│ - Chat streaming                                        │
└─────────────────────────────────────────────────────────┘
                        ↓
┌─────────────────────────────────────────────────────────┐
│ Component Tests (EXISTING)                              │
│ - URL Cache                                             │
│ - Graph Store                                           │
│ - Policy Engine                                         │
│ - Tool Sandbox                                          │
└─────────────────────────────────────────────────────────┘
```

---

## Implementation Phases

### Phase 1: Mock Infrastructure (Days 1-2)

**Goal**: Build mock components that simulate the enhanced orchestration behavior.

**Tasks**:
1. Create `MockPlannerLLM` class
   - Simulates Gemini 2.5 Pro thinking mode
   - Returns pre-scripted plans per iteration
   - File: `apps/api/tests/mocks/planner.py`

2. Create `MockVerifierLLM` class
   - Simulates KG completeness assessment
   - Returns progressively higher scores
   - File: `apps/api/tests/mocks/verifier.py`

3. Create `MockSearchProvider` class
   - Simulates web search with controlled URL overlap
   - Returns pre-defined results per query
   - File: `apps/api/tests/mocks/search_provider.py`

4. Create fixture data
   - Climate tech funding sample data
   - Pre-defined URL database with overlaps
   - Knowledge extraction templates
   - File: `apps/api/tests/fixtures/climate_tech_funding.py`

**Validation**: Mocks can be instantiated and return expected data types.

---

### Phase 2: Core Test Implementation (Days 3-4)

**Goal**: Implement the main E2E test with all assertions.

**Tasks**:
1. Create test file
   - File: `apps/api/tests/test_iterative_research_e2e.py`
   - Use pytest async fixtures
   - Inject mocks into orchestrator

2. Implement 12 core assertions (see test plan):
   - Iteration metrics (count, termination)
   - URL deduplication (hit rate, cache stats)
   - Search efficiency (improving over time)
   - KG completeness progression
   - Knowledge graph quality
   - Planning/verification events
   - Performance constraints
   - Data persistence

3. Add helper functions
   - `parse_iteration_events()`
   - `extract_completeness_scores()`
   - `validate_kg_structure()`

**Validation**: Test passes with mocks in place.

---

### Phase 3: Eval Integration (Days 5-6)

**Goal**: Add iterative research scenario to eval suite.

**Tasks**:
1. Add `scenario_iterative_research()` to `app/evals/run.py`
   - Validate iteration events
   - Check URL cache metrics
   - Verify completeness progression
   - Ensure reasonable performance

2. Update SCENARIOS tuple to include new scenario

3. Add mode flag to chat endpoint
   - `/chat` with `mode: "iterative_research"`
   - Routes to IterativeOrchestrator instead of regular Orchestrator

4. Update Makefile/CI
   - Ensure `make evals` runs new scenario
   - Add to CI pipeline

**Validation**: `make evals` passes with new scenario included.

---

### Phase 4: Real Orchestrator Implementation (Days 7-10)

**Goal**: Implement the actual IterativeOrchestrator that the test expects.

**Tasks**:
1. Create `IterativeOrchestrator` class
   - File: `apps/api/app/services/iterative_orchestrator.py`
   - Implements multi-iteration loop
   - Integrates planning, search, extraction, verification phases

2. Implement planning phase
   - Calls planner LLM (Gemini 2.5 Pro thinking mode)
   - Generates search queries based on KG gaps
   - Deduplicates queries against history

3. Implement verification phase
   - Calls verifier LLM
   - Assesses KG completeness (0.0-1.0 score)
   - Decides continue vs terminate

4. Integrate URL cache
   - Check cache before fetching
   - Report cache hit rates per iteration
   - Update cache after fetching

5. Add event emission
   - Planning events
   - Verification events
   - Cache events
   - Iteration start/complete events

**Validation**: Test passes with real orchestrator (using mocks for LLMs).

---

### Phase 5: Real LLM Integration (Days 11-14)

**Goal**: Replace mocks with real Gemini API calls.

**Tasks**:
1. Implement Gemini thinking mode client
   - File: `apps/api/app/services/llm/gemini_thinking.py`
   - Use `gemini-2.0-flash-thinking-exp` model
   - Parse thinking/reasoning from response

2. Implement planning prompts
   - Template from ENHANCED_ORCHESTRATION.md
   - Include KG summary, cached URLs, iteration count
   - Extract structured JSON response

3. Implement verification prompts
   - Template from ENHANCED_ORCHESTRATION.md
   - Include KG stats, sources consulted
   - Extract completeness score and reasoning

4. Add configuration
   - `config/local.yaml` overrides for thinking mode model
   - Fallback to Flash for non-planning tasks
   - Cost tracking/budgets

**Validation**: Integration test with real Gemini API (requires API key).

---

### Phase 6: Production Readiness (Days 15-16)

**Goal**: Ensure test suite is robust and maintainable.

**Tasks**:
1. Error handling
   - Test with API failures
   - Test with malformed responses
   - Test with rate limits

2. Edge cases
   - Empty search results
   - Zero completeness score
   - Max iterations reached
   - Cache corruption

3. Performance optimization
   - Profile slow tests
   - Add test timeouts
   - Optimize fixture loading

4. Documentation
   - Update README with new test info
   - Document mock usage patterns
   - Add troubleshooting guide

**Validation**: All tests pass reliably; no flaky tests.

---

## Test Execution Strategy

### Local Development
```bash
# Run specific test
pytest apps/api/tests/test_iterative_research_e2e.py -v

# Run with mocks (fast)
pytest apps/api/tests/test_iterative_research_e2e.py --use-mocks

# Run with real API (slow, requires key)
GEMINI_API_KEY=xxx pytest apps/api/tests/test_iterative_research_e2e.py --real-api

# Run full eval suite
make evals
```

### CI/CD
```yaml
# .github/workflows/ci.yml
- name: Run unit and integration tests
  run: pytest apps/api/tests -m "not integration"

- name: Run iterative research E2E (mocked)
  run: pytest apps/api/tests/test_iterative_research_e2e.py --use-mocks

- name: Run eval scenarios
  run: make evals

# Optional: Real API test (requires secret)
- name: Run E2E with real API
  if: github.event_name == 'schedule'  # Nightly only
  env:
    GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
  run: pytest apps/api/tests/test_iterative_research_e2e.py --real-api
```

---

## Success Criteria

### Phase 1-3 (Mock-based)
- ✅ All 12 core assertions pass
- ✅ Test completes in <10s
- ✅ Integrated into `make evals`
- ✅ CI pipeline passes

### Phase 4-5 (Real orchestrator)
- ✅ Test passes with real IterativeOrchestrator
- ✅ URL deduplication works across iterations
- ✅ Completeness scores progress as expected
- ✅ Planning/verification events emitted correctly

### Phase 6 (Production)
- ✅ Integration test with real Gemini API passes
- ✅ Error handling covers edge cases
- ✅ No flaky tests (100 consecutive runs pass)
- ✅ Documentation complete

---

## Metrics Dashboard

Track these metrics during implementation:

| Metric | Target | Current | Status |
|--------|--------|---------|--------|
| Test Coverage | 85% | TBD | 🔴 |
| Test Pass Rate | 100% | TBD | 🔴 |
| E2E Test Duration (mock) | <10s | TBD | 🔴 |
| E2E Test Duration (real) | <60s | TBD | 🔴 |
| URL Cache Hit Rate | >30% | TBD | 🔴 |
| Completeness Threshold | >85% | TBD | 🔴 |
| Avg Iterations to Complete | 2-3 | TBD | 🔴 |

Update this table as you implement each phase.

---

## Risk Mitigation

### Risk 1: Real API Costs
**Mitigation**:
- Use mocks for 99% of test runs
- Reserve real API for nightly/release tests
- Set cost budgets per test run
- Monitor usage with alerts

### Risk 2: Flaky Tests
**Mitigation**:
- Use deterministic mocks
- Seed random number generators
- Add retry logic for real API calls
- Implement proper test isolation

### Risk 3: Test Maintenance Burden
**Mitigation**:
- Use fixtures for common setup
- Extract test helpers to shared modules
- Document test patterns
- Automate test data generation

### Risk 4: Implementation Complexity
**Mitigation**:
- Start with mocks (test interface first)
- Incremental implementation (one phase at a time)
- Parallel work (test + implementation)
- Regular integration checks

---

## Next Steps

1. **Review this plan** with the team
2. **Prioritize phases** (can we skip any?)
3. **Assign ownership** (who implements what?)
4. **Set timeline** (2-3 week sprint?)
5. **Create tickets** for each phase
6. **Start with Phase 1** (mock infrastructure)

**Ready to begin?** Start with Phase 1, Task 1: Create `MockPlannerLLM` class.
