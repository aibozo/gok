# Autonomous Agent Architecture

**Status**: Design Phase
**Created**: 2025-10-06
**Purpose**: Refactor tool-wrapper agents into autonomous LLM-powered research agents

---

## Problem Statement

### Current Architecture Issues

**Current Implementation** (`app/services/agents/`):
- Agents are **tool wrappers** without LLM reasoning
- `WebSearchAgent` calls search APIs but has no context understanding
- `KnowledgeAgent` extracts knowledge but doesn't reason about what to extract
- All intelligence lives in `IterativeOrchestrator`
- Knowledge extraction happens in final response (expensive, duplicates)

**Problems**:
1. **No agent autonomy**: Agents can't reason about their tasks
2. **Expensive orchestrator calls**: All LLM reasoning uses Pro model
3. **Duplicate knowledge extraction**: Final response re-extracts what agents already saw
4. **No modularity**: Can't easily add domain-specific agents (financial, scientific)
5. **No agent-level tool calling**: Agents can't use function calls during execution

---

## Target Architecture

### 2-Tier Autonomous System

```
┌─────────────────────────────────────────────────────────┐
│            IterativeOrchestrator                        │
│         Model: Gemini 2.5 Pro / Flash                   │
│         Role: Strategic planning & verification         │
└────────────────┬────────────────────────────────────────┘
                 │
                 ├─── Delegates research tasks to agents
                 │
     ┌───────────┴───────────────┬────────────────────────┐
     ▼                           ▼                        ▼
┌─────────────────┐   ┌──────────────────────┐   ┌──────────────────┐
│ WebSearchAgent  │   │ FinancialAgent       │   │ ScientificAgent  │
│ Gemini 2.5      │   │ Gemini 2.5           │   │ Gemini 2.5       │
│ Flash           │   │ Flash                │   │ Flash            │
├─────────────────┤   ├──────────────────────┤   ├──────────────────┤
│ • System prompt │   │ • System prompt      │   │ • System prompt  │
│ • LLM client    │   │ • LLM client         │   │ • LLM client     │
│ • Tools:        │   │ • Tools:             │   │ • Tools:         │
│   - search      │   │   - search           │   │   - search       │
│   - extract_kg  │   │   - extract_kg       │   │   - extract_kg   │
│   - cache       │   │   - financial_parse  │   │   - paper_parse  │
└─────────────────┘   └──────────────────────┘   └──────────────────┘
```

**Key Principles**:
1. **Autonomous agents** with LLM reasoning
2. **Cheap workhorses** (Gemini 2.5 Flash at ~$0.01/1M tokens)
3. **Strategic orchestrator** (Gemini 2.5 Pro/Flash for planning)
4. **Agent-level knowledge extraction** via function calls
5. **Modular agent types** for different domains

---

## BaseResearchAgent Design

### Abstract Class Contract

