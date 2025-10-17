#!/usr/bin/env python3
"""Test script for autonomous WebSearchResearchAgent.

This script tests the new autonomous agent architecture where agents have their own
LLM clients and extract knowledge inline during research via function calls.

Usage:
    python test_autonomous_agent.py
"""

import asyncio
import sys
from pathlib import Path

# Add app to path
sys.path.insert(0, str(Path(__file__).parent))

import pytest

pytestmark = pytest.mark.skip(reason="Manual integration script for autonomous agent workflow")

from config import CONFIG


async def test_autonomous_agent():
    """Test autonomous web search research agent."""
    from app.services.agents import WebSearchResearchAgent
    from app.services.kg.graph_store import get_graph_store

    print("=" * 80)
    print("TESTING AUTONOMOUS WEB SEARCH RESEARCH AGENT")
    print("=" * 80)

    # Verify API keys
    if not CONFIG.llm.gemini_api_key:
        print("❌ ERROR: llm.gemini_api_key not configured (see config/local.yaml)")
        return

    if not CONFIG.search.tavily_api_key and not CONFIG.search.brave_api_key:
        print("⚠️  WARNING: No search API key (Tavily or Brave). Agent will fail.")

    print(f"\n✅ LLM Provider: {CONFIG.llm.provider}")
    print(f"✅ Agent Model: {CONFIG.agent.model}")
    print(f"✅ Preferred Search Provider: {CONFIG.search.internet_provider}")

    # Initialize agent
    print("\n" + "-" * 80)
    print("Initializing WebSearchResearchAgent...")
    agent = WebSearchResearchAgent(enable_memory=True)
    print(f"✅ Agent initialized: {agent.agent_name}")
    print(f"✅ LLM model: {agent.model}")

    # Test research task
    session_id = "test_autonomous_001"
    # Use a well-documented example with known concrete facts
    task = "What is OpenAI's funding history and who are their major investors?"

    print("\n" + "-" * 80)
    print(f"RESEARCH TASK: {task}")
    print("-" * 80)

    # Execute autonomous research
    print("\n🔬 Starting autonomous research...")
    print("   Agent will:")
    print("   1. Search the web")
    print("   2. Reason about results with its own LLM")
    print("   3. Extract knowledge inline via extract_knowledge() function calls")
    print("   4. Populate knowledge graph during research\n")

    result = await agent.research(
        session_id=session_id,
        task=task,
        context={"k": 3}  # Fetch 3 search results
    )

    # Display results
    print("\n" + "=" * 80)
    print("AGENT RESEARCH RESULTS")
    print("=" * 80)

    print(f"\n✅ Success: {result.success}")
    if not result.success:
        print(f"❌ Error: {result.error}")
        return

    print(f"\n📊 Metadata:")
    print(f"   - Model: {result.metadata.get('model')}")
    print(f"   - Tool calls: {result.metadata.get('tool_call_count', 0)}")
    print(f"   - Entities extracted: {result.metadata.get('extraction_count', 0)}")
    print(f"   - Execution time: {result.elapsed_ms}ms")

    print(f"\n📝 Findings (first 500 chars):")
    findings = result.data.get("findings", "")
    print(f"   {findings[:500]}...")

    print(f"\n🔧 Tool Calls ({len(result.data.get('tool_calls', []))}):")
    for i, call in enumerate(result.data.get("tool_calls", [])[:5], 1):
        tool_name = call.get("tool")
        print(f"   {i}. {tool_name}")
        if tool_name == "extract_knowledge":
            args = call.get("args", {})
            print(f"      - {args.get('source_entity')} --[{args.get('relationship')}]--> {args.get('target_entity')}")
            print(f"      - Confidence: {args.get('confidence', 0):.2f}")

    # Check knowledge graph
    print("\n" + "-" * 80)
    print("KNOWLEDGE GRAPH STATUS")
    print("-" * 80)

    store = get_graph_store()
    snapshot = store.snapshot()  # Fixed: use snapshot() not get_snapshot()
    nodes = snapshot.get("nodes", [])
    edges = snapshot.get("edges", [])

    print(f"\n📈 Graph Statistics:")
    print(f"   - Total nodes: {len(nodes)}")
    print(f"   - Total edges: {len(edges)}")

    if nodes:
        print(f"\n🏷️  Sample Nodes (first 5):")
        for node in nodes[:5]:
            print(f"   - {node.get('id')} ({node.get('label')})")

    if edges:
        print(f"\n🔗 Sample Edges (first 5):")
        for edge in edges[:5]:
            print(f"   - {edge.get('source')} --[{edge.get('type')}]--> {edge.get('target')}")
            props = edge.get("properties", {})
            if "confidence" in props:
                print(f"     Confidence: {props['confidence']:.2f}")

    print("\n" + "=" * 80)
    print("✅ TEST COMPLETE")
    print("=" * 80)

    # Summary
    extraction_count = result.metadata.get("extraction_count", 0)
    if extraction_count > 0:
        print(f"\n🎉 SUCCESS: Agent extracted {extraction_count} entities inline!")
        print("   Knowledge graph was populated during research, not in final response.")
        print("   This is the new autonomous agent architecture in action!")
    else:
        print("\n⚠️  WARNING: No entities extracted. Agent may need tuning.")
        print("   Check:")
        print("   - Gemini API key is valid")
        print("   - Function calling is enabled")
        print("   - Agent system prompt is correct")


