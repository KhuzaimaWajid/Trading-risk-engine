"""Exponential backoff with jitter for reconnects.

Without jitter, every client that lost the connection at the same moment would retry
at the same moments too. "Equal jitter": wait between half and all of the current step.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass
class Backoff:
    base: float = 0.5
    cap: float = 30.0
    factor: float = 2.0
    rng: Callable[[], float] = random.random
    _attempt: int = field(default=0, init=False)

    @property
    def attempts(self) -> int:
        return self._attempt

    def next_delay(self) -> float:
        step = min(self.cap, self.base * self.factor**self._attempt)
        self._attempt += 1
        return step / 2 + self.rng() * step / 2

    def reset(self) -> None:
        self._attempt = 0
