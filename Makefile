.PHONY: dev dev-stop api web test lint format evals compose-up compose-down

dev: ## start api + web + neo4j (if available)
	./scripts/dev-start.sh

dev-stop: ## stop api + web + neo4j
	./scripts/dev-stop.sh

api:
	cd apps/api && uvicorn app.main:app --reload --port 8000

web:
	cd apps/web/public && python -m http.server 5173

test:
	cd apps/api && pytest -q

lint:
	cd apps/api && ruff check . ; black --check . ; mypy app || true

format:
	cd apps/api && ruff check --fix . ; black .

evals:
	cd apps/api && python -m app.evals.run

compose-up:
	docker compose up --build

compose-down:
	docker compose down -v
