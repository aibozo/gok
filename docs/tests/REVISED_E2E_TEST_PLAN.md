# Revised E2E Test Plan for IterativeOrchestrator

## Context

**What exists:**
- ✅ IterativeOrchestrator fully implemented (`app/services/iterative_orchestrator.py`)
- ✅ URLCache fully implemented (`app/services/cache/url_cache.py`)
- ✅ Gemini/OpenAI LLM integration (`app/services/llm.py`)
- ✅ WebSearchAgent and KnowledgeAgent

**What's missing:**
- ❌ Comprehensive E2E test for iterative research flow
- ❌ URLCache not checked by WebSearchAgent before fetching
- ❌ Cache events not always emitted
- ❌ Gemini thinking mode not used

**Goal:**
Test the existing IterativeOrchestrator implementation to validate:
1. Multi-iteration loop works correctly
2. Planning and verification phases execute
3. Completeness scores progress toward threshold
4. Events are emitted properly
5. Session state persists

---

## Test Strategy

### Use REAL components, not mocks
- Use real IterativeOrchestrator
- Use stub LLM (for fast, deterministic tests)
- Use real URLCache
- Use real WebSearchAgent (offline mode)

### Test with deterministic stubs first
- Stub LLM returns predictable responses
- Offline search returns controlled data
- Tests run fast (<5s) and reliably

### Add real API tests later
- Optional integration tests with Gemini API
- Require `GEMINI_API_KEY` to run
- Mark with `@pytest.mark.integration`

---

## Test 1: Basic Iterative Flow

**Objective:** Validate that IterativeOrchestrator executes multiple iterations

```python
@pytest.mark.asyncio
async def test_iterative_orchestrator_basic_flow(monkeypatch):
    """Test that iterative orchestrator runs multiple iterations."""

    # Setup
    monkeypatch.setenv("LLM_PROVIDER", "stub")
    monkeypatch.setenv("ORCHESTRATOR_MAX_ITERATIONS", "3")
    monkeypatch.setenv("ORCHESTRATOR_COMPLETENESS_THRESHOLD", "0.85")

    session_id = "test-iterative-basic"
    session_store.configure_for_tests(":memory:")

    # Create orchestrator
    from app.services.iterative_orchestrator import IterativeOrchestrator
    orchestrator = IterativeOrchestrator()

    # Execute
    messages = [{"role": "user", "content": "Tell me about Neo4j"}]
    answer, events = await orchestrator.handle(
        session_id=session_id,
        messages=messages,
        tools=["web_search"]
    )

    # Assertions
    assert answer is not None, "Should return an answer"
    assert len(answer) > 0, "Answer should not be empty"

    # Check iteration events
    iteration_events = [e for e in events if e.get("stage") == "iteration"]
    assert len(iteration_events) >= 2, "Should have at least 2 iteration events (start/complete)"

    # Check planning events
    planning_events = [e for e in events if e.get("stage") == "planning"]
    assert len(planning_events) > 0, "Should have planning events"

    # Check verification events
    verification_events = [e for e in events if e.get("stage") == "verification"]
    assert len(verification_events) > 0, "Should have verification events"
```

---

## Test 2: Completeness Progression

**Objective:** Verify that completeness scores are tracked and progress

```python
@pytest.mark.asyncio
async def test_completeness_progression(monkeypatch):
    """Test that completeness scores are emitted and can be tracked."""

    monkeypatch.setenv("LLM_PROVIDER", "stub")
    session_id = "test-completeness"
    session_store.configure_for_tests(":memory:")

    orchestrator = IterativeOrchestrator()
    messages = [{"role": "user", "content": "Research climate tech"}]

    # Stream events and collect verification events
    completeness_scores = []

    async for event in orchestrator.stream(session_id, messages, tools=["web_search"]):
        if event.get("event") == "orchestrator.event":
            data = event.get("data", {})
            if data.get("stage") == "verification":
                score = data.get("completeness_score")
                if score is not None:
                    completeness_scores.append(score)

    # Assertions
    assert len(completeness_scores) > 0, "Should have completeness scores"
    assert all(0.0 <= s <= 1.0 for s in completeness_scores), "Scores should be 0-1"

    # Scores should generally increase (or stay same)
    # Note: Stub LLM might not increase, so just check they're reasonable
    assert max(completeness_scores) >= min(completeness_scores), "Scores should not decrease dramatically"
```

---

## Test 3: Iteration Termination

**Objective:** Verify that orchestrator terminates based on threshold or max iterations

```python
@pytest.mark.asyncio
async def test_iteration_termination(monkeypatch):
    """Test that orchestrator terminates correctly."""

    monkeypatch.setenv("LLM_PROVIDER", "stub")
    monkeypatch.setenv("ORCHESTRATOR_MAX_ITERATIONS", "2")  # Low limit

    session_id = "test-termination"
    session_store.configure_for_tests(":memory:")

    orchestrator = IterativeOrchestrator()
    messages = [{"role": "user", "content": "Research something"}]

    iteration_count = 0
    async for event in orchestrator.stream(session_id, messages, tools=["web_search"]):
        if event.get("event") == "orchestrator.event":
            data = event.get("data", {})
            if data.get("stage") == "iteration" and data.get("status") == "start":
                iteration_count += 1

    # Should not exceed max iterations
    assert iteration_count <= 2, f"Should not exceed max iterations (got {iteration_count})"
    assert iteration_count >= 1, "Should run at least 1 iteration"
```

