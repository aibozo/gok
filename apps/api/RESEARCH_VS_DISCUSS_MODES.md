# Research vs Discuss Modes

**Status**: ✅ Implemented (2025-10-06)

The system now supports **two distinct modes** for interacting with knowledge:

## 1. Research Mode (Build KG)
**Purpose**: Learn new things from the web and build the knowledge graph

## 2. Discuss Mode (Query KG)
**Purpose**: Query existing knowledge and discuss what we already know

---

## Mode Comparison

| Feature | Research Mode | Discuss Mode |
|---------|--------------|--------------|
| **Agent** | `WebSearchResearchAgent` | `KGDiscussionAgent` |
| **Tools** | `web_search`, `extract_knowledge` | `query_knowledge_graph`, `get_entity_timeline` |
| **Data Source** | Internet (Tavily/Brave) | Knowledge Graph (Neo4j/Memory) |
| **Behavior** | Searches, extracts facts, builds KG | Queries KG, retrieves context, discusses |
| **KG Impact** | **Adds** to knowledge graph | **Reads** from knowledge graph |
| **Cost** | Higher (LLM + Search API calls) | Lower (local KG queries only) |
| **Speed** | Slower (web searches) | Faster (local queries) |

---

## Usage

### Option 1: Intent Parameter (API)

```bash
# Research Mode
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{
    "session_id": "my_session",
    "messages": [{"role": "user", "content": "What is OpenAI funding history?"}],
    "intent": "research",
    "tools": ["web_search"]
  }'

# Discuss Mode
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{
    "session_id": "my_session",
    "messages": [{"role": "user", "content": "What do we know about OpenAI?"}],
    "intent": "discuss"
  }'
```

### Option 2: UI Toggle (Recommended)

**Frontend Implementation:**

```javascript
// State
const [mode, setMode] = useState('research'); // or 'discuss'
const [selectedKG, setSelectedKG] = useState('my_session');

// Toggle component
<ToggleButton>
  <option value="research">🔬 Research Mode</option>
  <option value="discuss">💬 Discuss Mode</option>
</ToggleButton>

// KG Selector (for discuss mode)
{mode === 'discuss' && (
  <KGSelector>
    <option value="session_1">Project Alpha KG</option>
    <option value="session_2">Investment Research KG</option>
    <option value="session_3">Tech News KG</option>
  </KGSelector>
)}

// Send chat message
fetch('/chat', {
  method: 'POST',
  body: JSON.stringify({
    session_id: mode === 'discuss' ? selectedKG : currentSession,
    messages: messages,
    intent: mode,  // 'research' or 'discuss'
    tools: mode === 'research' ? ['web_search'] : []
  })
})
```

---

## When to Use Each Mode

### Use Research Mode When:
- ✅ Learning about new topics
- ✅ Finding recent news/updates
- ✅ Building knowledge graph for first time
- ✅ Discovering new relationships
- ✅ Extracting facts from sources

**Example Queries:**
- "What companies are investing in climate tech?"
- "Find recent funding rounds for AI startups"
- "What is Microsoft's acquisition history?"

### Use Discuss Mode When:
- ✅ Asking about existing knowledge
- ✅ Exploring relationships we've already captured
- ✅ Getting investment timelines
- ✅ Summarizing what we know
- ✅ Fast lookups without web search

**Example Queries:**
- "What do we know about OpenAI's investors?"
- "Show me Microsoft's investment timeline"
- "How is Company X connected to Company Y?"
- "Summarize our knowledge about Topic Z"

---

## Implementation Details

### Research Mode Flow

```
User Query
    ↓
WebSearchResearchAgent
    ↓
Internet Search (Tavily/Brave)
    ↓
LLM Reasoning + extract_knowledge()
    ↓
Knowledge Graph Updated
    ↓
Response with findings
```

### Discuss Mode Flow

```
User Query
    ↓
KGDiscussionAgent
    ↓
Extract Entity Names (NER)
    ↓
query_knowledge_graph(entity)
    ↓
Retrieve nodes/edges/timelines
    ↓
Response with KG data
```

---

## KG Query Tools

### `query_knowledge_graph(entity, relationship_types, max_hops)`

Retrieves entities and their relationships from the KG.

```python
from app.services.tools.kg_query import query_knowledge_graph

# Find all investors in OpenAI
result = query_knowledge_graph(
    entity="OpenAI",
    relationship_types=["RECEIVED_FUNDING_FROM"],
    max_hops=1,
    include_properties=True
)

print(result["summary"])
# Found entity: OpenAI (Organization) | Connected nodes: 6 | Relationships: 5
```

### `get_entity_timeline(entity, relationship_type)`

Retrieves temporal events sorted chronologically.

```python
from app.services.tools.kg_query import get_entity_timeline

# Get OpenAI's funding timeline
timeline = get_entity_timeline(
    entity="OpenAI",
    relationship_type="RECEIVED_FUNDING_FROM"
)

for event in timeline["timeline"]:
    print(f"{event['date']}: {event['amount']} from {event['event']}")

# Output:
# 2019-07: $1B from Microsoft → OpenAI
# 2023-01: $10B from Microsoft → OpenAI
```

