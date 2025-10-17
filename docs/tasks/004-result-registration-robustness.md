# Task 004: Search Result Registration Robustness

## Summary
- Ensure queries are only marked as explored when the corresponding search task succeeds.

## Current State
- `SearchCoordinator.register(query)` is called before launching async search tasks.
- If a task fails (timeout/API error), the query is still considered processed.
- Planner may never retry failed queries.

## Tasks
1. Delay registration until after `WebSearchResearchAgent.research` completes successfully.
2. Emit telemetry for failures to help orchestrator reschedule queries.
3. Add tests simulating agent failure (mock research() raising exception) and confirm query is retried.
