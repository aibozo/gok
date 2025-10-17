# Task 007: Agent Memory Sharing for Parallel Searches

## Summary
- Ensure parallel search agents benefit from intrinsic memory without stomping shared state.

## Current State
- Parallel execution instantiates new `WebSearchResearchAgent(enable_memory=False)` per task.
- Main agent updates memory after tasks finish, but subagents do not learn successful heuristics.

## Tasks
1. Evaluate feasibility of sharing a single agent instance protected by an asyncio lock.
2. Alternatively, snapshot memory before launching tasks and reuse after tasks complete.
3. Benchmark impact on latency and memory quality.
4. Update AGENTS.md to reflect new concurrency strategy.
