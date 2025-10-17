import pytest

from app.services.iterative_orchestrator import IterativeOrchestrator


@pytest.mark.asyncio
async def test_initialize_goal_ledger_fallback(monkeypatch):
    orchestrator = IterativeOrchestrator()

    async def fake_llm(prompt: str, model=None):
        return "(stub) fallback"

    monkeypatch.setattr(
        "app.services.iterative_orchestrator.llm_complete",
        fake_llm,
    )

    state = await orchestrator._initialize_goal_ledger("Map AI investments")
    assert state["primary_goal"] == "Map AI investments"
    assert state["goals"], "Expected at least one goal"
    assert state["goals"][0]["status"] in {"pending", "in_progress", "complete"}
    assert state["next_id"] >= 2


@pytest.mark.asyncio
async def test_goal_ledger_refinement_adds_and_completes(monkeypatch):
    orchestrator = IterativeOrchestrator()
    base_state = orchestrator._normalize_goal_state(
        {
            "primary_goal": "Track Bill Gates investments",
            "goals": [{"description": "Catalog known investment vehicles", "priority": 1.0}],
        },
        "Track Bill Gates investments",
    )

    async def fake_llm(prompt: str, model=None):
        return """
        {
          "completed_goal_ids": ["G1"],
          "new_goals": [
            {
              "description": "Investigate Cascade Investment holdings for ShellCo links",
              "parent_goal_id": "G1",
              "priority": 0.9,
              "status": "pending"
            }
          ],
          "notes": "Discovered Cascade Investment as key shell entity."
        }
        """

    monkeypatch.setattr(
        "app.services.iterative_orchestrator.llm_complete",
        fake_llm,
    )

    summary = await orchestrator._refine_goal_ledger(
        base_state,
        iteration=0,
        findings_text="Cascade Investment is an investment vehicle linked to Bill Gates.",
        graph_summary="Graph contains node Cascade Investment -> Bill Gates.",
        plan={"search_queries": []},
    )

    assert summary["completed"] == 1
    assert summary["new"] == 1
    assert any(goal["id"] == "G1" and goal["status"] == "complete" for goal in base_state["goals"])
    assert any(goal["id"] != "G1" and goal.get("parent_goal_id") == "G1" for goal in base_state["goals"])


def test_goal_completion_helpers():
    orchestrator = IterativeOrchestrator()
    goal_state = orchestrator._normalize_goal_state(
        {
            "primary_goal": "Demo goals",
            "goals": [
                {"description": "Goal A", "status": "complete"},
                {"description": "Goal B", "status": "pending"},
            ],
        },
        "Demo goals",
    )

    assert orchestrator._are_goals_complete(goal_state) is False
    pending = orchestrator._pending_goal_ids(goal_state)
    assert pending, "Expected pending goals"

    for goal in goal_state["goals"]:
        goal["status"] = "complete"

    assert orchestrator._are_goals_complete(goal_state) is True
