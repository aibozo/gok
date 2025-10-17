"""Iterative orchestrator with planning and verification using Gemini thinking mode.

REFACTORED: Now delegates to autonomous research agents (BaseResearchAgent) that have
their own LLM clients and extract knowledge inline during research, not in final response.
"""

import asyncio
import copy
import json
import logging
import time
import uuid
from collections import Counter
from typing import Any, AsyncIterator, Dict, List, Optional, Set, Tuple

import numpy as np
from prometheus_client import Counter as PromCounter
from prometheus_client import Histogram

from .llm import llm_complete, get_llm_client
from . import session_store
from .agents import WebSearchResearchAgent, KnowledgeAgent
from .kg.graph_store import get_graph_store
from .memory import AgentMemory, get_memory_store
from .memory.schemas import WEBSEARCH_RESEARCH_AGENT_MEMORY, KNOWLEDGE_AGENT_MEMORY
from .cache import get_url_cache
from .search_coordinator import SearchCoordinator
from .embeddings import embed_text
from ..config_loader import CONFIG
from .orchestrator.state import AgentState, Budget, PlanTask, StepResult

logger = logging.getLogger(__name__)
metrics_logger = logging.getLogger("orchestrator.metrics")

PROM_ITERATION_DURATION = Histogram(
    "iterative_orchestrator_iteration_seconds",
    "Duration of each orchestrator iteration",
    ["status"],
)
PROM_GAP_FOLLOWUPS = PromCounter(
    "iterative_orchestrator_gap_followups_total",
    "Number of gap follow-up queries added",
)
PROM_DUPLICATES_SKIPPED = PromCounter(
    "iterative_orchestrator_duplicates_skipped_total",
    "Number of duplicate queries skipped",
)
PROM_CACHE_NEW_ENTRIES = PromCounter(
    "iterative_orchestrator_cache_new_entries_total",
    "Number of new cache entries added during execution",
)


def _control_should_pause(job_control: Optional[Any]) -> bool:
    if not job_control:
        return False
    handler = getattr(job_control, "should_pause", None)
    if callable(handler):
        try:
            return bool(handler())
        except Exception:  # pragma: no cover - defensive
            logger.warning("job_control.should_pause() failed", exc_info=True)
            return False
    return False


def _control_should_cancel(job_control: Optional[Any]) -> bool:
    if not job_control:
        return False
    handler = getattr(job_control, "should_cancel", None)
    if callable(handler):
        try:
            return bool(handler())
        except Exception:  # pragma: no cover - defensive
            logger.warning("job_control.should_cancel() failed", exc_info=True)
            return False
    return False


async def _control_wait_for_resume(job_control: Optional[Any]) -> None:
    if not job_control:
        return
    waiter = getattr(job_control, "wait_for_resume", None)
    if callable(waiter):
        await waiter()


def _control_notify_status(job_control: Optional[Any], status: str) -> None:
    if not job_control:
        return
    notifier = getattr(job_control, "notify_status", None)
    if callable(notifier):
        try:
            notifier(status)
        except Exception:  # pragma: no cover - defensive
            logger.debug("job_control.notify_status failed", exc_info=True)


