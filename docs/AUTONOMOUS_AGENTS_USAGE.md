# Autonomous Agents - Usage Guide

**Status**: ✅ Implemented (2025-10-06)

This guide explains how to use the new autonomous agent architecture where agents have their own LLM clients and extract knowledge inline during research.

---

## Quick Start

### 1. Configure Settings

Add overrides to your `config/local.yaml`:

```yaml
agent:
  model: gemini-2.5-flash            # Cost-efficient for agent tasks
  thinking_budget: -1                # Dynamic thinking (recommended)
llm:
  provider: gemini
  gemini_api_key: your_key_here
  gemini_model: gemini-2.5-flash     # For orchestrator planning
```

### 2. Test Standalone Agent

```bash
cd apps/api
source .venv/bin/activate
python test_autonomous_agent.py
```

This runs the autonomous `WebSearchResearchAgent` and validates inline knowledge extraction.

### 3. Use in Your Code

```python
from app.services.agents import WebSearchResearchAgent

# Create autonomous agent
agent = WebSearchResearchAgent(enable_memory=True)

# Run autonomous research (agent will search, reason, extract)
result = await agent.research(
    session_id="my_session_123",
    task="Find recent climate tech funding news",
    context={"k": 5}  # Number of search results
)

# Check results
print(f"Findings: {result.data['findings']}")
print(f"Entities extracted: {result.data['entities_extracted']}")
print(f"Tool calls: {result.data['tool_calls']}")
```

---

## Architecture Overview

### Before (Tool Wrapper)
```
Orchestrator → WebSearchAgent (no LLM) → Returns search results
                                       ↓
                            Final response extracts knowledge
```

**Problems:**
- All intelligence in orchestrator (expensive Pro model)
- Knowledge extraction duplicated in final response
- Agents can't reason about sources

### After (Autonomous)
```
Orchestrator (Pro) → WebSearchResearchAgent (Flash)
                            ↓
                   Searches + Reasons + Extracts inline
                            ↓
                   Knowledge graph updated during research!
                            ↓
                   Final response only synthesizes
```

**Benefits:**
- Agents reason about sources with their own LLM
- Knowledge extracted inline via `extract_knowledge()` function calls
- Cheaper Flash model does extraction (~$0.01/1M tokens)
- No duplicate extraction in final response

---

## How Autonomous Agents Work

### 1. Agent Initialization

```python
from app.services.agents import WebSearchResearchAgent

agent = WebSearchResearchAgent(
    model="gemini-2.5-flash",  # Optional, uses AGENT_MODEL env var
    enable_memory=True         # Enable intrinsic learning
)
```

**What happens:**
- Agent gets its own Gemini Flash LLM client
- System prompt loaded (defines expertise and behavior)
- Memory initialized (learns from past executions)
- Tools registered (`extract_knowledge`, etc.)

### 2. Autonomous Research

```python
result = await agent.research(
    session_id="session_id",
    task="Research task description",
    context={"k": 5, "cache_stats": {...}}
)
```

**Research flow:**

1. **Gather Context** (`_gather_context`)
   - Agent searches web via Tavily/Brave
   - Checks URLCache to avoid duplicates
   - Formats results for LLM

2. **Build Agent Prompt** (`_build_agent_context`)
   - System prompt (role, expertise, guidelines)
   - Intrinsic memory (learned strategies)
   - Current task + research context

3. **Stream with Tools** (`_stream_with_tools`)
   - Agent LLM streams response
   - **Function calling enabled** ✨
   - Agent calls `extract_knowledge()` inline
   - Knowledge graph updated during streaming!

4. **Return Results**
   - Findings (text synthesis)
   - Tool calls (extractions made)
   - Metadata (extraction count, timing)

### 3. Knowledge Extraction (Inline)

**Key difference:** Agents extract knowledge **during research**, not after!

```python
# Agent's internal function call during streaming:
extract_knowledge(
    source_entity="Acme Corp",
    target_entity="Venture Capital Fund",
    relationship="RECEIVED_FUNDING_FROM",
    confidence=0.9,
    source_url="https://techcrunch.com/...",
    source_name="TechCrunch"
)
```

**This happens automatically** as the agent reasons about sources. No need for explicit extraction in final response!

---

## System Prompts

### WebSearchResearchAgent

**Expertise:**
- Business intelligence
- Technology news
- Funding rounds and acquisitions
- Source credibility assessment

**Credibility Guidelines:**
- 1.0: Official documents, SEC filings
- 0.9: Major news (Reuters, Bloomberg)
- 0.8: Industry pubs (TechCrunch)
- 0.7: General news
- 0.6: Social media
- 0.5: User statements

**Key Behaviors:**
- Use `extract_knowledge()` immediately when discovering relationships
- Cross-reference multiple sources
- Include temporal information
- Be specific with relationship types
- Quality over quantity

Full prompt: `apps/api/app/services/agents/web_search_research_agent.py:53`

---

## Intrinsic Memory

Agents learn from their own executions via **intrinsic memory** (arXiv:2508.08997v1).

### Memory Schema (WebSearchResearchAgent)