```python
# app/services/agents/base_research_agent.py

from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional, AsyncIterator
from ..llm import LLMClient

class BaseResearchAgent(ABC):
    """Base class for autonomous research agents with LLM reasoning.

    Each agent has:
    - Its own LLM client (Gemini 2.5 Flash by default)
    - Domain-specific system prompt
    - Registered tools (search, extract_knowledge, etc.)
    - Intrinsic memory (optional)
    - Autonomous execution loop with function calling
    """

    def __init__(
        self,
        agent_name: str,
        model: str = "gemini-2.5-flash",
        enable_memory: bool = True,
    ):
        self.agent_name = agent_name
        self.llm_client = LLMClient(model=model)
        self.memory = AgentMemory(agent_name, self.get_memory_template()) if enable_memory else None
        self.tools = self._register_tools()

    @abstractmethod
    def get_system_prompt(self) -> str:
        """Return the agent's system prompt defining its role and expertise."""
        pass

    @abstractmethod
    def get_memory_template(self) -> Dict[str, Any]:
        """Return the memory schema template for this agent type."""
        pass

    @abstractmethod
    def _register_tools(self) -> List[str]:
        """Return list of tool names this agent can use."""
        pass

    async def research(
        self,
        task: str,
        context: Optional[Dict[str, Any]] = None,
    ) -> AgentResult:
        """Autonomous research execution with LLM reasoning and tool calling.

        Flow:
        1. Build agent context (system prompt + memory + task)
        2. Stream LLM response with function calling enabled
        3. Execute tools as LLM requests them (search, extract_knowledge)
        4. Return structured result with findings

        Args:
            task: Research task description from orchestrator
            context: Optional context (cached URLs, KG state, etc.)

        Returns:
            AgentResult with findings, tool calls, and metadata
        """
        pass

    async def _build_agent_context(self, task: str, context: Dict) -> str:
        """Build the full context for LLM including system prompt and memory."""
        system_prompt = self.get_system_prompt()
        memory_context = self.memory.get_context_string(task) if self.memory else ""

        return f"""## Agent Role
{system_prompt}

{memory_context}

## Current Task
{task}

## Research Context
{json.dumps(context, indent=2)}

Conduct research autonomously. Use available tools to gather information and extract knowledge.
When you discover important entities and relationships, use extract_knowledge to build the knowledge graph.
"""
```

---

## Concrete Agent Implementations

### 1. WebSearchResearchAgent

**Purpose**: General web/news research for business entities, funding, trends

**System Prompt**:
```
You are a Web Search Research Agent specializing in business intelligence and technology news.

Your expertise:
- Finding recent news about companies, investments, and funding rounds
- Identifying key entities: companies, investors, people, products
- Extracting structured relationships: funding, partnerships, acquisitions
- Assessing source credibility and recency

When researching:
1. Use search() to find authoritative sources
2. Cross-reference multiple sources for accuracy
3. Use extract_knowledge() for important findings:
   - Companies and their descriptions
   - Investors and investment firms
   - Funding rounds with amounts
   - Key people and their roles
   - Relationships (FUNDED_BY, PARTNERED_WITH, ACQUIRED, etc.)

Focus on quality over quantity. Extract only well-supported facts.
```

**Tools**: `["search", "extract_knowledge", "url_cache"]`

**Memory Template**:
```python
WEBSEARCH_RESEARCH_AGENT_MEMORY = {
    "agent_role": "Web Search Research Agent",
    "domain_expertise": "Business intelligence, technology news, funding research",
    "successful_search_patterns": [],
    "reliable_sources": [],
    "extraction_quality": {
        "precision": 0.0,
        "recall": 0.0,
        "duplicates_created": 0,
    },
    "learned_heuristics": [],
}
```

---

### 2. FinancialResearchAgent (Future)

**Purpose**: Deep financial analysis, SEC filings, earnings reports

**System Prompt**:
```
You are a Financial Research Agent specializing in quantitative analysis and regulatory filings.

Your expertise:
- Parsing SEC filings (10-K, 10-Q, 8-K)
- Extracting financial metrics and ratios
- Identifying material events and risk factors
- Building multi-dimensional financial relationships

When researching:
1. Use search() to find SEC filings and financial reports
2. Use financial_parse() to extract structured metrics
3. Use extract_knowledge() to create:
   - Companies with financial_metrics properties
   - REPORTED_REVENUE, RAISED_CAPITAL relationships
   - Risk factors and material events
   - Multi-dimensional edges (amount, date, confidence)

Maintain strict accuracy. Financial data must be verifiable.
```

**Tools**: `["search", "financial_parse", "extract_knowledge"]`

---

### 3. ScientificResearchAgent (Future)

**Purpose**: Scientific paper analysis, citation graphs, research trends

