"""Test research vs discuss mode switching in the orchestrator."""

import asyncio
import json

import pytest

pytestmark = pytest.mark.skip(reason="Manual integration script for orchestrator mode switching")

from app.services.orchestrator import Orchestrator
from app.services.kg.graph_store import get_graph_store


async def test_research_mode():
    """Test research mode builds the knowledge graph."""
    print("\n" + "="*60)
    print("TEST 1: Research Mode (Build KG)")
    print("="*60)

    orchestrator = Orchestrator()
    session_id = "mode_test_001"

    messages = [
        {"role": "user", "content": "What is Microsoft's investment history in OpenAI?"}
    ]

    print(f"\n📊 Query: {messages[0]['content']}")
    print(f"🔬 Mode: RESEARCH")
    print(f"📝 Session: {session_id}\n")

    # Execute research mode
    events = []
    answer_parts = []

    async for payload in orchestrator.stream(
        session_id=session_id,
        messages=messages,
        intent="research",
        tools=["web_search"]
    ):
        event_type = payload.get("event")
        data = payload.get("data", {})

        if event_type == "message.delta":
            answer_parts.append(data.get("content", ""))
        elif event_type == "orchestrator.event":
            events.append(data)
            if data.get("stage") == "mode":
                print(f"✅ Routed to mode: {data.get('status')}")
        elif event_type == "message.complete":
            answer = data.get("content", "")
            metadata = data.get("metadata", {})

            print(f"\n📄 Answer Preview:")
            print(answer[:300] + "..." if len(answer) > 300 else answer)

            print(f"\n📊 Metadata:")
            print(json.dumps(metadata, indent=2))

    # Check KG was updated
    store = get_graph_store()
    snapshot = store.snapshot()

    print(f"\n📈 Knowledge Graph Stats:")
    print(f"  Nodes: {len(snapshot.get('nodes', []))}")
    print(f"  Edges: {len(snapshot.get('edges', []))}")

    # Look for Microsoft → OpenAI edges
    investment_edges = [
        e for e in snapshot.get('edges', [])
        if 'microsoft' in e.get('source', '').lower() or 'openai' in e.get('source', '').lower()
    ]

    if investment_edges:
        print(f"\n✅ Found {len(investment_edges)} investment edges")
        for edge in investment_edges[:3]:
            print(f"  - {edge.get('source')} --[{edge.get('type')}]--> {edge.get('target')}")
            props = edge.get('properties', {})
            if props.get('timestamp'):
                print(f"    📅 {props.get('timestamp')} | 💰 {props.get('amount', 'N/A')}")

    print("\n" + "="*60)
    return session_id


async def test_discuss_mode(session_id: str):
    """Test discuss mode queries the knowledge graph."""
    print("\n" + "="*60)
    print("TEST 2: Discuss Mode (Query KG)")
    print("="*60)

    orchestrator = Orchestrator()

    messages = [
        {"role": "user", "content": "What do we know about Microsoft's investments?"}
    ]

    print(f"\n📊 Query: {messages[0]['content']}")
    print(f"💬 Mode: DISCUSS")
    print(f"📝 Session: {session_id}\n")

    # Execute discuss mode
    events = []
    answer_parts = []

    async for payload in orchestrator.stream(
        session_id=session_id,
        messages=messages,
        intent="discuss"
    ):
        event_type = payload.get("event")
        data = payload.get("data", {})

        if event_type == "message.delta":
            answer_parts.append(data.get("content", ""))
        elif event_type == "orchestrator.event":
            events.append(data)
            if data.get("stage") == "mode":
                print(f"✅ Routed to mode: {data.get('status')}")
        elif event_type == "message.complete":
            answer = data.get("content", "")
            metadata = data.get("metadata", {})

            print(f"\n📄 Answer:")
            print(answer)

            print(f"\n📊 Metadata:")
            print(json.dumps(metadata, indent=2))

    print("\n" + "="*60)


async def main():
    """Run both mode tests."""
    print("\n🚀 Starting Mode Switching Test")
    print("="*60)
    print("This test validates:")
    print("  1. Research mode builds KG via WebSearchResearchAgent")
    print("  2. Discuss mode queries KG via KGDiscussionAgent")
    print("  3. Both modes integrate correctly with orchestrator")

    # Test 1: Research mode
    session_id = await test_research_mode()

    # Wait a bit for graph to settle
    await asyncio.sleep(2)

    # Test 2: Discuss mode (using same session to query what we just built)
    await test_discuss_mode(session_id)

    print("\n✅ Mode switching test complete!")
    print("="*60)


if __name__ == "__main__":
    asyncio.run(main())
