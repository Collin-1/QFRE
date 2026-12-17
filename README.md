# QFRE

QFRE runs a single-asset backtest from a daily CSV with `date` and
`adjusted_close` columns. Dates use `YYYY-MM-DD`. QFRE rejects duplicate or invalid
dates and missing, nonfinite, or non-positive adjusted closes. It sorts sessions by date.

With the default buy-and-hold strategy, the signal occurs after the first close.
At the next available session's close,
the strategy uses its cash to buy fractional units and holds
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
for both strategies. Both use the same evaluation dates, starting cash,
next-session close execution, and fee rate.

Use `--start-date` and `--end-date` in `YYYY-MM-DD` form to set inclusive evaluation
bounds. If a bound is omitted, the evaluation extends to that end of the CSV.
Earlier rows warm up the moving average. Both portfolios start the first
evaluation session in cash, and the earliest fill is at the following session's
close. Equity and fills cover only the evaluation sessions.

`--fee-bps` sets the proportional fee for each buy and sell and defaults to 0.
It accepts finite values of at least 0 and less than 10,000 basis points. A rate of
10 basis points charges 0.10% of each trade's notional. Buys use the available
cash for both the purchase and the fee. Sells deduct the fee from gross proceeds.

```sh
qfre tests/fixtures/moving_average.csv --strategy moving-average --window 2 --starting-cash 1000 --compare-buy-and-hold --fee-bps 10 --trades ma-trades.csv --equity ma-equity.csv
```

The command writes `ma-trades.csv` and `ma-equity.csv` for moving-average. It also
writes `equity_comparison.csv` with `date`, `strategy_equity`, and `benchmark_equity`
columns and `benchmark_trades.csv` with the standard trade columns. The two
comparison files are written to the current directory.

See the [SPY historical comparison](SPY-COMPARISON.md) for the development and
holdout results, dataset checksums, and commands to reproduce all six runs.

### Portfolio volatility and covariance

Run the risk module on a CSV with a `date` column and one column of daily simple
returns per asset. Enter returns and long-only weights as decimals. Supply one
weight per asset, with all weights summing to 1.

```sh
python -m qfre.risk tests/fixtures/risk_returns.csv --weight A=0.75 --weight B=0.25
```

The command prints daily and annualized asset and portfolio volatility, the daily
sample covariance matrix, and the dated portfolio return series. Returns and
volatilities are displayed as decimals, so `0.05` means 5%. Sample variance and
covariance use `n - 1`. Annualization multiplies daily volatility by `sqrt(252)`,
assuming 252 trading sessions per year. Fixed weights model rebalancing each
session without trading costs.

### One-session historical VaR and Expected Shortfall

Add `--confidence` with a finite decimal strictly between 0 and 1 to print
one-session historical Value at Risk (VaR) and Expected Shortfall (ES), along with
the confidence, sample size, and effective number of tail observations.

```sh
python -m qfre.risk tests/fixtures/risk_tail_returns.csv --weight A=1 --confidence 0.8125
```

Each loss is the negative of its portfolio return, so a negative VaR or ES
represents a gain. Sort losses from smallest to largest. VaR is the loss at the
one-based rank `ceil(confidence × sample size)`. ES averages the worst
`(1 − confidence) × sample size` observations, weighting the next observation by
the fractional remainder. Ties are counted by rank and leave the tail size unchanged.
Both estimates use one session as their horizon.

The example gives 6% VaR and about 8.6667% ES. The tail represents 1.5 sessions,
with full weight on the 10% loss and half weight on the 6% loss. With so few tail
observations, a single extreme return can dominate ES, and a small change in the
sample can move VaR to a different observed loss.

### Portfolio scenario simulation

Use the same daily returns CSV and long-only weights as the risk module.
For example, simulate the synthetic two-asset portfolio for five sessions.

```sh
python -m qfre.simulate tests/fixtures/risk_returns.csv --weight A=0.75 --weight B=0.25 --paths 1000 --horizon 5 --block-size 2 --seed 42 --initial-value 1000 --output simulation_percentiles.csv
```

For each path, the simulator draws uniformly from all valid starts of contiguous
historical blocks, with replacement. It keeps each day's asset returns together
and trims the final block to the requested horizon. It applies the same weights
each session and compounds the resulting portfolio returns without trading costs.
Asset returns must be at least −100%.

The CLI prints the run settings, terminal value percentiles, and the fraction of
paths that finish strictly below the starting value. The CSV contains `session`,
`p05`, `p50`, and `p95`, starting at session zero. For each session, the simulator
sorts portfolio values and evaluates each percentile at zero-based position
`(path count − 1) × percentile / 100`, interpolating linearly between adjacent
values when the position is fractional. Results depend on the historical sample
and the block size, which determines how many consecutive sessions stay together.
