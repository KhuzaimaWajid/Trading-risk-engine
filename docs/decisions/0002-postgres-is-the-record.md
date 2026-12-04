# 2. Postgres is the record, Redis is the fast copy

**Status:** accepted

## Context

The Redis ledger decides whether an order is allowed, but Redis is memory first: a
restart without persistence, a flush or a bug can lose or corrupt it.

## Decision

Every order (including rejections), fill and position is written to Postgres. The Redis
ledger is derived data and can always be rebuilt from Postgres (`risk/reconcile.py`):

- `ensure` creates the ledger only if it is missing; used automatically (on `NO_STATE`,
  on monitor start, when reading `/risk`).
- `rebuild` overwrites it; used by `scripts/rebuild_risk.py` with the API stopped.

Write order is chosen so that a crash between the two stores leaves Redis more
cautious than Postgres: reserve before saving the order (a crash leaves extra reserved
risk), save the close before releasing its risk (a crash leaves the risk reserved).

## Consequences

- A lost Redis costs a short rebuild, not money or history.
- The rare crash windows cost room, not safety (one exception: a close that slipped
  past its stop and crashed before `apply_close` leaves Redis with too much room
  until a rebuild); `make rebuild-risk` clears them.
- Redis runs with AOF (`appendfsync everysec`) so rebuilds are the exception.
