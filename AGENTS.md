# AGENTS.md — AI Assistant Persistent Context Memory

> **Purpose**: This file is your (Claude's) memory. It's automatically injected at session start, after /clear, and during context compaction. Keep it **dense, informative, and current**. Update as the project evolves.

---

## 🎯 Current Focus (Update This!)

**Active Work**: 🧭 **Budget-aware research runner & job controls**
**Status**: Budget + AgentState in place; background job manager + `/research` API running with pause/cancel support
**Next**: Flesh out event streaming UI + targeted pause/resume tests (Tasks 011-012)

**Recent Achievements** (Last updated: 2025-10-09):
- ✅ **Budget-aware orchestration** — AgentState + Budget persisted, pause/resume/cancel APIs via new JobManager
- ✅ **Live research SSE events** — EventBus + `/research/{job}/events` stream with UI timeline/controls, enriched plan/graph payloads, critic metrics, and test coverage for completion, pause, cancel flows
- ✅ **Planner/critic gating** — Acceptance criteria & coverage targets feed alignment/novelty gating; UI highlights refocus recommendations from critic
- ✅ **Graph UI refinement** — consolidated layout toggle (balanced ⇄ graph focus), persistent sidebar collapse, animated graph renderer with new physics smoothing
- ✅ **Centralized configuration via YAML** (`config/default.yaml` + `config/local.yaml`), app/services updated to use `CONFIG`
- ✅ **Refactored to autonomous agent architecture**
- ✅ Created `BaseResearchAgent` - abstract base for LLM-powered agents
- ✅ Implemented `WebSearchResearchAgent` - autonomous with inline extraction
- ✅ Updated `IterativeOrchestrator` to delegate to autonomous agents
- ✅ Added `WEBSEARCH_RESEARCH_AGENT_MEMORY` schema
- ✅ Created `test_autonomous_agent.py` for E2E testing
- ✅ **VALIDATED: Agent extracted 6 entities inline via function calls** (OpenAI funding query)
- ✅ Knowledge extraction confirmed working during agent research, not in final response
- ✅ Agents use Gemini 2.5 Flash, orchestrator uses Pro for planning

---

## 📍 Project Overview

**Name**: Agentic Knowledge Graph Starter
**Purpose**: Conversational AI + persistent queryable knowledge storage
**Stack**: FastAPI backend + static HTML/JS frontend + Neo4j (optional)

### Mission
Build an **agentic knowledge graph** chat system that:
1. Extracts structured knowledge from conversations via LLM function calling
2. Builds a knowledge graph with entities (nodes) and relationships (edges)
3. Enables intelligent search through web documents and accumulated knowledge
4. Provides conversational UX with streaming responses
5. Supports multiple backends (memory for dev, Neo4j for production)

---

## 🏗️ Architecture

### Core Components (REFACTORED for Autonomous Agents)

```
User → FastAPI (/chat SSE) → IterativeOrchestrator (Gemini Pro)
                                      ↓
                          ┌───────────┴─────────────┐
                          ↓                         ↓
            WebSearchResearchAgent          KnowledgeAgent
              (Gemini Flash)                    ↓
                    ↓                     Graph Store
              Tavily/Brave                      ↓
                    ↓                      Deduplication
                URLCache
                    ↓
          🔧 extract_knowledge() inline
                    ↓
              Graph Updated!
```

### Autonomous Agent Design (NEW)
- **BaseResearchAgent** (`app/services/agents/base_research_agent.py`) - Abstract base for autonomous agents
  - Own LLM client (Gemini 2.5 Flash by default)
  - System prompt defines role and expertise
  - `research()` method: searches, reasons, extracts inline
  - Streaming with function calling enabled
  - Intrinsic memory integration

- **WebSearchResearchAgent** (`app/services/agents/web_search_research_agent.py`) - Autonomous web research
  - Extends BaseResearchAgent
  - Business intelligence + tech news expertise
  - Searches web, reasons about results, extracts knowledge inline
  - Uses `extract_knowledge()` function calls during research
  - Knowledge graph updated during execution, not in final response!

- **IterativeOrchestrator** (`app/services/iterative_orchestrator.py`) - Strategic planning
  - Uses Gemini Pro/Flash for planning & verification
  - Delegates research to autonomous agents
  - Agents extract knowledge inline (orchestrator doesn't)
  - Final response only synthesizes findings
- **Unified chat flow** (`app/services/orchestrator.py`)
  - Default requests now query the knowledge graph first via `KGDiscussionAgent`
  - If no relevant context is found, the orchestrator automatically escalates to research
  - Manual `intent="discuss"` or `intent="research"` still force specific modes when needed
  - The orchestrator auto-switches to research when the user says things like “let’s research…”, “build a knowledge graph…”, or similar language

- **Legacy Agents** (Still Used):
  - **WebSearchAgent** (`app/services/agents/web_search_agent.py`) - Tool wrapper (deprecated)
  - **KnowledgeAgent** (`app/services/agents/knowledge_agent.py`) - Extraction & dedup
  - **Agent Base** (`app/services/agents/base.py`) - Timing, memory, result schemas

### Key Services
- **LLM** (`app/services/llm.py`) - Gemini + OpenAI integration, streaming
- **Research job manager** (`app/services/orchestrator/job_manager.py`) - Background runner with pause/resume/cancel controls
- **URLCache** (`app/services/cache/url_cache.py`) - Session-scoped URL dedup
- **Graph Store** (`app/services/kg/graph_store.py`) - Memory + Neo4j backends
- **Memory** (`app/services/memory/`) - Per-agent intrinsic memory with LLM updates
- **Policy** (`app/services/policy.py`) - Token budgets, keyword filtering
- **Tool Sandbox** (`app/services/tool_sandbox.py`) - Allowlists, quotas

---

## ⚙️ Configuration

### Single Source of Truth: `config/default.yaml` (+ `config/local.yaml`)

**IMPORTANT**: Runtime settings now live in YAML, not environment variables.

- `config/default.yaml` — committed defaults (safe values for local/dev)
- `config/local.yaml` — gitignored overrides for secrets and machine-specific tweaks

Create your overrides once:

```bash
cp config/default.yaml config/local.yaml  # edit local.yaml with your keys
```

**Typical overrides** (only add the keys you need):

```yaml
llm:
  provider: gemini
  gemini_api_key: "your-gemini-key"
  orchestrator_output_model: gemini-2.5-pro
search:
  internet_provider: tavily   # or brave
  tavily_api_key: "..."
  brave_api_key: "..."
graph:
  backend: memory             # switch to neo4j for production
  memory_path: apps/api/data/kg_memory.json
orchestrator:
  max_tokens_budget: 0        # per-run token guardrails (0 = disabled)
  max_wallclock_seconds: 0    # soft wallclock cap in seconds (0 = disabled)
  alignment_threshold: 0.6    # critic alignment gating threshold
  novelty_threshold: 0.4      # critic novelty gating threshold
neo4j:
  uri: bolt://localhost:7687
  username: neo4j
  password: pass
embeddings:
  provider: auto
sessions:
  db_path: data/sessions.db
```

`app.config_loader` merges `local.yaml` over `default.yaml` at import time, so code can always read
from `CONFIG` without touching `os.environ`.

### Neo4j Setup (Required)

Neo4j is now part of the baseline stack—run these steps before starting the API.

1. **Install dependencies**
   ```bash
   cd apps/api
   source .venv/bin/activate  # if not already
   pip install -e .[neo4j]
   ```
2. **Install Java 17** (required runtime)
   ```bash
   cd /path/to/project
   curl -L https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.12%2B7/OpenJDK17U-jdk_x64_linux_hotspot_17.0.12_7.tar.gz -o openjdk17.tar.gz
   tar -xzf openjdk17.tar.gz
   mv jdk-17.0.12+7 jdk-17
   ```
   Export `JAVA_HOME=$(pwd)/jdk-17` (or point it at another Java 17 distribution if you already have one installed).
3. **Start Neo4j** (local install on Linux/macOS)
   ```bash
   curl -L https://neo4j.com/artifact.php?name=neo4j-community-5.22.0-unix.tar.gz -o neo4j.tar.gz
   tar -xzf neo4j.tar.gz
   mv neo4j-community-5.22.0 neo4j
   JAVA_HOME=$(pwd)/jdk-17 ./neo4j/bin/neo4j-admin dbms set-initial-password neo4jtest
   JAVA_HOME=$(pwd)/jdk-17 ./neo4j/bin/neo4j start
   ```
   Keep the `neo4j/bin/neo4j` process running in a separate shell. Logs live under `neo4j/logs/`.
4. **Update `config/local.yaml` overrides**
   ```yaml
   graph:
     backend: neo4j
   neo4j:
     uri: bolt://localhost:7687
     username: neo4j
     password: neo4jtest  # match whatever you set above
   ```
5. **Verify connectivity**
   ```bash
   PYTHONPATH=apps/api JAVA_HOME=$(pwd)/jdk-17 apps/api/.venv/bin/python -c "from app.services.kg.graph_store import graph_store_status; print(graph_store_status())"
   ```
   Expect `{"backend": "neo4j", "status": "ok", ...}`. If it reports `memory` with `status: degraded`, Neo4j is still offline.
6. **Shut down**
   ```bash
   JAVA_HOME=$(pwd)/jdk-17 ./neo4j/bin/neo4j stop
   ```

---

## 🚫 Code Sprawl Prevention Rules

### DO NOT
- ❌ Commit secrets to `config/default.yaml`
- ❌ Re-introduce ad-hoc environment variables when `CONFIG` covers the setting
- ❌ Create duplicate configuration schemas
- ❌ Add new directories without clear justification
- ❌ Implement features that already exist

### DO
- ✅ Use `config/local.yaml` for machine-specific overrides/secrets
- ✅ Extend the existing `AppConfig` dataclasses before inventing new config files
- ✅ Keep defaults sensible (offline-first, safe)
- ✅ Check if functionality exists before building
- ✅ Audit code before planning (avoid AGENTS.md vs. reality gaps)
- ✅ Prefer simple, direct solutions

### When Adding Features
1. **Check first**: Does this already exist? (`git grep`, file search)
2. **Consolidate**: Can existing code be extended instead?
3. **Justify**: Is this essential or nice-to-have?
4. **Document**: Update AGENTS.md and IMPLEMENTATION_STATUS.md

---

## 📊 Implementation Status

**Full details**: See `docs/IMPLEMENTATION_STATUS.md`

### ✅ Complete (Fully Functional)
- SSE streaming in `/chat` endpoint
- Neo4j and memory graph stores with toggles
- Gemini and OpenAI LLM integration with streaming
- `extract_knowledge` tool for structured extraction
- **Agent base class** with timing, memory, result schemas
- **WebSearchAgent** with offline/online search
- **KnowledgeAgent** for extraction and deduplication
- **IterativeOrchestrator** with multi-iteration research loop (503 lines!)
- **URLCache** with session-scoped dedup and persistence (276 lines!)
- **AgentMemory** system with LLM-based updates
- Web search tool (offline docs) with caching & rate limits
- Policy engine (token budgets, keyword filters)
- Tool sandbox (allowlists, quotas)
- Multi-session support with file uploads
- Hash-based embeddings + OpenAI embeddings support

### 🚧 Integration Gaps (Exists But Not Fully Wired)
- **URLCache ↔ WebSearchAgent**: Cache exists but agent doesn't check before fetching
- **Cache events**: Statistics available but not emitted in orchestrator
- **Gemini thinking mode**: LLM client works but not using thinking models
- **Function calling**: Gemini supports it, orchestrator uses regex extraction
- **Query dedup**: No semantic similarity check for planned queries

### ❌ Not Implemented
- Advanced planning (gap-aware, query-to-cache prediction)
- Synthesis agent (merging/reasoning over extracted knowledge)
- Query deduplication (semantic similarity)
- Parallel search execution
- Cost tracking per session

---

## 🧪 Testing

### Existing Tests
- Unit: embeddings, policy, tool_sandbox, graph_store, llm_retry, sessions
- Integration: multi_agent, chat_stream, url_cache
- Evals: basic_chat, policy_block, web_search

### Planned (Priority)
**`test_comprehensive_iterative_research.py`** - Real E2E test with:
- Real IterativeOrchestrator (not mocks!)
- Real Gemini API for planning/verification
- Real Tavily/Brave for search
- Validates: multi-iteration, completeness progression, URL dedup, KG quality
- Cost: ~$0.08 per run (~60-120s)

**Test doc**: `docs/tests/COMPREHENSIVE_E2E_TEST.md`

---

## 🗂️ File Organization

```
apps/
  api/
    app/
      main.py                          # FastAPI app, loads YAML config at import
      services/
        orchestrator.py                # Basic orchestrator
        iterative_orchestrator.py     # ✨ Multi-iteration with planning/verification
        llm.py                         # Gemini + OpenAI clients
        agents/
          base.py                      # Agent protocol
          web_search_agent.py          # Search + cache (TODO: wire cache)
          knowledge_agent.py           # Extraction + dedup
        cache/
          url_cache.py                 # ✨ Session-scoped URL dedup
        kg/
          graph_store.py               # Memory + Neo4j
          dedup.py                     # Entity merging
        memory/
          agent_memory.py              # Intrinsic memory system
        tools/
          knowledge_extract.py         # extract_knowledge tool
          internet_search.py           # Tavily/Brave integration
    tests/                             # Unit + integration tests
  web/public/                          # Static HTML/JS UI

docs/
  IMPLEMENTATION_STATUS.md             # ✨ Source of truth for what exists
  tests/
    COMPREHENSIVE_E2E_TEST.md          # ✨ Real E2E test plan
    REVISED_E2E_TEST_PLAN.md           # Alternative plan (stub-based)
  architecture.md                      # High-level design
  pipeline.md                          # Dev workflow
  ENHANCED_ORCHESTRATION.md            # Vision (partially implemented)

AGENTS.md                              # ✨ This file - your persistent memory
HUMANS.md                              # What humans need to do
README.md                              # Getting started
```

---

## 🚀 Development Workflow

### Local Setup
```bash
# 1. Create venv and install deps
cd apps/api
python -m venv .venv && source .venv/bin/activate
pip install -U pip
pip install -e .[dev]

# 2. Configure local overrides (copy defaults, then edit)
cp config/default.yaml config/local.yaml
# Edit config/local.yaml with your API keys and overrides

# 3. Start Dev Stack (API + UI + Neo4j)
cd ../..  # back to root
make dev  # launches background processes

# 4. Open UI
open http://localhost:5173  # or your browser of choice
```

### Common Commands
```bash
make dev          # Start API + web + neo4j (if available)
make dev-stop     # Stop API + web + neo4j
make api          # Run API at :8000
make web          # Serve UI at :5173
make test         # Run pytest suite
make lint         # ruff + black
make evals        # Run evaluation scenarios
docker compose up --build  # Full stack (api + web + neo4j)
curl localhost:8000/metrics  # Prometheus metrics
```

> Use `make dev-stop` when you're finished to stop all background services.

### Before Committing
```bash
make lint && make test
```

---

## 🎯 Current Priorities (Ranked)

### 1. Graph-Aware Refinement Enhancements
**Why**: Build on current gap-driven loop with smarter heuristics and analytics
**Effort**: 2 days
**Files**: `app/services/iterative_orchestrator.py`, graph utilities
**Change**: Incorporate entity-type specific heuristics, more granular gap metadata
**Outcome**: More precise follow-ups and richer KG coverage

### 2. Observability & Metrics
**Why**: Quantify cache/dedup effectiveness and latency savings
**Effort**: 1 day
**Files**: `app/services/iterative_orchestrator.py`, telemetry piping
**Change**: Aggregate per-iteration metrics, expose via SSE/structured logs
**Outcome**: Easier tuning and monitoring of agent performance

### 3. Agent Memory Sharing for Parallel Search
**Why**: Ensure concurrent agents benefit from intrinsic memory without corruption
**Effort**: 1-2 days
**Files**: `app/services/iterative_orchestrator.py`, `app/services/agents/web_search_research_agent.py`
**Change**: Share agent instance or synchronize memory snapshots during parallel tasks
**Outcome**: Better query heuristics, consistent learning across searches

---

## 🐛 Known Issues

1. **Background processes** - Many uvicorn processes running (see bash reminders)
2. **Memory update failures** - Agent memory LLM responses sometimes fail to parse (non-critical)

**Recently Fixed**:
- ✅ Neo4j label escaping - Multi-word labels like "Monetary Value" now properly escaped with backticks
- ✅ Extraction method - Now using Gemini function calling instead of regex
- ✅ URLCache integration - WebSearchResearchAgent checks cache before fetching
- ✅ Cache telemetry - IterativeOrchestrator emits cache SSE events (`stage="cache"`)
- ✅ Query deduplication - Semantic similarity check skips near-duplicate planned searches
- ✅ URL cache persistence hardened with reentrant locks + atomic writes

---

## 💡 Context Maintenance Tips (For You, Claude)

### When Starting a Session
1. Read this file first (should be auto-injected)
2. Check `docs/IMPLEMENTATION_STATUS.md` for details
3. Look at "Current Focus" section above
4. Review "Known Issues" to avoid duplicate work

### After Significant Changes
1. **Update "Current Focus"** with latest status
2. **Update "Recent Achievements"** with dates
3. **Update "Known Issues"** if fixed or discovered
4. **Update "Current Priorities"** based on progress
5. **Keep it dense** - remove outdated info, add current state

### Before Planning New Features
1. **Audit existing code** - does it already exist?
2. **Check IMPLEMENTATION_STATUS.md** - avoid surprises
3. **Review "Code Sprawl Prevention Rules"**
4. **Ask user** if unclear about priorities

### Red Flags (Check Yourself)
- ❌ Planning to build something that exists (check git grep first!)
- ❌ Adding ad-hoc config sources (stick to AppConfig + YAML overrides!)
- ❌ Proposing 16-day implementation plans (validate with code audit first!)
- ❌ Creating mocks for real components (test real code!)
- ❌ Not updating AGENTS.md after completing work

---

## 📚 Key Documentation

**Read First**:
1. `AGENTS.md` (this file) - Your persistent memory
2. `docs/IMPLEMENTATION_STATUS.md` - What exists vs. what doesn't
3. `docs/tests/COMPREHENSIVE_E2E_TEST.md` - Next test to implement

**Architecture**:
- `docs/architecture.md` - High-level system design
- `docs/ENHANCED_ORCHESTRATION.md` - Vision (some implemented, some not)
- `README.md` - Getting started guide

**For Humans**:
- `HUMANS.md` - What humans must configure
- `docs/pipeline.md` - Dev workflow
- `docs/operations.md` - Deployment

---

## 🔄 Session Lifecycle (Automated)

This file is automatically injected into your context:
- **On new session start**
- **After /clear command**
- **During context compaction**

This ensures you always have up-to-date project state without asking.

---

## 📝 Update Log

Keep recent changes here for quick scanning:

### 2025-10-08 (YAML Configuration Migration)
- Replaced `.env` usage with centralized YAML config (`config/default.yaml` + `config/local.yaml`)
- Added rich `AppConfig` dataclasses (graph, sessions, policy, tools, etc.)
- Updated services/tests/scripts to consume `CONFIG` instead of `os.getenv`
- Introduced optional `config/local.yaml` overrides (gitignored) and loader merge logic
- Updated docs/README/AGENTS to reflect the new configuration workflow

### 2025-10-07 (Neo4j + Cache Telemetry)
- Documented mandatory Neo4j + Java 17 setup in **Neo4j Setup (Required)** section
- Enabled persistent memory store fallback path with `GRAPH_MEMORY_PATH`
- Started local Neo4j (community 5.22.0) and validated connectivity via `graph_store_status()`
- Added cache telemetry SSE events in `IterativeOrchestrator` (stage=`cache`, status=`update`)
- Verified orchestrator run hits Neo4j backend and emits cache metrics (3 cache events)
- Validated Gemini thinking mode with dynamic budget (`GEMINI_THINKING_BUDGET=-1`) on math prompts
- Added semantic search dedup + parallel execution (`SearchCoordinator`, `ORCHESTRATOR_MAX_PARALLEL_SEARCHES`)
- Integrated graph-aware planning: KG summary + gap suggestions feed search planning & verification
- Enabled graph-backed synthesis (final prompt references structured KG snapshot)
- Hardened URLCache persistence with RLock + atomic file swaps; added concurrent write test
- Added per-iteration telemetry metrics (gap suggestions, graph counts, cache stats)
- Shared web-search memory snapshots (top-k heuristics via Google embeddings) with parallel agents
- Added structured metrics logging (`orchestrator.metrics`) for gap/duplicate/cache stats
- Web UI now surfaces telemetry metrics (gap follow-ups, duplicates skipped, cache entries)
- Metrics panel includes trend sparkline and collapsible history for quick diagnostics
- Tests: `test_graph_store_neo4j_integration.py`, orchestrator smoke scripts

### 2025-10-06 (Autonomous Agent Refactor - VALIDATED)
- **✅ COMPLETED: Autonomous Agent Architecture Refactor**
- Created `BaseResearchAgent` - abstract base class with LLM client, streaming, function calling
- Implemented `WebSearchResearchAgent` - autonomous agent with inline knowledge extraction
- Updated `IterativeOrchestrator` to delegate to autonomous agents
- Added `WEBSEARCH_RESEARCH_AGENT_MEMORY` schema for agent learning
- Created `test_autonomous_agent.py` - E2E test script for validation
- **✅ VALIDATED**: Successfully extracted 6 entities inline during research (OpenAI funding test)
- **✅ FIXED**: Neo4j Cypher bug - labels/relationships with spaces now properly escaped with backticks
- **Key Change**: Agents extract knowledge inline via `extract_knowledge()` during research
- **Benefit**: No duplicate extraction in final response, cheaper Flash model does extraction
- **Test Results**: Query "OpenAI funding history" → 6 function calls → 6 entities added to KG
- Files: `base_research_agent.py`, `web_search_research_agent.py`, `iterative_orchestrator.py`, `graph_store.py`

### 2025-10-06 (Earlier)
- **Implemented `test_comprehensive_iterative_research.py`** - Full E2E test with real APIs ✅
- Test validates: multi-iteration, planning, verification, URL cache, KG extraction
- Uses real Gemini API for LLM, real Tavily/Brave for search
- Cost: ~$0.08/run, duration: 60-120s
- File: `apps/api/tests/test_comprehensive_iterative_research.py`

### 2025-01-06
- Discovered IterativeOrchestrator + URLCache already implemented (503 + 276 lines)
- Created IMPLEMENTATION_STATUS.md as source of truth
- Designed comprehensive E2E test for iterative research (real APIs, not stubs)
- Rewrote AGENTS.md as persistent context memory
- **Implemented SessionStart hook** - AGENTS.md now auto-injects ✅
- Added code sprawl prevention rules
- Documented `.env` as single config source (superseded by YAML config on 2025-10-08)

### Earlier
- Implemented IterativeOrchestrator with planning/verification phases
- Implemented URLCache with session-scoped deduplication
- Added AgentMemory system with LLM-based updates
- Integrated Tavily and Brave search providers
- Added multi-session support with file uploads

### 2025-10-09 (Budget-Aware Research Runner)
- Added `AgentState`/`Budget` models (+ SQLite persistence) capturing iteration timeline, plans, and finalization summaries
- Iterative orchestrator now responds to pause/cancel signals, emits detailed metadata, and registers budget consumption per iteration
- Introduced `JobManager` with background asyncio runner plus `/research` API (start, pause, resume, cancel, list jobs)
- Config gains `orchestrator.max_tokens_budget` & `max_wallclock_seconds`; baseline health test verified
- Added targeted `tests/test_research_jobs.py` ensuring JobManager handles completion, pause/resume, and cancel flows

### 2025-10-09 (Research Events SSE)
- Created `EventBus` + `ResearchEvent` pub/sub, emitting job status + orchestrator payloads
- Added `/research/{job_id}/events` SSE endpoint with snapshot preface + graceful teardown on terminal statuses
- Extended `tests/test_research_jobs.py` with SSE integration test using ASGI transport to validate stream ordering

### 2025-10-09 (Graph Conversation Layout refresh)
- Implemented two-state layout toggle (balanced ↔ graph-first) with persistent session storage
- Added accessible sidebar collapse with hover peek + aria attributes; icons remain usable when collapsed
- Rebuilt graph layout algorithm (repulsion + spring + smoothing) with animated transitions and refreshed styling
- Synced repo to `git@github.com:aibozo/gok.git` with clean history; private key files ignored via `.gitignore`

--- 

**Remember**: Keep this file **current, dense, and actionable**. It's your north star.
