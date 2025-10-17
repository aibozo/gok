# Staging Environment

This directory contains a thin Docker Compose definition for a single-node staging
environment. It uses pre-built images for the API and web containers and ships a
Neo4j sidecar for the knowledge graph.

## Prerequisites

1. Build and push images (or make them available locally):
   ```bash
   # from repo root
   docker build -t ghcr.io/your-org/agentic-kg-api:staging apps/api
   docker build -t ghcr.io/your-org/agentic-kg-web:staging apps/web
   docker push ghcr.io/your-org/agentic-kg-api:staging
   docker push ghcr.io/your-org/agentic-kg-web:staging
   ```
2. Copy `staging.env.example` to `staging.env` and fill in secrets (Neo4j password,
   optional OpenAI key, etc.). The file is excluded via `.gitignore`.

## Launch

```bash
# 1) Populate env vars (adjust image registry/tag as needed)
export STAGING_API_IMAGE=ghcr.io/your-org/agentic-kg-api
export STAGING_WEB_IMAGE=ghcr.io/your-org/agentic-kg-web
export STAGING_IMAGE_TAG=staging

# 2) Run compose
cd infra/staging
cp staging.env.example staging.env   # if not already created
# edit staging.env values, then:
docker compose --env-file staging.env up -d
```

Services will become available at:
- API: `http://localhost:8000`
- Web UI: `http://localhost:5173`
- Neo4j Browser: `http://localhost:7474`

## Operations

- Logs: `docker compose logs -f api` (or `web`, `neo4j`).
- Health check: `curl http://localhost:8000/healthz`.
- Smoke test: `make evals` against the same code revision before pushing images.
- Teardown: `docker compose down -v` (removes containers and Neo4j volumes).

Adjust the exported image variables to pull from your registry or use locally built
artifacts. The compose file defaults to the `staging` tag when no explicit tag is set.
