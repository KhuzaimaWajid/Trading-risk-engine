# Results

Every number here must come from a run on your machine. Fill a section in only after
you have run its command, and keep the raw output (paste it below each table or commit
the JSON from `loadtest/results/` to a gist). Write down the machine, because the
numbers mean nothing without it.

**Machine:** _CPU, cores, RAM, OS (e.g. Windows 11 + WSL2 Ubuntu 24.04), Docker version_
**Commit:** _`git rev-parse --short HEAD`_
**Date:** _YYYY-MM-DD_

## 1. Race condition: naive check vs atomic Lua

```bash
make up
make race-demo        # 1,000 orders at once, room for exactly 100
```

| Check | Accepted | Risk reserved | Over the limit | Time |
|---|---|---|---|---|
| naive (read, check in Python, write) | | | | |
| atomic Lua script | | | | |

What it shows: with the naive check, orders that arrive together all read the same
remaining room and all pass. With the Lua script, exactly the room is used.
Run it 3 times; the naive number changes from run to run (that is what a race looks
like), the Lua number must be exactly 100 every time.

## 2. Test suite

```bash
make test
```

| Suite | Tests | Passed | Time |
|---|---|---|---|
| unit (no services) | | | |
| integration (Postgres + Redis) | | | |

Includes: Lua vs Python ledger (10 seeds × 300 random operations, full state compared
after each), 1,000 concurrent orders through the real order service (exactly 100
accepted, Redis committed risk equals the sum in Postgres), full HTTP order flow,
rebuilding Redis state from Postgres.

## 3. Replay determinism

```bash
make import-day DAY=2026-11-01     # one day of real BTCUSDT trades from data.binance.vision
make replay DAY=2026-11-01         # the same 6 hours, twice
```

| Trades replayed | Trades taken | Rejections | Fingerprint run 1 | Fingerprint run 2 | Identical |
|---|---|---|---|---|---|
| | | | | | |

## 4. WebSocket fan-out

Setup used (change it if yours differs, and say so):
- synthetic trades: `SYNTHETIC_RATE=25`, 2 symbols → about 50 trades/s
- **one** API process, `WS_MAX_UPDATES_PER_SEC=0` (every trade to every client)
- k6 on the same machine (shares the clock used for latency)

```bash
make loadtest                        # or: STEPS="100 500 1000 2000" make loadtest
```

| Clients | Connected | Messages/s delivered | p50 latency | p95 | p99 | Server closes |
|---|---|---|---|---|---|---|
| 100 | | | | | | |
| 250 | | | | | | |
| 500 | | | | | | |
| 1000 | | | | | | |

Latency = time from the ingestor receiving a trade to k6 receiving it (Redis pub/sub,
the API hub and the WebSocket write included).

**Where it bends:** _the client count where p99 jumps or connections fail, and what
the API process's CPU was doing (`top`) at that point._

## Resume line

Only after the tables above are filled. Use your numbers, for example:

> Built a real-time paper-trading engine (FastAPI, Redis, PostgreSQL, React/TS) that
> streams live Binance trades to N concurrent WebSocket clients at p99 X ms, and
> enforces prop-firm loss limits with an atomic Redis Lua check — 0 limit breaches
> across 1,000 simultaneous orders, where a naive check over-reserved Y×.
