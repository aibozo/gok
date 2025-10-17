import json
from typing import Any, Dict, List

import pytest

from app.config_loader import CONFIG
from app.services import session_store
from app.services.iterative_orchestrator import IterativeOrchestrator
from app.services.agents.base import AgentResult
from app.services.orchestrator.state import AgentState, Budget


@pytest.mark.asyncio
async def test_plan_revision_queue_and_step_taxonomy(monkeypatch):
    session_store.configure_for_tests(":memory:")

    monkeypatch.setattr(CONFIG.orchestrator, "max_iterations", 2)
    monkeypatch.setattr(CONFIG.orchestrator, "max_iterations_hard", 4, raising=False)
    monkeypatch.setattr(CONFIG.orchestrator, "alignment_threshold", 0.6, raising=False)
    monkeypatch.setattr(CONFIG.orchestrator, "novelty_threshold", 0.4, raising=False)
    monkeypatch.setattr(CONFIG.orchestrator, "max_parallel_searches", 1, raising=False)
    monkeypatch.setattr(CONFIG.orchestrator, "max_gap_suggestions", 2, raising=False)
    monkeypatch.setattr(CONFIG.orchestrator, "max_queries_per_iteration", 3, raising=False)

    class FakeMemory:
        def __init__(self):
            self.content = {}

        def get_context_string(self, task: str) -> str:
            return f"context for {task}"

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

    summary_calls = {"count": 0}
    summaries = [
        ("- Pre iteration 1", [], {"total_nodes": 2, "total_edges": 1}),
        ("- Post iteration 1", [], {"total_nodes": 3, "total_edges": 2}),
        ("- Pre iteration 2", [], {"total_nodes": 3, "total_edges": 2}),
        ("- Post iteration 2", [], {"total_nodes": 4, "total_edges": 3}),
    ]

    def fake_summarize(self, graph_id: str):
        summary_calls["count"] += 1
        index = min(summary_calls["count"] - 1, len(summaries) - 1)
        return summaries[index]

    monkeypatch.setattr(IterativeOrchestrator, "_summarize_graph", fake_summarize)

    plan_calls = {"count": 0}

    async def fake_llm_complete(prompt: str) -> str:
        if "Auto-Generated Gap Suggestions" in prompt:
            plan_calls["count"] += 1
            payload = {
                "analysis": f"Plan {plan_calls['count']}",
                "gaps": ["regulatory coverage"],
                "goal_focus": [],
                "search_queries": [
                    {"query": "openai funding history", "rationale": "baseline coverage", "expected_value": 0.8},
                ],
                "termination_recommendation": False,
            }
            return json.dumps(payload)

        if "Assess the comprehensiveness" in prompt:
            if plan_calls["count"] == 1:
                response = {
                    "completeness_score": 0.3,
                    "alignment_score": 0.2,
                    "novelty_score": 0.1,
                    "covered_aspects": ["overview"],
                    "missing_aspects": ["regulatory obligations"],
                    "recommendation": "continue",
                    "reasoning": "Need regulatory focus",
                    "refocus_recommendations": ["Investigate regulatory exposure"],
                    "follow_up_queries": ["OpenAI regulatory risk"],
                }
            else:
                response = {
                    "completeness_score": 0.85,
                    "alignment_score": 0.8,
                    "novelty_score": 0.7,
                    "covered_aspects": ["overview", "regulatory obligations"],
                    "missing_aspects": [],
                    "recommendation": "sufficient",
                    "reasoning": "Coverage achieved",
                    "refocus_recommendations": [],
                    "follow_up_queries": [],
                }
            return json.dumps(response)

        return json.dumps({})

    monkeypatch.setattr("app.services.iterative_orchestrator.llm_complete", fake_llm_complete)

    async def fake_research(self, session_id: str, task: str, context: Dict[str, Any]):
        return AgentResult(
            success=True,
            agent_name="web_search_research",
            data={
                "findings": f"Synthetic findings for {task}",
                "entities_extracted": 2,
            },
            metadata={},
        )

    monkeypatch.setattr(
        "app.services.iterative_orchestrator.WebSearchResearchAgent.research",
        fake_research,
    )

    async def fake_update_memory(self, result, llm_client):
        return None

    monkeypatch.setattr(
        "app.services.iterative_orchestrator.WebSearchResearchAgent.update_memory_from_result",
        fake_update_memory,
    )

    session_id = "plan-revision-session"
    session_store.ensure_session(session_id)
    graph_record = session_store.create_graph("Plan Revision Graph")
    session_store.set_session_graph(session_id, graph_record.id)

    budget = Budget(max_steps=6)
    agent_state = AgentState(
        job_id="plan-revision-job",
        session_id=session_id,
        user_query="How is OpenAI managing regulatory risk?",
        budget=budget,
        status="created",
    )

    orchestrator = IterativeOrchestrator()

    events: List[Dict[str, Any]] = []
    async for payload in orchestrator.stream(
        session_id=session_id,
        messages=[{"role": "user", "content": agent_state.user_query}],
        tools=["web_search"],
        intent="search",
        graph_id=graph_record.id,
        agent_state=agent_state,
        budget=budget,
        options={"max_iterations": 2, "max_iterations_hard": 4},
    ):
        events.append(payload)

    telemetry = [evt["data"] for evt in events if evt.get("event") == "orchestrator.event"]
    gating_statuses = [evt.get("status") for evt in telemetry if evt.get("stage") == "gating"]
    assert "plan_revision" in gating_statuses
    assert "awaiting_resume" in gating_statuses
    assert "plan_revision_applied" in gating_statuses

    plan_history = agent_state.metadata.get("plan_history", [])
    assert plan_history, "Plan history should capture planning decisions"
    final_plan_entry = plan_history[-1]
    revision_applied = final_plan_entry.get("revision_applied")
    assert revision_applied, "Revision metadata should be recorded on plan history"
    assert revision_applied.get("appended_queries") == ["OpenAI regulatory risk"]

    revision_history = agent_state.metadata.get("plan_revision_history", [])
    assert revision_history, "Revision history should record gating outcomes"
    assert revision_history[-1].get("status") == "applied"
    assert not agent_state.metadata.get("needs_plan_revision"), "Revision queue should be cleared"

    assert any(task.task_type == "triage" for task in agent_state.plan), "Triaging tasks should be present"

    step_types = {step.step_type for step in agent_state.completed_steps}
    assert {"triage", "extract", "reconcile", "write"}.issubset(step_types), "All taxonomy steps should be recorded"

    triage_steps = [step for step in agent_state.completed_steps if step.step_type == "triage"]
    assert triage_steps and triage_steps[-1].output.get("revision_appended_queries") == ["OpenAI regulatory risk"]

    write_steps = [step for step in agent_state.completed_steps if step.step_type == "write"]
    assert write_steps, "Write steps should be emitted"
    assert write_steps[-1].output.get("nodes_added", 0) >= 0
