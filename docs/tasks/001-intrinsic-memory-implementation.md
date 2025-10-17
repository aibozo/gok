# Task 001: Implement Intrinsic Memory System for Multi-Agent Architecture

**Status**: 🟡 Planned
**Priority**: HIGH
**Estimated Effort**: Large (3-5 days)
**Research Basis**: [Intrinsic Memory Agents (arXiv:2508.08997v1)](../2508.08997v1.pdf)

## Executive Summary

Implement agent-specific persistent memory system based on the Intrinsic Memory Agents paper. This addresses critical limitations in our current multi-agent architecture where agents have no memory of past interactions, leading to:
- Repeated mistakes and redundant work
- Loss of learned patterns (e.g., which queries work best for web search)
- No entity disambiguation history (KnowledgeAgent keeps re-deduplicating same entities)
- Inability to improve over time

**Expected Impact**: 38.6% improvement in task quality with highest token efficiency (based on paper's PDDL benchmark results).

## Background Research

### Paper Key Findings

From "Intrinsic Memory Agents: Heterogeneous Multi-Agent LLM Systems through Structured Contextual Memory":

1. **Problem**: Multi-agent systems face context window limitations that cause:
   - Perspective inconsistency
   - Forgetting key requirements
   - Procedural drift
   - Role degradation

2. **Solution**: Three-part approach:
   - **Structured Memory Templates**: Predefined JSON schemas aligned with agent roles
   - **Intrinsic Updates**: Memory derived from agent's own outputs, not external summarization
   - **Agent-Specific Storage**: Each agent maintains independent, heterogeneous memory

3. **Results**:
   - PDDL tasks: 38.6% better than MetaGPT baseline
   - Token efficiency: 5.933×10⁻⁷ (best among all approaches)
   - Trade-off: +32% tokens but maintains same conversation turn count
   - Data pipeline case study: improvements across all 5 metrics (scalability, reliability, usability, cost-effectiveness, documentation)

### Current Architecture Gaps

**WebSearchAgent**: No memory of:
- Successful query patterns
- Document relevance signals
- Failed search strategies
- Query reformulation patterns

**KnowledgeAgent**: No memory of:
- Entity disambiguation decisions (keeps asking: "Is Apple the company or fruit?")
- Deduplication rationale
- Confidence scoring patterns
- Previous extraction quality signals

**Orchestrator**: No memory of:
- Agent collaboration patterns
- Task decomposition strategies
- Conflict resolution history

## Architecture Design

### 1. Memory Schema Definition

Each agent gets a structured memory template stored as JSON:

```python
# apps/api/app/services/agents/memory_templates.py

WEBSEARCH_AGENT_MEMORY = {
    "agent_role": "WebSearchAgent",
    "domain_expertise": "offline document retrieval and query optimization",

    "search_patterns": {
        "successful_queries": [],
        "failed_queries": [],
        "query_reformulations": {}
    },

    "document_signals": {
        "high_relevance_docs": [],
        "low_relevance_docs": [],
        "relevance_patterns": {}
    },

    "performance_history": {
        "average_chunks_returned": 0.0,
        "empty_result_count": 0,
        "quota_exceeded_count": 0
    },

    "learned_strategies": []
}

KNOWLEDGE_AGENT_MEMORY = {
    "agent_role": "KnowledgeAgent",
    "domain_expertise": "entity extraction, disambiguation, and graph construction",

    "entity_disambiguation": {
        "resolved_entities": {},
        "ambiguous_cases": [],
        "disambiguation_patterns": {}
    },

    "deduplication_history": {
        "merged_entities": [],
        "merge_rationale": {},
        "similarity_thresholds": {}
    },

    "extraction_quality": {
        "high_confidence_extractions": [],
        "low_confidence_patterns": [],
        "validation_failures": []
    },

    "graph_insights": {
        "common_relationship_types": {},
        "entity_type_distributions": {},
        "subgraph_patterns": []
    }
}

ORCHESTRATOR_MEMORY = {
    "agent_role": "Orchestrator",
    "domain_expertise": "multi-agent coordination and task decomposition",

    "task_decomposition": {
        "successful_patterns": [],
        "failed_patterns": [],
        "optimal_agent_sequences": []
    },

    "agent_collaboration": {
        "effective_combinations": [],
        "conflict_resolutions": [],
        "handoff_patterns": {}
    },

    "performance_metrics": {
        "average_turn_count": 0.0,
        "agent_utilization": {},
        "bottleneck_analysis": []
    }
}
```

### 2. Memory Infrastructure

```python
# apps/api/app/services/agents/memory.py

from typing import Dict, Any, Optional
from datetime import datetime
import json
import logging

logger = logging.getLogger(__name__)


class AgentMemory:
    """Structured memory for an agent with intrinsic update mechanism."""

    def __init__(self, template: Dict[str, Any], session_id: str):
        """Initialize memory from template.

        Args:
            template: JSON schema defining memory structure
            session_id: Session identifier for persistence
        """
        self.template = template
        self.session_id = session_id
        self.content = template.copy()
        self.update_count = 0
        self.last_updated = None

    async def update_intrinsically(
        self,
        agent_output: Dict[str, Any],
        llm_client
    ) -> None:
        """Update memory based on agent's own output.

        This implements the intrinsic update mechanism from the paper (Fig 2).
        Memory is updated by the agent's perspective, not external summarization.

        Args:
            agent_output: The agent's latest output/result
            llm_client: LLM instance for memory update reasoning
        """
        prompt = self._build_update_prompt(agent_output)

        try:
            updated_json = await llm_client.complete(prompt)
            new_content = json.loads(updated_json)

            # Validate structure matches template
            if self._validate_structure(new_content):
                self.content = new_content
                self.update_count += 1
                self.last_updated = datetime.utcnow()
                logger.info(
                    f"Memory updated for {self.content.get('agent_role')} "
                    f"(update #{self.update_count})"
                )
            else:
                logger.warning("Memory update failed validation, keeping old memory")

        except Exception as exc:
            logger.error(f"Memory update failed: {exc}", exc_info=True)

    def _build_update_prompt(self, agent_output: Dict[str, Any]) -> str:
        """Build prompt for intrinsic memory update (from paper Fig 2)."""
        return f"""You are maintaining the memory of an agent working as {self.content.get('agent_role')} in a multi-agent conversation.

Use the old memory and the newest output by the agent to populate and update the current memory JSON with factual information.

For context, old memory content:
{json.dumps(self.content, indent=2)}

Current output generated by the agent:
{json.dumps(agent_output, indent=2)}

Update the memory content to incorporate new information while preserving key historical context. The updated content should be:
- Concise and focused on information relevant to both the old memory and new output
- Aligned with the agent's role: {self.content.get('domain_expertise')}
- Structured to match the template (same keys, maintain schema)

Return ONLY valid JSON matching the original structure.
"""

    def _validate_structure(self, new_content: Dict[str, Any]) -> bool:
        """Ensure updated memory maintains template structure."""
        try:
            # Check top-level keys
            template_keys = set(self.template.keys())
            new_keys = set(new_content.keys())

            if template_keys != new_keys:
                logger.warning(
                    f"Memory structure mismatch. Expected {template_keys}, got {new_keys}"
                )
                return False

            return True
        except Exception:
            return False

    def get_context_summary(self, max_tokens: int = 500) -> str:
        """Get concise summary for context construction.

        Returns a string representation focusing on most relevant info.
        """
        # TODO: Implement intelligent summarization based on recency and importance
        return json.dumps(self.content, indent=2)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize for storage."""
        return {
            "content": self.content,
            "session_id": self.session_id,
            "update_count": self.update_count,
            "last_updated": self.last_updated.isoformat() if self.last_updated else None,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any], template: Dict[str, Any]) -> "AgentMemory":
        """Deserialize from storage."""
        memory = cls(template, data["session_id"])
        memory.content = data["content"]
        memory.update_count = data.get("update_count", 0)
        if data.get("last_updated"):
            memory.last_updated = datetime.fromisoformat(data["last_updated"])
        return memory
```

### 3. Update Agent Base Class

```python
# apps/api/app/services/agents/base.py

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import time
from .memory import AgentMemory


@dataclass
class AgentResult:
    """Result from an agent execution."""
    success: bool
    agent_name: str
    data: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    elapsed_ms: int = 0

    def to_event(self) -> Dict[str, Any]:
        """Convert to SSE event format for orchestrator."""
        return {
            "type": "agent",
            "name": self.agent_name,
            "success": self.success,
            "data": self.data,
            "metadata": self.metadata,
            "error": self.error,
            "elapsed_ms": self.elapsed_ms,
        }


class Agent(ABC):
    """Base class for all agents with intrinsic memory support."""

    def __init__(self, name: str, memory_template: Dict[str, Any]):
        self.name = name
        self.memory_template = memory_template
        self.memory: Optional[AgentMemory] = None

    def initialize_memory(self, session_id: str) -> None:
        """Initialize or load memory for this session."""
        # TODO: Check if memory exists in storage
        # For now, create fresh memory
        self.memory = AgentMemory(self.memory_template, session_id)

    @abstractmethod
    async def execute(
        self,
        session_id: str,
        messages: List[Dict[str, Any]],
        context: Optional[Dict[str, Any]] = None,
    ) -> AgentResult:
        """Execute the agent's task.

        Args:
            session_id: Current session identifier
            messages: Conversation history
            context: Optional context from orchestrator or other agents

        Returns:
            AgentResult with success status and data
        """
        pass

    async def execute_with_memory(
        self,
        session_id: str,
        messages: List[Dict[str, Any]],
        context: Optional[Dict[str, Any]] = None,
        llm_client = None,
    ) -> AgentResult:
        """Execute with memory initialization and update.

        This wraps the execute() call with memory management.
        """
        # Initialize memory if needed
        if self.memory is None:
            self.initialize_memory(session_id)

        # Add memory to context
        if context is None:
            context = {}
        context["agent_memory"] = self.memory.content

        # Execute agent task
        start = time.perf_counter()
        result = await self.execute(session_id, messages, context)
        result.elapsed_ms = int((time.perf_counter() - start) * 1000)

        # Update memory intrinsically if execution succeeded
        if result.success and llm_client:
            await self.memory.update_intrinsically(
                agent_output=result.data,
                llm_client=llm_client
            )

        return result
```

### 4. Context Construction Algorithm

Implement the priority ordering from Algorithm 1 (page 4 of paper):

```python
# apps/api/app/services/agents/context.py

def construct_agent_context(
    initial_task: str,
    agent_memory: Dict[str, Any],
    conversation_history: List[Dict[str, Any]],
    max_tokens: int = 4000
) -> List[Dict[str, Any]]:
    """Construct context with proper prioritization (Algorithm 1 from paper).

    Priority order:
    1. Initial task description (objective alignment)
    2. Agent's structured memory (role consistency)
    3. Most recent conversation turns (immediate context)

    Args:
        initial_task: The original task/query
        agent_memory: Agent's structured memory content
        conversation_history: Full conversation
        max_tokens: Maximum context window size

    Returns:
        Ordered list of context elements
    """
    context = []

    # 1. Always include initial task
    context.append({
        "role": "system",
        "content": f"TASK: {initial_task}"
    })

    # 2. Include agent memory (critical for role consistency)
    context.append({
        "role": "system",
        "content": f"YOUR MEMORY:\n{json.dumps(agent_memory, indent=2)}"
    })

    # 3. Add recent conversation turns until limit
    remaining_tokens = max_tokens - count_tokens(context)
    recent_turns = []

    for turn in reversed(conversation_history):
        turn_tokens = count_tokens([turn])
        if turn_tokens <= remaining_tokens:
            recent_turns.insert(0, turn)
            remaining_tokens -= turn_tokens
        else:
            break

    context.extend(recent_turns)

    return context


def count_tokens(messages: List[Dict[str, Any]]) -> int:
    """Rough token count estimation."""
    # Simple approximation: 4 chars ≈ 1 token
    total_chars = sum(len(str(m)) for m in messages)
    return total_chars // 4
```

## Implementation Plan

### Phase 1: Core Memory Infrastructure (Day 1-2)

**Files to create:**
- `apps/api/app/services/agents/memory.py` - AgentMemory class
- `apps/api/app/services/agents/memory_templates.py` - Template definitions
- `apps/api/app/services/agents/context.py` - Context construction

**Files to modify:**
- `apps/api/app/services/agents/base.py` - Add memory support to Agent class

**Tasks:**
- [ ] Implement AgentMemory class with intrinsic update mechanism
- [ ] Define memory templates for WebSearchAgent, KnowledgeAgent, Orchestrator
- [ ] Add memory initialization to Agent base class
- [ ] Implement context construction algorithm
- [ ] Add unit tests for memory update logic

### Phase 2: Agent Integration (Day 2-3)

**Files to modify:**
- `apps/api/app/services/agents/web_search_agent.py`
- `apps/api/app/services/agents/knowledge_agent.py`
- `apps/api/app/services/orchestrator.py`

**Tasks:**
- [ ] Update WebSearchAgent to use memory for query optimization
- [ ] Update KnowledgeAgent to use memory for disambiguation
- [ ] Update Orchestrator to initialize agent memories
- [ ] Wire memory updates into agent execution flow
- [ ] Add memory content to AgentResult metadata for debugging

### Phase 3: Persistence Layer (Day 3-4)

**Files to create:**
- `apps/api/app/services/memory_store.py` - Memory persistence

**Files to modify:**
- `apps/api/app/services/session_store.py` - Integrate with sessions

**Tasks:**
- [ ] Implement MemoryStore for saving/loading agent memories
- [ ] Add memory lifecycle to session management
- [ ] Support memory export/import for debugging
- [ ] Add memory versioning for rollback
- [ ] Implement memory cleanup policies (LRU, age-based)

### Phase 4: LLM Integration (Day 4)

**Files to modify:**
- `apps/api/app/services/llm.py` - Add memory-aware completion method

**Tasks:**
- [ ] Create `llm_complete_for_memory()` method with appropriate prompts
- [ ] Handle JSON parsing failures gracefully
- [ ] Add retry logic for malformed memory updates
- [ ] Support both Gemini and OpenAI backends

### Phase 5: Testing & Validation (Day 5)

**Files to create:**
- `apps/api/tests/test_agent_memory.py`
- `apps/api/tests/test_memory_integration.py`

**Tasks:**
- [ ] Unit tests for AgentMemory class
- [ ] Integration tests for memory-aware agents
- [ ] Test memory persistence across sessions
- [ ] Benchmark token usage before/after (expect +32%)
- [ ] Validate memory improves quality over multiple turns

## Testing Strategy

### Unit Tests

```python
# apps/api/tests/test_agent_memory.py

async def test_memory_initialization():
    """Memory initializes with template structure."""
    memory = AgentMemory(WEBSEARCH_AGENT_MEMORY, "test-session")
    assert memory.content["agent_role"] == "WebSearchAgent"
    assert "search_patterns" in memory.content

async def test_intrinsic_update():
    """Memory updates preserve structure."""
    memory = AgentMemory(WEBSEARCH_AGENT_MEMORY, "test-session")

    agent_output = {
        "chunks": ["doc1", "doc2"],
        "query": "neo4j integration",
        "success": True
    }

    # Mock LLM client
    mock_llm = MockLLM(return_value=memory.content)
    await memory.update_intrinsically(agent_output, mock_llm)

    assert memory.update_count == 1
    assert memory.last_updated is not None

async def test_memory_validation():
    """Invalid memory updates are rejected."""
    memory = AgentMemory(WEBSEARCH_AGENT_MEMORY, "test-session")

    # Mock LLM returns invalid structure
    invalid_memory = {"wrong": "structure"}
    mock_llm = MockLLM(return_value=invalid_memory)

    await memory.update_intrinsically({}, mock_llm)

    # Should keep old memory
    assert memory.content["agent_role"] == "WebSearchAgent"
```

### Integration Tests

```python
# apps/api/tests/test_memory_integration.py

async def test_websearch_learns_patterns():
    """WebSearchAgent improves queries over multiple calls."""
    agent = WebSearchAgent()
    agent.initialize_memory("test-session")

    # First search
    result1 = await agent.execute_with_memory(
        "test-session",
        [{"role": "user", "content": "neo4j"}],
        llm_client=get_llm()
    )

    # Second search with similar query
    result2 = await agent.execute_with_memory(
        "test-session",
        [{"role": "user", "content": "neo4j database"}],
        llm_client=get_llm()
    )

    # Memory should contain learned patterns
    assert len(agent.memory.content["search_patterns"]["successful_queries"]) > 0

async def test_knowledge_agent_disambiguation():
    """KnowledgeAgent remembers entity disambiguation decisions."""
    agent = KnowledgeAgent()
    agent.initialize_memory("test-session")

    # Extract "Apple" first time
    extraction1 = {
        "source_entity": "Apple",
        "target_entity": "iPhone",
        "relationship": "created"
    }

    result = await agent.execute_with_memory(
        "test-session",
        [],
        context={"extractions": [extraction1]},
        llm_client=get_llm()
    )

    # Check memory recorded the decision
    resolved = agent.memory.content["entity_disambiguation"]["resolved_entities"]
    assert "apple" in resolved
```

### Performance Benchmarks

```python
# apps/api/tests/test_memory_performance.py

async def test_token_usage_increase():
    """Memory increases tokens by ~32% (acceptable per paper)."""
    baseline_tokens = measure_tokens_without_memory()
    memory_tokens = measure_tokens_with_memory()

    increase_pct = (memory_tokens - baseline_tokens) / baseline_tokens * 100

    # Expect 25-40% increase per paper
    assert 25 <= increase_pct <= 40

async def test_conversation_turn_count():
    """Memory should NOT increase conversation turns."""
    baseline_turns = run_task_without_memory()
    memory_turns = run_task_with_memory()

    # Should be similar
    assert abs(memory_turns - baseline_turns) <= 2
```

## Success Metrics

### Quantitative
- [ ] Token efficiency ≥ baseline (measure reward per token)
- [ ] +32% token usage (acceptable per paper)
- [ ] No increase in conversation turn count
- [ ] Memory update latency < 500ms

### Qualitative
- [ ] Agents avoid repeating failed strategies
- [ ] Entity disambiguation consistency improves
- [ ] Search queries become more effective over time
- [ ] Better role adherence across long conversations

## Risks & Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Memory updates fail/corrupt | HIGH | Validation + keep old memory on failure |
| Token budget exceeded | MEDIUM | Implement memory summarization for old content |
| Memory drift from template | MEDIUM | Strict validation, periodic template reconciliation |
| LLM hallucinates memory | HIGH | Schema validation, reject invalid updates |
| Storage costs for persistence | LOW | Implement cleanup policies, compress old memories |

## Future Enhancements

### Memory Compression (Post-MVP)
When memory grows too large:
- Hierarchical summarization of old events
- Keep recent items at full detail
- Compress historical patterns

### Cross-Agent Memory Sharing (Post-MVP)
Allow agents to query each other's memories:
```python
# KnowledgeAgent queries WebSearchAgent's memory
relevant_searches = await orchestrator.query_agent_memory(
    agent="WebSearchAgent",
    query="successful queries about Neo4j"
)
```

### Memory Analytics Dashboard (Post-MVP)
Visualize:
- Memory growth over time
- Update frequency per agent
- Memory effectiveness correlation with task success

## References

- Paper: Intrinsic Memory Agents (arXiv:2508.08997v1)
- Code: See implementation in `apps/api/app/services/agents/`
- Tests: See `apps/api/tests/test_agent_memory.py`

## Questions for Review

1. Should memory be session-scoped or user-scoped?
2. How long should we retain memory? (30 days? indefinitely?)
3. Should we support memory "forking" for experimentation?
4. Do we need memory access controls (privacy)?
5. Should Orchestrator memory be separate from agent memories?
