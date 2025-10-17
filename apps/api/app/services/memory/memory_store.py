"""Persistent storage for agent memories.

Stores agent memories per session, allowing agents to maintain learned
strategies and patterns across conversations.
"""

import json
import logging
from pathlib import Path
from typing import Dict, Optional

from .agent_memory import AgentMemory

logger = logging.getLogger(__name__)


class MemoryStore:
    """Persistent storage for agent memories."""

    def __init__(self, storage_path: Optional[str] = None):
        """Initialize memory store.

        Args:
            storage_path: Path to store memory files. Defaults to .data/memory/
        """
        if storage_path:
            self.storage_path = Path(storage_path)
        else:
            # Default to .data/memory/ directory
            self.storage_path = Path(".data/memory")

        self.storage_path.mkdir(parents=True, exist_ok=True)

    def save_memory(
        self,
        session_id: str,
        agent_name: str,
        memory: AgentMemory,
    ) -> None:
        """Save agent memory for a session.

        Args:
            session_id: Session identifier
            agent_name: Agent name
            memory: AgentMemory instance to save
        """
        try:
            # Create session directory
            session_dir = self.storage_path / session_id
            session_dir.mkdir(parents=True, exist_ok=True)

            # Save memory as JSON
            memory_file = session_dir / f"{agent_name}.json"
            memory_data = memory.to_dict()

            with open(memory_file, "w") as f:
                json.dump(memory_data, f, indent=2, default=str)

            logger.info(
                f"Saved memory for {agent_name} in session {session_id} "
                f"(updates={memory.update_count})"
            )

        except Exception as exc:
            logger.error(f"Failed to save memory: {exc}", exc_info=True)

    def load_memory(
        self,
        session_id: str,
        agent_name: str,
    ) -> Optional[AgentMemory]:
        """Load agent memory for a session.

        Args:
            session_id: Session identifier
            agent_name: Agent name

        Returns:
            AgentMemory instance if found, None otherwise
        """
        try:
            memory_file = self.storage_path / session_id / f"{agent_name}.json"

            if not memory_file.exists():
                return None

            with open(memory_file, "r") as f:
                memory_data = json.load(f)

            memory = AgentMemory.from_dict(memory_data)
            logger.info(
                f"Loaded memory for {agent_name} in session {session_id} "
                f"(updates={memory.update_count})"
            )
            return memory

        except Exception as exc:
            logger.error(f"Failed to load memory: {exc}", exc_info=True)
            return None

    def list_sessions(self) -> list[str]:
        """List all sessions with stored memories.

        Returns:
            List of session IDs
        """
        try:
            return [
                d.name for d in self.storage_path.iterdir()
                if d.is_dir()
            ]
        except Exception as exc:
            logger.error(f"Failed to list sessions: {exc}")
            return []

    def delete_session(self, session_id: str) -> None:
        """Delete all memories for a session.

        Args:
            session_id: Session identifier
        """
        try:
            session_dir = self.storage_path / session_id
            if session_dir.exists():
                import shutil
                shutil.rmtree(session_dir)
                logger.info(f"Deleted memory for session {session_id}")
        except Exception as exc:
            logger.error(f"Failed to delete session memory: {exc}", exc_info=True)


# Global memory store instance
_memory_store: Optional[MemoryStore] = None


def get_memory_store() -> MemoryStore:
    """Get or create the global memory store instance."""
    global _memory_store
    if _memory_store is None:
        _memory_store = MemoryStore()
    return _memory_store


def configure_memory_store(storage_path: str) -> None:
    """Configure memory store with custom storage path.

    Args:
        storage_path: Path to store memory files
    """
    global _memory_store
    _memory_store = MemoryStore(storage_path=storage_path)