**System Prompt**:
```
You are a Scientific Research Agent specializing in academic literature and citation analysis.

Your expertise:
- Analyzing scientific papers and preprints
- Extracting research findings and methodologies
- Building citation networks
- Identifying research trends and breakthrough work

When researching:
1. Use search() to find papers (arXiv, PubMed, Google Scholar)
2. Use paper_parse() to extract structured content
3. Use extract_knowledge() to create:
   - Papers with abstracts and findings
   - Authors and institutions
   - CITED_BY, BUILDS_UPON relationships
   - Research topics and methodologies

Prioritize peer-reviewed sources. Note preprint status when applicable.
```

**Tools**: `["search", "paper_parse", "extract_knowledge"]`

---

## Knowledge Extraction Workflow

### Agent-Level Extraction (NEW)

```python
async def research(self, task: str, context: Dict) -> AgentResult:
    """Autonomous research with inline knowledge extraction."""

    # Build context with system prompt
    agent_context = await self._build_agent_context(task, context)

    findings = []
    tool_calls = []

    # Stream LLM response with function calling enabled
    async for chunk in self.llm_client.stream(
        prompt=agent_context,
        enable_tools=True,  # ✨ Key: Enable function calling
        tools=self.tools,   # Registered tools for this agent
    ):
        if chunk.get("type") == "tool_call":
            # LLM requested a tool call (e.g., extract_knowledge)
            tool_result = await self._execute_tool(chunk)
            tool_calls.append(tool_result)

            # ✨ Knowledge extraction happens here, not in orchestrator!
            if chunk.get("tool") == "extract_knowledge":
                # Graph store updated directly by agent
                findings.append(tool_result.get("entities"))

        elif chunk.get("type") == "content":
            # Normal text response
            findings.append(chunk.get("text"))

    return AgentResult(
        agent_name=self.agent_name,
        success=True,
        data={
            "findings": findings,
            "tool_calls": tool_calls,
            "entities_extracted": len([t for t in tool_calls if t["tool"] == "extract_knowledge"]),
        },
    )
```

**Benefits**:
1. **No duplicate extraction**: Agent extracts while researching
2. **Cheaper**: Flash model does extraction, not Pro orchestrator
3. **Better context**: Agent has full source context when extracting
4. **Less duplicates**: Agent can check URLCache and existing KG before extracting

---

## Orchestrator Delegation Pattern

### Updated IterativeOrchestrator

```python
class IterativeOrchestrator:
    """Strategic orchestrator delegating to autonomous agents."""

    def __init__(self):
        self.llm_client = LLMClient(model="gemini-2.5-pro")  # Strategic planning

        # Register autonomous agents
        self.agents = {
            "web_search": WebSearchResearchAgent(),
            "financial": FinancialResearchAgent(),
            "scientific": ScientificResearchAgent(),
        }

    async def stream(self, session_id: str, messages: List[dict]) -> AsyncIterator:
        """Iterative research with agent delegation."""

        for iteration in range(self.max_iterations):
            # Phase 1: Strategic Planning (Pro model)
            plan = await self._plan_search_strategy(query, iteration, kg_state)

            # Phase 2: Delegate to Agents (Flash models)
            for task in plan["research_tasks"]:
                agent_type = task["agent_type"]  # "web_search", "financial", etc.
                agent = self.agents[agent_type]

                # ✨ Agent does autonomous research with own LLM + tools
                result = await agent.research(
                    task=task["description"],
                    context={
                        "cached_urls": url_cache.get_stats(),
                        "kg_entities": kg.get_entity_count(),
                    },
                )

                # Agent already extracted knowledge via function calls!
                # No need for orchestrator to re-extract

                yield self._emit_agent_result(result)

            # Phase 3: Verification (Pro model)
            assessment = await self._assess_completeness(query, kg_state)

            if assessment["completeness_score"] >= self.threshold:
                break

        # Phase 4: Final Synthesis (Pro model)
        # Just synthesize findings, no extraction needed
        answer = await self._synthesize_answer(query, agent_results)
        yield answer
```

**Key Changes**:
1. Orchestrator delegates to autonomous agents
2. Agents do their own LLM reasoning and extraction
3. Orchestrator only does strategic planning and synthesis
4. Pro model used sparingly, Flash does heavy lifting

