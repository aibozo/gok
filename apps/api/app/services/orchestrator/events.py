"""In-process event bus for research job streaming."""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional


@dataclass
class ResearchEvent:
    """Structured event emitted during a research job."""

    type: str
    job_id: str
    payload: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {"type": self.type, "job_id": self.job_id, "payload": self.payload}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)


class EventBus:
    """Lightweight pub/sub for research job events."""

    def __init__(self) -> None:
        self._subscribers: Dict[str, List[asyncio.Queue]] = defaultdict(list)
        self._lock = asyncio.Lock()

    async def subscribe(self, job_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue()
        async with self._lock:
            self._subscribers[job_id].append(queue)
        return queue

    async def unsubscribe(self, job_id: str, queue: asyncio.Queue) -> None:
        async with self._lock:
            subscribers = self._subscribers.get(job_id)
            if not subscribers:
                return
            try:
                subscribers.remove(queue)
            except ValueError:
                return
            if not subscribers:
                self._subscribers.pop(job_id, None)

    async def publish(self, event: ResearchEvent | Dict[str, Any]) -> None:
        if isinstance(event, ResearchEvent):
            data = event.to_dict()
            job_id = event.job_id
        else:
            data = dict(event)
            job_id = data.get("job_id")
            if not job_id:
                raise ValueError("Job ID required for event publication")

        async with self._lock:
            queues = list(self._subscribers.get(job_id, []))

        if not queues:
            return

        for queue in queues:
            queue.put_nowait(data)


def make_event(job_id: str, event_type: str, **payload: Any) -> ResearchEvent:
    return ResearchEvent(type=event_type, job_id=job_id, payload=payload)
