# Task 005: Graph-Aware Refinement Enhancements

**Status:** ✅ Initial implementation complete (2025-10-07)

## Summary
- Orchestrator now snapshots the KG each iteration, summarizes entity/relationship stats, and auto-suggests gap-focused follow-up queries (isolated entities, low-confidence edges, missing timestamps).
- Planning/verification prompts consume the summary, and telemetry reports `search.gap_followup_added` events.

## Follow-ups
- Add deeper heuristics (e.g., per-entity coverage ratios, relationship-type goals) to prioritize follow-ups.
- Consider deduplicating gap suggestions across iterations and tracking completion status.
- Add regression tests ensuring gap telemetry and targeted queries fire when expected.
