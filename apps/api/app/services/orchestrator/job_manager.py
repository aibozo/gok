"""Background job manager for long-running research orchestration."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from ..iterative_orchestrator import IterativeOrchestrator
from .. import session_store
from .events import EventBus, ResearchEvent, make_event
from .state import AgentState, Budget

logger = logging.getLogger(__name__)


class JobControl:
    """Cooperative control signals for a running research job."""

    def __init__(self, job_id: str, event_bus: EventBus):
        self.job_id = job_id
        self._pause_flag = False
        self._cancel_flag = False
        self._resume_event = asyncio.Event()
        self._resume_event.set()
        self._finished = False
        self.last_status = "created"
        self._event_bus = event_bus

    def should_pause(self) -> bool:
        return self._pause_flag and not self._cancel_flag

    def should_cancel(self) -> bool:
        return self._cancel_flag

    async def wait_for_resume(self) -> None:
        if self._cancel_flag:
            return
        if not self._pause_flag:
            return
        await self._resume_event.wait()
        self._resume_event.clear()

    def request_pause(self) -> bool:
        if self._finished or self._cancel_flag:
            return False
        if self._pause_flag:
            return False
        self._pause_flag = True
        self._resume_event.clear()
        self.last_status = "pause_requested"
        self._publish_status_async("pause_requested")
        return True

    def request_resume(self) -> bool:
        if not self._pause_flag:
            return False
        self._pause_flag = False
        self._resume_event.set()
        self.last_status = "resume_requested"
        self._publish_status_async("resume_requested")
        return True

    def request_cancel(self) -> bool:
        if self._cancel_flag or self._finished:
            return False
        self._cancel_flag = True
        self._resume_event.set()
        self.last_status = "cancel_requested"
        self._publish_status_async("cancel_requested")
        return True

    def notify_status(self, status: str) -> None:
        self.last_status = status
        self._publish_status_async(status)

    def mark_finished(self) -> None:
        self._finished = True
        self._resume_event.set()

    def _publish_status_async(self, status: str) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:  # pragma: no cover - should not happen
            return
        loop.create_task(
            self._event_bus.publish(make_event(self.job_id, "job.status", status=status))
        )

    @property
    def finished(self) -> bool:
        return self._finished


@dataclass
class JobHandle:
    job_id: str
    control: JobControl
    task: asyncio.Task
    created_at: float


class JobManager:
    """Tracks and controls background research jobs."""

    def __init__(
        self,
        orchestrator: Optional[IterativeOrchestrator] = None,
        event_bus: Optional[EventBus] = None,
    ):
        self._orchestrator = orchestrator or IterativeOrchestrator()
        self._events = event_bus or EventBus()
        self._jobs: Dict[str, JobHandle] = {}
        self._lock = asyncio.Lock()

    async def start_job(
        self,
        session_id: str,
        messages: List[dict],
        *,
        tools: Optional[List[str]] = None,
        intent: Optional[str] = None,
        graph_id: Optional[str] = None,
        options: Optional[Dict[str, Any]] = None,
    ) -> AgentState:
        options = dict(options or {})
        job_id = options.get("job_id") or str(uuid.uuid4())
        options["job_id"] = job_id
        budget = Budget(
            max_steps=int(options.get("max_steps", 0) or 0),
            max_tokens=options.get("max_tokens"),
            max_wallclock_s=options.get("max_wallclock_s"),
        )
        user_query = messages[-1].get("content", "") if messages else ""
        state = AgentState(
            job_id=job_id,
            session_id=session_id,
            user_query=user_query,
            budget=budget,
            status="created",
        )
        session_store.save_research_state(state)
        control = JobControl(job_id, self._events)

        await self._events.publish(make_event(job_id, "job.status", status="created"))

        async def runner() -> None:
            try:
                async for payload in self._orchestrator.stream(
                    session_id,
                    messages,
                    tools=tools,
                    intent=intent,
                    graph_id=graph_id,
                    options=options,
                    agent_state=state,
                    budget=budget,
                    job_control=control,
                ):
                    await self._events.publish(
                        ResearchEvent(
                            type="orchestrator.event",
                            job_id=job_id,
                            payload=payload,
                        )
                    )
            except Exception as exc:  # pragma: no cover - defensive logging
                logger.exception("Research job %s failed: %s", job_id, exc)
                stored = session_store.get_research_state(job_id)
                if stored:
                    stored.status = "error"
                    stored.metadata.setdefault("errors", []).append(str(exc))
                    stored.touch()
                    session_store.save_research_state(stored)
                await self._events.publish(
                    make_event(job_id, "job.status", status="error", error=str(exc))
                )
                raise
            finally:
                control.mark_finished()
                async with self._lock:
                    self._jobs.pop(job_id, None)

        task = asyncio.create_task(runner(), name=f"research-job-{job_id}")
        handle = JobHandle(job_id=job_id, control=control, task=task, created_at=time.time())
        async with self._lock:
            self._jobs[job_id] = handle
        return state

    async def _with_handle(self, job_id: str) -> Optional[JobHandle]:
        async with self._lock:
            return self._jobs.get(job_id)

    async def pause_job(self, job_id: str) -> bool:
        handle = await self._with_handle(job_id)
        if not handle:
            return False
        return handle.control.request_pause()

    async def resume_job(self, job_id: str) -> bool:
        handle = await self._with_handle(job_id)
        if not handle:
            return False
        return handle.control.request_resume()

    async def cancel_job(self, job_id: str) -> bool:
        handle = await self._with_handle(job_id)
        if not handle:
            return False
        cancelled = handle.control.request_cancel()
        return cancelled

    @property
    def events(self) -> EventBus:
        return self._events

    async def list_jobs(self, session_id: Optional[str] = None) -> List[AgentState]:
        return session_store.list_research_states(session_id=session_id)

    async def get_state(self, job_id: str) -> Optional[AgentState]:
        return session_store.get_research_state(job_id)
