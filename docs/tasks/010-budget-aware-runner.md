# Task 010: Budget-Aware Orchestrator & Resumable Runner

**Status**: 🟢 In Progress  
**Priority**: CRITICAL  
**Estimated Effort**: Large (4-5 days)

## Goal
Redesign the core research loop to operate with an explicit `Budget`, a Planner→Executor→Critic state machine, and a persisted `AgentState` so long-running investigations can pause/resume cleanly while staying within constraints.

## Motivation
- Current `IterativeOrchestrator` relies on a single `max_iterations` guard and cannot pause or resume mid-run.
- Budget drift leads to abrupt cutoffs with no structured wrap-up.
- We need deterministic state transitions to support richer UX (timeline, controls) and future multi-agent extensions.

## Scope
1. **Budget API**
   - Define `Budget` dataclass (`max_steps`, optional `max_tokens`, optional `max_wallclock_s`, tracking fields).
   - Add helper methods: `remaining_steps()`, `should_stop()`, `register_step(tokens_used=0)`.
   - Thread `Budget` through planner/executor/critic prompts (LLM sees remaining budget).
2. **State Machine Runner**
   - Model explicit phases: `plan`, `execute_step`, `critic_review`, `finalize`.
   - Encode `Step` taxonomy hooks but keep existing step implementations temporarily.
   - Ensure each transition records start/end timestamps + increments budget usage.
3. **Persisted AgentState**
   - Create `AgentState` serializable structure (SQLite via existing sessions DB is acceptable).
   - Persist: `job_id`, `session_id`, `user_query`, `plan`, `pending_steps`, `in_progress`, `completed_results`, `budget`, `graph_diff`, `status`.
   - Expose CRUD helpers to save/load state between loop iterations.
4. **Pause/Resume/Cancel Controls**
   - Add API endpoints `/research/{job}/pause|resume|cancel`.
   - Runner must honor pause by checkpointing state and exiting loop gracefully.
5. **Finalization Step**
   - When `Budget.should_stop()` returns true, enforce a final summary phase that surfaces:
     - Completed vs. remaining plan items.
     - Outstanding gaps and recommended budget for continuation.
     - Staged `GraphDelta` preview.

## Deliverables
- `app/services/iterative_orchestrator.py` (or successor module) refactored to use `Budget` + state machine.
- New module (e.g., `app/services/orchestrator/state.py`) housing `Budget`, `AgentState`, serialization helpers.
- API routes in `apps/api/app/main.py` (or dedicated router) for job lifecycle control.
- Unit tests covering Budget math, serialization round-trips, and pause/resume flow.
- Smoke script or integration test exercising pause/resume on a short research job.

## Progress Log
- **2025-10-09**: Added `Budget`, `PlanTask`, `StepResult`, and `AgentState` models with SQLite persistence hooks. Iterative orchestrator now records iteration progress into AgentState, honours pause/cancel requests, and emits finalization summaries keyed by termination reason. Background `JobManager` plus `/research` API enable starting, pausing, resuming, and cancelling jobs. Baseline health test passes.
- **2025-10-09**: Landed `tests/test_research_jobs.py` with JobManager completion, pause/resume, and cancel coverage using a deterministic stub orchestrator.

## Dependencies / Notes
- Coordinate with Task 011 (event stream) for emitting state transitions once available.
- Ensure backward compatibility: default budget should mimic current iteration limit when pause/resume not used.
- Document config knobs (yaml `agent.max_steps`, `agent.max_wallclock_s`) in README/AGENTS.
