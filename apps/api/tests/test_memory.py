"""Unit tests for intrinsic agent memory."""

import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services.memory import AgentMemory, WEBSEARCH_AGENT_MEMORY, KNOWLEDGE_AGENT_MEMORY


class TestAgentMemory:
    """Tests for AgentMemory class."""

    def test_initialization(self):
        """Test memory initialization with template."""
        memory = AgentMemory(
            agent_name="web_search",
            template=WEBSEARCH_AGENT_MEMORY,
        )

        assert memory.agent_name == "web_search"
        assert memory.update_count == 0
        assert memory.last_updated is None
        assert memory.content["agent_role"] == "WebSearchAgent"

    def test_to_dict_and_from_dict(self):
        """Test serialization and deserialization."""
        memory = AgentMemory(
            agent_name="knowledge",
            template=KNOWLEDGE_AGENT_MEMORY,
        )
        memory.update_count = 5
        memory.last_updated = datetime.now(timezone.utc)

        # Serialize
        data = memory.to_dict()
        assert data["agent_name"] == "knowledge"
        assert data["update_count"] == 5
        assert data["last_updated"] is not None

        # Deserialize
        restored = AgentMemory.from_dict(data)
        assert restored.agent_name == memory.agent_name
        assert restored.update_count == memory.update_count
        assert restored.content == memory.content

    @pytest.mark.asyncio
    async def test_intrinsic_update_success(self):
        """Test successful intrinsic memory update."""
        memory = AgentMemory(
            agent_name="web_search",
            template=WEBSEARCH_AGENT_MEMORY,
        )

        # Mock LLM client
        mock_llm = MagicMock()
        updated_memory = WEBSEARCH_AGENT_MEMORY.copy()
        updated_memory["learned_strategies"] = ["Always reformulate query if no results"]
        mock_llm.complete = AsyncMock(return_value=json.dumps(updated_memory))

        # Agent output
        agent_output = {
            "type": "agent",
            "name": "web_search",
            "success": True,
            "data": {"chunks": [], "query": "test query", "count": 0},
        }

        initial_count = memory.update_count
        await memory.update_intrinsically(agent_output, mock_llm)

        assert memory.update_count == initial_count + 1
        assert memory.last_updated is not None
        assert len(memory.content["learned_strategies"]) == 1

    @pytest.mark.asyncio
    async def test_intrinsic_update_invalid_json(self):
        """Test handling of invalid JSON from LLM."""
        memory = AgentMemory(
            agent_name="web_search",
            template=WEBSEARCH_AGENT_MEMORY,
        )

        # Mock LLM returning invalid JSON
        mock_llm = MagicMock()
        mock_llm.complete = AsyncMock(return_value="not valid json {")

        agent_output = {"type": "agent", "name": "web_search", "success": True}

        initial_count = memory.update_count
        await memory.update_intrinsically(agent_output, mock_llm)

        # Should not crash, should keep old memory
        assert memory.update_count == initial_count
        assert memory.last_updated is None

    @pytest.mark.asyncio
    async def test_intrinsic_update_invalid_structure(self):
        """Test handling of structurally invalid memory from LLM."""
        memory = AgentMemory(
            agent_name="web_search",
            template=WEBSEARCH_AGENT_MEMORY,
        )

        # Mock LLM returning wrong structure
        mock_llm = MagicMock()
        mock_llm.complete = AsyncMock(return_value=json.dumps({"wrong": "structure"}))

        agent_output = {"type": "agent", "name": "web_search", "success": True}

        initial_count = memory.update_count
        await memory.update_intrinsically(agent_output, mock_llm)

        # Should not crash, should keep old memory
        assert memory.update_count == initial_count
        assert memory.last_updated is None

    def test_trim_history(self):
        """Test trimming of list fields to max_history_items."""
        memory = AgentMemory(
            agent_name="web_search",
            template=WEBSEARCH_AGENT_MEMORY,
            max_history_items=3,
        )

        # Manually add many items to a list field
        memory.content["search_patterns"]["successful_queries"] = [
            f"query_{i}" for i in range(10)
        ]

        # Trim
        trimmed = memory._trim_history(memory.content)

        # Should keep only last 3
        assert len(trimmed["search_patterns"]["successful_queries"]) == 3
        assert trimmed["search_patterns"]["successful_queries"] == [
            "query_7",
            "query_8",
            "query_9",
        ]

    def test_get_context_string(self):
        """Test context string generation."""
        memory = AgentMemory(
            agent_name="web_search",
            template=WEBSEARCH_AGENT_MEMORY,
        )
        memory.update_count = 3

        task_desc = "Search for Neo4j documentation"
        context = memory.get_context_string(task_desc)

        assert "Current Task" in context
        assert "Search for Neo4j documentation" in context
        assert "web_search" in context
        assert "WebSearchAgent" in context
        assert "Updates: 3" in context

    def test_build_update_prompt(self):
        """Test intrinsic update prompt construction."""
        memory = AgentMemory(
            agent_name="knowledge",
            template=KNOWLEDGE_AGENT_MEMORY,
        )

        agent_output = {
            "type": "agent",
            "name": "knowledge",
            "success": True,
            "data": {"nodes": [{"id": "node1"}], "edges": []},
        }

        prompt = memory._build_update_prompt(agent_output)

        assert "KnowledgeAgent" in prompt
        assert "current memory" in prompt.lower()
        assert "latest execution output" in prompt.lower()
        assert "node1" in prompt
        assert "valid JSON" in prompt

    def test_validate_structure(self):
        """Test memory structure validation."""
        memory = AgentMemory(
            agent_name="web_search",
            template=WEBSEARCH_AGENT_MEMORY,
        )

        # Valid structure
        valid = WEBSEARCH_AGENT_MEMORY.copy()
        assert memory._validate_structure(valid) is True

        # Invalid structure (missing keys)
        invalid = {"agent_role": "WebSearchAgent"}
        assert memory._validate_structure(invalid) is False

        # Invalid structure (extra keys)
        extra = WEBSEARCH_AGENT_MEMORY.copy()
        extra["extra_key"] = "value"
        assert memory._validate_structure(extra) is False


