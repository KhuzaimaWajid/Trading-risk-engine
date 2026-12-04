# 4. Latest-wins WebSocket fan-out

**Status:** accepted

## Context

Busy symbols trade dozens of times a second. A browser on a slow connection cannot
receive every trade; if the server queues them, the queue grows without limit, memory
grows, and the user sees prices that are seconds old. If the server waits for the slow
client, every other client waits too.

## Decision

- Each API process subscribes to Redis once (all symbols, all account events) and
  hands messages to its clients in memory.
- Prices: per client and symbol, keep only the newest unsent price, and send at most
  `WS_MAX_UPDATES_PER_SEC` per symbol. A slow client skips stale prices.
- Account events (fills, locks) are never skipped. They go into a bounded queue; if it
  overflows, the server closes the socket with code 1013 and the client reconnects and
  reloads its state from the REST API.

## Consequences

- Memory per client is bounded; one slow client does not affect the others.
- Clients do not see every trade at high rates (the chart does not need them; the risk
  monitor reads the full stream from Redis, not from the WebSocket).
- Correctness of balances never depends on the socket: the REST API is the source,
  events only say "reload now".
