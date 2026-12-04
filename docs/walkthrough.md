# Code walkthrough

Read the code in this order. Each step says what the files do and the one idea you
should be able to explain without notes. If you cannot explain a step yet, run its test
and change a number until the test fails: that is the fastest way to own it.

## 1. Money and time (`money.py`, `clock.py`)

- Money is `Decimal` everywhere in Python and `NUMERIC` in Postgres, never `float`
  (0.1 + 0.2 ≠ 0.3 in floats). Redis and Lua get whole **cents** as integers.
- `to_cents_ceil` rounds risk **up**: if a stop is $0.004 away, we reserve $0.01, never $0.
- The trading day is not the calendar day: `trading_day(ts, reset_hour)` says which
  risk day a moment belongs to when the reset is at, say, 17:00 UTC.
- Time comes from a `Clock` object, so tests can freeze it (`FixedClock`) and jump past
  a reset without waiting a day.

Test: `tests/unit/test_clock.py`, `test_money_and_pnl.py`.

## 2. The risk rule (`risk/book.py`, `risk/rules.py`) — the heart of the project

`RiskBook` is a plain Python class holding one account's ledger in cents. It is the
**specification**: everything else must behave exactly like it.

- `reserve(risk, day)`: accept the order only if, when every open stop (this one too)
  is hit, both limits still hold:
  `(sod − balance) + committed + risk ≤ daily_limit` and
  `(peak − balance) + committed + risk ≤ dd_limit`.
- `apply_close(risk, pnl)`: free the position's reserved risk, book the P&L, raise the
  peak if needed, and report a breach if the **realized** loss went past a limit (this
  can happen when a stop fills worse than its price — slippage).
- `roll_day`: new day → start-of-day balance = current balance, daily lock cleared,
  max-drawdown lock kept. Rolling to the same day twice does nothing (idempotent).
- Breach is "strictly more than the limit": losing exactly the limit is allowed.

Why floating profit is ignored: an open winner can turn into a loser before it
closes; counting it would let an account take more risk than it can afford.

Tests: `test_book.py` (13 cases), `test_rules.py`.

## 3. The same rule, atomic, in Redis (`risk/lua/*.lua`, `risk/gate.py`)

The API runs in several processes and handles many requests at once. If it read the
ledger, checked in Python and wrote back, two orders could both read "room = $600",
both pass, and both write: the account would reserve $1,200 against $600 of room.

Redis runs one Lua script at a time, with nothing in between, so **read, check and
write happen as one step**. `reserve.lua` is `RiskBook.reserve` translated line by line.
`gate.py` loads the scripts once and turns their replies into the same `Decision`
objects `RiskBook` returns, so the two can be compared directly.

Tests (need Docker): `integration/test_lua_matches_book.py` runs thousands of random
operations against both and compares the full state after each one.
`integration/test_race.py` fires 1,000 orders at once at an account with room for
exactly 100: exactly 100 are accepted. `scripts/race_demo.py` shows the naive version
failing next to it.

## 4. Market data in (`marketdata/`)

- `binance/source.py`: one WebSocket for all symbols (combined stream), REST for gaps.
  HTTP 451/403 means "your region is blocked": raised as `SourceBlocked` and retried
  slowly instead of hammering Binance.
- `sequencer.py`: aggregate trade ids go up by exactly 1. Same id → duplicate. Jump →
  gap, which `service.py` fills from REST before passing the new trade on.
- `backoff.py`: reconnect delays double (0.5 s … 30 s) with random jitter, so 1,000
  clients that drop together do not reconnect together.
- `publisher.py`: one Redis round trip per batch (pipeline: SET last price + PUBLISH).
- `tick_writer.py`: batches inserts into Postgres in its own task. Live prices never
  wait for the database; if it is down, trades stay buffered and retries are paced.
- `service.py`: depends only on small interfaces (`MarketDataSource`, `TickSink`,
  `TickStore`), which is why `test_ingestor_service.py` can run it with a fake exchange.

## 5. Orders (`orders/service.py`)

Read the docstring at the top first, then `open_position`:

1. same `client_order_id` again → return the first result (safe retries)
2. account must be ACTIVE
3. price from Redis, refused if older than 15 s
4. stop on the correct side; risk = qty × distance, rounded up
5. `reserve` in Lua; on `NO_STATE` rebuild from Postgres and retry once; on
   `STALE_DAY` roll the day and retry once
6. position + order + fill in **one** Postgres transaction
7. if 6 fails (or the request is cancelled), release the reservation

`close_position` locks the row (`SELECT … FOR UPDATE`) so a user's click and the
monitor's stop cannot close the same position twice, then calls `apply_close`.

Why Postgres stays the record even though Redis decides: Redis can lose data; Postgres
has every fill. `risk/reconcile.py` can always rebuild the Redis ledger from Postgres.
The order of operations is chosen so that any crash leaves Redis **more** cautious than
the truth (it may count risk that no longer exists), never less.

Tests (need Docker): `integration/test_orders_api.py` walks the whole flow through HTTP.

## 6. Risk monitor (`risk/monitor.py`, `risk/daily_reset.py`)

