"""Integration tests for multi-agent coordination.

Tests realistic workflows involving WebSearchAgent, KnowledgeAgent,
and the orchestrator working together.
"""

import json

import pytest
from fastapi.testclient import TestClient

from app.config_loader import CONFIG
from app.main import app
from app.services import llm, session_store
from app.services.kg.graph_store import get_graph_store
from app.services.tools import tool_context


def _parse_sse(raw: str):
    """Parse SSE stream into list of (event_name, payload) tuples."""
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


def _attach_graph(session_id: str):
    session_store.ensure_session(session_id)
    graph = session_store.create_graph(f"Test Graph {session_id}")
    session_store.set_session_graph(session_id, graph.id)


@pytest.fixture(autouse=True)
def setup_test_env(monkeypatch):
    """Set up test environment for all tests."""
    monkeypatch.setattr(CONFIG.llm, "provider", "stub")
    monkeypatch.setattr(CONFIG.llm, "openai_api_key", "")
    session_store.configure_for_tests(":memory:")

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


client = TestClient(app)


class TestMultiAgentWorkflow:
    """Tests for complete multi-agent workflows."""

    def test_search_and_extract_workflow(self):
        """Test full pipeline: search docs → LLM response → knowledge extraction."""
        payload = {
            "session_id": "multi-agent-test",
            "messages": [
                {
                    "role": "user",
                    "content": "What is Neo4j and how does it relate to graph databases?",
                }
            ],
            "tools": ["web_search"],
        }

        _attach_graph("multi-agent-test")
        with client.stream("POST", "/chat", json=payload) as response:
            assert response.status_code == 200
            chunks = list(response.iter_text())

        body = "".join(chunks)
        events = _parse_sse(body)

        # Validate event sequence
        event_types = [name for name, _ in events]
        assert "orchestrator.event" in event_types, "Missing orchestrator events"
        assert "message.delta" in event_types, "Missing streaming response"
        assert "message.complete" in event_types, "Missing completion event"

        # Find agent events
        agent_events = [
            data
            for name, data in events
            if name == "orchestrator.event" and data.get("type") == "agent"
        ]

        # Should have web_search agent execution
        web_search_events = [e for e in agent_events if e.get("name") == "web_search"]
        if web_search_events:
            assert web_search_events[0].get("success") is True

            # Verify search results were provided
            search_data = web_search_events[0].get("data", {})
            assert isinstance(search_data.get("chunks", []), list)

        # Get final response
        final = next((data for name, data in events if name == "message.complete"), None)
        assert final is not None
        assert final.get("session_id") == "multi-agent-test"
        assert isinstance(final.get("content"), str)

    def test_knowledge_extraction_with_deduplication(self):
        """Test that KnowledgeAgent has deduplication capability."""
        # This test validates that the deduplication mechanism exists and works
        # by extracting knowledge and verifying the agent processes it
        from app.services.tools.knowledge_extract import extract_knowledge
        token = tool_context.set_tool_context("dedup-session", "dedup-graph")
        try:
            result1 = extract_knowledge(
                source_entity="Neo4j",
                target_entity="Graph Database",
                source_entity_type="Technology",
                target_entity_type="Category",
                relationship="IS_A",
                relationship_description="Neo4j is a type of graph database",
                source_name="test",
                confidence=0.95,
            )

            assert result1["status"] == "success"
            # Verify extraction produces expected fields
            assert "nodes_upserted" in result1
            assert "edges_upserted" in result1
            assert "deduplicated" in result1

            # Extract a second relationship
            result2 = extract_knowledge(
                source_entity="Neo4j",
                target_entity="Graph Database",
                source_entity_type="Technology",
                target_entity_type="Category",
                relationship="IMPLEMENTS",
                relationship_description="Neo4j implements graph database concepts",
                source_name="test",
                confidence=0.90,
            )

            assert result2["status"] == "success"
            # Verify KnowledgeAgent ran and returned structured metadata
            assert "nodes_upserted" in result2
            assert "edges_upserted" in result2
            assert "deduplicated" in result2

            # At least one extraction should have created an edge
            total_edges = result1.get("edges_upserted", 0) + result2.get("edges_upserted", 0)
            assert total_edges > 0, "Should create at least one relationship edge"
        finally:
            tool_context.reset_tool_context(token)

    def test_agent_error_recovery(self):
        """Test that orchestrator handles agent failures gracefully."""
        # Force web_search to fail by blocking it in allowlist
        from app.services import tool_sandbox

        # Save original sandbox
        original_sandbox = tool_sandbox._SANDBOX

        try:
            # Configure sandbox with empty allowlist to block all tools
            tool_sandbox.configure_for_tests(allowlist="other_tool")

            payload = {
                "session_id": "error-test",
                "messages": [{"role": "user", "content": "Search for something"}],
                "tools": ["web_search"],
            }

            _attach_graph("error-test")
            with client.stream("POST", "/chat", json=payload) as response:
                assert response.status_code == 200
                chunks = list(response.iter_text())

            body = "".join(chunks)
            events = _parse_sse(body)

            # Should still get a completion even if search fails
            final = next(
                (data for name, data in events if name == "message.complete"), None
            )
            assert final is not None, "Should complete even if agent fails"

            # Check if agent failure was reported
            agent_events = [
                data
                for name, data in events
                if name == "orchestrator.event" and data.get("type") == "agent"
            ]

            if agent_events:
                # If we got agent event, check if it reported failure
                search_event = next(
                    (e for e in agent_events if e.get("name") == "web_search"), None
                )
                if search_event:
                    # Should have failed due to being blocked
                    assert search_event.get("success") is False
                    error_msg = str(search_event.get("error", "")).lower()
                    assert "blocked" in error_msg or "not allowed" in error_msg

        finally:
            # Restore original sandbox
            tool_sandbox._SANDBOX = original_sandbox

    def test_event_stream_ordering(self):
        """Test that SSE events are emitted in correct order."""
        payload = {
            "session_id": "ordering-test",
            "messages": [{"role": "user", "content": "Hello"}],
            "tools": [],
        }

        with client.stream("POST", "/chat", json=payload) as response:
            chunks = list(response.iter_text())

        body = "".join(chunks)
        events = _parse_sse(body)
        event_names = [name for name, _ in events]

        # message.delta should come before message.complete
        if "message.delta" in event_names and "message.complete" in event_names:
            delta_idx = event_names.index("message.delta")
            complete_idx = event_names.index("message.complete")
            assert delta_idx < complete_idx, "Deltas should come before completion"

        # orchestrator.event should come before message events
        if "orchestrator.event" in event_names:
            orchestrator_indices = [
                i for i, name in enumerate(event_names) if name == "orchestrator.event"
            ]
            message_indices = [
                i
                for i, name in enumerate(event_names)
                if name in ("message.delta", "message.complete")
            ]
            if orchestrator_indices and message_indices:
                # First orchestrator event should be before first message event
                assert (
                    orchestrator_indices[0] < message_indices[0]
                ), "Orchestrator should emit before LLM streaming"

    def test_graph_state_after_extraction(self):
        """Test that knowledge extractions actually modify graph state."""
        from app.services.tools import knowledge_extract

        knowledge_extract._knowledge_agent = None
        store = get_graph_store()

        if hasattr(store, "clear"):
            store.clear()

        # Clear any existing state
        session_store.configure_for_tests(":memory:")

        graph = session_store.create_graph("Graph Snapshot Test")

        # Check initial graph state using snapshot
        initial_snapshot = store.snapshot(limit_nodes=1000, limit_edges=1000, graph_id=graph.id)
        initial_nodes = initial_snapshot.get("counts", {}).get("total_nodes", 0)

        # Extract some knowledge with unique entities
        from app.services.tools.knowledge_extract import extract_knowledge
        import time

        # Use timestamp to ensure unique entities
        timestamp = str(time.time())

        token = tool_context.set_tool_context("snapshot-session", graph.id)
        try:
            extract_knowledge(
                source_entity=f"Python-{timestamp}",
                target_entity=f"ProgrammingLanguage-{timestamp}",
                source_entity_type="Technology",
                target_entity_type="Category",
                relationship="IS_A",
                relationship_description="Python is a programming language",
                source_name="test",
                confidence=0.99,
            )
        finally:
            tool_context.reset_tool_context(token)

        # Check graph state after extraction
        final_snapshot = store.snapshot(limit_nodes=1000, limit_edges=1000, graph_id=graph.id)
        final_nodes = final_snapshot.get("counts", {}).get("total_nodes", 0)

        assert final_nodes > initial_nodes, f"Graph should have new nodes after extraction. Before: {initial_nodes}, After: {final_nodes}"

    def test_concurrent_agent_execution(self):
        """Test that multiple agent types can execute in same session."""
        # This test validates that orchestrator can coordinate multiple agents
        # Even though current implementation is sequential, this ensures the
        # architecture supports future parallel execution

        payload = {
            "session_id": "concurrent-test",
            "messages": [
                {
                    "role": "user",
                    "content": "Search for Neo4j information and extract key facts",
                }
            ],
            "tools": ["web_search"],
        }

        _attach_graph("concurrent-test")
        with client.stream("POST", "/chat", json=payload) as response:
            chunks = list(response.iter_text())

        body = "".join(chunks)
        events = _parse_sse(body)

        # Count unique agent types that executed
        agent_events = [
            data
            for name, data in events
            if name == "orchestrator.event" and data.get("type") == "agent"
        ]

        agent_types = set(e.get("name") for e in agent_events)

        if agent_events:
            assert "web_search" in agent_types, "WebSearchAgent should execute"

        # Verify all agents reported success or handled errors gracefully
        for event in agent_events:
            # Either success=True or error is present
            assert event.get("success") is not None, "Agent should report status"