class TestMemoryTemplates:
    """Tests for memory schema templates."""

    def test_websearch_template_structure(self):
        """Test WebSearchAgent memory template structure."""
        assert WEBSEARCH_AGENT_MEMORY["agent_role"] == "WebSearchAgent"
        assert "search_patterns" in WEBSEARCH_AGENT_MEMORY
        assert "document_signals" in WEBSEARCH_AGENT_MEMORY
        assert "performance_history" in WEBSEARCH_AGENT_MEMORY
        assert "learned_strategies" in WEBSEARCH_AGENT_MEMORY

    def test_knowledge_template_structure(self):
        """Test KnowledgeAgent memory template structure."""
        assert KNOWLEDGE_AGENT_MEMORY["agent_role"] == "KnowledgeAgent"
        assert "entity_disambiguation" in KNOWLEDGE_AGENT_MEMORY
        assert "extraction_patterns" in KNOWLEDGE_AGENT_MEMORY
        assert "deduplication_history" in KNOWLEDGE_AGENT_MEMORY
        assert "graph_statistics" in KNOWLEDGE_AGENT_MEMORY
        assert "learned_strategies" in KNOWLEDGE_AGENT_MEMORY

    def test_templates_have_consistent_keys(self):
        """Test that all templates have agent_role and learned_strategies."""
        from app.services.memory.schemas import ORCHESTRATOR_MEMORY

        for template in [
            WEBSEARCH_AGENT_MEMORY,
            KNOWLEDGE_AGENT_MEMORY,
            ORCHESTRATOR_MEMORY,
        ]:
            assert "agent_role" in template
            assert "learned_strategies" in template
            assert "domain_expertise" in template
