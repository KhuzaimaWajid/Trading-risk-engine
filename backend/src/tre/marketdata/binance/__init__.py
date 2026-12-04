"""Binance spot, public market data only (no API key).

Uses the market-data-only domains (data-stream.binance.vision, data-api.binance.vision).
Their REST list has aggTrades with a fromId parameter but no historicalTrades, so we
stream aggregate trades: that is what makes gap filling by trade id possible.
"""