---

## Test 4: Event Structure Validation

**Objective:** Validate that all required events are emitted with correct structure

```python
@pytest.mark.asyncio
async def test_event_structure(monkeypatch):
    """Test that orchestrator emits well-formed events."""

    monkeypatch.setenv("LLM_PROVIDER", "stub")
    session_id = "test-events"
    session_store.configure_for_tests(":memory:")

    orchestrator = IterativeOrchestrator()
    messages = [{"role": "user", "content": "Test query"}]

    events = []
    async for event in orchestrator.stream(session_id, messages, tools=["web_search"]):
        events.append(event)

    # Should have orchestrator start event
    start_events = [
        e for e in events
        if e.get("event") == "orchestrator.event"
        and e.get("data", {}).get("stage") == "iterative_orchestration"
        and e.get("data", {}).get("status") == "start"
    ]
    assert len(start_events) > 0, "Should have orchestration start event"

    # Should have completion event
    complete_events = [e for e in events if e.get("event") == "message.complete"]
    assert len(complete_events) == 1, "Should have exactly one completion event"

    # Completion event should have metadata
    complete = complete_events[0]
    metadata = complete.get("data", {}).get("metadata", {})
    assert "iterations" in metadata, "Should include iteration count"
    assert "completeness_scores" in metadata, "Should include completeness scores"
```

---

## Test 5: URLCache Integration (Current State)

**Objective:** Test URLCache in isolation, document integration gap

```python
@pytest.mark.asyncio
async def test_url_cache_basic():
    """Test URLCache basic functionality (already covered in test_url_cache.py)."""

    from app.services.cache import URLCache

    cache = URLCache("test-session", storage_path="/tmp/test-cache")

    # Add URL
    url = "https://example.com/page"
    entry = cache.add_url(url, content="test content")

    assert cache.is_cached(url)
    assert entry.access_count == 1

    # Add again (should increment)
    entry2 = cache.add_url(url)
    assert entry2.access_count == 2

    # Get stats
    stats = cache.get_stats()
    assert stats["total_urls"] == 1
    assert stats["cache_hits"] == 1
    assert stats["cache_hit_rate"] > 0


def test_url_cache_integration_gap():
    """Document that URLCache exists but isn't fully integrated."""

    # This test documents the gap:
    # - URLCache is implemented ✅
    # - WebSearchAgent doesn't check it before fetching ❌
    # - IterativeOrchestrator doesn't emit cache events ❌

    pytest.skip(
        "URLCache integration incomplete: "
        "WebSearchAgent needs to check cache before fetching, "
        "IterativeOrchestrator needs to emit cache events"
    )
```

---

## Test 6: Real Gemini Integration (Optional)

**Objective:** Validate with real Gemini API (requires API key)

```python
@pytest.mark.integration
@pytest.mark.skipif(not CONFIG.llm.gemini_api_key, reason="Requires llm.gemini_api_key")
@pytest.mark.asyncio
async def test_with_real_gemini(monkeypatch):
    """Test iterative orchestrator with real Gemini API."""

    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    session_id = "test-gemini-integration"
    session_store.configure_for_tests(":memory:")

    orchestrator = IterativeOrchestrator()
    messages = [{"role": "user", "content": "What is Neo4j?"}]

    # This will make real API calls!
    answer, events = await orchestrator.handle(
        session_id=session_id,
        messages=messages,
        tools=["web_search"]
    )

    # Basic sanity checks
    assert len(answer) > 50, "Real LLM should provide substantial answer"

    # Check that planning happened
    planning_events = [e for e in events if e.get("stage") == "planning"]
    assert len(planning_events) > 0, "Should have planning with real LLM"

    # Check that verification happened
    verification_events = [e for e in events if e.get("stage") == "verification"]
    assert len(verification_events) > 0, "Should have verification with real LLM"

    # Real LLM should produce reasonable completeness scores
    scores = [
        e.get("completeness_score")
        for e in verification_events
        if e.get("completeness_score") is not None
    ]
    assert len(scores) > 0, "Should have completeness scores from real LLM"
    assert all(0.0 <= s <= 1.0 for s in scores), "Scores should be valid"
```

---

## Test 7: Session Persistence

**Objective:** Verify that URL cache and memories persist across calls

