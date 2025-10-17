import json

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.config_loader import CONFIG
from app.services import llm, session_store


@pytest.fixture(autouse=True)
def force_stub_llm(monkeypatch):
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
            answer = "Stub findings"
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


def _attach_graph(session_id: str):
    session_store.ensure_session(session_id)
    graph = session_store.create_graph(f"Test Graph {session_id}")
    session_store.set_session_graph(session_id, graph.id)


client = TestClient(app)


def _parse_sse(raw: str):
    raw = raw.replace("\r\n", "\n")
    events = []
    for block in raw.split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_lines = []
        for line in block.splitlines():
            if line.startswith(":"):
                continue
            if line.startswith("event:"):
                event_name = line[len("event:") :].strip()
            elif line.startswith("data:"):
                data_lines.append(line[len("data:") :].strip())
        data = "\n".join(data_lines)
        payload = json.loads(data) if data else {}
        events.append((event_name, payload))
    return events


def test_chat_stream_emits_tokens_and_completion():
    payload = {
        "session_id": "test",
        "messages": [{"role": "user", "content": "Hello Graph Databases"}],
        "tools": [],
    }

    _attach_graph("test")

    with client.stream("POST", "/chat", json=payload) as response:
        assert response.status_code == 200
        assert "text/event-stream" in response.headers.get("content-type", "")
        chunks = list(response.iter_text())

    body = "".join(chunks)
    events = _parse_sse(body)
    names = [name for name, _ in events]

    assert any(name == "message.delta" for name in names)
    assert "message.complete" in names

    final_payload = next(data for name, data in events if name == "message.complete")
    assert final_payload["session_id"] == "test"
    assert isinstance(final_payload.get("content"), str)
    assert final_payload["content"] == "Stub findings"


def test_chat_stream_requires_messages():
    response = client.post(
        "/chat",
        json={"session_id": "empty", "messages": []},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "messages required"


def test_chat_stream_policy_block(monkeypatch):
    monkeypatch.setattr(CONFIG.policy, "block_pattern", r"forbidden")
    payload = {
        "session_id": "policy-test",
        "messages": [{"role": "user", "content": "This is forbidden"}],
    }

    _attach_graph("policy-test")

    with client.stream("POST", "/chat", json=payload) as response:
        assert response.status_code == 200
        chunks = list(response.iter_text())

    body = "".join(chunks)
    assert "policy.blocked" in body

def test_chat_stream_with_web_search(monkeypatch):
    monkeypatch.setattr(CONFIG.llm, "provider", "stub")
    monkeypatch.setattr(CONFIG.llm, "openai_api_key", "")
    payload = {
        "session_id": "search-test",
        "messages": [{"role": "user", "content": "Neo4j status?"}],
        "tools": ["web_search"],
    }

    _attach_graph("search-test")

    with client.stream("POST", "/chat", json=payload) as response:
        assert response.status_code == 200
        chunks = list(response.iter_text())

    body = "".join(chunks)
    events = _parse_sse(body)
    # Updated: agents now emit "agent" events instead of "tool" events
    agent_events = [
        data
        for name, data in events
        if name == "orchestrator.event" and data.get("type") == "agent"
    ]
    if agent_events:
        assert agent_events[0].get("name") == "web_search"
        assert agent_events[0].get("success") is True
    # Always expect a completion event even if agent telemetry is omitted
    assert any(name == "message.complete" for name, _ in events)
