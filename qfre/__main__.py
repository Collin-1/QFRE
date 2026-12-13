"""Command-line entry point for QFRE."""

import argparse
import csv
from datetime import date
from decimal import Decimal, DecimalException, InvalidOperation
from pathlib import Path

from .backtest import BacktestResult, buy_and_hold, parse_session_date, read_closes, run_backtest
from .strategies import DEFAULT_MOVING_AVERAGE_WINDOW, MovingAverage


def decimal_amount(value: str) -> Decimal:
    try:
        return Decimal(value)
    except InvalidOperation:
        raise argparse.ArgumentTypeError("must be a decimal number") from None


def evaluation_date(value: str) -> date:
    try:
        return parse_session_date(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a valid date in YYYY-MM-DD form") from None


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


def write_equity_comparison(path: Path, strategy: BacktestResult, benchmark: BacktestResult) -> None:
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(("date", "strategy_equity", "benchmark_equity"))
        for selected, baseline in zip(strategy.equity, benchmark.equity, strict=True):
            if selected.date != baseline.date:
                raise ValueError("strategy and benchmark equity dates must match")
            writer.writerow((selected.date, selected.equity, baseline.equity))


def print_summary(result: BacktestResult) -> None:
    print(f"Total return: {result.total_return:.2%}")
    print(f"Maximum drawdown: {result.maximum_drawdown:.2%}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a daily single-asset backtest.")
    parser.add_argument("prices", type=Path, help="input CSV with date and adjusted_close columns")
    parser.add_argument(
        "--starting-cash", type=decimal_amount, default="1000", help="starting cash (default: 1000)"
    )
    parser.add_argument(
        "--fee-bps", type=decimal_amount, default="0", metavar="BPS",
        help="fee per trade in basis points, from 0 up to 10000 exclusive (default: 0)",
    )
    parser.add_argument("--trades", type=Path, default=Path("trades.csv"), help="trade log CSV path")
    parser.add_argument("--equity", type=Path, default=Path("equity.csv"), help="daily equity CSV path")
    parser.add_argument(
        "--start-date", type=evaluation_date, metavar="YYYY-MM-DD", help="first evaluation date (inclusive)",
    )
    parser.add_argument(
        "--end-date", type=evaluation_date, metavar="YYYY-MM-DD", help="last evaluation date (inclusive)",
    )
    parser.add_argument(
        "--strategy", choices=("buy-and-hold", "moving-average"), default="buy-and-hold",
        help="strategy to backtest (default: buy-and-hold)",
    )
    parser.add_argument(
        "--window", type=int, metavar="N",
        help=f"moving-average window in sessions (minimum: 2, default: {DEFAULT_MOVING_AVERAGE_WINDOW})",
    )
    parser.add_argument(
        "--compare-buy-and-hold", action="store_true",
        help="compare moving-average with buy-and-hold and write comparison CSVs",
    )
    args = parser.parse_args(argv)
    if args.strategy == "buy-and-hold":
        if args.window is not None:
            parser.error("--window requires --strategy moving-average")
        if args.compare_buy_and_hold:
            parser.error("--compare-buy-and-hold requires --strategy moving-average")

    comparison_path = Path("equity_comparison.csv")
    benchmark_trades_path = Path("benchmark_trades.csv")
    paths = (args.prices, args.trades, args.equity)
    if args.compare_buy_and_hold:
        paths += (comparison_path, benchmark_trades_path)

    try:
        strategy = None
        if args.strategy == "moving-average":
            window = DEFAULT_MOVING_AVERAGE_WINDOW if args.window is None else args.window
            strategy = MovingAverage(window)
        if len({path.resolve() for path in paths}) != len(paths):
            raise ValueError("input and output CSV paths must be distinct")
        closes = read_closes(args.prices)
        if strategy is None:
            result = buy_and_hold(
                closes, args.starting_cash, fee_bps=args.fee_bps,
                start_date=args.start_date, end_date=args.end_date,
            )
        else:
            result = run_backtest(
                closes, args.starting_cash, strategy, fee_bps=args.fee_bps,
                start_date=args.start_date, end_date=args.end_date,
            )
        benchmark = None
        if args.compare_buy_and_hold:
            benchmark = buy_and_hold(
                closes, args.starting_cash, fee_bps=args.fee_bps,
                start_date=args.start_date, end_date=args.end_date,
            )
        write_trade_log(args.trades, result)
        write_daily_equity(args.equity, result)
        if benchmark is not None:
            write_trade_log(benchmark_trades_path, benchmark)
            write_equity_comparison(comparison_path, result, benchmark)
    except (ValueError, OSError, csv.Error, DecimalException) as error:
        parser.error(str(error))

    if benchmark is not None:
        print("Moving-average strategy")
    print_summary(result)
    if benchmark is not None:
        print("\nBuy-and-hold benchmark")
        print_summary(benchmark)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