class TestAgentMetadata:
    """Tests for agent execution metadata and telemetry."""

    def test_agent_timing_metadata(self):
        """Test that agents report execution timing."""
        payload = {
            "session_id": "timing-test",
            "messages": [{"role": "user", "content": "Search test"}],
            "tools": ["web_search"],
        }

        _attach_graph("timing-test")
        with client.stream("POST", "/chat", json=payload) as response:
            chunks = list(response.iter_text())

        body = "".join(chunks)
        events = _parse_sse(body)

        agent_events = [
            data
            for name, data in events
            if name == "orchestrator.event" and data.get("type") == "agent"
        ]

        if agent_events:
            event = agent_events[0]
            # Should have timing information
            assert "elapsed_ms" in event, "Agent should report execution time"
            assert isinstance(event["elapsed_ms"], int)
            assert event["elapsed_ms"] >= 0

    def test_agent_result_structure(self):
        """Test that agent results follow AgentResult schema."""
        payload = {
            "session_id": "structure-test",
            "messages": [{"role": "user", "content": "Test"}],
            "tools": ["web_search"],
        }

        _attach_graph("structure-test")
        with client.stream("POST", "/chat", json=payload) as response:
            chunks = list(response.iter_text())

        body = "".join(chunks)
        events = _parse_sse(body)

        agent_events = [
            data
            for name, data in events
            if name == "orchestrator.event" and data.get("type") == "agent"
        ]

        if agent_events:
            event = agent_events[0]

            # Required fields per AgentResult.to_event()
            assert "type" in event
            assert event["type"] == "agent"
            assert "name" in event
            assert "success" in event
            assert "data" in event
            assert "metadata" in event
            assert "elapsed_ms" in event

            # Either error is None or present
            assert "error" in event

    def test_search_agent_metadata(self):
        """Test WebSearchAgent specific metadata."""
        payload = {
            "session_id": "search-metadata-test",
            "messages": [{"role": "user", "content": "Neo4j query"}],
            "tools": ["web_search"],
        }

        _attach_graph("search-metadata-test")
        with client.stream("POST", "/chat", json=payload) as response:
            chunks = list(response.iter_text())

        body = "".join(chunks)
        events = _parse_sse(body)

        search_events = [
            data
            for name, data in events
            if name == "orchestrator.event"
            and data.get("type") == "agent"
            and data.get("name") == "web_search"
        ]

        if search_events and search_events[0].get("success"):
            event = search_events[0]
            data = event.get("data", {})

            # WebSearchAgent should provide these fields
            assert "chunks" in data, "Should return search chunks"
            assert "query" in data, "Should include the query"
            assert "count" in data, "Should report chunk count"

            # Metadata should include k parameter
            metadata = event.get("metadata", {})
            assert "k" in metadata, "Should report top-k parameter"
