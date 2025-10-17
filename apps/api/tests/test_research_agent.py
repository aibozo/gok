import pytest

from app.services.agents.base_research_agent import BaseResearchAgent
from app.services.agents.base import AgentResult


class DummyAgent(BaseResearchAgent):
    def __init__(self):
        super().__init__(agent_name="dummy", model="stub-model", enable_memory=False)

    def get_system_prompt(self) -> str:
        return "You are a dummy agent used for testing."

    def get_memory_template(self):
        return None

    async def _gather_context(self, session_id: str, task: str, context):
        return "context"


@pytest.mark.asyncio
async def test_research_agent_generates_fallback_findings(monkeypatch):
    agent = DummyAgent()

    async def fake_stream(self, prompt: str):
        call_count = getattr(self, "_test_call_count", 0)
        if call_count == 0:
            self._test_call_count = 1
            yield {
                "type": "tool_call",
                "tool_name": "extract_knowledge",
                "args": {"mock": True},
                "result": {"status": "ok"},
            }
        return

    monkeypatch.setattr(
        DummyAgent,
        "_stream_with_tools",
        fake_stream,
    )

    result = await agent.research(
        session_id="session",
        task="test task",
        context={"graph_id": "test-graph", "session_id": "session"},
    )

    assert isinstance(result, AgentResult)
    assert result.success is True
    assert result.data["tool_calls"], "Expected tool call data"
    assert result.data["entities_extracted"] == 1
    assert result.data["findings"].startswith("Research complete. Updated the knowledge graph")
