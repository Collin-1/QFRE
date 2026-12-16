"""Volatility, covariance, and historical tail risk from daily portfolio returns."""

import argparse
import csv
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, DecimalException, InvalidOperation
from fractions import Fraction
from math import ceil
from pathlib import Path
from statistics import mean, variance

from .backtest import parse_session_date


TRADING_SESSIONS_PER_YEAR = 252


@dataclass(frozen=True)
class DailyReturns:
    assets: tuple[str, ...]
    sessions: dict[date, tuple[Decimal, ...]]


@dataclass(frozen=True)
class Volatility:
    daily: Decimal
    annualized: Decimal


@dataclass(frozen=True)
class RiskResult:
    covariance: dict[str, dict[str, Decimal]]
    asset_volatility: dict[str, Volatility]
    portfolio_returns: dict[date, Decimal]
    portfolio_volatility: Volatility


@dataclass(frozen=True)
class HistoricalTailRisk:
    confidence: Decimal
    sample_size: int
    tail_observations: Decimal
    value_at_risk: Decimal
    expected_shortfall: Decimal


def read_returns(path: Path) -> DailyReturns:
    sessions = {}
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        headers = reader.fieldnames or []
        if "date" not in headers or len(headers) < 2:
            raise ValueError("CSV must have a date column and at least one asset column")
        if len(set(headers)) != len(headers) or any(not header.strip() for header in headers):
            raise ValueError("CSV column names must be unique and nonempty")
        assets = tuple(header for header in headers if header != "date")

        for row in reader:
            if None in row:
                raise ValueError(f"line {reader.line_num}: too many columns")
            raw_date = (row["date"] or "").strip()
            try:
                session = parse_session_date(raw_date)
            except ValueError:
                raise ValueError(f"line {reader.line_num}: invalid date {raw_date!r}") from None
            if session in sessions:
                raise ValueError(f"line {reader.line_num}: duplicate date {session}")

            returns = []
            for asset in assets:
                try:
                    value = Decimal(row[asset] or "")
                    if not value.is_finite():
                        raise InvalidOperation
                except InvalidOperation:
                    raise ValueError(
                        f"line {reader.line_num}: {asset!r} return must be a finite decimal"
                    ) from None
                returns.append(value)
            sessions[session] = tuple(returns)

    if len(sessions) < 2:
        raise ValueError("at least two trading sessions are required")
    return DailyReturns(assets, dict(sorted(sessions.items())))


def as_decimal(value: Fraction) -> Decimal:
    return Decimal(value.numerator) / value.denominator


def validate_weights(assets: tuple[str, ...], weights: dict[str, Decimal]) -> tuple[Fraction, ...]:
    """Return exact long-only weights in CSV column order."""
    if set(weights) != set(assets):
        raise ValueError("weights must match the asset columns exactly")
    if any(not weight.is_finite() or not 0 <= weight <= 1 for weight in weights.values()):
        raise ValueError("weights must be finite and between 0 and 1")
    ordered_weights = tuple(Fraction(weights[asset]) for asset in assets)
    if sum(ordered_weights) != 1:
        raise ValueError("weights must sum to 1")
    return ordered_weights


def weighted_return(weights: tuple[Fraction, ...], returns: tuple[Fraction, ...]) -> Fraction:
    return sum((weight * value for weight, value in zip(weights, returns, strict=True)), Fraction(0))


def analyze_risk(data: DailyReturns, weights: dict[str, Decimal]) -> RiskResult:
    """Compute sample statistics with the given weights applied to every session."""
    ordered_weights = validate_weights(data.assets, weights)
    if len(data.sessions) < 2:
        raise ValueError("at least two trading sessions are required")

    # Preserve exact sample arithmetic until the reported Decimal results.
    returns = [tuple(map(Fraction, row)) for row in data.sessions.values()]
    columns = zip(*returns, strict=True)
    centered = {}
    for asset, column in zip(data.assets, columns, strict=True):
        average = mean(column)
        centered[asset] = [value - average for value in column]

    degrees_of_freedom = len(returns) - 1
    covariance = {
        asset: {
            other: as_decimal(
                sum(x * y for x, y in zip(values, other_values, strict=True)) / degrees_of_freedom
            )
            for other, other_values in centered.items()
        }
        for asset, values in centered.items()
    }
    portfolio = [weighted_return(ordered_weights, row) for row in returns]
    annualization = Decimal(TRADING_SESSIONS_PER_YEAR).sqrt()
    asset_daily = {asset: covariance[asset][asset].sqrt() for asset in data.assets}
    portfolio_daily = as_decimal(variance(portfolio)).sqrt()

    return RiskResult(
        covariance=covariance,
        asset_volatility={
            asset: Volatility(daily, daily * annualization) for asset, daily in asset_daily.items()
        },
        portfolio_returns=dict(zip(data.sessions, map(as_decimal, portfolio), strict=True)),
        portfolio_volatility=Volatility(portfolio_daily, portfolio_daily * annualization),
    )


