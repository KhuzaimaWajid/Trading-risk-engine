# Architecture

## Processes

| Process | Command | Job | How many |
|---|---|---|---|
| Ingestor | `python -m tre.marketdata` | Binance trades → Redis pub/sub + Postgres | exactly 1 |
| API | `uvicorn tre.api.main:app` | REST, order engine, WebSocket hub | 1 or more |
| Risk monitor | `python -m tre.risk.monitor` | stop-losses, breach locks, daily reset | exactly 1 |
| Strategy runner | `python -m tre.strategy live …` | runs a strategy on live trades (optional) | any |
| Web | Vite dev server or nginx | React dashboard | any |

All Python processes share one package (`tre`) and build their objects the same way
(`tre/wiring.py`). They never call each other directly: they only meet in Redis and
Postgres. That is why any of them can restart without the others noticing much.

## Where state lives

**Postgres is the record.** Users, accounts, every order (including rejected ones),
every fill, every position, daily equity snapshots and recorded trades.

**Redis is the fast copy plus the message bus.**

| Key / channel | Type | Contents |
|---|---|---|
| `tre:tick:{SYMBOL}` | pub/sub channel | every trade, compact JSON |
| `tre:last:{SYMBOL}` | string | latest trade `{"p", "t", "id"}`, used to price orders |
| `tre:risk:{account}` | hash | the risk ledger: `day, sod_balance_c, balance_c, peak_c, daily_limit_c, dd_limit_c, committed_c, locked` (money in whole cents) |
| `tre:events:{account}` | pub/sub channel | fills and lock/unlock events for one account |

Money in Redis is in whole cents (integers), because Lua numbers are floating point and
floats cannot hold money exactly. In Python and Postgres, money is `Decimal`/`NUMERIC`.

If the Redis risk hash disappears, it is rebuilt from Postgres (`tre/risk/reconcile.py`):

```
balance    = starting balance + all realized P&L
sod        = starting balance + realized P&L closed before today's reset
peak       = highest balance after any closed trade
committed  = sum of the open positions' reserved risk
```

## Path of one trade

1. **Binance → ingestor.** `marketdata/binance/source.py` reads the combined
   `aggTrade` stream from the market-data-only host (`data-stream.binance.vision`).
2. **Sequencer.** Aggregate trade ids rise by exactly 1 per symbol. Same id again →
   dropped as a duplicate. An id jump → a gap: the missing trades are fetched from the
   REST API (`/api/v3/aggTrades?fromId=`) and emitted first, in order.
3. **Publisher.** One Redis pipeline per batch: `SET tre:last:SYMBOL` and `PUBLISH` on
   `tre:tick:SYMBOL`.
4. **Writer.** Trades are buffered and inserted into Postgres in batches
   (`ON CONFLICT DO NOTHING`, so a replayed trade is harmless). A failed insert is
   retried; the live stream does not wait for Postgres.
5. **API hub.** Each API process holds one Redis subscription for all symbols and all
   account events, and hands each message to the clients that want it.
6. **Browser.** Prices are "latest wins": a client that falls behind skips old prices
   and gets at most `WS_MAX_UPDATES_PER_SEC` per symbol. Fills and lock events are
   queued and never dropped silently; if that queue overflows, the server closes the
   socket (code 1013) and the page reloads its state when it reconnects.
7. **Monitor.** Also subscribes to every trade: it fires stops and checks equity.

Disconnects are retried with exponential backoff plus jitter (0.5 s doubling to 30 s,
each wait a random value between half and all of the step), so many clients that lost
the connection together do not all retry at the same instant.

## Path of one order

`POST /api/accounts/{id}/orders` with `symbol, side, qty, stop_price, client_order_id`
(`tre/orders/service.py`):

1. **Idempotency.** If this `client_order_id` exists for the account, return the
   original result (HTTP 200, nothing new happens). A unique constraint on
   `(account_id, client_order_id)` backs this up if two copies arrive at once.
2. **Account active?** A locked or failed account gets 409.
3. **Price.** The latest trade from `tre:last:SYMBOL`. Older than 15 s → 503
   (`STALE_PRICE`): we never fill at a price we cannot trust.