---

## Session-Based Knowledge Graphs

Each **session** has its own knowledge graph:

```python
# Session 1: Climate tech research
{
  "session_id": "climate_tech_001",
  "kg": {
    "nodes": [...],  # Climate tech companies, investors
    "edges": [...]   # Funding relationships
  }
}

# Session 2: AI investment tracking
{
  "session_id": "ai_investments_002",
  "kg": {
    "nodes": [...],  # AI startups, VCs
    "edges": [...]   # Investment timelines
  }
}
```

In **discuss mode**, select which KG to query via `session_id`.

---

## UI Design Mockup

```
┌─────────────────────────────────────────────────┐
│ Agentic Knowledge Graph Chat                    │
├─────────────────────────────────────────────────┤
│                                                  │
│  Mode: [🔬 Research] [💬 Discuss] ← Toggle      │
│                                                  │
│  Knowledge Graph: [Climate Tech Research ▼]     │
│                  ↑ Only shown in discuss mode   │
│                                                  │
├─────────────────────────────────────────────────┤
│                                                  │
│  Chat Messages:                                  │
│                                                  │
│  User: What do we know about OpenAI?            │
│                                                  │
│  Agent: Based on the knowledge graph:            │
│         - OpenAI (Organization)                  │
│         - 5 investors connected                  │
│         - Timeline: 2019-2023                    │
│         - Latest: $10B from Microsoft (2023)     │
│                                                  │
│  [Type your message...]                          │
│                                                  │
└─────────────────────────────────────────────────┘
```

---

## API Endpoint Updates

### Current Endpoint

```python
# app/routes/chat.py

class ChatRequest(BaseModel):
    session_id: str = "default"
    messages: List[Message] = Field(default_factory=list)
    tools: Optional[List[str]] = None
    intent: Optional[str] = None  # ← Use this for mode!

@router.post("/chat")
async def chat(req: ChatRequest):
    # Route based on intent
    if req.intent == "discuss":
        # Use KGDiscussionAgent
        pass
    else:
        # Use WebSearchResearchAgent (default)
        pass
```

### Usage from UI

```javascript
// Research mode
const response = await fetch('/chat', {
  method: 'POST',
  body: JSON.stringify({
    session_id: currentSession,
    messages: [{role: 'user', content: userQuery}],
    intent: 'research',
    tools: ['web_search']
  })
});

// Discuss mode
const response = await fetch('/chat', {
  method: 'POST',
  body: JSON.stringify({
    session_id: selectedKG,  // User chooses which KG
    messages: [{role: 'user', content: userQuery}],
    intent: 'discuss'
    // No tools needed for discuss mode
  })
});
```

---

## Testing

### Test Research Mode

```bash
cd apps/api
source .venv/bin/activate
python test_autonomous_agent.py
# Runs research mode, builds KG
```

### Test Discuss Mode

```python
from app.services.agents import KGDiscussionAgent

agent = KGDiscussionAgent()

result = await agent._execute(
    session_id="test_session",
    messages=[
        {"role": "user", "content": "What do we know about Microsoft?"}
    ],
    context={}
)

print(result.data["answer"])
# Based on what I know from the knowledge graph:
#
# **Microsoft:**
# - Found entity: microsoft (Organization) | Connected nodes: 3 | Relationships: 2
# - Relationships: INVESTED_IN (2)
```

---

## Benefits

### Separation of Concerns ✅
- Research agent focuses on discovery
- Discussion agent focuses on retrieval
- No confusion about what mode we're in

### Explicit Control ✅
- User chooses mode via UI toggle
- No auto-detection guessing wrong
- Clear UX for different behaviors

### Performance ✅
- Discuss mode is **much faster** (no web searches)
- Discuss mode is **much cheaper** (no API calls)
- Research mode builds knowledge incrementally

### Multi-KG Support ✅
- Each session = separate knowledge graph
- Switch between KGs in discuss mode
- Organize knowledge by project/topic

---

## Implementation Status

✅ **1. Orchestrator routing** - COMPLETE (see MODE_SWITCHING_INTEGRATION.md)
   - Routes to WebSearchResearchAgent when intent="research"
   - Routes to KGDiscussionAgent when intent="discuss"
   - Validated with test_mode_switching.py

⏳ **2. Frontend UI integration** - TODO
   - Add toggle button for Research vs Discuss mode
   - Add KG selector dropdown
   - Wire UI to send `intent` parameter

⏳ **3. KG Management** - TODO
   - List available KGs (session IDs)
   - User-friendly KG naming
   - KG export/import functionality

---

## Summary

✅ **Two distinct agents with clear roles**
✅ **UI toggle for explicit mode selection**
✅ **Session-based KG isolation**
✅ **Query tools for efficient KG access**

The foundation is complete - now it's ready for frontend integration!