async def test_iterative_orchestrator():
    """Test full iterative orchestrator with autonomous agents."""
    from app.services.iterative_orchestrator import IterativeOrchestrator
    from app.services.kg.graph_store import get_graph_store

    print("\n" + "=" * 80)
    print("TESTING ITERATIVE ORCHESTRATOR WITH AUTONOMOUS AGENTS")
    print("=" * 80)

    session_id = "test_iterative_001"
    query = "What are the latest climate tech investments?"

    print(f"\nQuery: {query}")
    print("\nOrchestrator will:")
    print("   1. Plan search strategy")
    print("   2. Delegate to autonomous agents")
    print("   3. Agents extract knowledge inline")
    print("   4. Verify completeness")
    print("   5. Synthesize final answer (no extraction)\n")

    orchestrator = IterativeOrchestrator()

    # Run orchestration
    answer, events = await orchestrator.handle(
        session_id=session_id,
        messages=[{"role": "user", "content": query}],
        tools=["web_search"],
        intent="search"
    )

    print("\n" + "-" * 80)
    print("ORCHESTRATOR RESULTS")
    print("-" * 80)

    print(f"\n📝 Answer (first 500 chars):")
    print(f"   {answer[:500]}...")

    print(f"\n📊 Events ({len(events)}):")
    for event in events[:10]:
        event_type = event.get("type")
        stage = event.get("stage", event.get("name", ""))
        print(f"   - {event_type}: {stage}")

    # Check KG
    store = get_graph_store()
    snapshot = store.snapshot()  # Fixed: use snapshot() not get_snapshot()
    print(f"\n📈 Knowledge Graph:")
    print(f"   - Nodes: {len(snapshot.get('nodes', []))}")
    print(f"   - Edges: {len(snapshot.get('edges', []))}")

    print("\n✅ ITERATIVE ORCHESTRATOR TEST COMPLETE\n")


if __name__ == "__main__":
    print("\nRunning autonomous agent tests...\n")

    # Test 1: Standalone agent
    asyncio.run(test_autonomous_agent())

    # Test 2: Full orchestrator (optional)
    run_orchestrator = input("\nRun full orchestrator test? (y/N): ").lower() == 'y'
    if run_orchestrator:
        asyncio.run(test_iterative_orchestrator())
    else:
        print("\nSkipping orchestrator test.")

    print("\n✅ All tests complete!\n")
