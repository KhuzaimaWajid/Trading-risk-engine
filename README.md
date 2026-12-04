  # Real-Time Trading & Risk Engine

[![CI](https://github.com/khuzaimawajid/trading-risk-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/khuzaimawajid/trading-risk-engine/actions/workflows/ci.yml)

A paper-trading platform with prop-firm risk rules. Live Binance trades stream to the
browser over WebSockets, and every order is checked against the account's loss limits
in one atomic step, so no burst of orders can push an account past its limit.

**Stack:** Python 3.13 · FastAPI · PostgreSQL 18 · Redis 8 (pub/sub + Lua) · React 19 + TypeScript · WebSockets · Docker


## Concept preview

Animated mockup of the dashboard flow (made before the build; not a screen recording).


https://github.com/user-attachments/assets/767c8b71-1ef6-41c9-b233-254081fa0483

## What it does

- **Live market data.** An ingestor streams BTC and ETH trades from Binance's public
  market-data stream, fills gaps after a disconnect from the REST API, saves trades to
  Postgres and publishes them on Redis pub/sub.
- **Fan-out to browsers.** Each API process holds one Redis subscription and copies
  prices to its WebSocket clients. Slow clients get the latest price instead of a
  growing queue, so one slow browser cannot slow down the others.
- **Prop-firm rules.** Each account has a daily loss limit (resets at a fixed UTC hour)
  and a maximum drawdown measured from its peak balance. Breaking the daily limit locks
  the account until the next reset; breaking the drawdown fails the account for good.
- **Atomic risk check.** Every order needs a stop-loss. Its worst-case loss
  (`qty × |price − stop|`) is checked and reserved inside Redis by a Lua script, which
  Redis runs without interleaving other commands. Two orders arriving at the same
  moment cannot both use the same remaining room.
- **Risk monitor.** A separate process executes stop-losses (at the first trade at or
  through the stop, so fast markets slip like real ones), locks and flattens accounts
  that break a limit, and runs the daily reset.
- **Backtest = live.** Strategies are written once. The same loop runs them on recorded
  trades (backtest), twice in a row (replay, must produce identical results) or on live
  trades through the real order engine.

## Architecture

```mermaid
flowchart LR
    BN[Binance public trades] -->|WebSocket + REST gap fill| ING[Ingestor]
    ING -->|batch insert| PG[(PostgreSQL<br/>source of truth)]
    ING -->|PUBLISH trades, SET last price| RD[(Redis)]
    RD -->|1 subscription per process| API[FastAPI<br/>REST + WebSocket hub]
    API -->|prices, fills, locks| WEB[React dashboard]
    WEB -->|orders, closes| API
    API -->|Lua: check + reserve risk| RD
    API -->|order + fill + position<br/>in 1 transaction| PG
    RD -->|trades + account events| MON[Risk monitor]
    MON -->|stops, locks, daily reset| PG
```

More detail, including what happens when each part fails: [docs/architecture.md](docs/architecture.md).

## The risk rule in one line

An order is accepted only if, assuming **every** open stop (including the new one) is hit,
the account still stays within both limits:

```
(start_of_day − balance) + committed_risk + order_risk ≤ daily_loss_limit
(peak_balance − balance) + committed_risk + order_risk ≤ max_drawdown_limit
```

`committed_risk` is the sum of the worst-case losses of the open positions. The check and
the reservation happen in one Lua script ([reserve.lua](backend/src/tre/risk/lua/reserve.lua)),
mirrored by a plain Python class ([book.py](backend/src/tre/risk/book.py)) that the tests
compare it against.

## Results

Measured on my machine; how each number is produced is in [docs/results.md](docs/results.md).

| Test | Result |
|---|---|
| Race: 1,000 simultaneous orders, room for 100 — naive check | _fill in from `make race-demo`_ |
| Race: same, atomic Lua check | _fill in_ |
| Lua scripts vs Python spec: 3,000 random operations, full state compared after each | _fill in: pass/fail from `make test`_ |
| Backtest replay identical across runs | _fill in from `make replay`_ |
| WebSocket fan-out: clients at p99 ingest→browser latency | _fill in from `make loadtest`_ |

## Run it

You need Docker, [uv](https://docs.astral.sh/uv/), Node 22+ and `make`.
On Windows, use WSL2 (Ubuntu) and keep the repo inside the Linux file system
(`~/code/...`), not under `/mnt/c`: file watching and Docker are much faster there.

```bash
cp .env.example .env          # then set POSTGRES_PASSWORD and JWT_SECRET
make up                       # Postgres + Redis in Docker
make install                  # Python and Node dependencies
make migrate                  # create the tables
```

Then one terminal each:

```bash
make api        # http://localhost:8000/docs
make ingestor   # live Binance trades (or: make ingestor-synthetic)
make monitor    # stops, locks, daily reset
make web        # http://localhost:5173 — create an account and trade
```

Or everything in Docker: `make app-up`, then open http://localhost:8080.

**If Binance blocks your network** (HTTP 451 in the ingestor log), set
`MARKET_SOURCE=synthetic` in `.env`. Everything else works the same with random-walk trades.

## Tests

```bash
make test-unit   # no Docker needed
make test        # unit + integration (needs `make up`): race, Lua vs Python, API flow, rebuild
make race-demo   # the race condition, then the fix, side by side
make replay DAY=2026-11-01   # after: make import-day DAY=2026-11-01
make loadtest    # WebSocket ladder with k6, see loadtest/run_ladder.sh
make lint        # ruff, mypy (strict), TypeScript
```

## API

All REST routes are under `/api`; interactive docs at `http://localhost:8000/docs`.

| Method | Path | What |
|---|---|---|
| POST | `/api/auth/register`, `/api/auth/login` | email + password → token (register also opens a $100k challenge) |
| GET | `/api/accounts` | your accounts |
| GET | `/api/accounts/{id}/risk` | live limits, room left, next reset |
| POST | `/api/accounts/{id}/orders` | market order with a required stop; `client_order_id` makes retries safe |
| POST | `/api/accounts/{id}/positions/{pid}/close` | close at the last price |
| GET | `/api/accounts/{id}/positions`, `/fills`, `/orders`, `/snapshots` | history |
| GET | `/api/market/symbols`, `/api/market/{symbol}/ticks` | last prices, recent trades |
| WS | `/ws?token=…` | prices (`subscribe`), plus your fills and lock events |

## Layout

```
backend/src/tre/
  marketdata/   ingestor: Binance client, sequencer (dedupe + gaps), publisher, writer
  risk/         RiskBook (the spec), Lua scripts, gate, monitor, daily reset, reconcile
  orders/       order service: validate → reserve → one DB transaction → events
  api/          FastAPI routes, schemas, WebSocket hub
  strategy/     strategy interface, one run loop, simulator, replay fingerprint
  db/           SQLAlchemy models + repositories      migrations/  Alembic
backend/tests/  unit/ (no services)   integration/ (real Postgres + Redis)
frontend/src/   features/ prices, orders, positions, risk, auth
loadtest/       k6 WebSocket ladder
docs/           architecture, code walkthrough, results, design decisions
```

## Design decisions

- [Atomic risk check in Redis Lua](docs/decisions/0001-atomic-risk-check-in-redis-lua.md)
- [Postgres is the record, Redis is the fast copy](docs/decisions/0002-postgres-is-the-record.md)
- [Required stop-loss and reserved risk](docs/decisions/0003-required-stop-and-reserved-risk.md)
- [Latest-wins WebSocket fan-out](docs/decisions/0004-latest-wins-websocket-fanout.md)
- [One loop for backtest and live](docs/decisions/0005-one-loop-for-backtest-and-live.md)

## Limits (on purpose, for scope)

- Paper trading only: market orders fill at the last trade price; no order book.
- One position per order (no netting), long or short, one stop each.
- Max drawdown trails the peak *balance* (closed trades), not floating equity.
- The token is kept in `localStorage`, fine for a demo, not for real money.
- One region, one Redis. No API rate limiting.
