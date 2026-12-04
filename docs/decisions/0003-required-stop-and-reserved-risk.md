# 3. Required stop-loss and reserved risk

**Status:** accepted

## Context

A prop-firm limit is about losses that *could* happen, not only losses that already
happened. Checking only realized P&L would let an account open ten positions at once,
each fine alone, that together break the limit the moment the market moves.

## Decision

Every opening order must carry a stop-loss on the correct side of the price. The risk
of an order is `qty × |price − stop|`, rounded up to the cent, and it is reserved until
the position closes. The rule: with every open stop hit at its price, both limits still
hold. Floating profit is not counted.

## Consequences

- The check is exact and cheap: no need to model prices, only add numbers.
- Conservative: an account with winners open cannot "spend" unrealized profit.
- Gaps and slippage can still push a realized loss past the reserved amount. Two
  backstops handle that: `apply_close` checks the limits after every close, and the
  monitor checks floating equity; either one locks the account and closes everything.
- Traders cannot open a position without a stop. For a prop-firm style product, that
  is the point.
