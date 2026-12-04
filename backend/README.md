# Backend (`tre`)

One Python package, several processes. Setup and the big picture: the repo root
`README.md` and `docs/`.

| Process | Command | Job |
|---|---|---|
| API | `uv run uvicorn tre.api.main:app --reload` | REST + WebSocket, order engine (docs at `/docs`) |
| Ingestor | `uv run python -m tre.marketdata` | Binance trades → Redis + Postgres |
| Risk monitor | `uv run python -m tre.risk.monitor` | stop-losses, breach locks, daily reset |
| Strategy CLI | `uv run python -m tre.strategy --help` | backtest, replay, live strategy |

Scripts:

| Script | Job |
|---|---|
| `scripts/race_demo.py` | 1,000 simultaneous orders: naive check vs atomic Lua, side by side |
| `scripts/import_history.py` | load daily trade files from data.binance.vision into `ticks` |
| `scripts/rebuild_risk.py` | rebuild the Redis risk ledgers from Postgres (stop the API first) |

Checks: `uv run pytest` (integration tests need `docker compose up -d`),
`uv run ruff check . && uv run ruff format --check .`, `uv run mypy`.