```python
{
    "agent_role": "Web Search Research Agent",
    "successful_search_patterns": [
        {"query": "...", "results_quality": 0.9}
    ],
    "reliable_sources": [
        {"domain": "techcrunch.com", "credibility": 0.9}
    ],
    "extraction_quality": {
        "precision": 0.85,
        "duplicates_created": 2
    },
    "learned_heuristics": [
        "Always check cache before searching"
    ]
}
```

### How Memory Works

1. **After each execution**, agent's memory is updated:
   ```python
   await agent.update_memory_from_result(result, llm_client)
   ```

2. **LLM analyzes** agent's own output and updates memory:
   - What worked well or failed?
   - New patterns discovered?
   - Strategies to improve?

3. **Next execution**, memory is included in context:
   - Agent sees its learned strategies
   - Applies past lessons
   - Avoids previous mistakes

---

## Cost Analysis

### Per 3-Iteration Research Query

**Before (Tool Wrapper):**
- Orchestrator planning: 3 × $0.03 = $0.09
- Orchestrator verification: 3 × $0.03 = $0.09
- **Final extraction (Pro)**: $0.05
- **Total: ~$0.25**

**After (Autonomous):**
- Orchestrator planning: 3 × $0.03 = $0.09
- **Agent research (Flash, 10 calls)**: 10 × $0.001 = $0.01 ✨
- Orchestrator verification: 3 × $0.03 = $0.09
- Final synthesis: $0.02
- **Total: ~$0.21** (16% cheaper + better quality)

**Real savings:**
- Flash extraction is 97% cheaper than Pro
- Higher precision → fewer duplicate nodes
- Better context → less rework

---

## Creating New Autonomous Agents

### Example: FinancialResearchAgent

```python
from app.services.agents.base_research_agent import BaseResearchAgent

class FinancialResearchAgent(BaseResearchAgent):
    """Autonomous agent for financial research (SEC filings, earnings)."""

    def __init__(self, model=None, enable_memory=True):
        super().__init__(
            agent_name="financial_research",
            model=model,
            enable_memory=enable_memory
        )

    def get_system_prompt(self) -> str:
        return """You are a Financial Research Agent specializing in
        SEC filings, earnings reports, and quantitative analysis.

        When you discover financial relationships, use extract_knowledge()
        immediately with high precision..."""

    def get_memory_template(self) -> Dict[str, Any]:
        return {
            "agent_role": "Financial Research Agent",
            "successful_queries": [],
            "reliable_data_sources": [],
            # ...
        }

    async def _gather_context(self, session_id, task, context):
        # Custom logic: fetch SEC filings, parse 10-Ks, etc.
        # Return formatted context for LLM
        pass
```

**Then use it:**

```python
from app.services.agents import FinancialResearchAgent

agent = FinancialResearchAgent()
result = await agent.research(
    session_id="fin_001",
    task="Analyze Apple's latest 10-K filing",
    context={"filing_type": "10-K"}
)
```

---

## Testing

### Unit Test (Standalone Agent)

```bash
python test_autonomous_agent.py
```

**Validates:**
- Agent initialization
- Web search integration
- Inline knowledge extraction
- KG population
- Memory updates

### Integration Test (Full Orchestrator)

```python
from app.services.iterative_orchestrator import IterativeOrchestrator

orch = IterativeOrchestrator()
answer, events = await orch.handle(
    session_id="test_123",
    messages=[{"role": "user", "content": "Latest climate tech funding?"}],
    tools=["web_search"],
    intent="search"
)
```

**Validates:**
- Orchestrator → Agent delegation
- Multi-iteration research
- Planning and verification
- Final synthesis (no extraction)

---

## Troubleshooting

### "No entities extracted"

**Check:**
1. `GEMINI_API_KEY` is valid
2. `AGENT_MODEL` is set (default: `gemini-2.5-flash`)
3. Function calling is enabled in LLM client
4. Search provider is configured (Tavily/Brave)

### "Agent failing to search"

**Check:**
1. `TAVILY_API_KEY` or `BRAVE_API_KEY` is set
2. Search quota not exceeded
3. URLCache not blocking all results

### "Memory not persisting"

**Check:**
1. Memory store is configured
2. Session ID is consistent
3. `enable_memory=True` when creating agent

---

## References

- **Base class**: `app/services/agents/base_research_agent.py`
- **Web agent**: `app/services/agents/web_search_research_agent.py`
- **Orchestrator**: `app/services/iterative_orchestrator.py`
- **Test script**: `apps/api/test_autonomous_agent.py`
- **Memory schemas**: `app/services/memory/schemas.py`
- **Architecture doc**: `docs/AUTONOMOUS_AGENTS.md`

---

## Next Steps

1. ✅ Test with real Gemini API
2. ⏳ Add `FinancialResearchAgent` for SEC filings
3. ⏳ Add `ScientificResearchAgent` for papers
4. ⏳ Implement agent registry with capability matching
5. ⏳ Enable parallel agent execution

**The foundation is complete!** You can now build domain-specific autonomous agents that reason, research, and extract knowledge inline. 🎉
