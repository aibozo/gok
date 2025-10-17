# Task 012: Planner Discipline & Step Taxonomy

**Status**: 🟢 In Progress  
**Priority**: HIGH  
**Estimated Effort**: Medium (3 days)

## Goal
Formalize planning artifacts (Plan of Record + acceptance criteria) and enforce a consistent step taxonomy so the critic can keep research loops on-rails.

## Motivation
- Current planning prompt can drift; no explicit acceptance criteria for the critic to validate.
- Steps are loosely typed, making downstream analytics and UI labeling inconsistent.
- Tight alignment is prerequisite for Tasks 010/011 and upcoming evaluations.

## Scope
1. **Plan of Record Schema**
   - Define `PlanTask` model (id, description, acceptance_criteria, status, rationale).
   - Update planner prompt to emit structured JSON; persist into `AgentState`.
   - Require planner to refresh the PoR each cycle with short rationale deltas.
2. **Acceptance Criteria Tracking**
   - Critic computes alignment score vs. user query + criteria (cosine similarity + rule checks).
   - Gate transitions when drift exceeds threshold (request planner revision).
3. **Step Taxonomy Enforcement**
   - Implement enums/classes for step types: `search`, `triage`, `open`, `extract`, `reconcile`, `write`, `synthesize`.
   - Map existing executor actions onto taxonomy; ensure each step references originating `PlanTask`.
4. **Critic Feedback Loop**
   - After each cycle, critic emits `critique` object (alignment, coverage, novelty scores, next_focus).
   - Integrate with event stream (Task 011) and store within `AgentState`.
5. **Testing & Evaluation**
   - Add unit tests for planner JSON schema validation and critic alignment heuristics.
   - Extend orchestrator integration test to ensure drift triggers plan revision.

## Deliverables
- Updated planner/critic modules with new schemas and prompts.
- Serialization helpers for PoR + step taxonomy stored alongside AgentState.
- Tests covering planner output validation and critic gating.
- Documentation updates (AGENTS.md, IMPLEMENTATION_STATUS.md) describing new plan lifecycle.

## Dependencies / Notes
- Builds on Task 010 data models; ensure shared schema definitions live in one place.
- Coordinates with Task 011 timeline (needs step type + status metadata).
- Sets up groundwork for Task 013’s provenance and quality scoring.

## Progress Log
- **2025-10-09**: Planner prompt now emits acceptance criteria, coverage targets, and risk notes per task; `PlanTask` schema carries new fields into persisted `AgentState` and SSE telemetry. Critic response augmented with alignment/novelty scores and refocus recommendations, surfaced in UI timeline.
