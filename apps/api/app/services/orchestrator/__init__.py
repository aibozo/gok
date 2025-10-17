"""Helpers for the budget-aware orchestrator pipeline."""

from ..legacy_orchestrator import Orchestrator  # Re-export legacy orchestrator entry point
from .events import EventBus, ResearchEvent, make_event
from .state import AgentState, Budget, PlanTask, StepResult

__all__ = [
    "AgentState",
    "Budget",
    "EventBus",
    "IterativeOrchestrator",
    "Orchestrator",
    "PlanTask",
    "ResearchEvent",
    "StepResult",
    "JobControl",
    "JobManager",
    "make_event",
]


def __getattr__(name):
    if name == "IterativeOrchestrator":
        from ..iterative_orchestrator import IterativeOrchestrator

        return IterativeOrchestrator
    if name in {"JobManager", "JobControl"}:
        from .job_manager import JobManager, JobControl

        return {"JobManager": JobManager, "JobControl": JobControl}[name]
    raise AttributeError(name)
