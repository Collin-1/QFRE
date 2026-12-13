# QFRE

QFRE runs a single-asset backtest from a daily CSV with `date` and
`adjusted_close` columns. Dates use `YYYY-MM-DD`. QFRE rejects duplicate or invalid
dates and missing, nonfinite, or non-positive adjusted closes. It sorts sessions by date.

With the default buy-and-hold strategy, the signal occurs after the first close.
At the next available session's close,
the strategy invests all starting cash in fractional units with zero fees and holds
the position through the final close. If the input contains only one session, the
portfolio stays in cash and the trade log contains only its header.

Install with the test extra and run the fixture with Python 3.10 or later.

```sh
python -m pip install -e ".[test]"
qfre tests/fixtures/daily.csv --starting-cash 1000 --trades trades.csv --equity equity.csv
python -m pytest
```

Use `--strategy moving-average` to target a fully invested portfolio whenever the
latest close is strictly above the arithmetic mean of the last N closes, including
the latest close. The strategy targets cash while the window fills and whenever
the close is at or below the average. Target changes fill at the next available
session's close. The window defaults to 200 sessions and must be at least 2.
`--window` applies only to the moving-average strategy.

```sh
qfre tests/fixtures/moving_average.csv --strategy moving-average --window 2 --starting-cash 1000 --trades ma-trades.csv --equity ma-equity.csv
```

You can also run `python -m qfre` with the same arguments. Starting cash defaults
to 1000, and the default output files are `trades.csv` and `equity.csv` in the
current directory. The CLI prints total return relative to starting cash and the
largest percentage decline from a running equity peak, reported as a non-positive
percentage.

### Compare moving-average with buy-and-hold

Add `--compare-buy-and-hold` to a moving-average run to print return and drawdown
for both strategies. Both use the full input CSV as the evaluation period, the
same starting cash, next-session close execution, and zero fees. Moving-average
stays in cash during warm-up, and that period counts toward its results.

```sh
qfre tests/fixtures/moving_average.csv --strategy moving-average --window 2 --starting-cash 1000 --compare-buy-and-hold --trades ma-trades.csv --equity ma-equity.csv
```

The command writes `ma-trades.csv` and `ma-equity.csv` for moving-average. It also
writes `equity_comparison.csv` with `date`, `strategy_equity`, and `benchmark_equity`
columns and `benchmark_trades.csv` with the standard trade columns. The two
comparison files are written to the current directory.
