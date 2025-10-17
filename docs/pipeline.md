# Pipeline (Dev → CI → Staging → Prod)

## Local Dev
- `make api` starts FastAPI at :8000
- `make web` serves the static UI at :5173
- `make test` runs unit tests
- `make evals` runs chat/policy/tool smoke evaluations
- `docker compose up --build` brings up the full stack (api, web, neo4j)

## Branching
- `main` is protected. Feature branches use `feature/<topic>`.
- Small commits with descriptive messages and a short diff explanation.

## CI
- Lint & tests via GitHub Actions (`.github/workflows/ci.yml`).
- Optional: add integration tests and contract tests.

## Staging
- Build Docker images tagged with branch names; deploy to a staging environment.
- Use `infra/staging/docker-compose.yml` with `staging.env` for the single-node stack.
- Run `infra/scripts/migrate.sh` if schemas change.
- Run smoke tests and scripted chat sessions.

## Production
- Promote a tested image; enable observability (logs, traces, metrics).
- Configure autoscaling, caching, and rate limits.
- Rotate keys and monitor token usage.

## Improvement Pipelines (post-GA)
- **New feature** template:
  1. Open an ADR in `docs/decisions/`.
  2. Add tasks to `tasks/BACKLOG.md` with acceptance checks.
  3. Implement behind a feature flag.
  4. Add unit/integration tests + KG assertions.
  5. Run staged evals; ship to a small cohort.
- **Model upgrades**: dual-run canary with shadow traffic.
- **KG quality**: periodic dedup & reconciliation job with stricter thresholds.
