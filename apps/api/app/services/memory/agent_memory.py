"""Agent memory with intrinsic self-updating capability.

Based on arXiv:2508.08997v1 Figure 2.
Memory is updated from the agent's own output perspective.
"""

import json
import logging
import re
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class AgentMemory:
    """Structured memory for a single agent with intrinsic update mechanism.

    Key features from the paper:
    - Role-specific templates (Figure 2)
    - Intrinsic updates from agent's own outputs
    - Heterogeneous memory per agent type
    - Efficient context construction
    """

    def __init__(
        self,
        agent_name: str,
        template: Dict[str, Any],
        max_history_items: int = 50,
    ):
        """Initialize agent memory with template.

        Args:
            agent_name: Name of the agent (e.g., "web_search", "knowledge")
            template: Memory schema template from schemas.py
            max_history_items: Maximum items to keep in list fields
        """
        self.agent_name = agent_name
        self.template = deepcopy(template)
        self.content = deepcopy(template)
        self.max_history_items = max_history_items
        self.update_count = 0
        self.last_updated: Optional[datetime] = None

    def to_dict(self) -> Dict[str, Any]:
        """Export memory as dictionary."""
        return {
            "agent_name": self.agent_name,
            "content": self.content,
            "update_count": self.update_count,
            "last_updated": self.last_updated.isoformat() if self.last_updated else None,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AgentMemory":
        """Load memory from dictionary."""
        memory = cls(
            agent_name=data["agent_name"],
            template=data["content"],  # Use saved content as template
        )
        memory.content = data["content"]
        memory.update_count = data.get("update_count", 0)
        if data.get("last_updated"):
            memory.last_updated = datetime.fromisoformat(data["last_updated"])
        return memory

    async def update_intrinsically(
        self,
        agent_output: Dict[str, Any],
        llm_client,
    ) -> None:
        """Update memory based on agent's own output.

        This implements the intrinsic update mechanism from the paper (Fig 2).
        Memory is updated by the agent's perspective, not external summarization.

        Args:
            agent_output: The agent's execution result (AgentResult.to_event())
            llm_client: LLM client with complete() method for generating updates
        """
        prompt = self._build_update_prompt(agent_output)

        try:
            # Ask LLM to update memory based on agent's output
            # Note: LLMClient.complete() only accepts prompt parameter
            updated_json = await llm_client.complete(prompt=prompt)

            # Parse and validate updated memory
            new_content = self._parse_json_response(updated_json)
            if new_content is None:
                logger.error(
                    f"AgentMemory[{self.agent_name}]: failed to parse LLM response - "
                    f"no valid JSON found"
                )
                return

            if self._validate_structure(new_content):
                # Trim lists to max_history_items
                new_content = self._trim_history(new_content)

                self.content = new_content
                self.update_count += 1
                self.last_updated = datetime.now(timezone.utc)

                logger.info(
                    f"AgentMemory[{self.agent_name}]: updated intrinsically "
                    f"(update #{self.update_count})"
                )
            else:
                logger.warning(
                    f"AgentMemory[{self.agent_name}]: invalid structure from LLM, "
                    f"keeping previous memory"
                )

        except Exception as exc:
            logger.error(
                f"AgentMemory[{self.agent_name}]: intrinsic update failed - {exc}",
                exc_info=True,
            )

    def _build_update_prompt(self, agent_output: Dict[str, Any]) -> str:
        """Build prompt for intrinsic memory update.

        Following the paper's approach: agent updates its own memory
        based on what it learned from its execution.
        """
        return f"""You are the {self.content.get('agent_role', self.agent_name)} agent.

Your current memory:
```json
{json.dumps(self.content, indent=2)}
```

Your latest execution output:
```json
{json.dumps(agent_output, indent=2)}
```

Based on your execution, update your memory to reflect:
1. What worked well or failed
2. New patterns you discovered
3. Strategies to improve future executions
4. Any disambiguation rules or learned heuristics

Return ONLY the updated memory as valid JSON matching the original structure.
Focus on learning from your own output - what did you discover that will help you perform better next time?

Updated memory:"""

    def _validate_structure(self, new_content: Dict[str, Any]) -> bool:
        """Validate that new content matches template structure."""
        # Basic validation: check top-level keys match
        template_keys = set(self.template.keys())
        new_keys = set(new_content.keys())

        if template_keys != new_keys:
            logger.warning(
                f"AgentMemory[{self.agent_name}]: key mismatch - "
                f"expected {template_keys}, got {new_keys}"
            )
            return False

        return True

    def _trim_history(self, content: Dict[str, Any]) -> Dict[str, Any]:
        """Trim list fields to max_history_items."""
        def trim_lists(obj: Any) -> Any:
            if isinstance(obj, list):
                return obj[-self.max_history_items:]
            elif isinstance(obj, dict):
                return {k: trim_lists(v) for k, v in obj.items()}
            else:
                return obj

        return trim_lists(content)

    def get_context_string(self, task_description: str) -> str:
        """Get memory as context string for agent execution.

        Implements context construction from paper Algorithm 1:
        Priority: task → memory → recent history

        Args:
            task_description: The current task for context

        Returns:
            Formatted context string
        """
        # Format memory in a compact, readable way
        memory_str = json.dumps(self.content, indent=2)

        context = f"""## Current Task
{task_description}

## Agent Memory ({self.agent_name})
Role: {self.content.get('agent_role', 'Unknown')}
Domain Expertise: {self.content.get('domain_expertise', 'General')}
Updates: {self.update_count}
Last Updated: {self.last_updated.isoformat() if self.last_updated else 'Never'}

### Learned Knowledge
{memory_str}

Use this memory to inform your execution. Apply learned strategies and avoid past mistakes.
"""
        return context

    def _parse_json_response(self, text: str) -> Optional[Dict[str, Any]]:
        """Extract JSON object from LLM response."""
        if not text:
            return None

        candidates: List[str] = []
        stripped = text.strip()

        # Prefer fenced code blocks
        if "```" in stripped:
            fenced = re.findall(r"```(?:json)?\\s*(.*?)```", stripped, re.DOTALL)
            candidates.extend(fenced)

        # Fall back to longest brace-delimited substring
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start != -1 and end > start:
            candidates.append(stripped[start : end + 1])

        # Include raw response as last resort
        candidates.append(stripped)

        for candidate in candidates:
            try:
                return json.loads(candidate.strip())
            except json.JSONDecodeError:
                continue

        return None
