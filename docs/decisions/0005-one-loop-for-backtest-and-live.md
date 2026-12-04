# 5. One loop for backtest and live

**Status:** accepted

## Context

Strategies often behave differently live than in backtests because the two use
different code: different order handling, different risk checks, different handling of
stops relative to signals.

## Decision

- A strategy only receives trades and a read-only context, and returns signals.
- `run_strategy` is the only loop. For each trade: the executor processes stops first,
  then the strategy sees the trade, then its signals are executed.
- Two executors implement one interface: `SimExecutor` (backtest; uses `RiskBook`, the
  same rule the Lua scripts are tested against) and `LiveExecutor` (calls the real
  `OrderService`).
- A backtest report carries a SHA-256 fingerprint of every trade, rejection and breach.
  `replay` runs the same backtest twice and fails if the fingerprints differ.

## Consequences

- A strategy that behaves differently live points to market differences (fills,
  latency), not to two code paths.
- Replay catches hidden non-determinism (wall-clock reads, unordered iteration, random
  numbers without a seed).
- The simulator fills at trade prices like the live engine; neither models an order
  book, so both share the same blind spot.
