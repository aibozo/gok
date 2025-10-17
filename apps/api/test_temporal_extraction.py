#!/usr/bin/env python3
"""Test temporal knowledge extraction with investment timelines."""

import asyncio
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skip(reason="Manual integration script for temporal extraction")

sys.path.insert(0, str(Path(__file__).parent))

from config import CONFIG

from app.services.agents import WebSearchResearchAgent
from app.services.kg.graph_store import get_graph_store


async def test_temporal_investment_extraction():
    """Test that the agent extracts temporal investment data with dates/amounts."""

    print("=" * 80)
    print("TEMPORAL INVESTMENT EXTRACTION TEST")
    print("=" * 80)

    if not CONFIG.llm.gemini_api_key:
        print("❌ llm.gemini_api_key not configured; update config/local.yaml before running this test.")
        return

    # Use a query with well-documented investment timeline
    query = "What is Microsoft's investment timeline in OpenAI? Include dates and amounts."
    session_id = "temporal_test_001"

    print(f"\nQuery: {query}")
    print(f"Session: {session_id}\n")

    # Create agent
    agent = WebSearchResearchAgent(enable_memory=True)

    print("-" * 80)
    print("Running autonomous research agent...")
    print("-" * 80)

    # Execute research
    result = await agent.research(
        session_id=session_id,
        task=query,
        context={"k": 5}
    )

    # Analyze results
    print("\n" + "=" * 80)
    print("EXTRACTION RESULTS")
    print("=" * 80)

    print(f"\nSuccess: {result.success}")
    print(f"Tool calls: {result.metadata.get('tool_call_count', 0)}")
    print(f"Entities extracted: {result.metadata.get('extraction_count', 0)}")

    # Show tool calls
    tool_calls = result.data.get("tool_calls", [])
    print(f"\n📊 Tool Calls ({len(tool_calls)}):")

    temporal_extractions = 0
    for i, call in enumerate(tool_calls, 1):
        if call.get("tool") == "extract_knowledge":
            args = call.get("args", {})
            relationship = args.get("relationship", "")

            print(f"\n{i}. {args.get('source_entity')} --[{relationship}]--> {args.get('target_entity')}")

            # Check for temporal properties
            has_timestamp = bool(args.get("timestamp"))
            has_amount = bool(args.get("amount"))
            has_round = bool(args.get("round"))

            if has_timestamp or has_amount or has_round:
                temporal_extractions += 1
                print(f"   ✅ TEMPORAL EXTRACTION:")
                if has_timestamp:
                    print(f"      Timestamp: {args.get('timestamp')}")
                if has_amount:
                    print(f"      Amount: {args.get('amount')}")
                if has_round:
                    print(f"      Round: {args.get('round')}")
                print(f"      Confidence: {args.get('confidence', 0):.2f}")
            else:
                print(f"   ⚠️  Missing temporal data")
                print(f"      Confidence: {args.get('confidence', 0):.2f}")

    # Check graph
    print("\n" + "-" * 80)
    print("KNOWLEDGE GRAPH")
    print("-" * 80)

    store = get_graph_store()
    snapshot = store.snapshot()
    edges = snapshot.get("edges", [])

    # Find investment edges
    investment_edges = [
        e for e in edges
        if "funding" in e.get("type", "").lower() or "invest" in e.get("type", "").lower()
    ]

    print(f"\nTotal edges: {len(edges)}")
    print(f"Investment edges: {len(investment_edges)}")

    if investment_edges:
        print(f"\n📈 Investment Timeline:")
        # Sort by timestamp if available
        sorted_edges = sorted(
            investment_edges,
            key=lambda e: e.get("properties", {}).get("timestamp", ""),
            reverse=False
        )

        for edge in sorted_edges[:10]:
            props = edge.get("properties", {})
            print(f"\n   {edge.get('source')} → {edge.get('target')}")
            print(f"   Type: {edge.get('type')}")
            if "timestamp" in props:
                print(f"   Date: {props['timestamp']}")
            if "amount" in props:
                print(f"   Amount: {props['amount']}")
            if "round" in props:
                print(f"   Round: {props['round']}")
            if "confidence" in props:
                print(f"   Confidence: {props['confidence']:.2f}")

    # Validation
    print("\n" + "=" * 80)
    print("VALIDATION")
    print("=" * 80)

    checks = [
        ("Agent extracted knowledge", result.metadata.get('extraction_count', 0) > 0),
        ("Temporal properties captured", temporal_extractions > 0),
        ("Investment edges created", len(investment_edges) > 0),
        ("Multiple timeline events", len(investment_edges) > 1),  # Key test!
    ]

    for check_name, passed in checks:
        status = "✅" if passed else "⚠️ "
        print(f"{status} {check_name}")

    all_passed = all(passed for _, passed in checks)

    if all_passed:
        print("\n" + "=" * 80)
        print("🎉 TEMPORAL EXTRACTION WORKING!")
        print("=" * 80)
        print(f"\n✅ Agent extracted {temporal_extractions} temporal events")
        print(f"✅ Created {len(investment_edges)} investment timeline entries")
        print("✅ Each event has its own edge with timestamp/amount/round")
    else:
        print("\n" + "=" * 80)
        print("⚠️  NEEDS TUNING")
        print("=" * 80)
        if temporal_extractions == 0:
            print("\n💡 Agent didn't extract temporal properties.")
            print("   This may be because:")
            print("   - Search results didn't contain specific dates/amounts")
            print("   - Agent needs more explicit prompting")
        if len(investment_edges) <= 1:
            print("\n💡 Only one investment edge created.")
            print("   Expected multiple edges for Microsoft's multiple investments.")

    print(f"\n📝 Agent Findings:")
    print(result.data.get("findings", "")[:500] + "...")


if __name__ == "__main__":
    print("\n🚀 Testing temporal investment extraction...\n")
    asyncio.run(test_temporal_investment_extraction())
    print("\n✅ Test complete!\n")
