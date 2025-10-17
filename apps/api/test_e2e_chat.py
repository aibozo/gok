#!/usr/bin/env python3
"""E2E test for chat endpoint with autonomous agents.

Tests the full user flow: HTTP request → SSE streaming → autonomous agent research
→ inline knowledge extraction → final answer.
"""

import asyncio
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skip(reason="Manual integration script for chat endpoint")

sys.path.insert(0, str(Path(__file__).parent))

import httpx
from config import CONFIG
from app.services.kg.graph_store import get_graph_store


async def test_chat_endpoint_e2e():
    """Test the full chat endpoint with autonomous agents."""

    print("=" * 80)
    print("E2E CHAT ENDPOINT TEST - AUTONOMOUS AGENTS")
    print("=" * 80)

    # Verify API keys
    if not CONFIG.llm.gemini_api_key:
        print("❌ ERROR: llm.gemini_api_key not configured")
        return

    if not CONFIG.search.tavily_api_key and not CONFIG.search.brave_api_key:
        print("⚠️  WARNING: No search API key")

    print(f"\n✅ Configuration:")
    print(f"   - LLM Provider: {CONFIG.llm.provider}")
    print(f"   - Orchestrator Model: {CONFIG.llm.orchestrator_output_model}")
    print(f"   - Agent Model: {CONFIG.agent.model}")
    print(f"   - Preferred Search: {CONFIG.search.internet_provider}")

    # Get initial KG state
    store = get_graph_store()
    initial_snapshot = store.snapshot()
    initial_nodes = len(initial_snapshot.get("nodes", []))
    initial_edges = len(initial_snapshot.get("edges", []))

    print(f"\n📊 Initial KG State:")
    print(f"   - Nodes: {initial_nodes}")
    print(f"   - Edges: {initial_edges}")

    # Test query - well-documented for validation
    query = "What major tech acquisitions did Microsoft make in recent years?"
    session_id = "e2e_test_001"

    print(f"\n🔍 Test Query: {query}")
    print(f"📝 Session ID: {session_id}\n")

    # Make request to chat endpoint
    url = "http://localhost:8000/chat"
    payload = {
        "session_id": session_id,
        "messages": [
            {"role": "user", "content": query}
        ],
        "tools": ["web_search"],
        "intent": "search"
    }

    print("-" * 80)
    print("STREAMING RESPONSE (SSE):")
    print("-" * 80)

    events = []
    answer_chunks = []

    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            async with client.stream("POST", url, json=payload) as response:
                response.raise_for_status()

                async for line in response.aiter_lines():
                    if not line.strip() or line.startswith(":"):
                        continue

                    if line.startswith("data: "):
                        import json
                        data = json.loads(line[6:])
                        events.append(data)

                        event_type = data.get("type")

                        # Print key events
                        if event_type == "stage":
                            stage = data.get("name", "")
                            print(f"\n🔧 Stage: {stage}")

                        elif event_type == "agent_start":
                            agent = data.get("agent", "")
                            print(f"   🤖 Agent: {agent}")

                        elif event_type == "agent_complete":
                            agent = data.get("agent", "")
                            elapsed = data.get("elapsed_ms", 0)
                            print(f"   ✅ {agent} complete ({elapsed}ms)")

                        elif event_type == "iteration_start":
                            iteration = data.get("iteration", 0)
                            print(f"\n🔄 Iteration {iteration}")

                        elif event_type == "answer_chunk":
                            chunk = data.get("content", "")
                            answer_chunks.append(chunk)
                            print(".", end="", flush=True)

                        elif event_type == "error":
                            error = data.get("error", "")
                            print(f"\n❌ Error: {error}")

                        elif event_type == "complete":
                            print(f"\n\n✅ Complete")

    except httpx.RequestError as e:
        print(f"\n❌ Request failed: {e}")
        print("\n💡 Make sure API server is running:")
        print("   cd /home/kil/dev/agentic-kg-starter/apps/api")
        print("   source .venv/bin/activate")
        print("   uvicorn app.main:app --reload --port 8000")
        return

    # Analyze results
    print("\n" + "=" * 80)
    print("TEST RESULTS")
    print("=" * 80)

    full_answer = "".join(answer_chunks)

    print(f"\n📝 Final Answer ({len(full_answer)} chars):")
    print(f"   {full_answer[:500]}...")

    # Count event types
    event_counts = {}
    for event in events:
        event_type = event.get("type")
        event_counts[event_type] = event_counts.get(event_type, 0) + 1

    print(f"\n📊 Event Counts:")
    for event_type, count in sorted(event_counts.items()):
        print(f"   - {event_type}: {count}")

    # Check KG growth
    final_snapshot = store.snapshot()
    final_nodes = len(final_snapshot.get("nodes", []))
    final_edges = len(final_snapshot.get("edges", []))

    nodes_added = final_nodes - initial_nodes
    edges_added = final_edges - initial_edges

    print(f"\n📈 Knowledge Graph Changes:")
    print(f"   - Nodes: {initial_nodes} → {final_nodes} (+{nodes_added})")
    print(f"   - Edges: {initial_edges} → {final_edges} (+{edges_added})")

    if nodes_added > 0 or edges_added > 0:
        print(f"\n   Sample new nodes:")
        new_nodes = final_snapshot.get("nodes", [])[initial_nodes:initial_nodes+5]
        for node in new_nodes:
            print(f"   - {node.get('id')} ({node.get('label')})")

    # Validate success
    print("\n" + "=" * 80)
    print("VALIDATION")
    print("=" * 80)

    checks = []

    # Check 1: Got a complete event
    has_complete = any(e.get("type") == "complete" for e in events)
    checks.append(("Complete event received", has_complete))

    # Check 2: Got answer chunks
    has_answer = len(answer_chunks) > 0
    checks.append(("Answer chunks received", has_answer))

    # Check 3: KG was updated (autonomous extraction)
    kg_updated = (nodes_added > 0 or edges_added > 0)
    checks.append(("Knowledge graph updated", kg_updated))

    # Check 4: No errors
    has_errors = any(e.get("type") == "error" for e in events)
    checks.append(("No errors", not has_errors))

    for check_name, passed in checks:
        status = "✅" if passed else "❌"
        print(f"{status} {check_name}")

    all_passed = all(passed for _, passed in checks)

    if all_passed:
        print("\n" + "=" * 80)
        print("🎉 E2E TEST PASSED!")
        print("=" * 80)
        print("\n✅ Autonomous agents are working correctly:")
        print(f"   - Orchestrator delegated to autonomous agents")
        print(f"   - Agents extracted {nodes_added} entities inline")
        print(f"   - Knowledge graph populated during research")
        print(f"   - Final answer synthesized successfully")
    else:
        print("\n" + "=" * 80)
        print("⚠️  E2E TEST HAD ISSUES")
        print("=" * 80)
        print("\nSome checks failed. Review the output above.")


if __name__ == "__main__":
    print("\n🚀 Starting E2E Chat Endpoint Test...\n")
    asyncio.run(test_chat_endpoint_e2e())
    print("\n✅ Test complete!\n")