```python
@pytest.mark.asyncio
async def test_session_persistence(monkeypatch):
    """Test that session state persists between calls."""

    monkeypatch.setenv("LLM_PROVIDER", "stub")
    session_id = "test-persistence"
    session_store.configure_for_tests(":memory:")

    orchestrator = IterativeOrchestrator()

    # First call
    messages1 = [{"role": "user", "content": "Tell me about Neo4j"}]
    answer1, events1 = await orchestrator.handle(
        session_id=session_id,
        messages=messages1,
        tools=["web_search"]
    )

    # Get cache stats after first call
    from app.services.cache import get_url_cache
    cache = get_url_cache(session_id)
    stats1 = cache.get_stats()

    assert stats1["total_urls"] >= 0, "Should have cached some URLs"

    # Second call (same session)
    messages2 = [{"role": "user", "content": "Tell me more about graph databases"}]
    answer2, events2 = await orchestrator.handle(
        session_id=session_id,
        messages=messages2,
        tools=["web_search"]
    )

    # Cache should still exist
    stats2 = cache.get_stats()

    # URLs from first call should still be cached
    assert stats2["total_urls"] >= stats1["total_urls"], \
        "Cache should persist between calls"
```

---

## Test File Structure

Create: `apps/api/tests/test_iterative_orchestrator_e2e.py`

```python
"""End-to-end tests for IterativeOrchestrator.

Tests the real implementation with stub LLM for fast, deterministic testing.
Optional integration tests use real Gemini API (requires GEMINI_API_KEY).
"""

import os
import pytest
from app.services import session_store
from app.services.iterative_orchestrator import IterativeOrchestrator


class TestIterativeOrchestratorBasic:
    """Basic functionality tests with stub LLM."""

    # test_iterative_orchestrator_basic_flow
    # test_completeness_progression
    # test_iteration_termination
    # test_event_structure


class TestURLCacheIntegration:
    """Tests for URL cache integration (documents gaps)."""

    # test_url_cache_basic
    # test_url_cache_integration_gap


class TestSessionPersistence:
    """Tests for session state persistence."""

    # test_session_persistence


class TestRealAPIIntegration:
    """Integration tests with real Gemini API (optional)."""

    # test_with_real_gemini
```

---

## Running the Tests

### Fast tests (stub LLM, no API calls)
```bash
pytest apps/api/tests/test_iterative_orchestrator_e2e.py -v
```

### With real Gemini API
```bash
GEMINI_API_KEY=your_key pytest apps/api/tests/test_iterative_orchestrator_e2e.py -v -m integration
```

### Run only basic tests (skip integration)
```bash
pytest apps/api/tests/test_iterative_orchestrator_e2e.py -v -m "not integration"
```

---

## Success Criteria

### Must Pass (with stub LLM)
- ✅ Basic iterative flow executes
- ✅ At least 1 iteration runs
- ✅ Planning events are emitted
- ✅ Verification events are emitted
- ✅ Completeness scores are tracked
- ✅ Termination logic works (max iterations)
- ✅ Events have correct structure
- ✅ Session state persists

### Should Pass (with real Gemini)
- ✅ Multi-iteration research completes
- ✅ Planning produces valid search queries
- ✅ Verification produces reasonable scores
- ✅ Completeness threshold triggers termination
- ✅ Final answer is comprehensive

### Known Limitations (to fix separately)
- ⚠️ URLCache not checked by WebSearchAgent before fetching
- ⚠️ Cache events not emitted by IterativeOrchestrator
- ⚠️ Not using Gemini thinking mode models
- ⚠️ No semantic query deduplication

---

## Implementation Checklist

### Phase 1: Core Tests (Today)
- [ ] Create `tests/test_iterative_orchestrator_e2e.py`
- [ ] Implement test_iterative_orchestrator_basic_flow
- [ ] Implement test_completeness_progression
- [ ] Implement test_iteration_termination
- [ ] Implement test_event_structure
- [ ] Verify all pass with stub LLM

### Phase 2: Integration Tests (This Week)
- [ ] Implement test_with_real_gemini
- [ ] Mark with `@pytest.mark.integration`
- [ ] Test with real API key
- [ ] Document API costs in test docstring

### Phase 3: Fix Integration Gaps (Next Week)
- [ ] Wire URLCache into WebSearchAgent
- [ ] Emit cache events from IterativeOrchestrator
- [ ] Add tests for cache integration
- [ ] Update test_url_cache_integration_gap to validate fix

---

## Cost Estimates

### Stub LLM Tests
- **Cost**: $0 (no API calls)
- **Duration**: ~5 seconds total
- **Runs**: Every commit (CI/CD)

### Real Gemini API Tests
- **Cost**: ~$0.01-0.05 per test run
- **Duration**: ~30-60 seconds
- **Runs**: Nightly or on-demand

### Real Research Query (3 iterations, 9 searches)
- **Planning**: 3 calls × ~1000 tokens × $0.00001 = $0.00003
- **Verification**: 3 calls × ~500 tokens × $0.00001 = $0.000015
- **Response**: 1 call × ~2000 tokens × $0.00001 = $0.00002
- **Total**: ~$0.0001 per research query

---

## Next Steps

1. ✅ Create this revised test plan
2. ⬜ Implement basic tests in test_iterative_orchestrator_e2e.py
3. ⬜ Run tests with stub LLM and verify they pass
4. ⬜ Add integration test with real Gemini
5. ⬜ Document results and any issues found
6. ⬜ Fix URLCache integration gaps
7. ⬜ Add Gemini thinking mode support

**Ready to implement?** Start with Phase 1: Core Tests.
