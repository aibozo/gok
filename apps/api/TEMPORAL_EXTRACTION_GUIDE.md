# Temporal Knowledge Extraction - Timeline Capability

**Status**: ✅ Implemented and validated (2025-10-06)

The system now supports **temporal knowledge extraction** with full investment timeline tracking.

---

## What's New

### 1. Temporal Edge Properties

Added support for time-series data on relationships:

- **timestamp**: Date in YYYY-MM-DD format (or YYYY-MM, YYYY for granularity)
- **amount**: Investment/acquisition amount ("$10M", "$1.5B")
- **round**: Funding round ("Series A", "Seed", "Series F")
- **event_type**: Event category ("investment", "acquisition", "partnership")

### 2. Multiple Events Between Same Nodes

**Before**: One edge per relationship type
```
Microsoft --[INVESTED_IN]--> OpenAI (merged all investments)
```

**After**: Separate edge for each temporal event
```
Microsoft --[RECEIVED_FUNDING_FROM]--> OpenAI
  - timestamp: 2019-07, amount: $1B, round: "Strategic"

Microsoft --[RECEIVED_FUNDING_FROM]--> OpenAI
  - timestamp: 2023-01, amount: $10B, round: "Partnership"
```

This enables **timeline visualization** and **historical analysis**.

---

## How It Works

### 1. Enhanced Tool Definition

Added temporal fields to `extract_knowledge()`:

```python
# apps/api/app/services/tools/tool_definitions.py

"timestamp": types.Schema(
    type=types.Type.STRING,
    description="When the relationship occurred, ISO format YYYY-MM-DD (HIGHLY RECOMMENDED for temporal events)",
),
"amount": types.Schema(
    type=types.Type.STRING,
    description="For investments: amount in format '$10M', '$1.5B'",
),
"round": types.Schema(
    type=types.Type.STRING,
    description="For investments: funding round like 'Series A', 'Seed'",
),
```

### 2. Updated Agent System Prompt

The WebSearchResearchAgent now has explicit temporal extraction guidelines:

```python
# apps/api/app/services/agents/web_search_research_agent.py

TEMPORAL INVESTMENT EXTRACTION (CRITICAL):
For funding/investment relationships, extract a SEPARATE edge for EACH funding round/event with:
- timestamp: Date in YYYY-MM-DD format
- amount: Funding amount as "$10M", "$1.5B"
- round: Funding round like "Series A", "Series B"

Example: If Microsoft invested in OpenAI in 2019 ($1B) and again in 2023 ($10B),
create TWO separate extract_knowledge() calls.
```

### 3. Graph Store Enhancement

Modified Neo4j graph store to support temporal edges:

```python
# apps/api/app/services/kg/graph_store.py:148

def upsert_edge(self, edge: Edge):
    if "timestamp" in edge.properties:
        # Temporal edge: CREATE new instance for each timestamp
        cypher = (
            "MERGE (a {id:$src})\n"
            "MERGE (b {id:$dst})\n"
            f"CREATE (a)-[r:`{edge.type}`]->(b)\n"  # CREATE not MERGE!
            "SET r = $props"
        )
    else:
        # Non-temporal edge: MERGE to avoid duplicates
        cypher = (...)
```

**Key**: Temporal edges use `CREATE` instead of `MERGE` to allow multiple instances.

---

## Usage Examples

### Research with Temporal Context

```python
from app.services.agents import WebSearchResearchAgent

agent = WebSearchResearchAgent(enable_memory=True)

# Query emphasizes timeline
result = await agent.research(
    session_id="timeline_session",
    task="What is Microsoft's investment timeline in OpenAI? Include dates and amounts.",
    context={"k": 5}
)

# Result will contain multiple temporal edges
print(result.metadata.get('extraction_count'))  # e.g., 3 temporal events
```

### Query the Timeline

```python
from app.services.kg.graph_store import get_graph_store

store = get_graph_store()
snapshot = store.snapshot()

# Filter investment edges
investment_edges = [
    e for e in snapshot["edges"]
    if "funding" in e.get("type", "").lower()
]

# Sort by timestamp
timeline = sorted(
    investment_edges,
    key=lambda e: e.get("properties", {}).get("timestamp", "")
)

# Display timeline
for event in timeline:
    props = event["properties"]
    print(f"{props.get('timestamp')}: {event['source']} → {event['target']}")
    print(f"  Amount: {props.get('amount')}, Round: {props.get('round')}")
```

---

## Validation Test

Run the temporal extraction test:

```bash
cd apps/api
source .venv/bin/activate
python test_temporal_extraction.py
```

