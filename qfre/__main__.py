"""Command-line entry point for QFRE."""

import argparse
import csv
from decimal import Decimal, DecimalException, InvalidOperation
from pathlib import Path

from .backtest import BacktestResult, buy_and_hold, read_closes, run_backtest
from .strategies import DEFAULT_MOVING_AVERAGE_WINDOW, MovingAverage


def cash_amount(value: str) -> Decimal:
    try:
        return Decimal(value)
    except InvalidOperation:
        raise argparse.ArgumentTypeError("starting cash must be a number") from None


def write_trade_log(path: Path, result: BacktestResult) -> None:
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(("signal_date", "fill_date", "side", "price", "units", "notional", "fee"))
        for trade in result.trades:
            writer.writerow(
                (
                    trade.signal_date, trade.fill_date, trade.side, trade.price,
                    trade.units, trade.notional, trade.fee,
                )
            )


def write_daily_equity(path: Path, result: BacktestResult) -> None:
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(("date", "equity"))
        writer.writerows((row.date, row.equity) for row in result.equity)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a daily single-asset backtest.")
    parser.add_argument("prices", type=Path, help="input CSV with date and adjusted_close columns")
    parser.add_argument(
        "--starting-cash", type=cash_amount, default="1000", help="starting cash (default: 1000)"
    )
    parser.add_argument("--trades", type=Path, default=Path("trades.csv"), help="trade log CSV path")
    parser.add_argument("--equity", type=Path, default=Path("equity.csv"), help="daily equity CSV path")
    parser.add_argument(
        "--strategy", choices=("buy-and-hold", "moving-average"), default="buy-and-hold",
        help="strategy to backtest (default: buy-and-hold)",
    )
    parser.add_argument(
        "--window", type=int, metavar="N",
        help=f"moving-average window in sessions (minimum: 2, default: {DEFAULT_MOVING_AVERAGE_WINDOW})",
    )
    args = parser.parse_args(argv)
    if args.strategy == "buy-and-hold" and args.window is not None:
        parser.error("--window requires --strategy moving-average")

    try:
        strategy = None
        if args.strategy == "moving-average":
            window = DEFAULT_MOVING_AVERAGE_WINDOW if args.window is None else args.window
            strategy = MovingAverage(window)
        if len({path.resolve() for path in (args.prices, args.trades, args.equity)}) != 3:
            raise ValueError("input, trade log, and equity CSV paths must be distinct")
        closes = read_closes(args.prices)
        if strategy is None:
            result = buy_and_hold(closes, args.starting_cash)
        else:
            result = run_backtest(closes, args.starting_cash, strategy)
        write_trade_log(args.trades, result)
        write_daily_equity(args.equity, result)
    except (ValueError, OSError, csv.Error, DecimalException) as error:
        parser.error(str(error))

    print(f"Total return: {result.total_return:.2%}")
    print(f"Maximum drawdown: {result.maximum_drawdown:.2%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