One process, three jobs:

- **Stops.** For each trade, any position whose stop is at or past the trade price is
  closed **at the trade price** — in a fast market that is worse than the stop, just
  like a real stop-market order.
- **Floating equity.** Four times a second per account at most: balance + open P&L
  checked against both limits. With stops in place this rarely fires; it catches a
  price jump through several stops at once.
- **Daily reset** at the configured UTC hour; plus, on start, apply any reset that was
  missed while it was down.

It learns about new positions from account events on Redis, and reloads from Postgres
every 30 s in case it missed one.

## 7. API and WebSocket fan-out (`api/`)

- `main.py`: `create_app()` builds everything in the lifespan (start-up/shut-down hook).
- `deps.py`: `CurrentUser` from the bearer token; `OwnedAccount` returns 404 (not 403)
  for someone else's account, so ids cannot be probed.
- `errors.py`: every `DomainError` has a stable code (`RISK_REJECTED`, `ACCOUNT_LOCKED`,
  …) and HTTP status. The frontend switches on the code, not on the message.
- `ws/hub.py`: one Redis subscription per process, not per browser. Per client, prices
  are "latest wins" with a rate cap; fills/locks are queued, and a client whose queue
  overflows is disconnected (1013) and reloads on reconnect.

Test: `test_ws_client.py` (throttle, overflow) with a fake socket.

## 8. Strategies (`strategy/`)

- `base.py`: a strategy only sees a trade and a read-only `Context`, and returns
  signals. It never calls the engine itself.
- `runner.py`: `run_strategy` is the **only** loop, used by backtest, replay and live.
  Stops are processed before the strategy sees the trade, in both modes.
- `sim.py`: the backtest executor uses `RiskBook` directly, so backtests enforce the
  same rule as live trading.
- `live.py`: the live executor calls the real `OrderService`.
- `report.py`: a SHA-256 fingerprint over every trade and rejection. `replay` runs the
  backtest twice and fails if the fingerprints differ (any hidden randomness, wall-clock
  use or dict-order bug would show up here).

Test: `test_backtest.py`.

## 9. Frontend (`frontend/src`)

- `lib/ws.ts`: one socket per page, reconnect with the same backoff idea, re-subscribes
  after reconnect, ignores events from replaced sockets (React StrictMode mounts twice).
- `features/prices/usePriceStream.ts`: trades kept in a ref (no copy per trade); React
  re-renders at most once per animation frame however fast trades arrive.
- `features/prices/PriceChart.tsx`: canvas, not SVG/DOM: thousands of points per frame.
- `features/orders/OrderTicket.tsx`: shows the risk and the room before you submit,
  but does **not** block an order that is over the limit — the server is the judge.
- `features/risk/RiskPanel.tsx`: red = loss taken, amber = risk still reserved to the
  stops, grey = room. As price falls toward a stop, red grows into amber; the sum only
  changes on a fill.

## Questions you should expect

**Why not a database transaction or a row lock for the risk check?**
That works, but every order would wait on Postgres and lock the account's row; the
check sits on the hot path of every order. Redis Lua gives the same "nobody in
between" guarantee in memory. Postgres still records every fill, and the Redis ledger
can be rebuilt from it.

**Is the Lua script really atomic?** Redis executes one command or script at a time on
its main thread, so no other client's command runs while a script runs. (Caveat: a
script that errors halfway does not roll back writes made before the error;
`reserve.lua` does its only write at the end, after every check.)

**What if Redis loses the ledger?** The next order gets `NO_STATE`; the service
rebuilds the ledger from Postgres (`ensure`, which never overwrites an existing one)
and retries. AOF persistence (`appendfsync everysec`) makes this rare.

**What happens if the API crashes between reserving and saving?** Redis keeps a
reservation for an order that does not exist: less room than the truth, never more.
`make rebuild-risk` (API stopped) fixes it.

**How do you stop a double close?** Row lock (`SELECT … FOR UPDATE`) plus an
idempotent `client_order_id` (the monitor uses `stop-{position_id}`).

**Why reserve the full stop distance instead of checking current P&L?** Because the
check must hold in the worst case. If every stop is hit at its price, the account still
cannot break a limit. Only slippage past a stop can, and that is what the post-close
breach check and the monitor are for.

**How do you know backtests match live trading?** Same strategy object, same loop,
same `RiskBook` rule (Lua is tested against it), and replay fingerprints.

**What limits the WebSocket fan-out?** One Python process serializes JSON writes to
every client. The load test (`make loadtest`) finds where latency bends; the fixes are
more API processes (each has its own subscription) and the per-client rate cap.

**What would you change for real money?** Order book and partial fills, a
leader-elected monitor (or one per account shard), audit logs, rate limiting, tokens
in httpOnly cookies instead of localStorage, and monitoring/alerting on stale prices.

## Be ready to say what is NOT true

- It is paper trading: fills are at the last trade price, no spread, no order book.
- The numbers in `results.md` are from your laptop, single machine, one API process
  unless you say otherwise.
- The example strategy exists to exercise the engine, not to make money.