**Expected Output**:
```
✅ Agent extracted 2 temporal events
✅ Created X investment timeline entries
✅ Each event has its own edge with timestamp/amount/round

   2019-07: Microsoft → OpenAI ($1B, Strategic)
   2023-01: Microsoft → OpenAI ($10B, Partnership)
```

---

## Current Granularity

### Coarse (Entity-Level)
- Nodes: Companies, investors, people
- Example: "Microsoft", "OpenAI", "Thrive Capital"

### Fine (Event-Level) ✨ NEW
- Edges: Each funding round, acquisition, partnership
- Properties: timestamp, amount, round, confidence
- Example: Multiple "RECEIVED_FUNDING_FROM" edges with different dates

### Future: Ultra-Fine
- Could add: deal_id, lead_investor, valuation, terms
- Could track: investor participation across rounds
- Could link: news articles, SEC filings as provenance nodes

---

## Timeline Visualization

With temporal edges, you can build:

1. **Investment Timeline View**
   - X-axis: Time
   - Y-axis: Investment amount
   - Nodes: Companies/Investors
   - Edges: Funding events

2. **Entity Relationship Timeline**
   - Show how relationships evolve over time
   - Microsoft + OpenAI: Partnership (2019) → Major Investment (2023) → Product Integration (2024)

3. **Industry Trend Analysis**
   - Aggregate investment amounts by quarter/year
   - Track funding velocity in sectors
   - Identify investor patterns

---

## Agent Behavior

The WebSearchResearchAgent is now **timeline-aware**:

### What It Does
- ✅ Extracts dates from search results (2019-07, 2023-01, etc.)
- ✅ Captures investment amounts ($1B, $10B)
- ✅ Identifies funding rounds (Series A, Strategic Partnership)
- ✅ Creates separate edges for each temporal event
- ✅ Maintains proper confidence scoring (0.7-0.9 for news sources)

### What It Doesn't Do Yet
- ⏳ Cross-validate dates across multiple sources
- ⏳ Extract exact day (currently month/year)
- ⏳ Infer missing dates from context
- ⏳ Track deal stages (announced → completed)

---

## Configuration

All temporal extraction is **automatic** when:

1. Agent finds temporal data in search results
2. Query mentions dates/timeline/history
3. Event types are funding/acquisition/partnership

No additional configuration needed! Just use descriptive queries:

**Good queries:**
- "What is X's investment timeline in Y?"
- "When did A acquire B and for how much?"
- "Show me funding history for Company Z"

**Bad queries:**
- "Does X invest in Y?" (yes/no, no timeline context)
- "Tell me about investments" (too broad)

---

## Files Modified

### Tool Definitions
- `app/services/tools/tool_definitions.py`: Added timestamp, amount, round, event_type parameters
- `app/services/tools/knowledge_extract.py`: Updated function signature to accept temporal params

### Agent System Prompt
- `app/services/agents/web_search_research_agent.py`: Added "TEMPORAL INVESTMENT EXTRACTION" section

### Graph Store
- `app/services/kg/graph_store.py`: Modified `upsert_edge()` to use CREATE for temporal edges

### Test Scripts
- `test_temporal_extraction.py`: Validates timeline extraction capability

---

## Examples from Real Test

Query: "What is Microsoft's investment timeline in OpenAI?"

**Extractions:**
```
1. OpenAI --[RECEIVED_FUNDING_FROM]--> Microsoft
   ✅ TEMPORAL EXTRACTION:
      Timestamp: 2019-07
      Amount: $1B
      Confidence: 0.90

2. OpenAI --[RECEIVED_FUNDING_FROM]--> Microsoft
   ✅ TEMPORAL EXTRACTION:
      Timestamp: 2023
      Amount: $10B
      Confidence: 0.70
```

**Result**: Two separate edges in the knowledge graph, enabling timeline analysis!

---

## Next Steps (Optional)

1. **Add date normalization**: Convert "July 2019" → "2019-07-01"
2. **Extract deal stages**: "announced", "completed", "pending"
3. **Add investor participation tracking**: Lead vs follow-on investors
4. **Timeline UI component**: Visual graph with time slider
5. **Temporal query language**: "Show investments between 2020-2023"

---

## Summary

✅ **Temporal extraction is working!**

The system now captures:
- **Full investment timelines** with dates and amounts
- **Multiple events** between same entities
- **Coarse granularity** for easy visualization

Perfect for:
- Investment research
- Company history tracking
- Market trend analysis
- Due diligence timelines

🎉 The foundation for timeline-based knowledge graphs is complete!
