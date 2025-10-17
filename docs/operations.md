# Operations Runbook

> **Update (2025-10-08):** Runtime settings now come from `config/default.yaml` plus optional
> `config/local.yaml` overrides. Treat legacy `.env` references here as historical—use the YAML
> workflow for new changes.

- **Health**: GET `/healthz` (returns `{status: "ok"}`).
- **Logs**: structured logs to stdout; set `CONFIG.api.log_level`.
- **Secrets**: populate `config/local.yaml` or platform secrets. Never commit secrets to git.
- **Backups**: if using Neo4j, snapshot `/data`. For in-memory store, export via `/graph/search` & `/graph/upsert` roundtrips.
- **Upgrades**: rebuild images and roll forward; keep a rollback tag handy.
- **SLOs**: p95 chat latency < 3s (stub); error rate < 1%.
- **Neo4j enablement**: set `GRAPH_BACKEND=neo4j`, `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`.
  Add `GRAPH_BACKEND_STRICT=1` in production to surface configuration issues instead of
  silently falling back to the in-memory store.
- **Neo4j integration tests**: export the same credentials as `NEO4J_TEST_*` (or reuse the
  primary vars) and run `pytest -m integration apps/api/tests/test_graph_store_neo4j_integration.py`.
- **CI integration**: when repository secrets `NEO4J_URI` and `NEO4J_PASSWORD` are defined,
  the `neo4j-integration` GitHub Actions workflow runs the guarded integration suite on every
  push/pull request (and remains skipped otherwise).
- **Local secrets**: place shared defaults in `config/default.yaml` and machine-specific overrides
  (OpenAI, Neo4j, etc.) in `config/local.yaml` (gitignored). The loader merges them automatically.
