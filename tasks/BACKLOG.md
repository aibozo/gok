# Backlog (rich & plentiful)

## Completed (M1)
- [x] **Gemini streaming with thinking mode** - Real-time token streaming with dynamic thinking budget
- [x] **Neo4j integration** - Persistent graph storage with Docker setup
- [x] **Knowledge extraction schema** - Rich provenance tracking with confidence scores
- [x] **Artifact storage system** - Track URLs, files, documents supporting relationships

## Knowledge Graph Extraction (In Progress - Research Copilot Mission)

### Core Extraction
- [x] `KnowledgeExtraction` schema with full provenance
- [x] `extract_knowledge()` tool for structured relationship extraction
- [ ] **Gemini function calling integration** - LLM auto-extracts relationships during chat
- [ ] Prompt engineering for reliable extraction patterns
- [ ] Entity disambiguation (e.g., "Trump" -> "Donald Trump" vs "Ivanka Trump")

### Confidence & Scoring
- [x] Basic confidence field (0.0-1.0)
- [ ] **Multi-signal confidence scoring**:
  - Source quality scoring (verified DB > news > LLM-generated)
  - LLM self-assessment with reasoning
  - Commonality scoring (multiple sources agreeing)
  - Bayesian confidence propagation
- [ ] Confidence decay over time for temporal facts
- [ ] Contradiction detection & resolution

### Agentic Deduplication
- [ ] **Embedding-based similarity for edges** - Semantic comparison of relationships
- [ ] **Agentic dedup workflow**:
  - Agent finds similar edges (semantic similarity)
  - Agent assesses which to merge vs keep
  - Agent creates consolidated edge with merged artifacts
  - Agent preserves provenance chain
- [ ] Scheduled dedup jobs (nightly/weekly)
- [ ] Manual review queue for low-confidence merges

### Document Ingestion (Gov Financial Docs)
- [ ] **Local artifact storage** - Save docs in `artifacts/` directory
- [ ] PDF extraction pipeline (government financial filings)
- [ ] SEC filing parser (10-K, 10-Q, 8-K)
- [ ] Automated pull from data sources (SEC EDGAR API)
- [ ] Document chunking & context preservation
- [ ] Link extracted facts to specific document sections

## Architecture & Foundations

- [ ] Conversation store (SQLite / Postgres) with TTL & export
- [ ] Pluggable policies: token limits, red teaming filters
- [ ] Tool sandboxing abstraction
- [ ] Prompt caching layer & transcript search
- [ ] Eval harness for end-to-end chat sessions
- [ ] Web search subagent (duckdb doc index + retriever as offline fallback)
- [ ] Summarizer agent for large subgraphs
- [ ] Graph queries for UI (path find, neighborhood, centrality)
- [ ] Export to GraphML / visualize in UI
- [ ] Graph mini-map view and inspector
- [ ] Keyboard-first UX, slash commands
- [ ] Typed HTTP clients (pydantic models) for the UI
- [ ] Structured logging with request IDs
- [ ] Prometheus metrics & Grafana dashboards

## Knowledge Graph (Infrastructure)

- [x] Switchable stores: Memory, Neo4j (baseline)
- [ ] Memgraph support (optional high-performance backend)
- [ ] Versioned merges and provenance on edges
- [ ] Graph snapshot/restore for backups
- [ ] Multi-hop query optimization
## UI

- [ ] Migrate static UI to Next.js (App Router)
- [ ] Graph mini-map view and inspector
- [ ] Keyboard-first UX, slash commands
## DevEx
- [ ] Pre-commit hooks (ruff/black/isort)
- [ ] Typed HTTP clients (pydantic models) for the UI
- [ ] Docker multi-stage builds + slim images
- [ ] Staging deploy with sample data
- [ ] Automated nightly dedup job

## Observability & Ops
- [ ] Structured logging with request IDs
- [ ] Prometheus metrics & Grafana dashboards
- [ ] Trace spans around tool invocations
