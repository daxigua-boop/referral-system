.PHONY: help install dev test lint format typecheck check docker-up docker-down clean

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

install: ## Install backend and frontend dependencies
	cd backend && uv sync
	cd frontend && npm install

dev-api: ## Run the API with autoreload on :8000
	cd backend && uv run uvicorn app.main:app --reload --port 8000

dev-web: ## Run the frontend dev server on :5173
	cd frontend && npm run dev

test: ## Run the backend test suite
	cd backend && uv run pytest -q

lint: ## Lint backend and frontend
	cd backend && uv run ruff check .
	cd frontend && npm run lint

format: ## Auto-format the backend
	cd backend && uv run ruff format . && uv run ruff check --fix .

typecheck: ## Type-check backend and frontend
	cd backend && uv run mypy app
	cd frontend && npx tsc -b --noEmit

check: lint typecheck test ## Everything CI runs

docker-up: ## Start the full stack (Postgres + API + web)
	docker compose up --build

docker-down: ## Stop the stack and remove volumes
	docker compose down -v

clean: ## Remove local build artefacts and databases
	rm -f backend/referral.db
	rm -rf backend/.pytest_cache backend/.ruff_cache backend/.mypy_cache frontend/dist
