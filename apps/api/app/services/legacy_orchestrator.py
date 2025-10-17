import time
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

from ..services.llm import llm_stream, get_llm_client
from ..services import session_store
from .agents import WebSearchAgent, KnowledgeAgent, WebSearchResearchAgent, KGDiscussionAgent
from .kg.graph_store import get_graph_store
from .memory import AgentMemory, get_memory_store
from .memory.schemas import WEBSEARCH_AGENT_MEMORY, KNOWLEDGE_AGENT_MEMORY


class Orchestrator:
    """Agentic orchestrator that coordinates specialized subagents.

    Uses an agent-based architecture where specialized agents handle:
      - WebSearchAgent: offline document search
      - KnowledgeAgent: extraction, deduplication, and KG storage

    The orchestrator:
      - Routes requests to appropriate agents
      - Streams LLM responses with function calling
      - Collects function call results and processes via KnowledgeAgent
      - Emits SSE events for real-time feedback
    """

    def __init__(self):
        self.store = get_graph_store()
        self.llm_client = get_llm_client()

        # Legacy agents (for backward compatibility)
        self.web_search_agent = WebSearchAgent()
        self.web_search_agent.set_memory(
            AgentMemory(agent_name="web_search", template=WEBSEARCH_AGENT_MEMORY)
        )

        self.knowledge_agent = KnowledgeAgent()
        self.knowledge_agent.set_memory(
            AgentMemory(agent_name="knowledge", template=KNOWLEDGE_AGENT_MEMORY)
        )

        # New autonomous agents for research vs discuss modes
        self.research_agent = WebSearchResearchAgent(enable_memory=True)
        self.discussion_agent = KGDiscussionAgent(enable_memory=False)
        # Lazy import to avoid circular imports during module initialization
        from .iterative_orchestrator import IterativeOrchestrator

        self.iterative_orchestrator = IterativeOrchestrator()

    async def handle(
        self,
        session_id: str,
        messages: List[dict],
        tools: Optional[List[str]] = None,
        intent: Optional[str] = None,
        options: Optional[Dict[str, Any]] = None,
    ) -> Tuple[str, list]:
        answer_parts: List[str] = []
        collected_events: List[dict] = []

        async for payload in self.stream(session_id, messages, tools=tools, intent=intent, options=options):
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

        # Fallback in case the stream exits without an explicit completion event
        return "".join(answer_parts), collected_events

    def _load_session_memories(self, session_id: str) -> None:
        """Load or create memories for the current session.

        Args:
            session_id: Session identifier
        """
        memory_store = get_memory_store()

        # Load or create web_search memory
        web_memory = memory_store.load_memory(session_id, "web_search")
        if web_memory is None:
            web_memory = AgentMemory(
                agent_name="web_search",
                template=WEBSEARCH_AGENT_MEMORY
            )
        self.web_search_agent.set_memory(web_memory)

        # Load or create knowledge memory
        knowledge_memory = memory_store.load_memory(session_id, "knowledge")
        if knowledge_memory is None:
            knowledge_memory = AgentMemory(
                agent_name="knowledge",
                template=KNOWLEDGE_AGENT_MEMORY
            )
        self.knowledge_agent.set_memory(knowledge_memory)

    async def stream(
        self,
        session_id: str,
        messages: List[dict],
        tools: Optional[List[str]] = None,
        intent: Optional[str] = None,
        options: Optional[Dict[str, Any]] = None,
    ) -> AsyncIterator[Dict[str, Any]]:
        """Stream responses using mode-specific agents.

        Routes based on intent parameter:
        - intent="discuss" → KGDiscussionAgent (query existing KG)
        - intent="research" or tools containing "web_search" → WebSearchResearchAgent (build KG)
        - default → legacy orchestration flow
        """
        tools = tools or []
        events: List[dict] = []
        stream_start = time.perf_counter()

        # Load memories for this session
        self._load_session_memories(session_id)

        session_record = session_store.ensure_session(session_id)
        active_graph_id = getattr(session_record, "active_graph_id", None)
        if not active_graph_id:
            session_store.ensure_session_graph(session_id)
            refreshed = session_store.get_session(session_id)
            if refreshed:
                active_graph_id = getattr(refreshed, "active_graph_id", None)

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
            return {"event": "orchestrator.event", "data": payload}

        mode = (intent or "auto").lower() if intent else "auto"
        if mode == "search":
            mode = "research"

        normalized_messages = [self._normalize_message(m) for m in messages]
        if not normalized_messages:
            raise ValueError("messages required")

        user_query = next(
            (m["content"] for m in reversed(normalized_messages) if m.get("role") == "user"),
            "",
        )

        lowered_query = user_query.lower()
        research_cues = (
            "let's research",
            "lets research",
            "research this",
            "research mode",
            "build a knowledge graph",
            "create a knowledge graph",
            "create a kg",
            "build a kg",
            "do some research",
        )
        if mode in {"auto", "discuss"} and any(phrase in lowered_query for phrase in research_cues):
            yield telemetry("mode", "auto_forced_research", reason="user_request")
            mode = "research"

        discuss_result = None

        # Route to discuss mode
        if mode == "discuss":
            yield telemetry("mode", "discuss")

            # Execute KGDiscussionAgent
            discuss_result = await self.discussion_agent.execute(
                session_id=session_id,
                messages=normalized_messages,
                context={"graph_id": active_graph_id},
            )

            # Stream the response
            answer = discuss_result.data.get("answer", "")
            for char in answer:
                yield {"event": "message.delta", "data": {"content": char}}

            # Emit completion
            conversation_log = normalized_messages + [{"role": "assistant", "content": answer}]
            yield {
                "event": "message.complete",
                "data": {
                    "session_id": session_id,
                    "content": answer,
                    "events": events,
                    "conversation": conversation_log,
                    "metadata": discuss_result.metadata,
                },
            }
            return

        if mode == "auto":
            yield telemetry("mode", "auto")
            discuss_result = await self.discussion_agent.execute(
                session_id=session_id,
                messages=normalized_messages,
                context={"graph_id": active_graph_id},
            )

            kg_context = discuss_result.data.get("kg_context") or []
            if discuss_result.success and kg_context:
                answer = discuss_result.data.get("answer", "")
                for char in answer:
                    yield {"event": "message.delta", "data": {"content": char}}

                conversation_log = normalized_messages + [{"role": "assistant", "content": answer}]
                yield {
                    "event": "message.complete",
                    "data": {
                        "session_id": session_id,
                        "content": answer,
                        "events": events,
                        "conversation": conversation_log,
                        "metadata": discuss_result.metadata,
                    },
                }
                return
            else:
                yield telemetry(
                    "mode",
                    "auto_research",
                    reason="kg_empty",
                    kg_matches=len(kg_context),
                )
                mode = "research"

        # Route to research mode
        if mode == "research" or "web_search" in tools:
            if not active_graph_id:
                error_msg = (
                    "No knowledge graph connected. Select or create a graph before running research."
                )
                for char in error_msg:
                    yield {"event": "message.delta", "data": {"content": char}}
                conversation_log = normalized_messages + [{"role": "assistant", "content": error_msg}]
                yield {
                    "event": "message.complete",
                    "data": {
                        "session_id": session_id,
                        "content": error_msg,
                        "events": events,
                        "conversation": conversation_log,
                        "metadata": {"error": "graph_not_selected"},
                    },
                }
                return

            yield telemetry("mode", "research")

            async for payload in self.iterative_orchestrator.stream(
                session_id=session_id,
                messages=normalized_messages,
                tools=tools,
                intent="search",
                graph_id=active_graph_id,
                options=options,
            ):
                data = payload.get("data", {})
                if payload.get("event") == "orchestrator.event":
                    events.append(data)
                yield payload
            return

        yield telemetry("stream", "start")

        # 1) Optional subagent: WebSearchAgent for offline doc search
        search_chunks: List[str] = []
        if "web_search" in tools:
            result = await self.web_search_agent._execute_with_timing(
                session_id, normalized_messages, context={"k": 3}
            )
            agent_event = result.to_event()
            events.append(agent_event)
            yield {"event": "orchestrator.event", "data": agent_event}

            if result.success:
                search_chunks.extend(result.data.get("chunks", []))

            # Trigger intrinsic memory update and save
            await self.web_search_agent.update_memory_from_result(result, self.llm_client)
            if self.web_search_agent.get_memory():
                memory_store = get_memory_store()
                memory_store.save_memory(
                    session_id,
                    "web_search",
                    self.web_search_agent.get_memory()
                )

        # 2) Synthesize prompt context
        system = (
            "You are a research assistant with internet access, specializing in extracting and tracking "
            "relationships between entities in a knowledge graph."
            "\n\n## Core Responsibilities:"
            "\n1. Search the web for current, accurate information when needed"
            "\n2. Extract structured knowledge about entity relationships"
            "\n3. Assess source credibility and information confidence"
            "\n4. Build a comprehensive knowledge graph over time"
            "\n\n## Knowledge Extraction:"
            "\nWhen you discover relationships between entities (people, organizations, locations, events), "
            "ALWAYS use the extract_knowledge function. Focus on:"
            "\n\n**Business & Economic:**"
            "\n- Acquisitions, mergers, partnerships, investments"
            "\n- Ownership structures, subsidiaries"
            "\n- Financial transactions, funding rounds"
            "\n\n**Professional & Organizational:**"
            "\n- Employment (works_for, founded, leads, advises)"
            "\n- Board memberships, advisory roles"
            "\n- Collaborations, research partnerships"
            "\n\n**Political & Social:**"
            "\n- Government positions, appointments"
            "\n- Meetings, summits, negotiations"
            "\n- Alliances, conflicts, diplomatic relations"
            "\n\n**Geographic & Physical:**"
            "\n- Headquarters, offices, facilities"
            "\n- Operations in regions/countries"
            "\n- Manufacturing, distribution locations"
            "\n\n## Source Credibility (confidence scoring 0.0-1.0):"
            "\n- **1.0**: Official documents, SEC filings, government records, verified press releases"
            "\n- **0.9**: Major news outlets (Reuters, AP, Bloomberg), academic papers"
            "\n- **0.8**: Industry publications, company blogs, verified social media"
            "\n- **0.7**: General news sites, analyst reports"
            "\n- **0.6**: Social media posts, forums, unverified claims"
            "\n- **0.5**: User statements, secondhand information"
            "\n\n## Best Practices:"
            "\n- Extract multiple relationships from rich sources"
            "\n- Include temporal information (dates, timeframes) when available"
            "\n- Cite URLs in source_url field"
            "\n- Be specific with relationship types (avoid generic 'relates_to')"
            "\n- When uncertain, explain your reasoning in confidence_reasoning"
            "\n- Cross-reference information from multiple sources when possible"
            "\n\nKeep conversational responses concise and well-cited."
        )
        user = normalized_messages[-1]["content"]
        context_parts: List[str] = []
        if search_chunks:
            context_parts.append("\n\n".join(search_chunks))

        session = session_store.get_session(session_id)
        if session and session.file_count:
            files = session_store.list_files(session_id)
            file_snippets = [f"From file '{f.name}': {f.content[:500]}" for f in files if f.content]
            if file_snippets:
                context_parts.append("\n\n".join(file_snippets))

        context = "\n\n".join(part for part in context_parts if part)
        prompt_parts = [system]
        if context:
            prompt_parts.append(f"Context:\n{context}")
        prompt_parts.append(f"User: {user}")
        prompt = "\n".join(prompt_parts)

        # 3) Call LLM (or stub) with streaming
        answer_parts: List[str] = []
        yield telemetry("llm", "start", token_count=0)

        token_counter = 0
        llm_start = time.perf_counter()
        async for chunk in llm_stream(prompt):
            answer_parts.append(chunk)
            token_counter += 1
            yield {"event": "message.delta", "data": {"content": chunk}}

        yield telemetry(
            "llm",
            "complete",
            token_count=token_counter,
            duration_ms=int((time.perf_counter() - llm_start) * 1000),
        )

        answer = "".join(answer_parts)
        conversation_log = normalized_messages + [{"role": "assistant", "content": answer}]

        # 4) Knowledge extraction happens via Gemini function calling
        # The LLM calls extract_knowledge tool during streaming, which handles:
        # - Entity extraction
        # - Relationship identification
        # - Deduplication (via KnowledgeAgent when wired)
        # - Graph storage
        # Future: collect function call results here and route through KnowledgeAgent

        yield telemetry("stream", "complete", token_count=token_counter)

        yield {
            "event": "message.complete",
            "data": {
                "session_id": session_id,
                "content": answer,
                "events": events,
                "conversation": conversation_log,
            },
        }

    @staticmethod
    def _normalize_message(message: Any) -> Dict[str, Any]:
        if isinstance(message, dict):
            return message
        if hasattr(message, "model_dump"):
            return message.model_dump()
        if hasattr(message, "dict"):
            return message.dict()
        raise TypeError("Message must be a dict-like object")
