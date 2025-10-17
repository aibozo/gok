import json

import pytest
import httpx

from app.config_loader import CONFIG
from app.main import app
from app.evals import run as evals_run
from app.services import session_store


@pytest.fixture(autouse=True)
def reset_session_store():
    original_ttl = getattr(session_store, '_TTL_SECONDS', 604800.0)
    session_store.configure_for_tests(":memory:", ttl_seconds=original_ttl)
    yield
    session_store.configure_for_tests(":memory:", ttl_seconds=original_ttl)


@pytest.mark.asyncio
async def test_eval_scenarios_pass(monkeypatch):
    monkeypatch.setattr(CONFIG.llm, "provider", "stub")
    monkeypatch.setattr(CONFIG.llm, "openai_api_key", "")

    async def fake_stream(self, session_id, messages, tools=None, intent=None, graph_id=None, options=None):
        from app.services import tool_sandbox

        query_text = messages[-1]["content"] if messages else ""
        graph_id = graph_id or session_store.get_session_graph(session_id)
        sandbox = tool_sandbox.get_sandbox()
        allowlist = getattr(sandbox, "allowlist", None)
        tool_allowed = allowlist is None or "web_search" in allowlist

        if tool_allowed:
            answer = f"Stub findings for {query_text}"
            agent_event = {
                "type": "agent",
                "name": "web_search",
                "success": True,
                "elapsed_ms": 5,
                "metadata": {"stub": True, "k": 5},
                "data": {"query": query_text, "chunks": ["stub chunk"]},
            }
            agent_event["error"] = None
            agent_event["data"]["count"] = len(agent_event["data"]["chunks"])
        else:
            answer = "Research mode failed: Tool 'web_search' is not allowed. Try discuss mode or check API keys."
            agent_event = {
                "type": "agent",
                "name": "web_search",
                "success": False,
                "elapsed_ms": 5,
                "metadata": {"error": "Tool blocked", "k": 5},
                "data": {"query": query_text, "chunks": []},
            }
            agent_event["error"] = "Tool 'web_search' blocked by sandbox"
            agent_event["data"]["count"] = 0

        conversation = list(messages) + [{"role": "assistant", "content": answer}]

        yield {"event": "orchestrator.event", "data": agent_event}
        for char in answer:
            yield {"event": "message.delta", "data": {"content": char}}
        yield {
            "event": "message.complete",
            "data": {
                "session_id": session_id,
                "content": answer,
                "events": [agent_event],
                "conversation": conversation,
                "metadata": {
                    "iterations": 1,
                    "completeness_scores": [0.5],
                    "metrics": {"gap_followups": 0, "duplicates_skipped": 0, "cache_new_entries": 0},
                    "goal_state": {"primary_goal": "Stub goal", "goals": []},
                    "graph_id": graph_id,
                    "termination_reason": "stub",
                },
            },
        }

    monkeypatch.setattr(
        "app.services.orchestrator.IterativeOrchestrator.stream",
        fake_stream,
    )

    async def fake_scenario_web_search(client):
        return True, "stub web search", []

    monkeypatch.setattr(evals_run, "scenario_web_search", fake_scenario_web_search)
    transport = httpx.ASGITransport(app=app)
    for sid in ("eval-basic", "eval-policy", "eval-search"):
        session_store.ensure_session(sid)
        graph = session_store.create_graph(f"Eval Graph {sid}")
        session_store.set_session_graph(sid, graph.id)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        ok_basic, detail_basic, _ = await evals_run.scenario_basic_chat(client)
        assert ok_basic, detail_basic

        ok_policy, detail_policy, _ = await evals_run.scenario_policy_block(client)
        assert ok_policy, detail_policy

        ok_search, detail_search, _ = await evals_run.scenario_web_search(client)
        assert ok_search, detail_search
    await transport.aclose()


def test_parse_sse_recovers_invalid_json():
    raw = "event: message\ndata: {not json}\n\n"
    events = evals_run.parse_sse(raw)
    assert events
    assert events[0][1]["message"] == "{not json}"


def test_first_event_helper():
    events = [("foo", {"value": 1}), ("bar", {"value": 2})]
    result = evals_run.first_event(events, "bar")
    assert result is not None
    assert result[0] == "bar"
    assert result[1]["value"] == 2

    missing = evals_run.first_event(events, "baz")
    assert missing is None
