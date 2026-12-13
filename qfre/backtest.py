"""Load daily closing prices and execute single-asset portfolio targets."""

import csv
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import Enum
from pathlib import Path


class Target(Enum):
    CASH = "cash"
    INVESTED = "invested"


@dataclass(frozen=True)
class Close:
    date: date
    adjusted_close: Decimal


@dataclass(frozen=True)
class Trade:
    signal_date: date
    fill_date: date
    price: Decimal
    units: Decimal
    notional: Decimal
    side: str = "BUY"
    fee: Decimal = Decimal(0)


@dataclass(frozen=True)
class Equity:
    date: date
    equity: Decimal


@dataclass(frozen=True)
class BacktestResult:
    trades: list[Trade]
    equity: list[Equity]
    total_return: Decimal
    maximum_drawdown: Decimal

    @property
    def trade(self) -> Trade | None:
        """Return the first fill for callers of the buy-and-hold API."""
        return self.trades[0] if self.trades else None


def parse_session_date(value: str) -> date:
    """Parse a calendar date in YYYY-MM-DD form."""
    session = date.fromisoformat(value)
    if session.isoformat() != value:
        raise ValueError("expected YYYY-MM-DD")
    return session


def read_closes(path: Path) -> list[Close]:
    closes = []
    seen = set()
    with path.open(encoding="utf-8-sig", newline="") as source:
        rows = csv.DictReader(source, strict=True)
        required = ("date", "adjusted_close")
        if any((rows.fieldnames or []).count(column) != 1 for column in required):
            raise ValueError("CSV must have one date and one adjusted_close column")

        for row in rows:
            raw_date = (row["date"] or "").strip()
            try:
                session = parse_session_date(raw_date)
            except ValueError:
                raise ValueError(
                    f"line {rows.line_num}: invalid date {raw_date!r} (expected YYYY-MM-DD)"
                ) from None
            if session in seen:
                raise ValueError(f"line {rows.line_num}: duplicate date {session}")

            raw_price = (row["adjusted_close"] or "").strip()
            try:
                price = Decimal(raw_price)
            except InvalidOperation:
                price = Decimal("NaN")
            if not price.is_finite() or price <= 0:
                raise ValueError(
                    f"line {rows.line_num}: adjusted_close must be a finite positive price"
                )

            seen.add(session)
            closes.append(Close(session, price))

    if not closes:
        raise ValueError("CSV must contain at least one closing price")
    return sorted(closes, key=lambda close: close.date)


def buy_and_hold(
    closes: list[Close], starting_cash: Decimal, *, fee_bps: Decimal = Decimal(0),
    start_date: date | None = None, end_date: date | None = None,
) -> BacktestResult:
    """Request an invested portfolio after every close."""
    return run_backtest(
        closes, starting_cash, lambda close: Target.INVESTED,
        fee_bps=fee_bps, start_date=start_date, end_date=end_date,
    )


def run_backtest(
    closes: list[Close], starting_cash: Decimal, strategy: Callable[[Close], Target],
    *, fee_bps: Decimal = Decimal(0), start_date: date | None = None, end_date: date | None = None,
) -> BacktestResult:
    """Call the strategy after each validated chronological close.

    Earlier closes warm up the strategy. Targets from the inclusive evaluation
    period fill at the next close if it is also within the period.
    """
    if not starting_cash.is_finite() or starting_cash <= 0:
        raise ValueError("starting cash must be finite and positive")
    if not fee_bps.is_finite() or not 0 <= fee_bps < 10_000:
        raise ValueError("fee-bps must be finite and in the range 0 <= fee-bps < 10000")
    if not closes:
        raise ValueError("backtest requires at least one closing price")
    if start_date is not None and end_date is not None and start_date > end_date:
        raise ValueError("start date must be on or before end date")

    fee_rate = fee_bps / 10_000
    buy_cost_multiplier = 1 + fee_rate
    zero = Decimal(0)
    cash = starting_cash
    position: Trade | None = None
    pending_signal: tuple[date, Target] | None = None
    trades = []
    equity = []
    for close in closes:
        if end_date is not None and close.date > end_date:
            break
        if start_date is not None and close.date < start_date:
            strategy(close)
            continue

        price = close.adjusted_close
        position_value = zero
        if position is not None:
            # Value the fractional units from the original buy to avoid rounding the units first.
            position_value = position.notional * price / position.price

        if pending_signal is not None:
            signal_date, target = pending_signal
            if target is Target.INVESTED and position is None:
                notional = cash / buy_cost_multiplier if fee_rate else cash
                fee = notional * fee_rate if fee_rate else zero
                position = Trade(signal_date, close.date, price, notional / price, notional, fee=fee)
                trades.append(position)
                position_value = notional
                cash = zero
            elif target is Target.CASH and position is not None:
                fee = position_value * fee_rate if fee_rate else zero
                trades.append(
                    Trade(
                        signal_date, close.date, price, position.units, position_value,
                        side="SELL", fee=fee,
                    )
                )
                cash = position_value - fee
                position = None
                position_value = zero

        equity.append(Equity(close.date, cash + position_value))
        pending_signal = (close.date, strategy(close))

    if not equity:
        raise ValueError("evaluation period contains no closing prices")

    peak = starting_cash
    maximum_drawdown = Decimal(0)
    for daily in equity:
        peak = max(peak, daily.equity)
        maximum_drawdown = min(maximum_drawdown, daily.equity / peak - 1)

    total_return = equity[-1].equity / starting_cash - 1
    return BacktestResult(trades, equity, total_return, maximum_drawdown)
