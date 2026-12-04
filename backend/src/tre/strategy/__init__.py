"""Strategies run through ONE loop (runner.py) in both modes:

  backtest: recorded trades from Postgres -> SimExecutor (in-memory fills, RiskBook)
  live:     trades from Redis pub/sub     -> LiveExecutor (the real order engine)

A strategy sees one trade at a time and nothing from the future, so a backtest cannot
peek ahead (no look-ahead bias). Fills use the last trade price in both modes.
"""