class IterativeOrchestrator:
    """Advanced orchestrator with iterative refinement and verification.

    Architecture (REFACTORED for Autonomous Agents):
    1. Planning Phase (Gemini Pro/Flash): Analyze query, identify gaps, plan searches
    2. Execution Phase: Delegate to autonomous research agents (Gemini Flash)
       - Agents search, reason, and extract knowledge inline via function calls
       - Knowledge graph updated during agent execution, not in final response
    3. Verification Phase (Gemini Pro/Flash): Assess completeness, decide to iterate
    4. Loop: Repeat until comprehensive or max iterations reached
    5. Synthesis: Orchestrator synthesizes findings (no extraction needed)

    Key Change: Agents are autonomous with own LLM clients. They extract knowledge
    during research using extract_knowledge() function calls. Orchestrator only
    synthesizes, doesn't extract.
    """

    def __init__(self):
        self.store = get_graph_store()
        self.llm_client = get_llm_client()

        # Initialize autonomous research agent (has own LLM client)
        self.web_search_agent = WebSearchResearchAgent(enable_memory=True)

        # Knowledge agent (for future direct KG operations if needed)
        self.knowledge_agent = KnowledgeAgent()
        self.knowledge_agent.set_memory(
            AgentMemory(agent_name="knowledge", template=KNOWLEDGE_AGENT_MEMORY)
        )

        # Configuration
        self.max_iterations = CONFIG.orchestrator.max_iterations
        self.completeness_threshold = CONFIG.orchestrator.completeness_threshold
        self.query_dedup_threshold = CONFIG.orchestrator.query_dedup_threshold
        self.max_parallel_searches = max(1, CONFIG.orchestrator.max_parallel_searches)
        self.max_queries_per_iteration = max(1, CONFIG.orchestrator.max_queries_per_iteration)
        self.max_gap_suggestions = max(0, CONFIG.orchestrator.max_gap_suggestions)
        self.memory_top_k = max(1, CONFIG.orchestrator.memory_top_k)
        self.alignment_threshold = getattr(CONFIG.orchestrator, "alignment_threshold", 0.6) or 0.6
        self.novelty_threshold = getattr(CONFIG.orchestrator, "novelty_threshold", 0.4) or 0.4
        self.verification_skip_if_no_delta = bool(
            getattr(CONFIG.orchestrator, "verification_skip_if_no_delta", True)
        )
        self.verification_max_graph_chars = max(
            400, int(getattr(CONFIG.orchestrator, "verification_max_graph_chars", 1600) or 1600)
        )
        self.verification_max_delta_chars = max(
            200, int(getattr(CONFIG.orchestrator, "verification_max_delta_chars", 1200) or 1200)
        )
        self.verification_max_search_digest = max(
            1, int(getattr(CONFIG.orchestrator, "verification_max_search_digest", 3) or 3)
        )
        hard_limit = getattr(CONFIG.orchestrator, "max_iterations_hard", None)
        if hard_limit is None or hard_limit < self.max_iterations:
            hard_limit = self.max_iterations * 2
        self.max_iterations_hard = max(self.max_iterations + 1, int(hard_limit))

    async def handle(
        self,
        session_id: str,
        messages: List[dict],
        tools: Optional[List[str]] = None,
        intent: Optional[str] = None,
        options: Optional[Dict[str, Any]] = None,
    ) -> Tuple[str, list]:
        """Handle a request with iterative refinement.

        Args:
            session_id: Session identifier
            messages: Conversation history
            tools: Optional tool names to enable
            intent: Optional intent hint

        Returns:
            Tuple of (answer, events)
        """
        answer_parts: List[str] = []
        collected_events: List[dict] = []

        async for payload in self.stream(session_id, messages, tools=tools, intent=intent, graph_id=None, options=options):
            event_type = payload.get("event")
            data = payload.get("data", {})
            if event_type == "message.delta":
                answer_parts.append(data.get("content", ""))
            elif event_type == "orchestrator.event":
                collected_events.append(data)
            elif event_type == "message.complete":
                answer = data.get("content", "".join(answer_parts))
                events = data.get("events", collected_events)
                conversation = data.get("conversation")
                if conversation:
                    session_store.save_messages(session_id, conversation)
                return answer, events

        return "".join(answer_parts), collected_events

    async def stream(
        self,
        session_id: str,
        messages: List[dict],
        tools: Optional[List[str]] = None,
        intent: Optional[str] = None,
        graph_id: Optional[str] = None,
        options: Optional[Dict[str, Any]] = None,
        agent_state: Optional[AgentState] = None,
        budget: Optional[Budget] = None,
        job_control: Optional[Any] = None,
    ) -> AsyncIterator[Dict[str, Any]]:
        """Stream iterative refinement process with planning and verification.

        Yields:
            SSE events for each stage of the process
        """
        tools = tools or []
        options = options or {}
        events: List[dict] = []
        stream_start = time.perf_counter()
        overall_metrics = {
            "gap_followups": 0,
            "duplicates_skipped": 0,
            "cache_new_entries": 0,
        }
        active_graph_id = graph_id

        def _coerce_positive_int(value: Any) -> Optional[int]:
            try:
                if value is None:
                    return None
                ivalue = int(value)
                return ivalue if ivalue >= 1 else None
            except (TypeError, ValueError):
                return None

        def _coerce_positive_float(value: Any) -> Optional[float]:
            try:
                if value is None:
                    return None
                fvalue = float(value)
                return fvalue if fvalue > 0 else None
            except (TypeError, ValueError):
                return None

        effective_max = _coerce_positive_int(options.get("max_iterations")) or self.max_iterations
        hard_override = _coerce_positive_int(options.get("max_iterations_hard"))
        default_hard = self.max_iterations_hard
        if hard_override is None:
            if default_hard is None:
                hard_override = max(effective_max + 2, effective_max * 2)
            else:
                hard_override = max(default_hard, effective_max + 1)
        effective_hard = max(hard_override, effective_max + 1)

        overall_metrics["applied_max_iterations"] = effective_max
        overall_metrics["applied_max_iterations_hard"] = effective_hard

        default_budget_max_tokens = getattr(CONFIG.orchestrator, "max_tokens_budget", None)
        if default_budget_max_tokens is not None:
            default_budget_max_tokens = _coerce_positive_int(default_budget_max_tokens)

        default_budget_wallclock = getattr(CONFIG.orchestrator, "max_wallclock_seconds", None)
        if default_budget_wallclock is not None:
            default_budget_wallclock = _coerce_positive_float(default_budget_wallclock)

        budget_max_tokens = _coerce_positive_int(options.get("max_tokens"))
        if budget_max_tokens is None:
            budget_max_tokens = default_budget_max_tokens

        wallclock_override = _coerce_positive_float(options.get("max_wallclock_s"))
        if wallclock_override is None:
            wallclock_override = default_budget_wallclock

        if budget is None:
            budget = Budget(
                max_steps=effective_hard,
                max_tokens=budget_max_tokens,
                max_wallclock_s=wallclock_override,
            )
        else:
            if budget.max_steps <= 0:
                budget.max_steps = effective_hard
            if budget.max_tokens is None and budget_max_tokens:
                budget.max_tokens = budget_max_tokens
            if budget.max_wallclock_s is None and wallclock_override:
                budget.max_wallclock_s = wallclock_override

        def telemetry(stage: str, status: str, **extra: Any) -> Dict[str, Any]:
            payload = {
                "type": "telemetry",
                "stage": stage,
                "status": status,
                "elapsed_ms": int((time.perf_counter() - stream_start) * 1000),
            }
            if extra:
                payload.update(extra)
            events.append(payload)
            metrics = payload.get("metrics")
            if metrics:
                log_record = {
                    "stage": stage,
                    "status": status,
                    "elapsed_ms": payload["elapsed_ms"],
                    "metrics": metrics,
                }
                if "iteration" in payload:
                    log_record["iteration"] = payload["iteration"]
                metrics_logger.info(json.dumps(log_record))
            return {"event": "orchestrator.event", "data": payload}

        yield telemetry(
            "iterative_orchestration",
            "start",
            config_max_iterations=self.max_iterations,
            config_max_iterations_hard=self.max_iterations_hard,
            applied_max_iterations=effective_max,
            applied_max_iterations_hard=effective_hard,
            step_type="iteration",
        )

        # Load memories for this session
        self._load_session_memories(session_id)

        # Extract user query
        user_query = messages[-1].get("content", "") if messages else ""
        if not user_query:
            yield telemetry("iterative_orchestration", "error", error="No query provided", step_type="iteration")
            yield {
                "event": "message.complete",
                "data": {
                    "session_id": session_id,
                    "content": "Error: No query provided",
                    "events": events,
                },
            }
            return

        # Ensure session record exists for downstream persistence (e.g., research state FK)
        try:
            session_store.ensure_session(session_id)
        except Exception:  # pragma: no cover - defensive
            logger.warning("Failed to ensure session exists for %s", session_id, exc_info=True)

        job_identifier = None
        if isinstance(options.get("job_id"), str) and options.get("job_id"):
            job_identifier = options["job_id"]
        elif agent_state is not None:
            job_identifier = agent_state.job_id
        else:
            job_identifier = str(uuid.uuid4())

        if agent_state is None:
            budget.started_at = budget.started_at if budget.started_at else time.time()
            agent_state = AgentState(
                job_id=job_identifier,
                session_id=session_id,
                user_query=user_query,
                budget=budget,
                status="running",
            )
        else:
            agent_state.status = "running"
            agent_state.user_query = user_query or agent_state.user_query
            agent_state.budget.max_steps = budget.max_steps
            agent_state.budget.max_tokens = budget.max_tokens
            agent_state.budget.max_wallclock_s = budget.max_wallclock_s
            budget = agent_state.budget
        agent_state.touch()
        session_store.save_research_state(agent_state)
        _control_notify_status(job_control, "running")

        goal_state = await self._initialize_goal_ledger(user_query)
        agent_state.metadata["goal_ledger"] = self._goal_state_snapshot(goal_state)
        agent_state.touch()
        session_store.save_research_state(agent_state)
        active_goals = sum(1 for goal in goal_state["goals"] if goal["status"] != "complete")
        yield telemetry(
            "goals",
            "initialized",
            active_goals=active_goals,
            total_goals=len(goal_state["goals"]),
            primary_goal=goal_state["primary_goal"],
            goal_state=self._goal_state_snapshot(goal_state),
        )

        # Get cache and KG summary
        url_cache = get_url_cache(session_id)
        cache_stats = url_cache.get_stats()
        search_coordinator = SearchCoordinator(threshold=self.query_dedup_threshold)

        iteration = 0
        kg_complete = False
        all_search_results = []
        completeness_scores = []
        assessment: Dict[str, Any] = {"completeness_score": 0.0, "recommendation": "unknown"}
        termination_reason: Optional[str] = None
        last_assessment: Optional[Dict[str, Any]] = None

        while not kg_complete and iteration < effective_hard:
            if _control_should_cancel(job_control):
                termination_reason = termination_reason or "cancelled"
                agent_state.status = "cancelled"
                agent_state.touch()
                session_store.save_research_state(agent_state)
                yield telemetry(
                    "iteration",
                    "cancelled",
                    iteration=iteration,
                    reason="cancel_requested",
                    step_type="iteration",
                )
                break

            if budget.should_stop():
                termination_reason = termination_reason or "budget_exhausted"
                yield telemetry(
                    "iteration",
                    "budget_stop",
                    iteration=iteration,
                    steps_used=budget.steps_used,
                    step_type="iteration",
                )
                break

            if _control_should_pause(job_control):
                agent_state.status = "paused"
                agent_state.touch()
                session_store.save_research_state(agent_state)
                yield telemetry(
                    "iteration",
                    "paused",
                    iteration=iteration + 1,
                    step_type="iteration",
                )
                _control_notify_status(job_control, "paused")
                await _control_wait_for_resume(job_control)
                if _control_should_cancel(job_control):
                    termination_reason = termination_reason or "cancelled"
                    agent_state.status = "cancelled"
                    agent_state.touch()
                    session_store.save_research_state(agent_state)
                    yield telemetry(
                        "iteration",
                        "cancelled",
                        iteration=iteration,
                        reason="cancel_requested",
                        step_type="iteration",
                    )
                    break
                agent_state.status = "running"
                agent_state.touch()
                session_store.save_research_state(agent_state)
                _control_notify_status(job_control, "running")
                if budget.should_stop():
                    termination_reason = termination_reason or "budget_exhausted"
                    yield telemetry(
                        "iteration",
                        "budget_stop",
                        iteration=iteration,
                        steps_used=budget.steps_used,
                        step_type="iteration",
                    )
                    break
                continue

            iteration_start = time.perf_counter()
            duplicates_skipped = 0
            cache_new_entries = 0
            soft_limit_reached = iteration >= effective_max - 1
            yield telemetry(
                "iteration",
                "start",
                iteration=iteration + 1,
                max_iterations=effective_max,
                soft_limit=soft_limit_reached,
                step_type="iteration",
            )
            step_id = f"iteration-{iteration + 1}"
            step_record = StepResult(
                step_id=step_id,
                step_type="iteration",
                status="running",
                started_at=time.time(),
            )
            agent_state.in_progress_step = {
                "step_id": step_id,
                "type": "iteration",
                "iteration": iteration + 1,
            }
            agent_state.metadata.setdefault("timeline", []).append(
                {
                    "iteration": iteration + 1,
                    "status": "running",
                    "started_at": step_record.started_at,
                }
            )
            agent_state.touch()
            session_store.save_research_state(agent_state)

            cache_stats = url_cache.get_stats()
            graph_summary, gap_suggestions, graph_summary_data = self._summarize_graph(active_graph_id)
            pre_graph_counts = {
                "nodes": graph_summary_data.get("total_nodes", 0),
                "edges": graph_summary_data.get("total_edges", 0),
            }
            revision_entry = self._peek_plan_revision(agent_state)
            appended_revision_queries: List[str] = []

            # Phase 1: Planning (Gemini Thinking Mode)
            logger.info(f"Iteration {iteration + 1}: Planning phase")
            plan = await self._plan_search_strategy(
                user_query,
                iteration,
                cache_stats,
                all_search_results,
                graph_summary,
                gap_suggestions,
                goal_state,
                revision_directives=revision_entry,
            )
            if revision_entry:
                appended_revision_queries = self._apply_revision_directives(plan, revision_entry)

            plan_tasks, plan_task_mapping = self._convert_plan_to_tasks(plan, iteration)
            if revision_entry:
                revision_tasks = self._build_revision_tasks(revision_entry, iteration, len(plan_tasks))
                if revision_tasks:
                    plan_tasks.extend(revision_tasks)
            if plan_tasks:
                agent_state.plan = plan_tasks
            else:
                plan_task_mapping = {}
            agent_state.pending_steps = [
                {
                    "type": "search",
                    "query": query_obj.get("query"),
                    "iteration": iteration + 1,
                    "plan_task_id": plan_task_mapping.get(idx),
                }
                for idx, query_obj in enumerate(plan.get("search_queries", []) or [])
                if isinstance(query_obj, dict) and query_obj.get("query")
            ]
            plan_task_dicts = [task.to_dict() for task in plan_tasks]
            plan_history_entry = {
                "iteration": iteration + 1,
                "analysis": plan.get("analysis"),
                "plan_tasks": plan_task_dicts,
                "queries": [
                    {
                        "query": query_obj.get("query"),
                        "rationale": query_obj.get("rationale"),
                        "goal_id": query_obj.get("goal_id"),
                    }
                    for query_obj in plan.get("search_queries", [])
                    if isinstance(query_obj, dict)
                ],
            }
            if revision_entry:
                plan_history_entry["revision_applied"] = {
                    "revision_id": revision_entry.get("revision_id"),
                    "appended_queries": list(appended_revision_queries),
                    "reasons": revision_entry.get("reasons", []),
                    "refocus": revision_entry.get("refocus", []),
                }
            agent_state.metadata.setdefault("plan_history", []).append(plan_history_entry)
            agent_state.metadata["plan_task_mapping"] = plan_task_mapping
            agent_state.metadata["pre_graph_counts"] = pre_graph_counts
            if revision_entry:
                self._mark_revision_applied(agent_state, revision_entry, iteration, appended_revision_queries)
                yield telemetry(
                    "gating",
                    "plan_revision_applied",
                    iteration=iteration + 1,
                    step_type="gating",
                    revision_id=revision_entry.get("revision_id"),
                    appended_queries=appended_revision_queries,
                    reasons=revision_entry.get("reasons", []),
                    refocus=revision_entry.get("refocus", []),
                )
            agent_state.metadata["last_revision_appended_queries"] = list(appended_revision_queries)
            agent_state.touch()
            session_store.save_research_state(agent_state)

            goal_focus_summary = self._update_goal_state_from_plan(goal_state, plan, iteration)
            if goal_focus_summary:
                yield telemetry(
                    "goals",
                    "focus",
                    iteration=iteration + 1,
                    **goal_focus_summary,
                    goal_state=self._goal_state_snapshot(goal_state),
                    step_type="goal",
                )

            yield telemetry(
                "planning",
                "complete",
                iteration=iteration + 1,
                queries_planned=len(plan.get("search_queries", [])),
                reasoning=plan.get("analysis", ""),
                plan=plan,
                plan_tasks=plan_task_dicts,
                gap_suggestions=gap_suggestions,
                graph_summary=graph_summary_data,
                metrics={
                    "gap_suggestions": len(gap_suggestions),
                    "graph_total_nodes": graph_summary_data.get("total_nodes", 0),
                    "graph_total_edges": graph_summary_data.get("total_edges", 0),
                },
                step_type="plan",
            )

            last_score = completeness_scores[-1] if completeness_scores else 0.0
            # Check if planner recommends termination
            if plan.get("termination_recommendation", False) and iteration > 0:
                if self._are_goals_complete(goal_state) and last_score >= self.completeness_threshold:
                    logger.info("Planner recommends termination (all goals complete and threshold met)")
                    termination_reason = termination_reason or "planner_threshold_met"
                    yield telemetry(
                        "planning",
                        "early_termination",
                        iteration=iteration + 1,
                        step_type="plan",
                    )
                    break
                logger.info("Planner termination deferred because goals remain pending or threshold not met")
                yield telemetry(
                    "goals",
                    "defer_termination",
                    iteration=iteration + 1,
                    pending_goals=self._pending_goal_ids(goal_state),
                    goal_state=self._goal_state_snapshot(goal_state),
                    last_completeness=last_score,
                    step_type="goal",
                )

            gap_followups_count = 0
            iteration_findings: List[str] = []

            # Phase 2: Execution (Autonomous Agent Research)
            if "web_search" in tools or intent == "search":
                triage_step_started = time.time()
                executed_queries = 0
                successful_searches = 0
                total_entities_extracted = 0

                async def run_search_task(query_obj: Dict[str, Any], index: int, plan_task_id: Optional[str]):
                    nonlocal total_entities_extracted, successful_searches
                    query = query_obj.get("query", "")
                    async with search_semaphore:
                        started_at = time.time()
                        is_gap_followup = bool(query_obj.get("gap_reason"))
                        agent = WebSearchResearchAgent(enable_memory=False)
                        shared_memory_context = self._build_shared_memory_context(query)
                        cache_stats_before = url_cache.get_stats().copy()
                        try:
                            result = await agent.research(
                                session_id=session_id,
                                task=query,
                                context={
                                    "k": 5,
                                    "cache_stats": cache_stats,
                                    "shared_memory_context": shared_memory_context,
                                    "graph_id": active_graph_id,
                                    "session_id": session_id,
                                },
                            )
                        except Exception as exc:  # pragma: no cover - defensive
                            logger.error(
                                "web_search_research task failed for query=%s: %s",
                                query,
                                exc,
                                exc_info=True,
                            )
                            result = None

                        payloads: List[Dict[str, Any]] = []
                        findings_text = ""
                        if result is not None:
                            agent_event = result.to_event()
                            events.append(agent_event)
                            payloads.append({"event": "orchestrator.event", "data": agent_event})

                            if result.success:
                                findings_text = result.data.get("findings", "")
                                extraction_count = result.data.get("entities_extracted", 0)
                                successful_searches += 1
                                try:
                                    total_entities_extracted += int(extraction_count or 0)
                                except (TypeError, ValueError):
                                    pass
                                logger.info(
                                    "Agent extracted %s entities inline for query=%s",
                                    extraction_count,
                                    query,
                                )
                        cache_stats_after = url_cache.get_stats()
                        cache_new = max(
                            0,
                            cache_stats_after.get("total_urls", 0)
                            - cache_stats_before.get("total_urls", 0),
                        )
                        payloads.append(
                            telemetry(
                                "cache",
                                "update",
                                iteration=iteration + 1,
                                step_type="cache",
                                query=query[:180],
                                cache_total=cache_stats_after.get("total_urls", 0),
                                cache_domains=cache_stats_after.get("unique_domains", 0),
                                cache_new=cache_new,
                                plan_task_id=plan_task_id,
                                gap_followup=is_gap_followup,
                                shared_memory_hit=bool(shared_memory_context),
                            )
                        )

                        payloads.append(
                            telemetry(
                                "execution",
                                "search_success" if result and result.success else "search_failed",
                                iteration=iteration + 1,
                                step_type="search",
                                plan_task_id=plan_task_id,
                                query=query[:180],
                                success=bool(result and result.success),
                                gap_followup=is_gap_followup,
                            )
                        )

                        completed_at = time.time()

                        return {
                            "result": result,
                            "findings": findings_text,
                            "payloads": payloads,
                            "query": query,
                            "index": index,
                            "cache_new": cache_new,
                            "plan_task_id": plan_task_id,
                            "gap_followup": is_gap_followup,
                            "started_at": started_at,
                            "completed_at": completed_at,
                        }

                search_queries = list(plan.get("search_queries", []))
                search_prepared_total = len(search_queries)
                gap_followups_count = 0
                search_queries, gap_events = self._augment_with_gap_queries(
                    search_queries,
                    gap_suggestions,
                    iteration,
                    telemetry,
                )
                gap_followups_count = len(gap_events)
                for payload in gap_events:
                    yield payload

                if search_queries:
                    search_queries = search_queries[: self.max_queries_per_iteration]

                search_tasks = []
                search_semaphore = asyncio.Semaphore(self.max_parallel_searches)
                for idx, query_obj in enumerate(search_queries):
                    query = query_obj.get("query", "")
                    if not query:
                        continue
                    key = query.strip().lower()
                    plan_task_id = plan_task_mapping.get(idx)
                    if search_coordinator.is_duplicate(key):
                        logger.info("Skipping duplicate query: %s", query)
                        yield telemetry(
                            "search",
                            "skipped_duplicate",
                            iteration=iteration + 1,
                            step_type="search",
                            query=query[:180],
                            plan_task_id=plan_task_id,
                        )
                        duplicates_skipped += 1
                        continue
                    search_coordinator.register(key)
                    search_tasks.append(
                        asyncio.create_task(run_search_task(query_obj, idx, plan_task_id))
                    )

                if search_tasks:
                    for completed in asyncio.as_completed(search_tasks):
                        outcome = await completed
                        executed_queries += 1
                        for payload in outcome["payloads"]:
                            yield payload

                        result = outcome["result"]
                        if result and result.success:
                            all_search_results.append(outcome["findings"])
                            if outcome["findings"]:
                                iteration_findings.append(outcome["findings"])
                        cache_new_entries += outcome.get("cache_new", 0)
                        search_status = "completed" if result and result.success else "failed"
                        error_message = None
                        if result and not result.success:
                            error_message = str(getattr(result, "error", "") or "") or None
                        elif result is None:
                            error_message = "no_result"
                        search_output = {
                            "query": outcome["query"],
                            "plan_task_id": outcome.get("plan_task_id"),
                            "gap_followup": outcome.get("gap_followup", False),
                            "cache_new": outcome.get("cache_new", 0),
                            "success": bool(result and result.success),
                        }
                        if result and result.success:
                            search_output["entities_extracted"] = result.data.get(
                                "entities_extracted", 0
                            )
                        search_step = StepResult(
                            step_id=f"iteration-{iteration + 1}-search-{outcome['index']}",
                            step_type="search",
                            status=search_status,
                            started_at=outcome.get("started_at", time.time()),
                            completed_at=outcome.get("completed_at", time.time()),
                            output=search_output,
                            error=error_message,
                            plan_task_id=outcome.get("plan_task_id"),
                        )
                        agent_state.completed_steps.append(search_step)
                        agent_state.touch()
                        session_store.save_research_state(agent_state)

                        if result:
                            await self.web_search_agent.update_memory_from_result(
                                result, self.llm_client
                            )

                    if self.web_search_agent.get_memory():
                        memory_store = get_memory_store()
                        memory_store.save_memory(
                            session_id,
                            "web_search_research",
                            self.web_search_agent.get_memory(),
                        )

                triage_completed_at = time.time()
                revision_appended = list(agent_state.metadata.get("last_revision_appended_queries") or [])
                triage_step = StepResult(
                    step_id=f"iteration-{iteration + 1}-triage",
                    step_type="triage",
                    status="completed",
                    started_at=triage_step_started,
                    completed_at=triage_completed_at,
                    output={
                        "planned_queries": search_prepared_total,
                        "executed_queries": executed_queries,
                        "gap_followups_added": gap_followups_count,
                        "duplicates_skipped": duplicates_skipped,
                        "revision_appended_queries": revision_appended,
                    },
                )
                agent_state.completed_steps.append(triage_step)

                extract_status = "completed" if executed_queries > 0 else "skipped"
                extract_step = StepResult(
                    step_id=f"iteration-{iteration + 1}-extract",
                    step_type="extract",
                    status=extract_status,
                    started_at=triage_step_started,
                    completed_at=time.time(),
                    output={
                        "total_entities_extracted": total_entities_extracted,
                        "successful_searches": successful_searches,
                        "executed_queries": executed_queries,
                    },
                )
                agent_state.completed_steps.append(extract_step)

                write_started_at = time.time()
                post_graph_summary, post_gap_suggestions, post_graph_summary_data = self._summarize_graph(active_graph_id)
                nodes_added = max(
                    0,
                    post_graph_summary_data.get("total_nodes", 0) - pre_graph_counts.get("nodes", 0),
                )
                edges_added = max(
                    0,
                    post_graph_summary_data.get("total_edges", 0) - pre_graph_counts.get("edges", 0),
                )
                graph_summary = post_graph_summary
                gap_suggestions = post_gap_suggestions
                graph_summary_data = post_graph_summary_data
                write_status = "completed" if (nodes_added or edges_added or cache_new_entries) else "noop"
                write_step = StepResult(
                    step_id=f"iteration-{iteration + 1}-write",
                    step_type="write",
                    status=write_status,
                    started_at=write_started_at,
                    completed_at=time.time(),
                    output={
                        "nodes_added": nodes_added,
                        "edges_added": edges_added,
                        "cache_new_entries": cache_new_entries,
                    },
                )
                agent_state.completed_steps.append(write_step)
                agent_state.metadata.pop("pre_graph_counts", None)

            goal_update_summary: Optional[Dict[str, Any]] = None
            reconcile_started_at = time.time()
            iteration_findings_text = ""
            if iteration_findings:
                iteration_findings_text = "\n\n".join(
                    finding for finding in iteration_findings if finding
                )
                reconcile_started_at = time.time()
                goal_update_summary = await self._refine_goal_ledger(
                    goal_state,
                    iteration,
                    iteration_findings_text,
                    graph_summary,
                    plan,
                )
                if goal_update_summary:
                    yield telemetry(
                        "goals",
                        "updated",
                        iteration=iteration + 1,
                        **goal_update_summary,
                        goal_state=self._goal_state_snapshot(goal_state),
                        step_type="goal",
                    )

            reconcile_completed_at = time.time()
            reconcile_status = "completed" if goal_update_summary else "skipped"
            reconcile_step = StepResult(
                step_id=f"iteration-{iteration + 1}-reconcile",
                step_type="reconcile",
                status=reconcile_status,
                started_at=reconcile_started_at,
                completed_at=reconcile_completed_at,
                output={
                    "goal_updates": goal_update_summary or {},
                    "findings_processed": len(iteration_findings),
                },
            )
            agent_state.completed_steps.append(reconcile_step)

            # Phase 3: Verification (Gemini Thinking Mode)
            logger.info(f"Iteration {iteration + 1}: Verification phase")
            trimmed_graph_summary = self._truncate_text(
                graph_summary, limit=self.verification_max_graph_chars
            )
            delta_parts: List[str] = []
            if iteration_findings_text:
                delta_parts.append(
                    self._truncate_text(
                        iteration_findings_text, limit=self.verification_max_delta_chars
                    )
                )
            if appended_revision_queries:
                delta_parts.append(
                    "Critic follow-up queries appended:\n- "
                    + "\n- ".join(appended_revision_queries[:8])
                )
            delta_summary = "\n\n".join(part.strip() for part in delta_parts if part).strip()
            search_digest = self._build_search_digest(
                all_search_results, max_items=self.verification_max_search_digest
            )
            skip_verification = (
                self.verification_skip_if_no_delta
                and iteration > 0
                and not delta_summary
                and last_assessment is not None
                and last_assessment.get("recommendation") == "sufficient"
                and completeness_scores
                and completeness_scores[-1] >= self.completeness_threshold
            )
            if skip_verification:
                assessment = copy.deepcopy(last_assessment or {})
                assessment.setdefault("skipped", True)
                assessment.setdefault("skip_reason", "no_significant_changes")
            else:
                assessment = await self._assess_completeness(
                    user_query,
                    session_id,
                    search_results=search_digest,
                    graph_summary=trimmed_graph_summary,
                    delta_summary=delta_summary,
                    previous_assessment=last_assessment,
                    iteration=iteration + 1,
                    search_result_count=len(all_search_results),
                )

            completeness_score = assessment.get("completeness_score", 0.0)
            completeness_scores.append(completeness_score)

            yield telemetry(
                "verification",
                "complete",
                iteration=iteration + 1,
                completeness_score=completeness_score,
                recommendation=assessment.get("recommendation", "unknown"),
                covered_aspects=assessment.get("covered_aspects", []),
                missing_aspects=assessment.get("missing_aspects", []),
                assessment=assessment,
                metrics={
                    "graph_total_nodes": graph_summary_data.get("total_nodes", 0),
                    "graph_total_edges": graph_summary_data.get("total_edges", 0),
                    "gap_followups": gap_followups_count,
                    "duplicates_skipped": duplicates_skipped,
                    "cache_new_entries": cache_new_entries,
                    "verification_skipped": bool(assessment.get("skipped")),
                },
                step_type="critic",
            )
            last_assessment = copy.deepcopy(assessment)

            # Decide: iterate or complete?
            goals_complete = self._are_goals_complete(goal_state)
            meets_threshold = completeness_score >= self.completeness_threshold
            recommendation = assessment.get("recommendation")
            allow_recommendation = recommendation == "sufficient" and meets_threshold
            alignment_score = assessment.get("alignment_score")
            novelty_score = assessment.get("novelty_score")
            refocus_recs = assessment.get("refocus_recommendations") or []
            follow_up_queries = assessment.get("follow_up_queries") or []
            gating_reasons: List[str] = []
            if alignment_score is not None and alignment_score < self.alignment_threshold:
                gating_reasons.append(
                    f"alignment {alignment_score:.2f} below threshold {self.alignment_threshold:.2f}"
                )
            if novelty_score is not None and novelty_score < self.novelty_threshold:
                gating_reasons.append(
                    f"novelty {novelty_score:.2f} below threshold {self.novelty_threshold:.2f}"
                )
            if recommendation == "continue":
                gating_reasons.append("critic recommends continuation")
            if refocus_recs:
                gating_reasons.append("critic provided refocus recommendations")

            pending_plan_revision_wait = False
            needs_plan_revision = bool(gating_reasons)
            agent_state.metadata["needs_plan_revision"] = needs_plan_revision
            if agent_state.metadata.get("plan_history"):
                agent_state.metadata["plan_history"][-1]["plan_tasks"] = plan_task_dicts
            if needs_plan_revision:
                revision_payload = {
                    "iteration": iteration + 1,
                    "reasons": gating_reasons,
                    "alignment_score": alignment_score,
                    "novelty_score": novelty_score,
                    "refocus": refocus_recs,
                    "follow_up_queries": follow_up_queries,
                }
                self._enqueue_plan_revision(agent_state, revision_payload)
                revision_id = revision_payload.get("revision_id")
                agent_state.metadata.setdefault("plan_revision_events", []).append(
                    {
                        "iteration": iteration + 1,
                        "reasons": gating_reasons,
                        "alignment_score": alignment_score,
                        "novelty_score": novelty_score,
                        "refocus": refocus_recs,
                        "follow_up_queries": follow_up_queries,
                        "revision_id": revision_id,
                    }
                )
                if agent_state.metadata.get("plan_history"):
                    agent_state.metadata["plan_history"][-1]["plan_revision"] = {
                        "reasons": gating_reasons,
                        "refocus": refocus_recs,
                    }
                for task in plan_tasks:
                    task.status = "needs_revision"
                pending_plan_revision_wait = True
                yield telemetry(
                    "gating",
                    "plan_revision",
                    iteration=iteration + 1,
                    step_type="gating",
                    reasons=gating_reasons,
                    alignment_score=alignment_score,
                    novelty_score=novelty_score,
                    refocus=refocus_recs,
                    follow_up_queries=follow_up_queries,
                    assessment=assessment,
                    plan_tasks=plan_task_dicts,
                    revision_id=revision_id,
                )
            else:
                pending_plan_revision_wait = False

            allow_termination = meets_threshold or allow_recommendation
            if needs_plan_revision:
                allow_termination = False
            auto_completed = []
            if meets_threshold and not goals_complete:
                auto_completed = self._auto_complete_goals(goal_state, iteration)
                if auto_completed:
                    yield telemetry(
                        "goals",
                        "auto_completed",
                        iteration=iteration + 1,
                        completed_goal_ids=auto_completed,
                        goal_state=self._goal_state_snapshot(goal_state),
                        step_type="goal",
                    )
                goals_complete = self._are_goals_complete(goal_state)
            forced_stop = iteration >= effective_hard - 1
            kg_complete = (goals_complete and allow_termination) or forced_stop
            if goals_complete and allow_termination:
                if meets_threshold:
                    termination_reason = termination_reason or "threshold_met"
                else:
                    termination_reason = termination_reason or "goals_completed"
            elif forced_stop:
                termination_reason = termination_reason or "max_iterations_hard"

            step_record.status = "completed"
            step_record.completed_at = time.time()
            step_record.output = {
                "completeness_score": completeness_score,
                "gap_followups": gap_followups_count,
                "duplicates_skipped": duplicates_skipped,
                "cache_new_entries": cache_new_entries,
                "recommendation": assessment.get("recommendation"),
                "goals_complete": goals_complete,
                "meets_threshold": meets_threshold,
                "assessment": assessment,
            }
            agent_state.completed_steps.append(step_record)
            agent_state.in_progress_step = None
            agent_state.pending_steps = []
            for task in agent_state.plan:
                if needs_plan_revision and task.status == "needs_revision":
                    continue
                task.status = "completed"
            agent_state.metadata["goal_ledger"] = self._goal_state_snapshot(goal_state)
            agent_state.metadata["last_iteration"] = {
                "iteration": iteration + 1,
                "duration_ms": int((time.perf_counter() - iteration_start) * 1000),
                "completeness_score": completeness_score,
                "gap_followups": gap_followups_count,
                "duplicates_skipped": duplicates_skipped,
                "cache_new_entries": cache_new_entries,
                "recommendation": assessment.get("recommendation"),
                "goals_complete": goals_complete,
                "pending_goals": self._pending_goal_ids(goal_state),
                "soft_limit_reached": soft_limit_reached,
            }
            if agent_state.metadata.get("timeline"):
                agent_state.metadata["timeline"][-1]["status"] = "completed"
                agent_state.metadata["timeline"][-1]["completed_at"] = step_record.completed_at
                agent_state.metadata["timeline"][-1]["completeness_score"] = completeness_score
            budget.register_step()
            agent_state.touch()
            session_store.save_research_state(agent_state)

            if pending_plan_revision_wait:
                agent_state.status = "needs_plan_revision"
                agent_state.touch()
                session_store.save_research_state(agent_state)
                pause_requested = False
                if job_control:
                    pause_requested = job_control.request_pause()
                yield telemetry(
                    "gating",
                    "awaiting_resume",
                    iteration=iteration + 1,
                    step_type="gating",
                    reasons=gating_reasons,
                    alignment_score=alignment_score,
                    novelty_score=novelty_score,
                )
                _control_notify_status(job_control, "plan_revision_required")
                await _control_wait_for_resume(job_control)
                if job_control and pause_requested and not job_control.finished:
                    _control_notify_status(job_control, "plan_revision_resumed")
                agent_state.status = "running"
                agent_state.touch()
                session_store.save_research_state(agent_state)
                _control_notify_status(job_control, "running")

            iteration += 1

            yield telemetry(
                "iteration",
                "complete",
                iteration=iteration,
                duration_ms=int((time.perf_counter() - iteration_start) * 1000),
                kg_complete=kg_complete,
                goal_state=self._goal_state_snapshot(goal_state),
                graph_summary=graph_summary_data,
                assessment=assessment,
                step_type="iteration",
                metrics={
                    "gap_followups": gap_followups_count,
                    "duplicates_skipped": duplicates_skipped,
                    "cache_new_entries": cache_new_entries,
                    "goals_complete": goals_complete,
                    "pending_goals": self._pending_goal_ids(goal_state),
                    "meets_threshold": meets_threshold,
                    "forced_stop": forced_stop,
                    "auto_completed": auto_completed,
                    "soft_limit_reached": soft_limit_reached,
                },
            )

            overall_metrics["gap_followups"] += gap_followups_count
            overall_metrics["duplicates_skipped"] += duplicates_skipped
            overall_metrics["cache_new_entries"] += cache_new_entries
            PROM_GAP_FOLLOWUPS.inc(gap_followups_count)
            PROM_DUPLICATES_SKIPPED.inc(duplicates_skipped)
            PROM_CACHE_NEW_ENTRIES.inc(cache_new_entries)
            iteration_duration = time.perf_counter() - iteration_start
            PROM_ITERATION_DURATION.labels(
                status="complete" if kg_complete else "continue"
            ).observe(iteration_duration)

        if termination_reason == "cancelled":
            final_summary = {
                "termination_reason": "cancelled",
                "iterations": iteration,
                "completeness_scores": completeness_scores,
                "metrics": overall_metrics,
                "goal_state": self._goal_state_snapshot(goal_state),
                "graph_id": active_graph_id,
                "budget": budget.to_dict() if budget else None,
            }
            agent_state.metadata["finalization"] = final_summary
            agent_state.status = "cancelled"
            agent_state.touch()
            session_store.save_research_state(agent_state)
            _control_notify_status(job_control, "cancelled")
            yield telemetry(
                "iterative_orchestration",
                "cancelled",
                iterations=iteration,
                termination_reason="cancelled",
            )
            yield {
                "event": "message.complete",
                "data": {
                    "session_id": session_id,
                    "content": "Research run cancelled before completion.",
                    "events": events,
                    "conversation": messages,
                    "metadata": final_summary,
                },
            }
            return

        # Generate final response
        yield telemetry("response_generation", "start", step_type="synthesis")

        # Prepare context from all searches
        context = "\n\n".join(all_search_results[:10])  # Top 10 results

        graph_snapshot = self._snapshot_graph(active_graph_id)
        graph_context = self._graph_context_for_synthesis(graph_snapshot)

        # Build final prompt
        final_prompt = self._build_final_response_prompt(
            user_query, context, assessment, graph_context
        )

        # Stream LLM response
        answer_parts = []
        async for chunk in self._stream_llm_response(final_prompt):
            answer_parts.append(chunk)
            yield {"event": "message.delta", "data": {"content": chunk}}

        answer = "".join(answer_parts)

        yield telemetry(
            "response_generation",
            "complete",
            total_iterations=iteration,
            completeness_scores=completeness_scores,
            final_score=completeness_scores[-1] if completeness_scores else 0.0,
            metrics=overall_metrics,
            step_type="synthesis",
        )

        final_reason = termination_reason
        if not final_reason:
            if iteration >= effective_hard:
                final_reason = "max_iterations_hard"
            elif iteration >= effective_max:
                final_reason = "max_iterations"
            else:
                final_reason = "threshold_met"

        yield telemetry(
            "iterative_orchestration",
            "complete",
            iterations=iteration,
            termination_reason=final_reason,
            step_type="iteration",
        )

        final_summary = {
            "termination_reason": final_reason,
            "iterations": iteration,
            "completeness_scores": completeness_scores,
            "metrics": overall_metrics,
            "goal_state": self._goal_state_snapshot(goal_state),
            "graph_id": active_graph_id,
            "budget": budget.to_dict() if budget else None,
        }
        agent_state.metadata["finalization"] = final_summary
        agent_state.status = (
            "completed"
            if final_reason in {"threshold_met", "planner_threshold_met", "goals_completed"}
            else final_reason
        )
        agent_state.touch()
        session_store.save_research_state(agent_state)
        _control_notify_status(job_control, agent_state.status)

        # Build conversation log
        conversation_log = messages + [{"role": "assistant", "content": answer}]

        yield {
            "event": "message.complete",
            "data": {
                "session_id": session_id,
                "content": answer,
                "events": events,
                "conversation": conversation_log,
                "metadata": {
                    "iterations": iteration,
                    "completeness_scores": completeness_scores,
                    "search_count": len(all_search_results),
                    "metrics": overall_metrics,
                    "goal_state": goal_state,
                    "graph_id": active_graph_id,
                    "termination_reason": final_reason,
                    "applied_max_iterations": effective_max,
                    "applied_max_iterations_hard": effective_hard,
                    "agent_state": agent_state.to_dict(),
                },
            },
        }

    async def _initialize_goal_ledger(self, query: str) -> Dict[str, Any]:
        prompt = f"""You maintain a goal ledger for a research orchestrator.

User request: {query}

Break the request into 3-6 concrete investigative goals that can be tracked over multiple iterations.

Return ONLY valid JSON:
{{
  "primary_goal": "concise summary of the user request",
  "goals": [
    {{"description": "goal description", "priority": 0.8, "status": "pending"}}
  ],
  "notes": "optional overview"
}}"""

        payload: Optional[Dict[str, Any]] = None
        try:
            response = await llm_complete(prompt)
            payload = self._extract_json_object(response)
        except Exception as exc:  # pragma: no cover - safety guard
            logger.warning("Goal ledger initialization failed (%s); using fallback", exc)

        return self._normalize_goal_state(payload, query)

    def _normalize_goal_state(
        self,
        payload: Optional[Dict[str, Any]],
        query: str,
    ) -> Dict[str, Any]:
        goals = []
        next_id = 1
        if isinstance(payload, dict):
            raw_goals = payload.get("goals") or payload.get("sub_goals") or []
            for item in raw_goals:
                if isinstance(item, dict):
                    description = (
                        item.get("description")
                        or item.get("goal")
                        or item.get("name")
                        or ""
                    )
                    priority = self._normalize_priority(item.get("priority"))
                    status = self._sanitize_goal_status(item.get("status"))
                else:
                    description = str(item)
                    priority = 0.5
                    status = "pending"

                description = description.strip()
                if not description:
                    continue
                goal_id = f"G{next_id}"
                next_id += 1
                goals.append(
                    {
                        "id": goal_id,
                        "description": description,
                        "status": status,
                        "priority": priority,
                        "source": "initial",
                    }
                )

        if not goals:
            goals = [
                {
                    "id": "G1",
                    "description": query.strip() or "Resolve the user request",
                    "status": "pending",
                    "priority": 1.0,
                    "source": "default",
                }
            ]
            next_id = 2

        state = {
            "primary_goal": (payload or {}).get("primary_goal", query),
            "goals": goals,
            "discovered_goals": [],
            "history": [],
            "version": 1,
            "next_id": next_id,
        }

        notes = (payload or {}).get("notes")
        if notes:
            state["notes"] = notes
        return state

    def _goal_state_snapshot(
        self,
        goal_state: Optional[Dict[str, Any]],
        limit: int = 12,
    ) -> Dict[str, Any]:
        snapshot: Dict[str, Any] = {
            "primary_goal": (goal_state or {}).get("primary_goal"),
            "goals": [],
            "total": 0,
            "active": 0,
            "completed": 0,
        }
        if not isinstance(goal_state, dict):
            return snapshot

        goals = goal_state.get("goals") or []
        snapshot["total"] = len(goals)
        truncated = goals[:limit]
        for goal in truncated:
            status = goal.get("status", "pending")
            if status != "complete":
                snapshot["active"] += 1
            else:
                snapshot["completed"] += 1
            snapshot["goals"].append(
                {
                    "id": goal.get("id"),
                    "description": goal.get("description"),
                    "status": status,
                    "priority": goal.get("priority"),
                    "parent_goal_id": goal.get("parent_goal_id"),
                }
            )

        if len(goals) > limit:
            snapshot["truncated"] = len(goals) - limit

        return snapshot

    def _are_goals_complete(self, goal_state: Optional[Dict[str, Any]]) -> bool:
        if not goal_state:
            return True
        goals = goal_state.get("goals") or []
        if not goals:
            return True
        return all(goal.get("status") == "complete" for goal in goals)

    def _pending_goal_ids(self, goal_state: Optional[Dict[str, Any]]) -> List[str]:
        if not goal_state:
            return []
        return [
            goal.get("id")
            for goal in goal_state.get("goals", [])
            if goal.get("status") != "complete"
        ]

    def _auto_complete_goals(self, goal_state: Dict[str, Any], iteration: int) -> List[str]:
        completed_ids: List[str] = []
        for goal in goal_state.get("goals", []):
            if goal.get("status") == "complete":
                continue
            goal["status"] = "complete"
            goal["completed_iteration"] = iteration + 1
            goal.setdefault("evidence_iterations", []).append(iteration + 1)
            completed_ids.append(goal.get("id"))

        if completed_ids:
            goal_state.setdefault("history", []).append(
                {
                    "iteration": iteration + 1,
                    "event": "auto_complete",
                    "completed": completed_ids,
                }
            )

        return completed_ids

    def _sanitize_goal_status(self, status: Optional[str]) -> str:
        valid_statuses = {"pending", "in_progress", "complete"}
        if not isinstance(status, str):
            return "pending"
        status_lower = status.strip().lower().replace("-", "_")
        if status_lower not in valid_statuses:
            return "pending"
        return status_lower

    def _normalize_priority(self, value: Any) -> float:
        try:
            priority = float(value)
        except (TypeError, ValueError):
            priority = 0.5
        return max(0.0, min(1.0, priority))

    def _extract_json_object(self, text: str) -> Optional[Dict[str, Any]]:
        if not text:
            return None
        json_start = text.find("{")
        json_end = text.rfind("}")
        if json_start == -1 or json_end == -1 or json_end <= json_start:
            return None
        snippet = text[json_start : json_end + 1]
        try:
            return json.loads(snippet)
        except json.JSONDecodeError:
            return None

    def _format_goal_ledger(self, goal_state: Dict[str, Any]) -> str:
        lines = []
        for goal in goal_state.get("goals", []):
            lines.append(
                f"- {goal.get('id')}: [{goal.get('status')}] priority={goal.get('priority')} :: {goal.get('description')}"
            )
        if not lines:
            lines.append("- No goals defined.")
        return "\n".join(lines)

    def _update_goal_state_from_plan(
        self,
        goal_state: Dict[str, Any],
        plan: Dict[str, Any],
        iteration: int,
    ) -> Dict[str, Any]:
        if not plan:
            return {}

        focus_candidates: List[str] = []
        goal_overview = plan.get("goal_overview") or {}
        if isinstance(goal_overview, dict):
            focus_candidates.extend(goal_overview.get("active") or goal_overview.get("focus") or [])
        focus_candidates.extend(plan.get("goal_focus", []))

        for query_obj in plan.get("search_queries", []):
            if isinstance(query_obj, dict):
                goal_id = query_obj.get("goal_id")
                if goal_id:
                    focus_candidates.append(str(goal_id))

        focus_ids = []
        seen: Set[str] = set()
        for candidate in focus_candidates:
            if not candidate:
                continue
            goal_id = str(candidate).strip()
            if goal_id and goal_id not in seen:
                seen.add(goal_id)
                focus_ids.append(goal_id)

        newly_in_progress = 0
        for goal in goal_state.get("goals", []):
            if goal.get("id") in focus_ids and goal.get("status") == "pending":
                goal["status"] = "in_progress"
                goal["last_updated_iteration"] = iteration + 1
                newly_in_progress += 1

        if focus_ids:
            goal_state.setdefault("history", []).append(
                {
                    "iteration": iteration + 1,
                    "event": "plan_focus",
                    "focus_goals": focus_ids,
                }
            )

        if newly_in_progress or focus_ids:
            active_goals = sum(1 for goal in goal_state.get("goals", []) if goal.get("status") != "complete")
            return {
                "focused_goals": focus_ids,
                "newly_in_progress": newly_in_progress,
                "active_goals": active_goals,
            }

        return {}

    def _truncate_text(self, text: str, limit: int = 4000) -> str:
        if not text:
            return ""
        trimmed = text.strip()
        if len(trimmed) <= limit:
            return trimmed
        return trimmed[:limit] + " … (truncated)"

    def _build_search_digest(
        self,
        search_results: List[str],
        max_items: int = 3,
        item_char_limit: int = 400,
    ) -> str:
        if not search_results or max_items <= 0:
            return ""
        selected = search_results[-max_items:]
        lines = []
        for idx, excerpt in enumerate(selected, start=1):
            snippet = self._truncate_text(excerpt or "", limit=item_char_limit)
            if snippet:
                lines.append(f"{idx}. {snippet}")
        return "\n".join(lines)

    def _summarize_previous_assessment(self, assessment: Optional[Dict[str, Any]]) -> str:
        if not assessment:
            return ""
        lines = ["**Previous Assessment Snapshot:**"]
        if "completeness_score" in assessment:
            lines.append(f"- Completeness: {float(assessment['completeness_score']):.2f}")
        recommendation = assessment.get("recommendation")
        if recommendation:
            lines.append(f"- Recommendation: {recommendation}")
        covered = assessment.get("covered_aspects") or []
        missing = assessment.get("missing_aspects") or []
        if covered:
            lines.append(f"- Covered: {', '.join(map(str, covered[:3]))}")
        if missing:
            lines.append(f"- Missing: {', '.join(map(str, missing[:3]))}")
        alignment = assessment.get("alignment_score")
        novelty = assessment.get("novelty_score")
        if alignment is not None or novelty is not None:
            score_line = []
            if alignment is not None:
                score_line.append(f"alignment {alignment:.2f}")
            if novelty is not None:
                score_line.append(f"novelty {novelty:.2f}")
            if score_line:
                lines.append("- Scores: " + ", ".join(score_line))
        return "\n".join(lines)

    def _convert_plan_to_tasks(self, plan: Dict[str, Any], iteration: int) -> Tuple[List[PlanTask], Dict[int, str]]:
        tasks: List[PlanTask] = []
        mapping: Dict[int, str] = {}
        search_queries = plan.get("search_queries") or []
        if isinstance(search_queries, list):
            for index, item in enumerate(search_queries, start=1):
                if isinstance(item, dict):
                    query_text = item.get("query")
                    if not query_text:
                        continue
                    acceptance = []
                    criteria = item.get("acceptance_criteria")
                    if isinstance(criteria, list):
                        acceptance = [str(entry) for entry in criteria if entry]
                    description = query_text
                    if item.get("focus"):
                        description = f"{query_text} (focus: {item.get('focus')})"
                    coverage_target = item.get("coverage_target")
                    priority = item.get("priority")
                    risks = item.get("risks")
                    risk_text = None
                    if isinstance(risks, list):
                        risk_text = ", ".join(str(r) for r in risks if r)
                    elif isinstance(risks, str):
                        risk_text = risks
                    tasks.append(
                        PlanTask(
                            id=f"iter-{iteration + 1}-task-{index}",
                            task_type="search",
                            description=description,
                            acceptance_criteria=acceptance,
                            status="in_progress",
                            rationale=item.get("rationale"),
                            coverage_target=float(coverage_target) if coverage_target is not None else None,
                            priority=float(priority) if priority is not None else None,
                            risk=risk_text,
                        )
                    )
                    mapping[index - 1] = tasks[-1].id
                elif isinstance(item, str):
                    tasks.append(
                        PlanTask(
                            id=f"iter-{iteration + 1}-task-{index}",
                            task_type="search",
                            description=item,
                            acceptance_criteria=[],
                            status="in_progress",
                            coverage_target=None,
                            priority=None,
                            risk=None,
                        )
                    )
                    mapping[index - 1] = tasks[-1].id
        if not tasks and plan.get("analysis"):
            tasks.append(
                PlanTask(
                    id=f"iter-{iteration + 1}-analysis",
                    task_type="search",
                    description="Assess query coverage and remaining gaps",
                    acceptance_criteria=[],
                    status="in_progress",
                    rationale=plan.get("analysis"),
                    coverage_target=None,
                    priority=None,
                    risk=None,
                )
            )
        return tasks, mapping

    def _enqueue_plan_revision(
        self,
        agent_state: AgentState,
        revision_entry: Dict[str, Any],
    ) -> None:
        revision_id = revision_entry.setdefault("revision_id", f"rev-{uuid.uuid4().hex[:8]}")
        revision_entry.setdefault("timestamp", time.time())
        queue: List[Dict[str, Any]] = list(agent_state.metadata.get("plan_revision_queue") or [])
        queue.append(dict(revision_entry))
        agent_state.metadata["plan_revision_queue"] = queue

        history: List[Dict[str, Any]] = list(agent_state.metadata.get("plan_revision_history") or [])
        history.append({**revision_entry, "status": "queued"})
        agent_state.metadata["plan_revision_history"] = history
        agent_state.metadata["needs_plan_revision"] = True

    @staticmethod
    def _peek_plan_revision(agent_state: AgentState) -> Optional[Dict[str, Any]]:
        queue = agent_state.metadata.get("plan_revision_queue")
        if not queue:
            return None
        if isinstance(queue, list) and queue:
            # Return shallow copy so callers can mutate without affecting queue
            return dict(queue[0])
        return None

    def _mark_revision_applied(
        self,
        agent_state: AgentState,
        revision_entry: Dict[str, Any],
        iteration: int,
        appended_queries: List[str],
    ) -> None:
        revision_id = revision_entry.get("revision_id")
        queue = [
            item for item in (agent_state.metadata.get("plan_revision_queue") or [])
            if item.get("revision_id") != revision_id
        ]
        agent_state.metadata["plan_revision_queue"] = queue
        agent_state.metadata["needs_plan_revision"] = bool(queue)

        history = agent_state.metadata.get("plan_revision_history") or []
        for record in history:
            if record.get("revision_id") == revision_id:
                record["status"] = "applied"
                record["applied_iteration"] = iteration + 1
                record["appended_queries"] = appended_queries
                break
        agent_state.metadata["plan_revision_history"] = history
        agent_state.metadata.setdefault("plan_revision_applied", []).append(
            {
                **revision_entry,
                "status": "applied",
                "applied_iteration": iteration + 1,
                "appended_queries": appended_queries,
            }
        )

    @staticmethod
    def _apply_revision_directives(plan: Dict[str, Any], revision_entry: Dict[str, Any]) -> List[str]:
        appended: List[str] = []
        if not revision_entry:
            return appended

        follow_ups = [
            item.strip()
            for item in (revision_entry.get("follow_up_queries") or [])
            if isinstance(item, str) and item.strip()
        ]
        if not follow_ups:
            plan.setdefault("revision_reasons", revision_entry.get("reasons") or [])
            plan.setdefault("refocus_actions", revision_entry.get("refocus") or [])
            return appended

        plan.setdefault("search_queries", [])
        existing_queries: Set[str] = set()
        for entry in plan["search_queries"]:
            if isinstance(entry, dict):
                query_text = entry.get("query")
            else:
                query_text = entry
            if isinstance(query_text, str):
                existing_queries.add(query_text.strip().lower())

        for follow_up in follow_ups:
            key = follow_up.lower()
            if key in existing_queries:
                continue
            existing_queries.add(key)
            rationale = "Critic follow-up to address plan revision"
            description = revision_entry.get("refocus") or revision_entry.get("reasons") or []
            if description:
                rationale = f"{rationale}: {description[0]}"
            plan["search_queries"].append(
                {
                    "query": follow_up,
                    "rationale": rationale,
                    "origin": "critic_follow_up",
                    "expected_value": 0.65,
                    "priority": 0.8,
                    "acceptance_criteria": ["Satisfy critic follow-up guidance"],
                }
            )
            appended.append(follow_up)

        plan.setdefault("revision_reasons", revision_entry.get("reasons") or [])
        plan.setdefault("refocus_actions", revision_entry.get("refocus") or [])
        return appended

    def _build_revision_tasks(
        self,
        revision_entry: Dict[str, Any],
        iteration: int,
        start_index: int,
    ) -> List[PlanTask]:
        tasks: List[PlanTask] = []
        refocus_items = [
            item.strip()
            for item in (revision_entry.get("refocus") or [])
            if isinstance(item, str) and item.strip()
        ]
        for offset, note in enumerate(refocus_items, start=1):
            tasks.append(
                PlanTask(
                    id=f"iter-{iteration + 1}-refocus-{start_index + offset}",
                    task_type="triage",
                    description=f"Refocus: {note}",
                    acceptance_criteria=[],
                    status="pending",
                    rationale="Critic refocus recommendation",
                )
            )
        return tasks

    async def _refine_goal_ledger(
        self,
        goal_state: Dict[str, Any],
        iteration: int,
        findings_text: str,
        graph_summary: str,
        plan: Dict[str, Any],
    ) -> Dict[str, Any]:
        trimmed_findings = self._truncate_text(findings_text, limit=3500)
        trimmed_summary = self._truncate_text(graph_summary, limit=1500)
        plan_section = self._truncate_text(json.dumps(plan.get("search_queries", []), indent=2), limit=1500)

        prompt = f"""You maintain a goal ledger for a research orchestrator.

Primary goal: {goal_state.get("primary_goal")}

Current goal ledger:
{self._format_goal_ledger(goal_state)}

New findings from iteration {iteration + 1}:
{trimmed_findings or "(no findings)"}

Knowledge graph summary:
{trimmed_summary or "(no summary)"}

Search queries executed:
{plan_section or "[]"}

Identify which goals are complete, which remain active, and whether new goals should be added (e.g. newly discovered shell companies related to the request). Only add goals that advance the primary objective. Update statuses to reflect progress.

Return ONLY valid JSON:
{{
  "completed_goal_ids": ["G1"],
  "status_updates": {{"G2": "in_progress"}},
  "new_goals": [
    {{"description": "Investigate ShellCo investments", "parent_goal_id": "G1", "priority": 0.8, "status": "pending"}}
  ],
  "notes": "optional ledger note"
}}"""

        payload: Optional[Dict[str, Any]] = None
        try:
            response = await llm_complete(prompt)
            payload = self._extract_json_object(response)
        except Exception as exc:  # pragma: no cover - safety guard
            logger.warning("Goal ledger refinement failed (%s); skipping updates", exc)
            return {}

        if not isinstance(payload, dict):
            return {}

        completed_ids = payload.get("completed_goal_ids") or []
        status_updates = payload.get("status_updates") or {}
        new_goals_payload = payload.get("new_goals") or []
        notes = payload.get("notes")

        summary = {
            "completed": 0,
            "new": 0,
            "status_changes": 0,
        }
        completed_list: List[str] = []
        new_goal_ids: List[str] = []

        for goal in goal_state.get("goals", []):
            if goal.get("id") in completed_ids and goal.get("status") != "complete":
                goal["status"] = "complete"
                goal["completed_iteration"] = iteration + 1
                goal.setdefault("evidence_iterations", []).append(iteration + 1)
                summary["completed"] += 1
                completed_list.append(goal.get("id"))

        if isinstance(status_updates, dict):
            for goal_id, new_status in status_updates.items():
                sanitized_status = self._sanitize_goal_status(new_status)
                if not goal_id:
                    continue
                for goal in goal_state.get("goals", []):
                    if goal.get("id") == goal_id and goal.get("status") != sanitized_status:
                        goal["status"] = sanitized_status
                        goal["last_updated_iteration"] = iteration + 1
                        summary["status_changes"] += 1

        for new_goal in new_goals_payload:
            if not isinstance(new_goal, dict):
                continue
            description = str(
                new_goal.get("description")
                or new_goal.get("goal")
                or new_goal.get("name")
                or ""
            ).strip()
            if not description:
                continue
            goal_id = f"G{goal_state.get('next_id', len(goal_state.get('goals', [])) + 1)}"
            goal_state["next_id"] = goal_state.get("next_id", len(goal_state.get("goals", [])) + 1) + 1
            normalized_goal = {
                "id": goal_id,
                "description": description,
                "status": self._sanitize_goal_status(new_goal.get("status") or "pending"),
                "priority": self._normalize_priority(new_goal.get("priority")),
                "source": "refinement",
                "parent_goal_id": new_goal.get("parent_goal_id"),
                "reason": new_goal.get("reason"),
                "added_iteration": iteration + 1,
            }
            goal_state.setdefault("goals", []).append(normalized_goal)
            goal_state.setdefault("discovered_goals", []).append(normalized_goal)
            summary["new"] += 1
            new_goal_ids.append(goal_id)

        if notes:
            goal_state.setdefault("notes_log", []).append(
                {"iteration": iteration + 1, "note": notes}
            )

        goal_state["version"] = goal_state.get("version", 1) + 1
        goal_state.setdefault("history", []).append(
            {
                "iteration": iteration + 1,
                "event": "refinement",
                "completed": completed_list,
                "new_goals": new_goal_ids,
            }
        )

        active_goals = sum(1 for goal in goal_state.get("goals", []) if goal.get("status") != "complete")
        summary["active_goals"] = active_goals
        if completed_list:
            summary["completed_goal_ids"] = completed_list
        if new_goal_ids:
            summary["new_goal_ids"] = new_goal_ids

        if notes:
            summary["note"] = notes

        if summary["completed"] or summary["new"] or summary["status_changes"]:
            return summary
        return {}

    def _augment_with_gap_queries(
        self,
        search_queries: List[Dict[str, Any]],
        gap_suggestions: List[Dict[str, Any]],
        iteration: int,
        telemetry,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        augmented = list(search_queries)
        telemetry_payloads: List[Dict[str, Any]] = []

        if not gap_suggestions or self.max_gap_suggestions <= 0:
            return augmented, telemetry_payloads

        existing = {
            (item.get("query") or "").strip().lower()
            for item in augmented
            if item.get("query")
        }

        added = 0
        for suggestion in gap_suggestions:
            query = (suggestion.get("query") or "").strip()
            if not query:
                continue
            key = query.lower()
            if key in existing:
                continue
            augmented.append(
                {
                    "query": query,
                    "rationale": suggestion.get(
                        "description",
                        suggestion.get("reason", "Follow-up on graph gap"),
                    ),
                    "expected_value": suggestion.get("expected_value", 0.7),
                    "gap_reason": suggestion.get("reason"),
                }
            )
            existing.add(key)
            added += 1
            telemetry_payloads.append(
                telemetry(
                    "search",
                    "gap_followup_added",
                    iteration=iteration + 1,
                    step_type="search",
                    query=query[:180],
                    reason=suggestion.get("reason", "gap"),
                    plan_task_id=None,
                )
            )
            if added >= self.max_gap_suggestions:
                break

        return augmented, telemetry_payloads

    def _summarize_graph(self, graph_id: Optional[str]) -> Tuple[str, List[Dict[str, Any]], Dict[str, Any]]:
        snapshot = self._snapshot_graph(graph_id)
        nodes = snapshot.get("nodes", []) or []
        edges = snapshot.get("edges", []) or []
        counts = snapshot.get("counts", {}) or {}

        total_nodes = counts.get("total_nodes", len(nodes))
        total_edges = counts.get("total_edges", len(edges))

        node_info: Dict[str, Dict[str, Any]] = {}
        label_counter: Counter = Counter()
        degrees: Dict[str, int] = {}
        node_labels: Dict[str, str] = {}

        for node in nodes:
            node_id = node.get("id") or (node.get("properties") or {}).get("id")
            if not node_id:
                continue
            props = node.get("properties") or {}
            label = node.get("label") or props.get("type") or "Concept"
            name = props.get("name") or str(node_id)
            node_type = props.get("type") or label
            node_info[str(node_id)] = {"name": name, "type": node_type}
            node_labels[str(node_id)] = label
            label_counter[label] += 1
            degrees[str(node_id)] = 0

        relation_counter: Counter = Counter()
        low_conf_edges: List[Dict[str, Any]] = []
        missing_timestamp_edges: List[Dict[str, Any]] = []

        for edge in edges:
            source = str(edge.get("source")) if edge.get("source") is not None else None
            target = str(edge.get("target")) if edge.get("target") is not None else None
            edge_type = edge.get("type") or "RELATES_TO"
            props = edge.get("properties") or {}
            relation_counter[edge_type] += 1

            if source in degrees:
                degrees[source] += 1
            if target in degrees:
                degrees[target] += 1

            confidence = props.get("confidence")
            try:
                confidence_val = float(confidence) if confidence is not None else None
            except (TypeError, ValueError):
                confidence_val = None

            timestamp = props.get("timestamp")

            if confidence_val is not None and confidence_val < 0.7:
                low_conf_edges.append({
                    "source": source,
                    "target": target,
                    "type": edge_type,
                    "properties": props,
                })
            if timestamp in (None, ""):
                missing_timestamp_edges.append({
                    "source": source,
                    "target": target,
                    "type": edge_type,
                    "properties": props,
                })

        isolated_nodes = [
            {"id": node_id, **info}
            for node_id, info in node_info.items()
            if degrees.get(node_id, 0) == 0
        ]

        top_entity_types = ", ".join(
            f"{label}: {count}"
            for label, count in label_counter.most_common(5)
        ) or "none"
        top_rel_types = ", ".join(
            f"{rtype}: {count}"
            for rtype, count in relation_counter.most_common(5)
        ) or "none"

        summary_lines = [
            f"- Total nodes: {total_nodes}",
            f"- Total edges: {total_edges}",
            f"- Top entity types: {top_entity_types}",
            f"- Top relationship types: {top_rel_types}",
        ]

        if isolated_nodes:
            names = ", ".join(info["name"] for info in isolated_nodes[:5])
            summary_lines.append(f"- Isolated entities: {names}")

        if low_conf_edges:
            summary_lines.append(
                f"- Low-confidence edges (<0.7): {len(low_conf_edges)}"
            )

        if missing_timestamp_edges:
            summary_lines.append(
                f"- Edges missing timestamps: {len(missing_timestamp_edges)}"
            )

        summary_text = "\n".join(summary_lines)

        gap_suggestions: List[Dict[str, Any]] = []

        # Entity-type-specific heuristics for isolated nodes
        for node in isolated_nodes[: self.max_gap_suggestions]:
            gap_suggestions.append(
                {
                    "reason": "isolated_node",
                    "entity": node.get("name"),
                    "query": self._suggest_query_for_isolated(node, node_labels),
                    "description": f"Isolated entity in KG: {node.get('name')} ({node.get('type')})",
                }
            )

        remaining_slots = max(self.max_gap_suggestions - len(gap_suggestions), 0)

        if remaining_slots > 0:
            for edge in low_conf_edges:
                source_name = node_info.get(edge.get("source"), {}).get("name", edge.get("source"))
                target_name = node_info.get(edge.get("target"), {}).get("name", edge.get("target"))
                gap_suggestions.append(
                    {
                        "reason": "low_confidence_edge",
                        "entity": f"{source_name} ↔ {target_name}",
                        "query": f"Verify reliable sources for the relationship between {source_name} and {target_name}",
                        "description": f"Low confidence edge ({edge.get('type')}): {source_name} ↔ {target_name}",
                    }
                )
                remaining_slots -= 1
                if remaining_slots <= 0:
                    break

        if remaining_slots > 0:
            for edge in missing_timestamp_edges:
                source_name = node_info.get(edge.get("source"), {}).get("name", edge.get("source"))
                target_name = node_info.get(edge.get("target"), {}).get("name", edge.get("target"))
                gap_suggestions.append(
                    {
                        "reason": "missing_timestamp",
                        "entity": f"{source_name} ↔ {target_name}",
                        "query": f"Find timeline details (timestamp) for the {edge.get('type', 'relationship')} between {source_name} and {target_name}",
                        "description": f"Relationship missing timestamp: {source_name} ↔ {target_name}",
                    }
                )
                remaining_slots -= 1
                if remaining_slots <= 0:
                    break

        summary_data = {
            "total_nodes": total_nodes,
            "total_edges": total_edges,
            "isolated_count": len(isolated_nodes),
            "low_conf_count": len(low_conf_edges),
            "missing_timestamp_count": len(missing_timestamp_edges),
        }

        return summary_text, gap_suggestions, summary_data

    def _suggest_query_for_isolated(self, node: Dict[str, Any], labels: Dict[str, str]) -> str:
        name = node.get("name")
        node_type = (node.get("type") or "Concept").lower()
        label = labels.get(node.get("id"), "Concept").lower() if node.get("id") else node_type

        if any(keyword in node_type for keyword in ["person", "executive", "founder", "ceo"]):
            return f"Find notable partnerships, positions, or public statements involving {name}."
        if "organization" in node_type or "company" in node_type or "corporation" in label:
            return f"Find recent collaborations, investments, or product announcements involving {name}."
        if "product" in node_type or "service" in node_type:
            return f"Find launch details, integrations, or adoption stories related to {name}."
        if "event" in node_type:
            return f"Collect context, participants, or outcomes for the event {name}."
        return f"Find additional context or relationships involving {name}."

    def _graph_context_for_synthesis(self, snapshot: Dict[str, Any]) -> str:
        nodes = snapshot.get("nodes", []) or []
        edges = snapshot.get("edges", []) or []
        counts = snapshot.get("counts", {}) or {}

        total_nodes = counts.get("total_nodes", len(nodes))
        total_edges = counts.get("total_edges", len(edges))

        node_lookup: Dict[str, Dict[str, str]] = {}
        for node in nodes:
            node_id = str(node.get("id") or (node.get("properties") or {}).get("id") or "")
            props = node.get("properties") or {}
            name = props.get("name") or node_id
            node_lookup[node_id] = {
                "name": name,
                "type": props.get("type") or node.get("label") or "Concept",
            }

        def edge_confidence(edge: Dict[str, Any]) -> float:
            try:
                return float(edge.get("properties", {}).get("confidence", 0))
            except (TypeError, ValueError):
                return 0.0

        def format_edge(edge: Dict[str, Any]) -> str:
            source = str(edge.get("source"))
            target = str(edge.get("target"))
            edge_type = edge.get("type") or "RELATES_TO"
            props = edge.get("properties") or {}

            source_name = node_lookup.get(source, {}).get("name", source)
            target_name = node_lookup.get(target, {}).get("name", target)
            confidence = props.get("confidence")
            timestamp = props.get("timestamp")
            source_url = props.get("source_url")
            description = props.get("description")

            details: List[str] = []
            if description:
                details.append(description)
            if timestamp:
                details.append(f"timestamp: {timestamp}")
            if confidence is not None:
                details.append(f"confidence: {confidence}")
            if source_url:
                details.append(f"source: {source_url}")

            detail_text = f" ({'; '.join(details)})" if details else ""
            return f"{source_name} --[{edge_type}]--> {target_name}{detail_text}"

        sorted_edges = sorted(edges, key=edge_confidence, reverse=True)
        top_edges = [format_edge(edge) for edge in sorted_edges[:10]]

        connected_nodes = {
            str(edge.get("source"))
            for edge in edges
            if edge.get("source") is not None
        } | {
            str(edge.get("target"))
            for edge in edges
            if edge.get("target") is not None
        }
        standalone = [
            f"{info.get('name')} ({info.get('type')})"
            for node_id, info in node_lookup.items()
            if node_id and node_id not in connected_nodes
        ][:5]

        lines = [
            f"Total entities: {total_nodes}",
            f"Total relationships: {total_edges}",
        ]

        if top_edges:
            lines.append("Key relationships:")
            for rel in top_edges:
                lines.append(f"- {rel}")

        if standalone:
            lines.append("Isolated entities needing more context:")
            for name in standalone:
                lines.append(f"- {name}")

        return "\n".join(lines)

    def _build_shared_memory_context(self, query: str) -> str:
        memory = self.web_search_agent.get_memory()
        if memory is None:
            return ""

        chunks = self._memory_chunks_from_content(getattr(memory, "content", {}))
        if not chunks:
            return ""

        query_vec = embed_text(query)
        if query_vec is not None:
            query_vec = self._normalize_vector(query_vec)

        scored: List[Tuple[float, str]] = []
        if query_vec is not None:
            for text in chunks:
                vec = embed_text(text)
                if vec is None:
                    continue
                vec = self._normalize_vector(vec)
                if vec.shape != query_vec.shape:
                    logger.debug(
                        "Skipping memory chunk due to embedding dimension mismatch (query=%s, chunk=%s)",
                        query_vec.shape,
                        vec.shape,
                    )
                    continue
                score = float(np.dot(query_vec, vec))
                scored.append((score, text))

        if scored:
            scored.sort(key=lambda item: item[0], reverse=True)
            top_chunks = [text for score, text in scored[: self.memory_top_k]]
        else:
            top_chunks = chunks[: self.memory_top_k]

        if not top_chunks:
            return ""

        return "\n".join(f"- {chunk}" for chunk in top_chunks)

    def _memory_chunks_from_content(self, content: Dict[str, Any]) -> List[str]:
        chunks: List[str] = []

        for pattern in content.get("successful_search_patterns", []) or []:
            if isinstance(pattern, dict):
                query = pattern.get("query")
                results_quality = pattern.get("results_quality")
                sources_found = pattern.get("sources_found")
                summary_parts = []
                if query:
                    summary_parts.append(f"Successful query '{query}'")
                if results_quality is not None:
                    summary_parts.append(f"quality score {results_quality}")
                if sources_found is not None:
                    summary_parts.append(f"sources found: {sources_found}")
                if summary_parts:
                    chunks.append("; ".join(summary_parts))
            elif isinstance(pattern, str):
                chunks.append(pattern)

        for source in content.get("reliable_sources", []) or []:
            if isinstance(source, dict):
                domain = source.get("domain")
                credibility = source.get("credibility")
                topics = source.get("topics")
                parts = []
                if domain:
                    parts.append(f"Trusted domain {domain}")
                if credibility is not None:
                    parts.append(f"credibility {credibility}")
                if topics:
                    if isinstance(topics, list):
                        parts.append(f"topics: {', '.join(map(str, topics))}")
                    else:
                        parts.append(f"topics: {topics}")
                if parts:
                    chunks.append("; ".join(parts))
            elif isinstance(source, str):
                chunks.append(source)

        for heuristic in content.get("learned_heuristics", []) or []:
            if isinstance(heuristic, str):
                chunks.append(f"Heuristic: {heuristic}")

        cache_awareness = content.get("cache_awareness") or {}
        for strategy in cache_awareness.get("learned_cache_strategies", []) or []:
            if isinstance(strategy, str):
                chunks.append(f"Cache strategy: {strategy}")

        research_effectiveness = content.get("research_effectiveness") or {}
        avg_entities = research_effectiveness.get("avg_entities_per_search")
        if avg_entities:
            chunks.append(f"Average entities per search: {avg_entities}")

        chunks.extend(self._flatten_memory(content, limit=50))

        seen: Set[str] = set()
        deduped: List[str] = []
        for chunk in chunks:
            text = str(chunk).strip()
            if not text or text in seen:
                continue
            seen.add(text)
            deduped.append(text)
        return deduped

    def _flatten_memory(self, obj: Any, limit: int = 100) -> List[str]:
        results: List[str] = []

        def _recurse(value: Any, path: str):
            if len(results) >= limit:
                return
            if isinstance(value, dict):
                for key, val in value.items():
                    new_path = f"{path}{key}" if not path else f"{path} -> {key}"
                    _recurse(val, new_path)
            elif isinstance(value, list):
                for item in value:
                    _recurse(item, path)
            else:
                text = str(value).strip()
                if text:
                    results.append(f"{path}: {text}" if path else text)

        _recurse(obj, "")
        return results[:limit]

    def _normalize_vector(self, vec: np.ndarray) -> np.ndarray:
        array = np.asarray(vec, dtype=np.float32)
        norm = np.linalg.norm(array)
        if norm:
            array = array / norm
        return array

    def _snapshot_graph(self, graph_id: Optional[str]) -> Dict[str, Any]:
        try:
            return self.store.snapshot(limit_nodes=200, limit_edges=400, graph_id=graph_id)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Graph snapshot failed: %s", exc)
            return {"nodes": [], "edges": [], "counts": {"total_nodes": 0, "total_edges": 0}}

    async def _plan_search_strategy(
        self,
        query: str,
        iteration: int,
        cache_stats: Dict,
        previous_results: List[str],
        graph_summary: str,
        gap_suggestions: List[Dict[str, Any]],
        goal_state: Dict[str, Any],
        revision_directives: Optional[Dict[str, Any]] = None,
    ) -> Dict:
        """Use Gemini thinking mode to plan search strategy.

        Args:
            query: User's original query
            iteration: Current iteration number
            cache_stats: URL cache statistics
            previous_results: Search results from previous iterations
            graph_summary: Textual summary of current KG state
            gap_suggestions: Auto-generated follow-up suggestions based on KG gaps
            revision_directives: Optional gating context requiring plan revision

        Returns:
            Dictionary with planning decisions
        """
        goal_context = self._format_goal_ledger(goal_state)
        gap_lines = "\n".join(
            f"- {suggestion.get('description', suggestion.get('reason', 'gap'))}: {suggestion.get('query', '')}"
            for suggestion in gap_suggestions[: self.max_gap_suggestions]
        ) or "- None identified"

        revision_lines: List[str] = []
        if revision_directives:
            reasons = [
                reason for reason in revision_directives.get("reasons", [])
                if isinstance(reason, str) and reason.strip()
            ]
            if reasons:
                revision_lines.append("Reasons to revise plan:")
                revision_lines.extend(f"- {reason}" for reason in reasons)
            refocus = [
                note for note in revision_directives.get("refocus", [])
                if isinstance(note, str) and note.strip()
            ]
            if refocus:
                revision_lines.append("Refocus recommendations:")
                revision_lines.extend(f"- {note}" for note in refocus)
            follow_ups = [
                item for item in revision_directives.get("follow_up_queries", [])
                if isinstance(item, str) and item.strip()
            ]
            if follow_ups:
                revision_lines.append("Critic follow-up queries to incorporate:")
                revision_lines.extend(f"- {item}" for item in follow_ups)
            alignment_score = revision_directives.get("alignment_score")
            novelty_score = revision_directives.get("novelty_score")
            if alignment_score is not None or novelty_score is not None:
                revision_lines.append(
                    "Latest critic scores:"
                )
                if alignment_score is not None:
                    revision_lines.append(f"- alignment_score: {alignment_score:.2f}")
                if novelty_score is not None:
                    revision_lines.append(f"- novelty_score: {novelty_score:.2f}")

        revision_block = ""
        if revision_lines:
            revision_block = "\n**Plan Revision Signals:**\n" + "\n".join(revision_lines)

        planning_prompt = f"""You are a master research orchestrator planning comprehensive knowledge graph construction.

**User Query:** {query}

**Current Iteration:** {iteration + 1}/{self.max_iterations}

**Goal Ledger (track coverage and completeness):**
{goal_context}

**Current State:**
- Cached URLs: {cache_stats.get('total_urls', 0)}
- Unique domains accessed: {cache_stats.get('unique_domains', 0)}
- Previous search results: {len(previous_results)}

**Knowledge Graph Summary:**
{graph_summary}

**Auto-Generated Gap Suggestions:**
{gap_lines}
{revision_block}

**Your Task:**
Analyze what information is still needed and plan 3-5 specific search queries that will fill knowledge gaps WITHOUT duplicating existing sources. Prioritize active goals from the ledger and note which goal each query supports. Pay special attention to the graph summary and gap suggestions above.

Think step-by-step:
1. What aspects of the query have we covered?
2. What information is still missing?
3. Which searches would provide the most value (including addressing graph gaps)?
4. Should we continue or is current knowledge sufficient?

Respond with ONLY a JSON object:
{{
  "analysis": "Brief analysis of current state",
  "gaps": ["gap1", "gap2"],
  "goal_focus": ["G1", "G2"],
  "search_queries": [
    {{
      "query": "specific search query",
      "rationale": "why this search",
      "goal_id": "G1",
      "expected_value": 0.8,
      "acceptance_criteria": ["specific fact to verify", "source quality requirement"],
      "coverage_target": 0.75,
      "priority": 0.9,
      "risks": ["potential duplication", "limited sources"]
    }}
  ],
  "termination_recommendation": false
}}"""

        try:
            response = await llm_complete(planning_prompt)
            payload = self._extract_json_object(response)
            if isinstance(payload, dict):
                return payload
        except Exception as e:
            logger.warning(f"Planning failed: {e}, using fallback")

        # Fallback plan
        return {
            "analysis": "Using fallback plan",
            "gaps": ["general information"],
             "goal_focus": [goal_state.get("goals", [{}])[0].get("id", "G1")] if goal_state.get("goals") else [],
            "search_queries": [{
                "query": query,
                "rationale": "primary query",
                "expected_value": 1.0,
                "acceptance_criteria": ["Confirm key facts", "Identify authoritative sources"],
                "coverage_target": 0.75,
                "priority": 0.9,
                "risks": ["fallback plan used"],
            }],
            "termination_recommendation": False,
        }

    async def _assess_completeness(
        self,
        query: str,
        session_id: str,
        search_results: str,
        graph_summary: str,
        *,
        delta_summary: str = "",
        previous_assessment: Optional[Dict[str, Any]] = None,
        iteration: int = 0,
        search_result_count: int = 0,
    ) -> Dict:
        """Use Gemini thinking mode to assess KG completeness.

        Args:
            query: Original user query.
            session_id: Session identifier (unused, reserved for future personalization).
            search_results: Condensed digest of recent search findings.
            graph_summary: Truncated knowledge graph snapshot.
            delta_summary: Summary of new findings in the current iteration.
            previous_assessment: Prior assessment dictionary (if available).
            iteration: 1-based iteration index.
            search_result_count: Total search result snippets considered so far.

        Returns:
            Dictionary with assessment metrics and recommendations.
        """

        graph_section = graph_summary.strip() or "(no graph snapshot available)"
        delta_section = delta_summary.strip() or "No substantial new findings this iteration."
        if len(delta_section) > self.verification_max_delta_chars:
            delta_section = (
                delta_section[: self.verification_max_delta_chars] + " … (truncated)"
            )
        search_section = search_results.strip() or "(no recent search snippets)"
        previous_section = self._summarize_previous_assessment(previous_assessment)
        search_count_line = (
            f"{search_result_count} search result snippet(s) reviewed so far."
            if search_result_count
            else "No external search snippets recorded yet."
        )

        verification_prompt = f"""Assess the comprehensiveness of the knowledge graph for answering the user's query.

You are a critical reviewer checking whether the current knowledge graph is sufficient to answer the user's question.

**Iteration:** {iteration}
**User Query:** {query}

**Condensed Graph Overview (truncated):**
{graph_section}

**New Findings This Iteration:**
{delta_section}

**Recent Search Highlights (latest {self.verification_max_search_digest} entries):**
{search_section}

{search_count_line}

{previous_section}

Rate completeness on a scale of 0.0 (no information) to 1.0 (comprehensive).

**Criteria:**
- 1.0: All aspects fully answered with authoritative sources
- 0.8: Main aspects covered, minor gaps
- 0.6: Core information present, significant gaps
- 0.4: Partial information, many gaps
- 0.2: Minimal information

Return ONLY a JSON object:
{{
  "completeness_score": 0.0,
  "alignment_score": 0.0,
  "novelty_score": 0.0,
  "covered_aspects": ["aspect1", "aspect2"],
  "missing_aspects": ["aspect3"],
  "recommendation": "continue" | "sufficient",
  "reasoning": "Detailed explanation",
  "refocus_recommendations": ["Revise plan item G2"],
  "follow_up_queries": ["targeted query example"],
  "confidence": 0.0
}}"""

        try:
            response = await llm_complete(verification_prompt)
            json_start = response.find("{")
            json_end = response.rfind("}") + 1
            if json_start != -1 and json_end > json_start:
                json_str = response[json_start:json_end]
                return json.loads(json_str)
        except Exception as e:
            logger.warning(f"Verification failed: {e}, using fallback")

        # Fallback assessment
        return {
            "completeness_score": 0.7,
            "alignment_score": 0.7,
            "novelty_score": 0.5,
            "covered_aspects": ["basic information"],
            "missing_aspects": [],
            "recommendation": "sufficient",
            "reasoning": "Fallback assessment",
            "refocus_recommendations": [],
            "follow_up_queries": [],
            "confidence": 0.5,
        }

    def _build_final_response_prompt(
        self,
        query: str,
        context: str,
        assessment: Dict,
        graph_context: str,
    ) -> str:
        """Build prompt for final response generation.

        NOTE: Knowledge extraction already happened during agent research.
        This prompt only synthesizes findings into a coherent answer.
        """
        return f"""Synthesize the research findings into a comprehensive answer.

**Question:** {query}

**Research Findings:**
{context}

**Knowledge Graph Snapshot:**
{graph_context}

**Knowledge Graph Status:**
- Completeness: {assessment.get('completeness_score', 0.0):.1%}
- Covered aspects: {', '.join(assessment.get('covered_aspects', []))}
- Missing aspects: {', '.join(assessment.get('missing_aspects', []))}

**Instructions:**
1. Provide a comprehensive, well-cited answer grounded in the knowledge graph relationships above.
2. Reference source URLs from the graph snapshot when making claims, prioritizing higher-confidence edges.
3. Explain the relationships in natural language (complete sentences, connective phrasing) rather than listing raw graph entries.
4. Highlight any gaps or low-confidence areas (e.g., missing timestamps, low confidence) and suggest follow-up research when appropriate.
5. Be concise and focus on directly answering the user's question without inventing unsupported facts.

NOTE: Knowledge extraction has already been completed by the research agents.
Your job is to synthesize their findings into a coherent, well-cited answer."""

    async def _stream_llm_response(self, prompt: str) -> AsyncIterator[str]:
        """Stream LLM response for final answer synthesis.

        NOTE: No function calling here - knowledge extraction already done by agents.
        This just streams a text synthesis of findings.
        """
        from .llm import llm_stream

        model_override = CONFIG.llm.orchestrator_output_model
        async for chunk in llm_stream(prompt, model=model_override):
            yield chunk

    def _load_session_memories(self, session_id: str) -> None:
        """Load or create memories for the current session."""
        memory_store = get_memory_store()

        # Load autonomous web search research agent memory
        web_memory = memory_store.load_memory(session_id, "web_search_research")
        if web_memory is None:
            web_memory = AgentMemory(
                agent_name="web_search_research",
                template=WEBSEARCH_RESEARCH_AGENT_MEMORY
            )
        self.web_search_agent.set_memory(web_memory)

        # Load knowledge memory
        knowledge_memory = memory_store.load_memory(session_id, "knowledge")
        if knowledge_memory is None:
            knowledge_memory = AgentMemory(
                agent_name="knowledge", template=KNOWLEDGE_AGENT_MEMORY
            )
        self.knowledge_agent.set_memory(knowledge_memory)

    @staticmethod
    def _normalize_message(message: Any) -> Dict[str, Any]:
        if isinstance(message, dict):
            return message
        if hasattr(message, "model_dump"):
            return message.model_dump()
        if hasattr(message, "dict"):
            return message.dict()
        raise TypeError("Message must be a dict-like object")
