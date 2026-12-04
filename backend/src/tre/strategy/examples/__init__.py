from tre.strategy.base import Strategy
from tre.strategy.examples.sma_cross import SmaCross

STRATEGIES: dict[str, type[Strategy]] = {SmaCross.name: SmaCross}