---

## Cost Analysis

### Before (Current)

```
Climate tech research query (3 iterations):
- Planning (3x Pro calls): 3 × $0.03 = $0.09
- Verification (3x Pro calls): 3 × $0.03 = $0.09
- Final response with extraction (1x Pro call): $0.05
- Search API calls: $0.02

Total: ~$0.25 per query
```

### After (Autonomous Agents)

```
Climate tech research query (3 iterations):
- Planning (3x Pro calls): 3 × $0.03 = $0.09
- Agent research (10x Flash calls): 10 × $0.001 = $0.01  ✨ 97% cheaper
- Verification (3x Pro calls): 3 × $0.03 = $0.09
- Final synthesis (1x Pro call): $0.02
- Search API calls: $0.02

Total: ~$0.23 per query (8% savings)

BUT with better quality:
- Less duplicate extraction → less dedup cost
- Better context → higher precision
- Modular agents → domain optimization
```

**Real Savings**:
- Reduced duplicate nodes → less graph traversal cost
- Higher quality extraction → better answers
- Modular optimization per domain

---

## Migration Strategy

### Phase 1: Foundation (1-2 days)
1. ✅ Create `BaseResearchAgent` abstract class
2. ✅ Implement LLM integration per agent
3. ✅ Test tool registration and function calling

### Phase 2: WebSearchAgent Refactor (1-2 days)
4. ✅ Implement `WebSearchResearchAgent` with system prompt
5. ✅ Wire `extract_knowledge` into agent execution
6. ✅ Test autonomous research loop

### Phase 3: Orchestrator Integration (1 day)
7. ✅ Update `IterativeOrchestrator` for agent delegation
8. ✅ Remove extraction from final response prompt
9. ✅ Test E2E with autonomous agents

### Phase 4: Validation (1 day)
10. ✅ Run comprehensive E2E test
11. ✅ Verify knowledge graph quality
12. ✅ Validate cost reduction

### Phase 5: Future Agents (Optional)
13. ⏳ Implement `FinancialResearchAgent`
14. ⏳ Implement `ScientificResearchAgent`
15. ⏳ Add domain-specific tools

**Total Effort**: 4-6 days for core refactor

---

## Success Criteria

### Functional Requirements
- ✅ Agents autonomously reason about tasks
- ✅ Agents call `extract_knowledge` during execution
- ✅ Knowledge graph populated without orchestrator extraction
- ✅ E2E test passes with ≥0.6 completeness score

### Quality Requirements
- ✅ Fewer duplicate nodes (measure dedup rate)
- ✅ Higher extraction precision (fewer hallucinated entities)
- ✅ Better source attribution (agents cite sources)

### Performance Requirements
- ✅ Total cost ≤ current architecture
- ✅ Agent research completes in <30s per task
- ✅ No degradation in answer quality

---

## Open Questions

1. **Memory persistence**: Should agent memories persist across sessions?
   - Pros: Agents learn over time
   - Cons: Memory drift, storage cost
   - Decision: ?

2. **Agent selection**: How does orchestrator choose agent type?
   - Option A: Explicit in planning ("use web_search agent")
   - Option B: Agent registry with capability matching
   - Decision: ?

3. **Tool sharing**: Should all agents share core tools or be isolated?
   - Current: All agents get `extract_knowledge`
   - Alternative: Domain-specific extraction tools
   - Decision: ?

4. **Error handling**: What if agent extraction fails mid-stream?
   - Retry? Skip? Fallback to orchestrator?
   - Decision: ?

---

## References

- `app/services/agents/base.py` - Current base class (minimal)
- `app/services/llm.py:293-390` - Function calling implementation
- `app/services/tools/knowledge_extract.py` - Knowledge extraction tool
- `docs/IMPLEMENTATION_STATUS.md` - Current state
- `AGENTS.md` - Project memory
