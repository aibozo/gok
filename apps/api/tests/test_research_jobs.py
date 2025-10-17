import asyncio
import json
import time
from typing import Any, Dict, List, Optional

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app

from app.services import session_store
from app.services.orchestrator.job_manager import JobManager
from app.services.orchestrator.state import AgentState


class StubOrchestrator:
    """Deterministic orchestrator that exercises JobManager control hooks."""

    def __init__(self, steps: int = 3, delay: float = 0.01):
        self.steps = steps
        self.delay = delay

    async def stream(  # type: ignore[override]
        self,
        session_id: str,
        messages: List[Dict[str, Any]],
        *,
        tools: Optional[List[str]] = None,
        intent: Optional[str] = None,
        graph_id: Optional[str] = None,
        options: Optional[Dict[str, Any]] = None,
        agent_state: AgentState,
        budget,
        job_control,
    ):
        agent_state.status = "running"
        agent_state.metadata.setdefault("ticks", [])
        agent_state.touch()
        session_store.save_research_state(agent_state)
        job_control.notify_status("running")

        plan_event = {
            "event": "orchestrator.event",
            "data": {
                "stage": "planning",
                "status": "complete",
                "plan_tasks": [
                    {
                        "id": "stub-task-1",
                        "task_type": "search",
                        "description": "Collect stub insights",
                        "acceptance_criteria": ["at least one summary"],
                        "coverage_target": 0.8,
                        "priority": 0.9,
                        "risk": "low",
                        "status": "in_progress",
                    }
                ],
                "gap_suggestions": ["Review stub results"],
                "graph_summary": {"total_nodes": 1, "total_edges": 0},
            },
        }
        yield plan_event

        for step in range(self.steps):
            await asyncio.sleep(self.delay)
            budget.register_step()
            agent_state.metadata["ticks"].append(step)
            agent_state.touch()
            session_store.save_research_state(agent_state)

            if job_control.should_cancel():
                agent_state.metadata["finalization"] = {"termination_reason": "cancelled"}
                agent_state.status = "cancelled"
                agent_state.touch()
                session_store.save_research_state(agent_state)
                job_control.notify_status("cancelled")
                return

            if job_control.should_pause():
                agent_state.status = "paused"
                agent_state.touch()
                session_store.save_research_state(agent_state)
                job_control.notify_status("paused")
                await job_control.wait_for_resume()
                if job_control.should_cancel():
                    agent_state.metadata["finalization"] = {"termination_reason": "cancelled"}
                    agent_state.status = "cancelled"
                    agent_state.touch()
                    session_store.save_research_state(agent_state)
                    job_control.notify_status("cancelled")
                    return
                agent_state.status = "running"
                agent_state.touch()
                session_store.save_research_state(agent_state)
                job_control.notify_status("running")

        agent_state.metadata["finalization"] = {"termination_reason": "threshold_met"}
        agent_state.status = "completed"
        agent_state.touch()
        session_store.save_research_state(agent_state)
        job_control.notify_status("completed")
        yield {"event": "orchestrator.event", "data": {"stage": "stub", "status": "complete"}}


@pytest.fixture(autouse=True)
def reset_session_store():
    session_store.configure_for_tests(":memory:")
    yield


async def wait_for_status(manager: JobManager, job_id: str, target: str, timeout: float = 1.0) -> AgentState:
    start = time.perf_counter()
    while time.perf_counter() - start < timeout:
        state = await manager.get_state(job_id)
        if state and state.status == target:
            return state
        await asyncio.sleep(0.01)
    raise AssertionError(f"Timed out waiting for status {target!r}")


@pytest.mark.asyncio
async def test_job_manager_records_completion():
    session_store.ensure_session("sess-1")
    manager = JobManager(orchestrator=StubOrchestrator())
    initial = await manager.start_job("sess-1", [{"role": "user", "content": "research topic"}])
    final = await wait_for_status(manager, initial.job_id, "completed")
    assert final.metadata["finalization"]["termination_reason"] == "threshold_met"
    assert final.budget.steps_used >= 1
    assert final.metadata["ticks"] == [0, 1, 2]


@pytest.mark.asyncio
async def test_job_manager_pause_and_resume():
    session_store.ensure_session("sess-2")
    manager = JobManager(orchestrator=StubOrchestrator(steps=4, delay=0.02))
    initial = await manager.start_job("sess-2", [{"role": "user", "content": "pause me"}])
    await asyncio.sleep(0.03)  # allow stub run to start
    assert await manager.pause_job(initial.job_id)
    paused = await wait_for_status(manager, initial.job_id, "paused")
    assert paused.status == "paused"

    assert await manager.resume_job(initial.job_id)
    final = await wait_for_status(manager, initial.job_id, "completed")
    assert final.metadata["finalization"]["termination_reason"] == "threshold_met"
    assert final.status == "completed"


@pytest.mark.asyncio
async def test_job_manager_cancel():
    session_store.ensure_session("sess-3")
    manager = JobManager(orchestrator=StubOrchestrator(steps=5, delay=0.02))
    initial = await manager.start_job("sess-3", [{"role": "user", "content": "cancel me"}])
    await asyncio.sleep(0.03)
    assert await manager.cancel_job(initial.job_id)
    cancelled = await wait_for_status(manager, initial.job_id, "cancelled")
    assert cancelled.metadata["finalization"]["termination_reason"] == "cancelled"
    assert cancelled.status == "cancelled"


@pytest.mark.asyncio
async def test_research_events_stream(monkeypatch):
    from app.routes import research as research_routes
    from app.services.orchestrator.events import EventBus

    session_store.ensure_session("sess-events")
    event_bus = EventBus()
    manager = JobManager(orchestrator=StubOrchestrator(steps=3, delay=0.05), event_bus=event_bus)
    monkeypatch.setattr(research_routes, "_EVENT_BUS", event_bus, raising=False)
    monkeypatch.setattr(research_routes, "_JOB_MANAGER", manager, raising=False)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/research/",
            json={
                "session_id": "sess-events",
                "messages": [{"role": "user", "content": "watch events"}],
            },
        )
        assert resp.status_code == 202
        job_id = resp.json()["job_id"]

        events: List[Dict[str, Any]] = []
        async with client.stream("GET", f"/research/{job_id}/events") as stream:
            async for line in stream.aiter_lines():
                if not line:
                    continue
                if not line.startswith("data: "):
                    continue
                event = json.loads(line[6:])
                events.append(event)
                payload = event.get("payload", {})
                if event.get("type") == "job.status" and payload.get("status") == "completed":
                    break

        assert events, "Expected SSE events to be streamed"
        assert events[0]["type"] == "job.snapshot"
        statuses = [evt for evt in events if evt["type"] == "job.status"]
        assert statuses[-1]["payload"]["status"] == "completed"
        orchestration_events = [evt for evt in events if evt["type"] == "orchestrator.event"]
        assert orchestration_events, "Expected orchestrator events in stream"
        plan_event = next(
            (
                evt
                for evt in orchestration_events
                if isinstance(evt.get("payload", {}).get("data", {}).get("plan_tasks"), list)
            ),
            None,
        )
        assert plan_event is not None, "Expected planning event with plan tasks"
        assert plan_event["payload"]["data"]["plan_tasks"], "Plan tasks should not be empty"
        first_task = plan_event["payload"]["data"]["plan_tasks"][0]
        assert first_task.get("acceptance_criteria"), "Plan task should include acceptance criteria"
        assert first_task.get("task_type") == "search"
