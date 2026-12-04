"""Risk rules: daily loss limit and max drawdown, enforced before and after every fill.

rules.py and book.py are pure Python (shared with the backtester). gate.py runs the same
logic atomically inside Redis with Lua scripts (lua/).
"""
