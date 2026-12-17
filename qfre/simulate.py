"""Simulate fixed-weight portfolios with a moving-block bootstrap."""

import argparse
import csv
import json
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal, DecimalException, InvalidOperation
from fractions import Fraction
from pathlib import Path
from random import Random

from .risk import (
    DailyReturns, as_decimal, collect_weights, parse_weight, read_returns, validate_weights,
    weighted_return,
)


PERCENTILES = (5, 50, 95)


@dataclass(frozen=True)
class SimulationResult:
    percentiles_by_session: list[tuple[Decimal, ...]]
    fraction_below_initial: Decimal


def sample_session_indices(
    sample_size: int, horizon: int, block_size: int, rng: Random,
) -> Iterator[int]:
    """Sample complete block starts, taking only the needed prefix of the final block."""
    for offset in range(0, horizon, block_size):
        start = rng.randrange(sample_size - block_size + 1)
        yield from range(start, start + min(block_size, horizon - offset))


def value_percentile(sorted_values: list[Decimal], percentile: int) -> Decimal:
    """Interpolate at zero-based position (path count - 1) * percentile / 100."""
    lower, remainder = divmod((len(sorted_values) - 1) * percentile, 100)
    if not remainder:
        return sorted_values[lower]
    fraction = Decimal(remainder) / 100
    return sorted_values[lower] + fraction * (sorted_values[lower + 1] - sorted_values[lower])


def simulate(
    data: DailyReturns, weights: dict[str, Decimal], *, paths: int, horizon: int,
    block_size: int, seed: int, initial_value: Decimal,
) -> SimulationResult:
    if paths < 1 or horizon < 1 or block_size < 1:
        raise ValueError("paths, horizon, and block size must be positive")
    if not initial_value.is_finite() or initial_value <= 0:
        raise ValueError("initial value must be finite and positive")
    if block_size > len(data.sessions):
        raise ValueError("block size cannot exceed the historical sample size")
    ordered_weights = validate_weights(data.assets, weights)

    growth_factors = []
    for row in data.sessions.values():
        if any(not value.is_finite() or value < -1 for value in row):
            raise ValueError("asset returns must be finite and at least -100%")
        # Calculate one growth factor per historical row before sampling whole sessions.
        portfolio_return = weighted_return(ordered_weights, tuple(map(Fraction, row)))
        growth_factors.append(as_decimal(1 + portfolio_return))

    rng = Random(seed)
    values_by_session = [[] for _ in range(horizon)]
    below_initial = 0
    for _ in range(paths):
        value = initial_value
        indices = sample_session_indices(len(growth_factors), horizon, block_size, rng)
        for session_values, index in zip(values_by_session, indices, strict=True):
            value *= growth_factors[index]
            session_values.append(value)
        below_initial += value < initial_value

    percentiles_by_session = [(initial_value,) * len(PERCENTILES)]
    for values in values_by_session:
        values.sort()
        percentiles_by_session.append(tuple(value_percentile(values, level) for level in PERCENTILES))
    return SimulationResult(percentiles_by_session, Decimal(below_initial) / paths)


def parse_initial_value(value: str) -> Decimal:
    try:
        return Decimal(value)
    except InvalidOperation:
        raise argparse.ArgumentTypeError("initial value must be a decimal number") from None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bootstrap fixed-weight portfolio scenarios.")
    parser.add_argument("returns", type=Path, help="CSV with date and asset return columns")
    parser.add_argument("--weight", action="append", type=parse_weight, required=True, metavar="ASSET=WEIGHT")
    parser.add_argument("--paths", type=int, required=True, help="number of simulated paths")
    parser.add_argument("--horizon", type=int, required=True, help="number of sessions per path")
    parser.add_argument("--block-size", type=int, required=True, help="number of sessions per sampled block")
    parser.add_argument("--seed", type=int, required=True, help="random seed")
    parser.add_argument("--initial-value", type=parse_initial_value, required=True, help="starting portfolio value")
    parser.add_argument("--output", type=Path, default=Path("simulation_percentiles.csv"), help="percentile CSV path")
    args = parser.parse_args(argv)

    try:
        if args.returns.resolve() == args.output.resolve() or (
            args.output.exists() and args.returns.exists() and args.returns.samefile(args.output)
        ):
            raise ValueError("input and output CSV paths must be distinct")
        weights = collect_weights(args.weight)
        result = simulate(
            read_returns(args.returns), weights, paths=args.paths, horizon=args.horizon,
            block_size=args.block_size, seed=args.seed, initial_value=args.initial_value,
        )
        with args.output.open("w", encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(("session", *(f"p{level:02d}" for level in PERCENTILES)))
            for session, values in enumerate(result.percentiles_by_session):
                writer.writerow((session, *values))
    except (OSError, ValueError, csv.Error, DecimalException) as error:
        parser.error(str(error))

    print(f"Seed: {args.seed}")
    print(f"Horizon: {args.horizon}")
    print(f"Paths: {args.paths}")
    print(f"Block size: {args.block_size}")
    print(f"Initial value: {args.initial_value}")
    print(f"Weights: {json.dumps({asset: str(weight) for asset, weight in weights.items()}, sort_keys=True)}")
    for level, value in zip(PERCENTILES, result.percentiles_by_session[-1], strict=True):
        print(f"Terminal value p{level:02d}: {value}")
    print(f"Fraction below initial value: {result.fraction_below_initial}")
    print(f"Percentile CSV: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
