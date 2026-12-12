"""Load daily closing prices and simulate one buy-and-hold position."""

import csv
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path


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


@dataclass(frozen=True)
class Equity:
    date: date
    equity: Decimal


@dataclass(frozen=True)
class BacktestResult:
    trade: Trade | None
    equity: list[Equity]
    total_return: Decimal
    maximum_drawdown: Decimal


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
                session = date.fromisoformat(raw_date)
                if session.isoformat() != raw_date:
                    raise ValueError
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


def buy_and_hold(closes: list[Close], starting_cash: Decimal) -> BacktestResult:
    """Use validated chronological closes and fill at the second close, if present."""
    if not starting_cash.is_finite() or starting_cash <= 0:
        raise ValueError("starting cash must be finite and positive")
    if not closes:
        raise ValueError("backtest requires at least one closing price")

    trade = None
    equity = [Equity(closes[0].date, starting_cash)]
    if len(closes) >= 2:
        fill = closes[1]
        trade = Trade(
            signal_date=closes[0].date,
            fill_date=fill.date,
            price=fill.adjusted_close,
            units=starting_cash / fill.adjusted_close,
            notional=starting_cash,
        )
        # Mark equity using the price ratio to avoid reusing rounded units.
        equity.extend(
            Equity(close.date, starting_cash * close.adjusted_close / fill.adjusted_close)
            for close in closes[1:]
        )

    peak = starting_cash
    maximum_drawdown = Decimal(0)
    for daily in equity:
        peak = max(peak, daily.equity)
        maximum_drawdown = min(maximum_drawdown, daily.equity / peak - 1)

    total_return = equity[-1].equity / starting_cash - 1
    return BacktestResult(trade, equity, total_return, maximum_drawdown)
