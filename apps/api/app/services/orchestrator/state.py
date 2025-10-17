"""Shared state models for the budget-aware research runner."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional


@dataclass
class Budget:
    """Represents execution limits and consumption for a research job."""

    max_steps: int
    max_tokens: Optional[int] = None
    max_wallclock_s: Optional[float] = None
    steps_used: int = 0
    tokens_used: int = 0
    started_at: float = field(default_factory=lambda: time.time())
    last_updated: float = field(default_factory=lambda: time.time())

    def remaining_steps(self) -> int:
        if self.max_steps < 0:
            return self.max_steps
        return max(self.max_steps - self.steps_used, 0)

    def remaining_wallclock(self) -> Optional[float]:
        if self.max_wallclock_s is None or self.max_wallclock_s < 0:
            return None
        elapsed = time.time() - self.started_at
        return max(self.max_wallclock_s - elapsed, 0.0)

    def remaining_tokens(self) -> Optional[int]:
        if self.max_tokens is None or self.max_tokens < 0:
            return None
        return max(self.max_tokens - self.tokens_used, 0)

    def register_step(self, tokens_used: int = 0) -> None:
        self.steps_used += 1
        if tokens_used:
            self.tokens_used += max(tokens_used, 0)
        self.last_updated = time.time()

    def should_stop(self) -> bool:
        if self.max_steps >= 0 and self.steps_used >= self.max_steps:
            return True
        remaining_wallclock = self.remaining_wallclock()
        if remaining_wallclock is not None and remaining_wallclock <= 0:
            return True
        remaining_tokens = self.remaining_tokens()
        if remaining_tokens is not None and remaining_tokens <= 0:
            return True
        return False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Budget":
        return cls(
            max_steps=int(data.get("max_steps", 0)),
            max_tokens=data.get("max_tokens"),
            max_wallclock_s=data.get("max_wallclock_s"),
            steps_used=int(data.get("steps_used", 0)),
            tokens_used=int(data.get("tokens_used", 0)),
            started_at=float(data.get("started_at", time.time())),
            last_updated=float(data.get("last_updated", time.time())),
        )


@dataclass
class PlanTask:
    """Structured unit of work for the planner."""

    id: str
    description: str
    task_type: str = "search"
    acceptance_criteria: List[str] = field(default_factory=list)
    status: str = "pending"
    rationale: Optional[str] = None
    coverage_target: Optional[float] = None
    priority: Optional[float] = None
    risk: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PlanTask":
        return cls(
            id=data["id"],
            description=data.get("description", ""),
            task_type=data.get("task_type", "search"),
            acceptance_criteria=list(data.get("acceptance_criteria") or []),
            status=data.get("status", "pending"),
            rationale=data.get("rationale"),
            coverage_target=data.get("coverage_target"),
            priority=data.get("priority"),
            risk=data.get("risk"),
        )


@dataclass
class StepResult:
    """Outcome of a single execution step."""

    step_id: str
    step_type: str
    status: str
    started_at: float
    completed_at: Optional[float] = None
    output: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    plan_task_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        if payload.get("output") is None:
            payload["output"] = None
        return payload

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StepResult":
        return cls(
            step_id=data["step_id"],
            step_type=data.get("step_type", "unknown"),
            status=data.get("status", "pending"),
            started_at=float(data.get("started_at", time.time())),
            completed_at=data.get("completed_at"),
            output=data.get("output"),
            error=data.get("error"),
            plan_task_id=data.get("plan_task_id"),
        )


@dataclass
class AgentState:
    """Serializable snapshot of a research job."""

    job_id: str
    session_id: str
    user_query: str
    plan: List[PlanTask] = field(default_factory=list)
    pending_steps: List[Dict[str, Any]] = field(default_factory=list)
    in_progress_step: Optional[Dict[str, Any]] = None
    completed_steps: List[StepResult] = field(default_factory=list)
    budget: Budget = field(default_factory=lambda: Budget(max_steps=0))
    graph_delta: Dict[str, Any] = field(default_factory=dict)
    status: str = "created"
    created_at: float = field(default_factory=lambda: time.time())
    updated_at: float = field(default_factory=lambda: time.time())
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "job_id": self.job_id,
            "session_id": self.session_id,
            "user_query": self.user_query,
            "plan": [task.to_dict() for task in self.plan],
            "pending_steps": self.pending_steps,
            "in_progress_step": self.in_progress_step,
            "completed_steps": [result.to_dict() for result in self.completed_steps],
            "budget": self.budget.to_dict(),
            "graph_delta": self.graph_delta,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "metadata": self.metadata,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AgentState":
        plan = [PlanTask.from_dict(item) for item in data.get("plan", [])]
        completed = [StepResult.from_dict(item) for item in data.get("completed_steps", [])]
        budget = Budget.from_dict(data.get("budget", {"max_steps": 0}))
        return cls(
            job_id=data["job_id"],
            session_id=data["session_id"],
            user_query=data.get("user_query", ""),
            plan=plan,
            pending_steps=list(data.get("pending_steps", [])),
            in_progress_step=data.get("in_progress_step"),
            completed_steps=completed,
            budget=budget,
            graph_delta=dict(data.get("graph_delta", {})),
            status=data.get("status", "created"),
            created_at=float(data.get("created_at", time.time())),
            updated_at=float(data.get("updated_at", time.time())),
            metadata=dict(data.get("metadata", {})),
        )

    @classmethod
    def from_json(cls, payload: str) -> "AgentState":
        return cls.from_dict(json.loads(payload))

    def touch(self) -> None:
        self.updated_at = time.time()
