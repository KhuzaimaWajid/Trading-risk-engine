# Common commands. Run from the repo root (WSL2 / Linux / macOS).
SHELL := /bin/bash

.DEFAULT_GOAL := help
.PHONY: help up down install migrate api ingestor ingestor-synthetic monitor web test test-unit lint fmt race-demo rebuild-risk import-day backtest replay app-up app-down loadtest

help: ## list the commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-20s %s\n", $$1, $$2}'

up: ## start Postgres + Redis
	docker compose up -d

down: ## stop them (data is kept)
	docker compose down

install: ## install backend + frontend dependencies
	cd backend && uv sync
	cd frontend && npm install

migrate: ## create / upgrade the database tables
	cd backend && uv run alembic upgrade head

api: ## API on :8000 with auto-reload (docs at /docs)
	cd backend && uv run uvicorn tre.api.main:app --reload --port 8000

ingestor: ## stream Binance trades into Redis + Postgres
	cd backend && uv run python -m tre.marketdata

ingestor-synthetic: ## fake trades instead (offline / load tests)
	cd backend && MARKET_SOURCE=synthetic uv run python -m tre.marketdata

monitor: ## risk monitor: stops, breach locks, daily reset
	cd backend && uv run python -m tre.risk.monitor

web: ## dashboard on :5173
	cd frontend && npm run dev

test: ## all backend tests (integration tests need `make up`)
	cd backend && uv run pytest

test-unit: ## unit tests only (no Docker needed)
	cd backend && uv run pytest tests/unit

lint: ## ruff + mypy + TypeScript type check
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy
	cd frontend && npm run typecheck

fmt: ## auto-fix formatting and import order
	cd backend && uv run ruff check --fix . && uv run ruff format .

race-demo: ## naive vs atomic risk check, 1,000 orders at once
	cd backend && uv run python scripts/race_demo.py

rebuild-risk: ## rebuild Redis risk state from Postgres (stop the API + monitor first)
	cd backend && uv run python scripts/rebuild_risk.py

import-day: ## load one day of Binance history: make import-day DAY=2026-11-01
	@test -n "$(DAY)" || { echo "usage: make import-day DAY=2026-11-01"; exit 1; }
	cd backend && uv run python scripts/import_history.py --symbol BTCUSDT --start $(DAY) --end $$(date -u -d "$(DAY) + 1 day" +%F)

backtest: ## backtest one day: make backtest DAY=2026-11-01
	@test -n "$(DAY)" || { echo "usage: make backtest DAY=2026-11-01"; exit 1; }
	cd backend && uv run python -m tre.strategy backtest --symbol BTCUSDT --start $(DAY)T00:00Z --end $$(date -u -d "$(DAY) + 1 day" +%F)T00:00Z

replay: ## same backtest twice, must be identical: make replay DAY=2026-11-01
	@test -n "$(DAY)" || { echo "usage: make replay DAY=2026-11-01"; exit 1; }
	cd backend && uv run python -m tre.strategy replay --symbol BTCUSDT --start $(DAY)T00:00Z --end $(DAY)T06:00Z

app-up: ## everything in Docker; dashboard on http://localhost:8080
	docker compose --profile app up -d --build

app-down: ## stop the Docker app
	docker compose --profile app down

loadtest: ## WebSocket load ladder with k6 (API + ingestor must be running)
	bash loadtest/run_ladder.sh
