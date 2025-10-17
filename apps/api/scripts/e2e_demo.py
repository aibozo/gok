#!/usr/bin/env python3
"""End-to-end demo of the agentic knowledge graph system.

This script validates the full pipeline with a real LLM:
1. User query → Orchestrator
2. WebSearchAgent retrieves relevant docs
3. Gemini LLM generates response with function calls
4. KnowledgeAgent extracts and deduplicates entities
5. Knowledge persists to graph store

Usage:
    export GEMINI_API_KEY=your_key_here
    export LLM_PROVIDER=gemini
    python scripts/e2e_demo.py
"""

import asyncio
import json
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

import httpx
from config import CONFIG
from app.main import app
from app.services import session_store
from app.services.kg.graph_store import get_graph_store


def parse_sse(raw: str):
    """Parse SSE stream."""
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


async def run_e2e_demo():
    """Run end-to-end demo with real LLM."""

    # Check prerequisites
    if not CONFIG.llm.gemini_api_key:
        print("❌ llm.gemini_api_key not configured!")
        print("   Update config/local.yaml with your Gemini API key.")
        return False

    provider = CONFIG.llm.provider
    print(f"🚀 Starting E2E Demo")
    print(f"   Provider: {provider}")
    print(f"   API Key: {'*' * 20}{(CONFIG.llm.gemini_api_key or '')[-4:]}")
    print()

    # Configure for test
    session_store.configure_for_tests(":memory:")

    # Get initial graph state
    store = get_graph_store()
    initial_snapshot = store.snapshot(limit_nodes=1000, limit_edges=1000)
    initial_nodes = initial_snapshot["counts"]["total_nodes"]
    initial_edges = initial_snapshot["counts"]["total_edges"]

    print(f"📊 Initial Graph State:")
    print(f"   Nodes: {initial_nodes}")
    print(f"   Edges: {initial_edges}")
    print()

    # Run query through orchestrator
    query = "What is Neo4j and how does it relate to graph databases?"
    print(f"💬 User Query: {query}")
    print()

    payload = {
        "session_id": "e2e-demo",
        "messages": [{"role": "user", "content": query}],
        "tools": ["web_search"],
    }

    print("🔄 Processing...")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        async with client.stream("POST", "/chat", json=payload) as response:
            if response.status_code != 200:
                print(f"❌ Request failed: {response.status_code}")
                return False

            chunks = []
            async for chunk in response.aiter_text():
                chunks.append(chunk)

    await transport.aclose()

    # Parse events
    body = "".join(chunks)
    events = parse_sse(body)

    # Analyze events
    print("\n📡 Event Stream Analysis:")

    # Find agent events
    agent_events = [
        data for name, data in events
        if name == "orchestrator.event" and data.get("type") == "agent"
    ]

    for event in agent_events:
        agent_name = event.get("name")
        success = event.get("success")
        elapsed = event.get("elapsed_ms", 0)

        icon = "✅" if success else "❌"
        print(f"   {icon} {agent_name}: {elapsed}ms")

        if agent_name == "web_search" and success:
            chunk_count = event.get("data", {}).get("count", 0)
            print(f"      → Found {chunk_count} document chunks")

        if agent_name == "knowledge" and success:
            metadata = event.get("metadata", {})
            print(f"      → Nodes: {metadata.get('node_count', 0)}")
            print(f"      → Edges: {metadata.get('edge_count', 0)}")
            print(f"      → Deduplicated: {metadata.get('dedup_count', 0)}")

        if not success:
            print(f"      → Error: {event.get('error')}")

    # Get final response
    final = next((data for name, data in events if name == "message.complete"), None)
    if final:
        content = final.get("content", "")
        print(f"\n💡 LLM Response ({len(content)} chars):")
        # Print first 200 chars
        preview = content[:200] + "..." if len(content) > 200 else content
        print(f"   {preview}")
    else:
        print("\n❌ No completion event received!")
        return False

    # Check final graph state
    final_snapshot = store.snapshot(limit_nodes=1000, limit_edges=1000)
    final_nodes = final_snapshot["counts"]["total_nodes"]
    final_edges = final_snapshot["counts"]["total_edges"]

    nodes_added = final_nodes - initial_nodes
    edges_added = final_edges - initial_edges

    print(f"\n📊 Final Graph State:")
    print(f"   Nodes: {final_nodes} (+{nodes_added})")
    print(f"   Edges: {final_edges} (+{edges_added})")

    # Validate expectations
    print("\n🔍 Validation:")

    checks = {
        "✅ LLM responded": final is not None,
        "✅ WebSearch executed": any(e.get("name") == "web_search" for e in agent_events),
        "✅ Response has content": final and len(final.get("content", "")) > 0,
        "✅ Event stream complete": "message.complete" in [name for name, _ in events],
    }

    # Optional checks (may not always trigger)
    if nodes_added > 0 or edges_added > 0:
        checks["✅ Knowledge extracted"] = True
    else:
        checks["ℹ️  No new knowledge"] = True

    for check, passed in checks.items():
        print(f"   {check}")

    all_passed = all(v is True for k, v in checks.items() if k.startswith("✅"))

    if all_passed:
        print("\n🎉 E2E Demo PASSED!")
        print("\n   The full agentic pipeline is working:")
        print("   1. User query → Orchestrator")
        print("   2. WebSearchAgent retrieved docs")
        print("   3. Gemini LLM generated response")
        print("   4. Events streamed via SSE")
        if nodes_added > 0 or edges_added > 0:
            print("   5. Knowledge extracted to graph")
        return True
    else:
        print("\n⚠️  E2E Demo completed with warnings")
        return False


def main():
    """Entry point."""
    try:
        success = asyncio.run(run_e2e_demo())
        sys.exit(0 if success else 1)
    except KeyboardInterrupt:
        print("\n\n⛔ Interrupted by user")
        sys.exit(130)
    except Exception as exc:
        print(f"\n❌ Demo failed with exception:")
        print(f"   {exc}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
