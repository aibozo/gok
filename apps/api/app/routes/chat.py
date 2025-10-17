import json

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import List, Literal, Optional, Dict, Any

from sse_starlette.sse import EventSourceResponse

from ..services.orchestrator import Orchestrator
from ..services import session_store, policy

router = APIRouter()


class Message(BaseModel):
    role: Literal["user", "assistant", "system", "tool"] = "user"
    content: str


class ChatOptions(BaseModel):
    max_iterations: Optional[int] = Field(default=None, ge=1, description="Soft iteration limit for this run")
    max_iterations_hard: Optional[int] = Field(default=None, ge=1, description="Absolute iteration ceiling for this run")


class ChatRequest(BaseModel):
    session_id: str = "default"
    messages: List[Message] = Field(default_factory=list)
    tools: Optional[List[str]] = None
    # optional knob to request KG building/search
    intent: Optional[str] = None
    options: Optional[ChatOptions] = None


orchestrator = Orchestrator()


# FastAPI automatically documents the endpoint as streaming when we set the response class.
@router.post("/chat", response_class=EventSourceResponse)
async def chat(req: ChatRequest):
    if not req.messages:
        raise HTTPException(status_code=400, detail="messages required")

    session_store.ensure_session(req.session_id)

    decision = policy.evaluate([m.model_dump() for m in req.messages], req.intent)
    if not decision.allowed:

        async def blocked_event():
            yield {
                "event": "policy.blocked",
                "data": json.dumps(
                    {
                        "session_id": req.session_id,
                        "reason": decision.reason,
                        "details": decision.details or {},
                    }
                ),
            }

        return EventSourceResponse(
            blocked_event(),
            headers={
                # Ensure browsers/intermediaries do not buffer the stream.
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    async def event_generator():
        try:
            options_dict: Optional[Dict[str, Any]] = req.options.dict(exclude_none=True) if req.options else None
            async for payload in orchestrator.stream(
                req.session_id,
                req.messages,
                tools=req.tools,
                intent=req.intent,
                options=options_dict,
            ):
                data = payload.get("data", {})
                event_name = payload.get("event", "message.delta")
                if event_name == "message.complete":
                    conversation = data.get("conversation")
                    if conversation:
                        session_store.save_messages(req.session_id, conversation)
                yield {"event": event_name, "data": json.dumps(data)}
        except Exception as exc:  # pragma: no cover - defensive streaming guard
            yield {
                "event": "error",
                "data": json.dumps({"message": str(exc)}),
            }

    return EventSourceResponse(
        event_generator(),
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
