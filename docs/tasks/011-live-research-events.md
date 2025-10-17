# Task 011: Live Research Events & Interactive Timeline

**Status**: 🟢 In Progress  
**Priority**: HIGH  
**Estimated Effort**: Medium (3-4 days)

## Goal
Surface real-time research progress via an internal event bus and SSE-powered UI so users can observe, pause, and resume jobs with confidence.

## Motivation
- Users currently see only final responses; no visibility into intermediate steps or budget burn.
- Planned pause/resume (Task 010) requires a front-end control surface and feedback loop.
- A structured event stream sets the stage for telemetry and audit trails.

## Scope
1. **Event Model**
   - Define `ResearchEvent` dataclasses for `plan_updated`, `step_started`, `step_completed`, `budget_updated`, `graph_delta`, `status_changed`, `finalized`.
   - Build an in-process pub/sub (simple async queue acceptable) for orchestrator to emit events.
2. **Server-Sent Events Endpoint**
   - Add `GET /research/{job_id}/events` returning SSE stream.
   - Ensure heartbeat/ping events keep the connection alive.
3. **UI Timeline & Controls**
   - In `apps/web/public/app.js`, subscribe via `EventSource`.
   - Render a vertical timeline with per-step cards showing status and duration.
   - Surface budget panel (steps remaining, elapsed wallclock).
   - Add Pause / Resume / Cancel buttons that call Task 010 endpoints and reflect current job status.
4. **Graph Delta Preview**
   - Display staged additions/merges with provenance within the UI when `graph_delta` events arrive.
   - Provide compact list (entity + relationship count, top sources).
5. **Accessibility & Resilience**
   - Ensure keyboard navigation for controls; aria-live region for status updates.
   - Handle reconnection/backoff if SSE stream drops; on reconnect, fetch latest `AgentState` snapshot.

## Deliverables
- Event bus module (e.g., `app/services/orchestrator/events.py`) with unit coverage.
- SSE route tested via integration test (pytest async client) asserting event order.
- Front-end timeline/controls implemented with graceful fallback when SSE unsupported.
- Documentation snippet in `docs/IMPLEMENTATION_STATUS.md` and AGENTS memory summarizing new UX.

## Dependencies / Notes
- Requires Task 010 runner to emit structured events.
- Coordinate with Task 012 for richer metadata (plan/acceptance criteria).
- Ensure SSE endpoint is opt-in to avoid breaking existing `/chat` streaming.

## Progress Log
- **2025-10-09**: Implemented `EventBus` + `ResearchEvent` abstractions with per-job pub/sub queues, wired `JobManager` to publish status and orchestrator payloads, and exposed `GET /research/{job_id}/events` SSE endpoint. Added `tests/test_research_jobs.py::test_research_events_stream` validating stream delivery and terminal status closure.
- **2025-10-09**: Wired web UI research panel with start/pause/resume/cancel controls, live timeline, and status updates driven by SSE events. Timeline now surfaces plan tasks, gap suggestions, and graph summaries from enriched orchestrator payloads.
