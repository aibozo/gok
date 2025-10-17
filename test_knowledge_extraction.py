#!/usr/bin/env python3
"""Test knowledge extraction tool."""
import sys
import os

# Add apps/api to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "apps/api"))

from app.services.tools.knowledge_extract import extract_knowledge
from app.services.tools import tool_context

token = tool_context.set_tool_context("demo-session", "demo-graph")

# Test extraction
result = extract_knowledge(
    source_entity="Donald Trump",
    target_entity="Vladimir Putin",
    source_entity_type="Person",
    target_entity_type="Person",
    relationship="met_with",
    relationship_description="Trump met with Putin at Helsinki summit in July 2018",
    source_name="CNN",
    source_url="https://cnn.com/2018/helsinki-summit",
    confidence=1.0,
    confidence_reasoning="Primary source with video evidence and official statements",
    context="First formal summit between the two leaders",
    artifacts=[
        {
            "type": "url",
            "location": "https://cnn.com/2018/helsinki-summit",
            "snippet": "President Trump and Russian President Putin met...",
            "metadata": {"published": "2018-07-16", "author": "CNN Staff"},
        }
    ],
)

print("Extraction Result:")
print(result)

# Test another extraction
result2 = extract_knowledge(
    source_entity="Apple Inc",
    target_entity="Meta Platforms",
    source_entity_type="Organization",
    target_entity_type="Organization",
    relationship="competes_with",
    relationship_description="Apple and Meta compete in VR/AR headset market",
    source_name="Bloomberg",
    source_url="https://bloomberg.com/tech/vr-market",
    confidence=0.9,
    confidence_reasoning="Based on market analysis and product announcements",
)

print("\nExtraction Result 2:")
print(result2)

tool_context.reset_tool_context(token)
