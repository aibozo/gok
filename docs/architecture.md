# Architecture (High Level)

## Overview
The system provides a chat UX with *agentic* behavior. A primary Orchestrator receives
user input and may spawn **subagents** for:
- Web/document search
- Knowledge graph ingestion/expansion
- Synthesis & deduplication

### Components
- **apps/api**: FastAPI service exposing REST endpoints:
  - `POST /chat` -> chat turn with optional tools
  - `POST /graph/upsert` -> add nodes/edges
  - `POST /graph/search` -> simple similarity search
  - `GET/POST /sessions` -> manage chat conversations (multi-session support)
  - `POST /sessions/{id}/files` -> attach user-uploaded files to a session
  - `GET /healthz` -> health probe
- **apps/web/public**: Static SPA-like prototype that calls the API.
- **KG Store**: In-memory by default. Set `GRAPH_BACKEND=neo4j` (and `NEO4J_URI`) to route
  writes to Neo4j; leave unset or `GRAPH_BACKEND=memory` for the in-process store. Add
  `GRAPH_BACKEND_STRICT=1` to fail fast instead of silently falling back to memory when
  the Neo4j driver or URI is missing.
- **Embeddings**: Offline-friendly **hash embeddings** by default; set
  `EMBEDDINGS_PROVIDER=openai` (and provide `OPENAI_API_KEY`) to use OpenAI
  embeddings instead.
- **Web Search Tool**: Scans local docs with a per-process cache and configurable
  rate limit (`WEB_SEARCH_CACHE_*`, `WEB_SEARCH_RATE_*` env vars) to avoid abuse.
- **Policy Engine**: Token budgets and basic red-team keyword filters guard chat
  requests (`POLICY_MAX_TOKENS`, `POLICY_BLOCK_PATTERN`). Blocks surface as
  `policy.blocked` SSE events.
- **Tool Sandbox**: Tool calls funnel through a sandbox that enforces allowlists
  and per-session quotas (`TOOL_ALLOWLIST`, `TOOL_MAX_CALLS_PER_SESSION`).

### Data Flow (chat)
1. Frontend posts messages to `/chat`.
2. API orchestrator determines subagents; e.g., a `web_search` agent.
3. Subagents produce artifacts (text chunks, candidate nodes/edges).
4. Dedup merges near-duplicates using cosine similarity of embeddings and merges edges.
5. Orchestrator synthesizes a final response and returns it.

### Knowledge Graph
Nodes have `id`, `label`, and `properties`. Edges have `source`, `target`, `type` and `properties`.
When connected to Neo4j, we use basic MERGE patterns; otherwise a memory store persists until
process exit. The backend selection is controlled entirely via environment toggles (`GRAPH_BACKEND`,
`NEO4J_*`, `GRAPH_BACKEND_STRICT`).

### Security & Privacy
- No network by default. Enable LLMs or web search explicitly via env vars.
- Secrets via YAML config overrides (`config/local.yaml`).

## Observability

- **Telemetry Stream**: `/chat` SSE emits `orchestrator.event` payloads with `metrics` (gap follow-ups, duplicate skips, cache additions, etc.).
- **Structured Logging**: metrics logged to `orchestrator.metrics` logger as JSON.
- **Prometheus**: `/metrics` exposes counters and histograms (`iterative_orchestrator_iteration_seconds`, `iterative_orchestrator_gap_followups_total`, etc.).
- **UI Panel**: Run metrics (latest + history + sparkline) shown in the chat header.

## Extensibility
- Add new Agents by subclassing `Agent`.
- Add tools under `services/tools/` (e.g., browser, code exec with sandboxes).
- Swap KG store: implement the `GraphStore` protocol.
