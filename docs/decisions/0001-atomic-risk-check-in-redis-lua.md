# 1. Atomic risk check in Redis Lua

**Status:** accepted

## Context

Every order must be checked against the account's remaining room under two limits, and
the room must be taken in the same step. Orders arrive concurrently: several API
processes, many requests each, plus strategies running live. A check-then-write done in
two steps lets two orders read the same room and both pass.

## Decision

Keep each account's ledger in a Redis hash (whole cents) and do check + reserve in one
Lua script (`reserve.lua`). Redis runs a script without running any other command in
the middle, so concurrent orders are applied one after another. The same rules live in
a plain Python class, `RiskBook`, which is the specification; an integration test runs
random operations against both and compares the full state after each one.

## Consequences

- No locks held across network calls, no retry loops; one round trip per order.
- Two implementations of one rule (Lua + Python) that must stay identical: the
  equivalence test is what makes that safe.
- Redis becomes part of the order path: if it is down, orders stop (fail closed).

## Alternatives considered

- **Postgres row lock (`SELECT … FOR UPDATE` on the account):** correct and simpler,
  but every order of an account waits on one row and on a database round trip.
  A fine choice at low volume; this project wanted the check off the database's path.
- **`WATCH`/`MULTI` optimistic transactions:** correct, but they retry under
  contention, which is exactly the burst case we care about.
- **One process owns each account (actor/queue):** strongest ordering, but adds
  routing and a single point of failure per shard.
