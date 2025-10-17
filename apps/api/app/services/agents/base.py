"""Base Agent abstraction for the agentic KG system."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, TYPE_CHECKING
import time

if TYPE_CHECKING:
    from ..memory import AgentMemory


@dataclass
class AgentResult:
    """Result from an agent execution.

    Agents return structured results that can be passed to the orchestrator
    or other agents for further processing.
    """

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
    """Base class for all agents in the system.

    Agents are specialized components that perform specific tasks:
    - WebSearchAgent: searches documents and returns relevant chunks
    - KnowledgeAgent: extracts, deduplicates, and stores knowledge
    - SynthesisAgent: merges and reasons over extracted knowledge

    Each agent:
    - Has a unique name
    - Executes asynchronously
    - Returns an AgentResult
    - Emits telemetry events
    - Maintains optional intrinsic memory (based on arXiv:2508.08997v1)
    """

    def __init__(self, name: str, memory: Optional["AgentMemory"] = None):
        self.name = name
        self.memory = memory

    def set_memory(self, memory: "AgentMemory") -> None:
        """Set or update the agent's memory."""
        self.memory = memory

    def get_memory(self) -> Optional["AgentMemory"]:
        """Get the agent's current memory."""
        return self.memory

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

    async def _execute_with_timing(
        self,
        session_id: str,
        messages: List[Dict[str, Any]],
        context: Optional[Dict[str, Any]] = None,
    ) -> AgentResult:
        """Wrapper that adds timing to execute calls."""
        start = time.perf_counter()
        try:
            result = await self.execute(session_id, messages, context)
            result.elapsed_ms = int((time.perf_counter() - start) * 1000)
            return result
        except Exception as exc:
            elapsed = int((time.perf_counter() - start) * 1000)
            return AgentResult(
                success=False,
                agent_name=self.name,
                error=str(exc),
                elapsed_ms=elapsed,
            )

    async def update_memory_from_result(
        self,
        result: AgentResult,
        llm_client,
    ) -> None:
        """Update agent's intrinsic memory based on execution result.

        This implements the intrinsic update mechanism from arXiv:2508.08997v1.
        Agents learn from their own outputs to improve future performance.

        Args:
            result: The execution result to learn from
            llm_client: LLM client with complete() method for generating updates
        """
        if self.memory is None:
            return

        if result.success:
            await self.memory.update_intrinsically(
                agent_output=result.to_event(),
                llm_client=llm_client,
            )

    def get_memory_context(self, task_description: str) -> str:
        """Get memory context string for execution.

        Args:
            task_description: Description of the current task

        Returns:
            Formatted memory context string, or empty if no memory
        """
        if self.memory is None:
            return ""
        return self.memory.get_context_string(task_description)