def historical_tail_risk(returns: Iterable[Decimal], confidence: Decimal) -> HistoricalTailRisk:
    """Estimate one-session VaR by rank and ES from the exact upper tail mass."""
    if not confidence.is_finite() or not 0 < confidence < 1:
        raise ValueError("confidence must be finite and strictly between 0 and 1")

    losses = sorted(-Fraction(value) for value in returns)
    sample_size = len(losses)
    if not sample_size:
        raise ValueError("at least one portfolio return is required")

    quantile_position = Fraction(confidence) * sample_size
    rank = ceil(quantile_position)
    value_at_risk = losses[rank - 1]
    tail_observations = sample_size - quantile_position
    # Higher ranks enter in full, including ties. The VaR rank contributes only the remainder.
    tail_loss_sum = sum(losses[rank:]) + (rank - quantile_position) * value_at_risk

    return HistoricalTailRisk(
        confidence=confidence,
        sample_size=sample_size,
        tail_observations=as_decimal(tail_observations),
        value_at_risk=as_decimal(value_at_risk),
        expected_shortfall=as_decimal(tail_loss_sum / tail_observations),
    )


def parse_weight(value: str) -> tuple[str, Decimal]:
    asset, separator, raw_weight = value.rpartition("=")
    if not separator or not asset:
        raise argparse.ArgumentTypeError("use ASSET=WEIGHT")
    try:
        return asset, Decimal(raw_weight)
    except InvalidOperation:
        raise argparse.ArgumentTypeError("weight must be a decimal number") from None


def collect_weights(entries: list[tuple[str, Decimal]]) -> dict[str, Decimal]:
    weights = dict(entries)
    if len(weights) != len(entries):
        raise ValueError("each asset must have exactly one weight")
    return weights


def parse_confidence(value: str) -> Decimal:
    try:
        return Decimal(value)
    except InvalidOperation:
        raise argparse.ArgumentTypeError("confidence must be a decimal number") from None


def print_risk(result: RiskResult, tail_risk: HistoricalTailRisk | None = None) -> None:
    writer = csv.writer(sys.stdout, lineterminator="\n")
    print("Asset volatility")
    writer.writerow(("asset", "daily_volatility", "annualized_volatility"))
    for asset, vol in result.asset_volatility.items():
        writer.writerow((asset, vol.daily, vol.annualized))

    print("\nDaily sample covariance")
    writer.writerow(("asset", *result.covariance))
    for asset, covariances in result.covariance.items():
        writer.writerow((asset, *covariances.values()))

    print("\nPortfolio volatility")
    writer.writerow(("daily_volatility", "annualized_volatility"))
    writer.writerow((result.portfolio_volatility.daily, result.portfolio_volatility.annualized))

    print("\nDaily portfolio returns")
    writer.writerow(("date", "portfolio_return"))
    writer.writerows(result.portfolio_returns.items())

    if tail_risk is not None:
        print("\nOne-session historical VaR and Expected Shortfall")
        writer.writerow(("confidence", "sample_size", "tail_observations", "var", "expected_shortfall"))
        writer.writerow((
            tail_risk.confidence, tail_risk.sample_size, tail_risk.tail_observations,
            tail_risk.value_at_risk, tail_risk.expected_shortfall,
        ))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Measure portfolio volatility from daily simple returns.")
    parser.add_argument("returns", type=Path, help="CSV with date and asset return columns")
    parser.add_argument(
        "--weight", action="append", type=parse_weight, required=True, metavar="ASSET=WEIGHT",
        help="long-only decimal weight (repeat once per asset)",
    )
    parser.add_argument(
        "--confidence", type=parse_confidence, metavar="LEVEL",
        help="confidence strictly between 0 and 1 for one-session historical VaR and Expected Shortfall",
    )
    args = parser.parse_args(argv)
    try:
        weights = collect_weights(args.weight)
        result = analyze_risk(read_returns(args.returns), weights)
        tail_risk = None
        if args.confidence is not None:
            tail_risk = historical_tail_risk(result.portfolio_returns.values(), args.confidence)
    except (OSError, ValueError, csv.Error, DecimalException) as error:
        parser.error(str(error))
    print_risk(result, tail_risk)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
