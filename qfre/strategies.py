"""Strategies that choose a portfolio target after each close."""

from collections import deque
from decimal import Decimal

from .backtest import Close, Target


DEFAULT_MOVING_AVERAGE_WINDOW = 200


class MovingAverage:
    """Compare each close with the mean of the most recent closes, including itself."""

    def __init__(self, window: int = DEFAULT_MOVING_AVERAGE_WINDOW) -> None:
        if window < 2:
            raise ValueError("moving-average window must be at least 2")
        self._window = window
        self._prices: deque[Decimal] = deque()

    def __call__(self, close: Close) -> Target:
        if len(self._prices) == self._window:
            self._prices.popleft()
        self._prices.append(close.adjusted_close)
        if len(self._prices) < self._window:
            return Target.CASH

        average = sum(self._prices) / self._window
        return Target.INVESTED if close.adjusted_close > average else Target.CASH
