import json
from typing import Any, Dict

import numpy as np
import pytest

from app.config_loader import CONFIG
from app.services import session_store
from app.services.iterative_orchestrator import (
    IterativeOrchestrator,
    PROM_CACHE_NEW_ENTRIES,
    PROM_DUPLICATES_SKIPPED,
    PROM_GAP_FOLLOWUPS,
)
from app.services.agents.base import AgentResult


@pytest.mark.asyncio
async def test_orchestrator_emits_metrics_and_shared_memory(monkeypatch):
    monkeypatch.setattr(CONFIG.orchestrator, "max_iterations", 2)
    monkeypatch.setattr(CONFIG.orchestrator, "max_iterations_hard", 4, raising=False)
    monkeypatch.setattr(CONFIG.orchestrator, "query_dedup_threshold", 0.5)
    monkeypatch.setattr(CONFIG.orchestrator, "max_parallel_searches", 2)
    monkeypatch.setattr(CONFIG.orchestrator, "max_gap_suggestions", 2)
    monkeypatch.setattr(CONFIG.orchestrator, "memory_top_k", 2)
    monkeypatch.setattr(CONFIG.llm, "gemini_api_key", "")

    class FakeMemory:
        def __init__(self):
            self.content = {
                "successful_search_patterns": [
                    {"query": "Company funding", "results_quality": 0.9, "sources_found": 3},
                ],
                "reliable_sources": [
                    {"domain": "techcrunch.com", "credibility": 0.95, "topics": ["funding", "startups"]},
                ],
                "learned_heuristics": ["Check for recent SEC filings"],
            }

        def get_context_string(self, task: str) -> str:
            return f"Memory for {task}"

        async def update_intrinsically(self, agent_output: Dict[str, Any], llm_client) -> None:
            return None

    class FakeMemoryStore:
        def __init__(self):
            self.memory = FakeMemory()

        def load_memory(self, session_id: str, key: str):
            return self.memory

        def save_memory(self, session_id: str, key: str, memory):
            self.memory = memory

    fake_store = FakeMemoryStore()
    monkeypatch.setattr("app.services.iterative_orchestrator.get_memory_store", lambda: fake_store)

    def fake_embed(text: str) -> np.ndarray:
        arr = np.ones(4, dtype=np.float32)
        arr[0] = (hash(text) % 5) + 1.0
        return arr

    monkeypatch.setattr("app.services.iterative_orchestrator.embed_text", fake_embed)

    gap_suggestions = [
        {"query": "Investigate OpenAI partnerships", "reason": "isolated_node", "description": "Isolated entity"},
        {"query": "Review Microsoft regulatory filings", "reason": "missing_timestamp", "description": "Missing timestamp"},
    ]

    def fake_summarize(self, graph_id):
        summary = "- Total nodes: 10\n- Total edges: 5"
        return summary, gap_suggestions, {"total_nodes": 10, "total_edges": 5}

    monkeypatch.setattr(IterativeOrchestrator, "_summarize_graph", fake_summarize)

    plan_counter = {"count": 0}
    verify_counter = {"count": 0}

    async def fake_llm_complete(prompt: str) -> str:
        if "Auto-Generated Gap Suggestions" in prompt:
            plan_counter["count"] += 1
            if plan_counter["count"] == 1:
                payload = {
                    "analysis": "Initial plan",
                    "gaps": ["gap1"],
                    "search_queries": [
                        {"query": "openai investments", "rationale": "coverage", "expected_value": 0.8},
                        {"query": "openai investments", "rationale": "duplicate", "expected_value": 0.5},
                    ],
                    "termination_recommendation": False,
                }
            else:
                payload = {
                    "analysis": "Second plan",
                    "gaps": ["gap2"],
                    "search_queries": [
                        {"query": "microsoft regulatory", "rationale": "coverage", "expected_value": 0.7}
                    ],
                    "termination_recommendation": False,
                }
            return json.dumps(payload)
        if "Assess the comprehensiveness" in prompt:
            verify_counter["count"] += 1
            if verify_counter["count"] == 1:
                response = {
                    "completeness_score": 0.4,
                    "covered_aspects": ["overview"],
                    "missing_aspects": ["regulation"],
                    "recommendation": "continue",
                    "reasoning": "Needs more data",
                }
            else:
                response = {
                    "completeness_score": 0.9,
                    "covered_aspects": ["overview", "regulation"],
                    "missing_aspects": [],
                    "recommendation": "sufficient",
                    "reasoning": "Coverage complete",
                }
            return json.dumps(response)
        return json.dumps({})

    monkeypatch.setattr("app.services.iterative_orchestrator.llm_complete", fake_llm_complete)

    shared_memory_used = []

    async def fake_research(self, session_id: str, task: str, context: Dict[str, Any]):
        shared_memory_used.append(context.get("shared_memory_context"))
        return AgentResult(
            success=True,
            agent_name="web_search_research",
            data={
                "findings": f"Findings for {task}. ",
                "tool_calls": [],
                "entities_extracted": 1,
            },
            metadata={}
        )

    monkeypatch.setattr(
        "app.services.iterative_orchestrator.WebSearchResearchAgent.research",
        fake_research,
    )

    start_gaps = PROM_GAP_FOLLOWUPS._value.get()
    start_dups = PROM_DUPLICATES_SKIPPED._value.get()
    start_cache = PROM_CACHE_NEW_ENTRIES._value.get()

    orchestrator = IterativeOrchestrator()

    session_id = "test-session"
    messages = [{"role": "user", "content": "Test query"}]
    session_store.ensure_session(session_id)
    graph_record = session_store.create_graph("Metrics Graph")
    session_store.set_session_graph(session_id, graph_record.id)

    events = []
    async for payload in orchestrator.stream(
        session_id=session_id,
        messages=messages,
        tools=["web_search"],
        intent="search",
        graph_id=graph_record.id,
        options={"max_iterations": 2, "max_iterations_hard": 4},
    ):
        events.append(payload)

    telemetry_events = [evt["data"] for evt in events if evt.get("event") == "orchestrator.event"]

    gap_events = [evt for evt in telemetry_events if evt.get("status") == "gap_followup_added"]
    assert gap_events, "Expected gap follow-up telemetry events"

    duplicate_events = [evt for evt in telemetry_events if evt.get("status") == "skipped_duplicate"]
    assert duplicate_events, "Expected duplicate skip telemetry event"

    response_event = next(
        evt for evt in telemetry_events if evt.get("stage") == "response_generation" and evt.get("status") == "complete"
    )
    metrics = response_event.get("metrics", {})
    assert metrics.get("gap_followups", 0) >= 1
    assert metrics.get("duplicates_skipped", 0) >= 1

    metadata = next(
        evt["data"].get("metadata")
        for evt in events
        if evt.get("event") == "message.complete"
    )
    assert metadata and metadata.get("metrics", {}).get("gap_followups", 0) >= 1

    assert any(shared_memory_used), "Shared memory context should be used"

    assert PROM_GAP_FOLLOWUPS._value.get() > start_gaps
    assert PROM_DUPLICATES_SKIPPED._value.get() > start_dups
    assert PROM_CACHE_NEW_ENTRIES._value.get() >= start_cache

    PROM_GAP_FOLLOWUPS._value.set(start_gaps)
    PROM_DUPLICATES_SKIPPED._value.set(start_dups)
    PROM_CACHE_NEW_ENTRIES._value.set(start_cache)
