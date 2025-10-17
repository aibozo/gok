from __future__ import annotations

from typing import Any, Dict, List, Optional

import json

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..services.orchestrator import EventBus, JobManager, make_event
from ..services.orchestrator.state import AgentState

router = APIRouter(prefix="/research", tags=["research"])

_EVENT_BUS = EventBus()
_JOB_MANAGER = JobManager(event_bus=_EVENT_BUS)


class MessagePayload(BaseModel):
    role: str
    content: str


class ResearchRequest(BaseModel):
    session_id: str = Field(..., description="Session identifier associated with the research job.")
    messages: List[MessagePayload] = Field(..., description="Conversation history (latest message last).")
    tools: Optional[List[str]] = Field(default=None, description="Optional list of tool names to enable.")
    intent: Optional[str] = Field(default=None, description="Intent hint for the orchestrator.")
    graph_id: Optional[str] = Field(default=None, description="Knowledge graph identifier to target.")
    options: Optional[Dict[str, Any]] = Field(default=None, description="Execution options (budget overrides, etc.).")


class ResearchResponse(BaseModel):
    job_id: str
    status: str
    state: Dict[str, Any]


class ControlRequest(BaseModel):
    action: str = Field(..., pattern="^(pause|resume|cancel)$")


@router.post("/", response_model=ResearchResponse, status_code=status.HTTP_202_ACCEPTED)
async def start_research_job(payload: ResearchRequest) -> ResearchResponse:
    """Start a background research job."""
    state = await _JOB_MANAGER.start_job(
        payload.session_id,
        [message.model_dump() for message in payload.messages],
        tools=payload.tools,
        intent=payload.intent,
        graph_id=payload.graph_id,
        options=payload.options,
    )
    return ResearchResponse(job_id=state.job_id, status=state.status, state=state.to_dict())


@router.get("/{job_id}", response_model=ResearchResponse)
async def get_research_job(job_id: str) -> ResearchResponse:
    state = await _JOB_MANAGER.get_state(job_id)
    if not state:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return ResearchResponse(job_id=state.job_id, status=state.status, state=state.to_dict())


@router.post("/{job_id}/control", response_model=ResearchResponse)
async def control_research_job(job_id: str, payload: ControlRequest) -> ResearchResponse:
    action = payload.action
    if action == "pause":
        ok = await _JOB_MANAGER.pause_job(job_id)
    elif action == "resume":
        ok = await _JOB_MANAGER.resume_job(job_id)
    else:
        ok = await _JOB_MANAGER.cancel_job(job_id)

    if not ok:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Unable to {action} job")

    state = await _JOB_MANAGER.get_state(job_id)
    if not state:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return ResearchResponse(job_id=state.job_id, status=state.status, state=state.to_dict())


@router.get("/", response_model=List[ResearchResponse])
async def list_research_jobs(session_id: Optional[str] = None) -> List[ResearchResponse]:
    states: List[AgentState] = await _JOB_MANAGER.list_jobs(session_id=session_id)
    return [
        ResearchResponse(job_id=state.job_id, status=state.status, state=state.to_dict())
        for state in states
    ]


def _encode_sse(event: Dict[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@router.get("/{job_id}/events")
async def stream_research_events(job_id: str) -> StreamingResponse:
    state = await _JOB_MANAGER.get_state(job_id)
    if not state:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    terminal_statuses = {"completed", "cancelled", "error"}
    initial_terminal = state.status in terminal_statuses
    queue = await _JOB_MANAGER.events.subscribe(job_id)

    async def event_stream():
        try:
            snapshot = make_event(job_id, "job.snapshot", state=state.to_dict()).to_dict()
            yield _encode_sse(snapshot)
            if initial_terminal:
                return
            while True:
                event = await queue.get()
                yield _encode_sse(event)
                payload = event.get("payload") or {}
                status_value = payload.get("status")
                if event.get("type") == "job.status" and status_value in terminal_statuses:
                    return
        finally:
            await _JOB_MANAGER.events.unsubscribe(job_id, queue)

    return StreamingResponse(event_stream(), media_type="text/event-stream")
