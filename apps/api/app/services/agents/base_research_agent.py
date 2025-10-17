"""Base class for autonomous research agents with LLM reasoning.

This implements the autonomous agent architecture where agents have their own
LLM clients and can reason about tasks, execute tools, and extract knowledge
inline during research (not in final orchestrator response).
"""

import asyncio
import json
import logging
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, AsyncIterator, Dict, List, Optional

from .base import AgentResult
from ...config_loader import CONFIG
from ..llm import _gemini_client
from ..tools.tool_definitions import get_available_tools
from ..tools import tool_context

if TYPE_CHECKING:
    from ..memory import AgentMemory

logger = logging.getLogger(__name__)


class BaseResearchAgent(ABC):
    """Base class for autonomous research agents with LLM reasoning.

    Each agent has:
    - Its own LLM client (Gemini 2.5 Flash by default)
    - Domain-specific system prompt
    - Registered tools (search, extract_knowledge, etc.)
    - Intrinsic memory (optional)
    - Autonomous execution loop with function calling

    Architecture:
    - Orchestrator (Gemini Pro) delegates research tasks to agents
    - Agents (Gemini Flash) autonomously research and extract knowledge
    - Knowledge extraction happens inline via function calls, not in final response
    """

    def __init__(
        self,
        agent_name: str,
        model: str = None,
        enable_memory: bool = True,
    ):
        """Initialize autonomous research agent.

        Args:
            agent_name: Unique name for this agent (e.g., "web_search", "financial")
            model: LLM model to use (default: config.agent.model)
            enable_memory: Whether to enable intrinsic memory for this agent
        """
        self.agent_name = agent_name
        self.model = model or CONFIG.agent.model

        # LLM client (lazy loaded)
        self._client = None
        self._types = None

        # Memory
        self.memory: Optional["AgentMemory"] = None
        if enable_memory:
            from ..memory import AgentMemory
            memory_template = self.get_memory_template()
            if memory_template:
                self.memory = AgentMemory(
                    agent_name=agent_name,
                    template=memory_template
                )

        # Thinking budget
        try:
            self.thinking_budget = int(CONFIG.agent.thinking_budget)
        except (TypeError, ValueError):
            self.thinking_budget = -1

    def _get_llm_client(self):
        """Lazy load Gemini client."""
        if self._client is None:
            self._client, self._types = _gemini_client()
        return self._client, self._types

    @abstractmethod
    def get_system_prompt(self) -> str:
        """Return the agent's system prompt defining its role and expertise.

        This should include:
        - Agent's domain expertise
        - What kinds of knowledge to extract
        - How to assess source credibility
        - When to use extract_knowledge tool

        Example:
            You are a Web Search Research Agent specializing in business intelligence.

            Your expertise:
            - Finding recent news about companies and investments
            - Identifying key entities and relationships
            - Extracting structured knowledge via extract_knowledge()

            When you discover important relationships, use extract_knowledge() immediately.
        """
        pass

    @abstractmethod
    def get_memory_template(self) -> Optional[Dict[str, Any]]:
        """Return the memory schema template for this agent type.

        Should define the structure of this agent's intrinsic memory.
        Return None to disable memory for this agent.

        Example:
            {
                "agent_role": "Web Search Research Agent",
                "domain_expertise": "Business intelligence, funding research",
                "successful_search_patterns": [],
                "reliable_sources": [],
                "learned_heuristics": [],
            }
        """
        pass

    @abstractmethod
    async def _gather_context(
        self,
        session_id: str,
        task: str,
        context: Dict[str, Any]
    ) -> str:
        """Gather domain-specific context for the research task.

        This is where agent-specific logic lives (e.g., WebSearchAgent searches,
        FinancialAgent fetches SEC filings, etc.).

        Args:
            session_id: Session identifier
            task: Research task description
            context: Additional context from orchestrator

        Returns:
            Formatted context string to include in LLM prompt
        """
        pass

    async def research(
        self,
        session_id: str,
        task: str,
        context: Optional[Dict[str, Any]] = None,
    ) -> AgentResult:
        """Autonomous research execution with LLM reasoning and inline tool calling.

        This is the main entry point. The agent:
        1. Gathers domain-specific context (via _gather_context)
        2. Builds agent context (system prompt + memory + task)
        3. Streams LLM response with function calling enabled
        4. Executes tools as LLM requests them (search, extract_knowledge)
        5. Returns structured result with findings

        Knowledge extraction happens inline during streaming, not in orchestrator!

        Args:
            session_id: Session identifier
            task: Research task description from orchestrator
            context: Optional context (cached URLs, KG state, etc.)

        Returns:
            AgentResult with findings, tool calls, and metadata
        """
        context = context or {}

        tool_tokens = tool_context.set_tool_context(
            context.get("session_id"),
            context.get("graph_id"),
        )

        try:
            # Step 1: Gather domain-specific context
            domain_context = await self._gather_context(session_id, task, context)

            # Step 2: Build full agent context
            agent_prompt = await self._build_agent_context(task, domain_context, context)

            # Step 3: Stream LLM response with function calling
            findings = []
            tool_calls = []
            extraction_count = 0

            async for chunk in self._stream_with_tools(agent_prompt):
                chunk_type = chunk.get("type")

                if chunk_type == "text":
                    # Normal text response
                    findings.append(chunk.get("content", ""))

                elif chunk_type == "tool_call":
                    # LLM requested a tool call
                    tool_result = chunk.get("result", {})
                    tool_calls.append({
                        "tool": chunk.get("tool_name"),
                        "args": chunk.get("args"),
                        "result": tool_result,
                    })

                    # Track knowledge extractions
                    if chunk.get("tool_name") == "extract_knowledge":
                        extraction_count += 1

            # Compile findings
            findings_text = "".join(findings).strip()
            if not findings_text and tool_calls:
                findings_text = (
                    "Research complete. Updated the knowledge graph with "
                    f"{extraction_count} new relationship{'s' if extraction_count != 1 else ''}."
                )

            logger.info(
                f"{self.agent_name}: completed research with {extraction_count} "
                f"extractions, {len(tool_calls)} total tool calls"
            )

            return AgentResult(
                success=True,
                agent_name=self.agent_name,
                data={
                    "findings": findings_text,
                    "tool_calls": tool_calls,
                    "entities_extracted": extraction_count,
                },
                metadata={
                    "model": self.model,
                    "task": task[:100],
                    "tool_call_count": len(tool_calls),
                    "extraction_count": extraction_count,
                },
            )

        except Exception as exc:
            logger.error(
                f"{self.agent_name}: research failed - {exc}",
                exc_info=True
            )
            return AgentResult(
                success=False,
                agent_name=self.agent_name,
                error=str(exc),
            )
        finally:
            tool_context.reset_tool_context(tool_tokens)

    async def _build_agent_context(
        self,
        task: str,
        domain_context: str,
        context: Dict[str, Any]
    ) -> str:
        """Build the full context for LLM including system prompt and memory.

        Args:
            task: Research task description
            domain_context: Context gathered by _gather_context()
            context: Additional context from orchestrator

        Returns:
            Formatted prompt string for LLM
        """
        system_prompt = self.get_system_prompt()

        # Get memory context if available
        memory_context = ""
        if self.memory:
            memory_context = self.memory.get_context_string(task)

        # Build full prompt
        parts = [
            "## Agent Role",
            system_prompt,
        ]

        if memory_context:
            parts.append(memory_context)

        shared_memory_context = context.get("shared_memory_context") if context else None
        if shared_memory_context:
            parts.extend(["## Shared Memory Insights", shared_memory_context])

        parts.extend([
            "## Current Task",
            task,
            "",
            "## Research Context",
            domain_context,
            "",
            "## Instructions",
            "Conduct autonomous research on the task above.",
            "When you discover important entities and relationships, use extract_knowledge() to build the knowledge graph.",
            "Focus on quality over quantity - extract only well-supported facts.",
        ])

        return "\n".join(parts)

    async def _stream_with_tools(self, prompt: str) -> AsyncIterator[Dict[str, Any]]:
        """Stream LLM response with function calling enabled.

        This implements the autonomous execution loop where the agent can call
        tools (like extract_knowledge) during streaming.

        Yields:
            Dictionaries with type="text" or type="tool_call"
        """
        client, types = self._get_llm_client()

        # Build conversation history
        contents = [
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=prompt)],
            ),
        ]

        # Function calling loop (max 5 iterations to prevent infinite loops)
        for iteration in range(5):
            def _get_stream():
                """Create streaming request."""
                config_kwargs = {
                    "thinking_config": types.ThinkingConfig(
                        thinking_budget=self.thinking_budget
                    ),
                }
                # Only provide tools on first call
                if iteration == 0:
                    config_kwargs["tools"] = get_available_tools()

                config = types.GenerateContentConfig(**config_kwargs)
                return client.models.generate_content_stream(
                    model=self.model,
                    contents=contents,
                    config=config,
                )

            stream = await asyncio.to_thread(_get_stream)

            # Collect response parts
            response_parts = []
            function_calls = []

            for chunk in stream:
                # Extract text
                text = getattr(chunk, "text", None)
                if text:
                    response_parts.append(types.Part.from_text(text=text))
                    yield {
                        "type": "text",
                        "content": text,
                    }
                    await asyncio.sleep(0)

                # Check for function calls
                if hasattr(chunk, "candidates") and chunk.candidates:
                    for candidate in chunk.candidates:
                        if hasattr(candidate, "content") and candidate.content:
                            if hasattr(candidate.content, "parts"):
                                for part in candidate.content.parts:
                                    if hasattr(part, "function_call") and part.function_call:
                                        fc = part.function_call
                                        function_calls.append((fc.name, dict(fc.args)))
                                        response_parts.append(part)

            # If no function calls, we're done
            if not function_calls:
                break

            # Execute function calls and add to conversation
            for func_name, func_args in function_calls:
                from ..tools.tool_executor import execute_tool_call

                logger.info(f"{self.agent_name}: executing {func_name}")
                result = execute_tool_call(func_name, func_args)

                yield {
                    "type": "tool_call",
                    "tool_name": func_name,
                    "args": func_args,
                    "result": result,
                }

                # Add model response with function call to history
                contents.append(types.Content(role="model", parts=response_parts))

                # Add function response to history
                contents.append(
                    types.Content(
                        role="user",
                        parts=[
                            types.Part.from_function_response(
                                name=func_name,
                                response=result,
                            )
                        ],
                    )
                )

            # Clear for next iteration
            response_parts = []

    def set_memory(self, memory: "AgentMemory") -> None:
        """Set or update the agent's memory."""
        self.memory = memory

    def get_memory(self) -> Optional["AgentMemory"]:
        """Get the agent's current memory."""
        return self.memory

    async def update_memory_from_result(
        self,
        result: AgentResult,
        llm_client,
    ) -> None:
        """Update agent's intrinsic memory based on research result.

        Args:
            result: The research result to learn from
            llm_client: LLM client for generating memory updates
        """
        if self.memory is None:
            return

        if result.success:
            await self.memory.update_intrinsically(
                agent_output=result.to_event(),
                llm_client=llm_client,
            )