4. **Stop on the right side.** A long needs its stop below the price, a short above.
5. **Risk** = `qty × |price − stop|`, in cents, rounded **up**.
6. **Reserve** (Lua, atomic). Returns OK or the reason: `DAILY_LIMIT`, `MAX_DRAWDOWN`,
   `LOCKED`, `STALE_DAY` (the reset has not run yet: the service rolls the day and
   retries once) or `NO_STATE` (the service rebuilds from Postgres and retries once).
   A rejection is saved as a `REJECTED` order and returned as 422 `RISK_REJECTED`.
7. **One transaction:** position + order + fill.
8. If step 7 fails or the request is cancelled, the reservation is released.
9. **Event** on `tre:events:{account}` → the dashboard and the monitor update.

Closing (`.../positions/{pid}/close`, or the monitor for stops):

1. `SELECT … FOR UPDATE` on the position row, so a position can only close once even
   if the user and the monitor try at the same moment.
2. Closing order + fill + realized P&L in one transaction.
3. `apply_close` (Lua): release the position's risk, book the P&L, move the peak, and
   check the limits on the new balance. If a stop slipped far enough to break a limit,
   the script locks the ledger, and the service locks the account in Postgres, publishes
   the event and closes the account's other positions.

## Account states

```
ACTIVE ──daily loss breached──▶ LOCKED (DAILY) ──next daily reset──▶ ACTIVE
   │                                  │
   └──────max drawdown breached───────┴──────────▶ FAILED (MAX_DD, permanent)
```

A breach can come from a close (realized loss past a limit, through slippage) or from
the monitor's floating-equity check (open losses past a limit, when prices jump past
several stops at once). Either way: lock, then close every open position.

The daily reset runs at `DAILY_RESET_HOUR_UTC`. It is idempotent: rolling to a day that
already started does nothing, so a restarted monitor or an order that notices the new
day first (`STALE_DAY`) cannot apply it twice.

## What happens when something fails

| Failure | Effect | Recovery |
|---|---|---|
| Binance disconnects | no new trades for a moment | reconnect with backoff; the gap is filled from REST (up to 10 pages of 1,000 trades; a bigger gap is logged and skipped) |
| Binance blocks the network (451/403) | no live data | retried every 60 s; set `MARKET_SOURCE=synthetic` |
| Ingestor down | prices go stale | orders are refused after 15 s (`STALE_PRICE`); stops wait for the next trade |
| Redis restarts | AOF persistence keeps the ledger | if the ledger is gone anyway, the next order, close or `/risk` call rebuilds it from Postgres; the monitor creates missing ones on start |
| Postgres down | orders fail before filling | the reservation is released; `/api/health` returns 503 |
| API crashes after reserving, before saving | Redis counts risk for an order that does not exist | errs on the safe side (less room, never more); `make rebuild-risk` with the API stopped |
| API crashes after saving a close, before `apply_close` | Redis still counts the closed position's risk and misses its P&L | also safe, unless the close slipped past its stop; `make rebuild-risk` |
| Monitor down | no stops, no reset, no equity check | on restart it creates missing ledgers, applies missed resets, reloads open positions; the first trade at or through each stop closes it |
| Monitor misses a pub/sub message | a new position is not watched | it reloads open positions from Postgres every 30 s |
| Slow browser | skips old prices | event overflow → socket closed with 1013 → the page reconnects and reloads |

## Known gaps

- **Run exactly one monitor.** There is no leader election; two monitors would both try
  to close the same stop (the row lock and idempotent ids make the second attempt a
  no-op, but both would do the work).
- **Rebuilding while trading.** `rebuild` overwrites the ledger. An order reserved
  between the rebuild's read and write could be forgotten, which is why the script asks
  you to stop the API first. Automatic recovery only ever uses `ensure` (create if
  missing), except after a close finds the ledger missing.
- **Trust in the price feed.** Orders fill at the last trade. There is no spread,
  no order book and no partial fill.
