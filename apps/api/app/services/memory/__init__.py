"""Memory infrastructure for intrinsic agent memory.

Based on arXiv:2508.08997v1 - Intrinsic Self-Correction for Enhanced Morality.
"""

from .agent_memory import AgentMemory
from .schemas import (
    WEBSEARCH_AGENT_MEMORY,
    KNOWLEDGE_AGENT_MEMORY,
    ORCHESTRATOR_MEMORY,
)
from .memory_store import (
    MemoryStore,
    get_memory_store,
    configure_memory_store,
)

__all__ = [
    "AgentMemory",
    "WEBSEARCH_AGENT_MEMORY",
    "KNOWLEDGE_AGENT_MEMORY",
    "ORCHESTRATOR_MEMORY",
    "MemoryStore",
    "get_memory_store",
    "configure_memory_store",
]
