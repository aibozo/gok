# Agentic KG Starter

A minimal, **self-contained** starter for an *agentic knowledge graph* system with:

- **FastAPI** backend (`apps/api`)
- **Static chat UI** prototype (`apps/web/public`) that talks to the API
- **In-memory KG** + pluggable stores (Neo4j, optional)
- **Dedup** using simple embeddings + thresholds (offline-friendly), with optional real embeddings
- **Docker Compose** for local orchestration
- **CI** skeleton and task runner
- **Docs** (architecture, pipeline, operations) and **AGENTS.md** tailored for Codex CLI

> Want to back the KG with Neo4j? Install the optional driver (`pip install -e apps/api[neo4j]`)
> and set `graph.backend: neo4j` plus the `neo4j.uri/username/password` values in `config/local.yaml`.

> CI note: define repository secrets `NEO4J_URI` and `NEO4J_PASSWORD` (and optional
> `NEO4J_USERNAME`, `NEO4J_TEST_*`) to enable the `neo4j-integration` GitHub workflow,
> which runs the Neo4j integration suite alongside the default lint/test job.

> Goals: enable Codex CLI to read, edit, run tests, start containers, and iterate end-to-end, with
> only a few secrets the human supplies (see `HUMANS.md`).

---

## Quick start

```bash
# 1) Clone and open
# git clone <your fork> && cd agentic-kg-starter

# 2) Local (no Docker): create venv and run API
cd apps/api
python -m venv .venv && source .venv/bin/activate
pip install -U pip
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000

# 3) Open the chat UI (static HTML)
# In another terminal:
cd ../../apps/web/public
python -m http.server 5173
# Visit http://localhost:5173 (it will call the API at http://localhost:8000)

# 4) With Docker Compose
cd ../../..
docker compose up --build
# web: http://localhost:5173  api: http://localhost:8000  neo4j: http://localhost:7474
```

### Evaluations

Run deterministic smoke scenarios (chat, policy, tools) with:

```bash
make evals
```

### Configuration

- `config/default.yaml` — committed defaults (safe values for local development)
- `config/local.yaml` — optional overrides for secrets/keys (gitignored)

```bash
cp config/default.yaml config/local.yaml  # then edit local.yaml with your keys
```

Populate `config/local.yaml` with the credentials you need, for example:

```yaml
llm:
  provider: gemini
  gemini_api_key: "your-key"
search:
  tavily_api_key: "..."
  brave_api_key: "..."
graph:
  backend: memory  # or neo4j
neo4j:
  uri: bolt://localhost:7687
  username: neo4j
  password: pass
```

At runtime the loader merges `default.yaml` with `local.yaml`, so you only need to specify the
fields you are overriding. No environment variables are required for the API.

---

## Project layout

```
apps/
  api/               # FastAPI app + agent orchestrator + KG
  web/               # static UI prototype
docs/                # architecture, pipeline, operations
infra/               # devcontainer + scripts
.github/workflows/   # ci
.codex/              # codex cli defaults
tasks/               # backlog/milestones
AGENTS.md            # Codex-focused instructions
HUMANS.md            # What humans must do
```

See `docs/pipeline.md` for the end-to-end dev→CI→staging→prod flow.

## Staging Compose

A ready-to-run single-node staging stack lives under `infra/staging`.

```bash
# example usage
cd infra/staging
cp staging.env.example staging.env  # fill secrets
export STAGING_API_IMAGE=ghcr.io/your-org/agentic-kg-api
export STAGING_WEB_IMAGE=ghcr.io/your-org/agentic-kg-web
export STAGING_IMAGE_TAG=staging
docker compose --env-file staging.env up -d
```

The compose file expects pre-built images; update the exported variables for your registry/tags. Logs: `docker compose logs -f api`.
