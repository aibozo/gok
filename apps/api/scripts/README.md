# E2E Demo Scripts

## Overview

Scripts for validating the full agentic knowledge graph pipeline with real LLM integration.

## Prerequisites

### Get a Gemini API Key

1. Go to [Google AI Studio](https://aistudio.google.com/app/apikey)
2. Create a new API key
3. Export it:
   ```bash
   export GEMINI_API_KEY=your_key_here
   export LLM_PROVIDER=gemini
   ```

### Alternative: OpenAI

```bash
export OPENAI_API_KEY=your_key_here
export LLM_PROVIDER=openai
```

## Running the E2E Demo

```bash
cd apps/api
source .venv/bin/activate

# Set your API key
export GEMINI_API_KEY=your_key_here

# Run the demo
python scripts/e2e_demo.py
```

## What It Tests

The demo validates the complete pipeline:

1. **User Query** → Orchestrator receives "What is Neo4j and how does it relate to graph databases?"
2. **WebSearchAgent** → Searches offline docs for relevant chunks
3. **Gemini LLM** → Generates response with knowledge extraction via function calling
4. **KnowledgeAgent** → Deduplicates entities and stores to graph
5. **SSE Streaming** → Events emitted in correct order
6. **Graph Persistence** → Verifies nodes/edges were added

## Expected Output

```
🚀 Starting E2E Demo
   Provider: gemini
   API Key: ********************xyz

📊 Initial Graph State:
   Nodes: 0
   Edges: 0

💬 User Query: What is Neo4j and how does it relate to graph databases?

🔄 Processing...

📡 Event Stream Analysis:
   ✅ web_search: 45ms
      → Found 3 document chunks
   ✅ knowledge: 120ms
      → Nodes: 2
      → Edges: 1
      → Deduplicated: 0

💡 LLM Response (487 chars):
   Neo4j is a graph database management system. It uses graph structures with nodes, edges, and properties to represent and store data...

📊 Final Graph State:
   Nodes: 2 (+2)
   Edges: 1 (+1)

🔍 Validation:
   ✅ LLM responded
   ✅ WebSearch executed
   ✅ Response has content
   ✅ Event stream complete
   ✅ Knowledge extracted

🎉 E2E Demo PASSED!
```

## Troubleshooting

### "GEMINI_API_KEY not set"
Export your API key before running:
```bash
export GEMINI_API_KEY=your_key_here
```

### "No knowledge extracted"
This is OK! Knowledge extraction only happens when:
- The LLM detects entity relationships in the response
- Function calling is triggered (not guaranteed on every query)

Try a more fact-heavy query:
```bash
# Edit the query in e2e_demo.py:
query = "Tell me about the relationship between Neo4j, Cypher query language, and property graphs"
```

### Function calling not working
Check that:
1. `LLM_PROVIDER=gemini` (not `stub`)
2. Tool definitions are loaded (`app/services/tool_definitions.py`)
3. Gemini model supports function calling (gemini-1.5-flash does)

## CI Integration

To run in CI without API keys:
```bash
# Tests will gracefully skip if no key
pytest tests/test_multi_agent_integration.py -v
```

To require real integration:
```bash
export REQUIRE_REAL_LLM=1
pytest tests/test_multi_agent_integration.py -v
```
