# QFRE · Quantitative Financial Research Engine

QFRE is a Python package and command-line tool for testing investment rules on historical data, measuring portfolio risk, and exploring possible future portfolio values. Use it to answer questions like **“Did this rule reduce drawdown after trading costs?”** and **“How much risk do these holdings contribute when combined?”**

| Research question | What you supply | What you get |
| --- | --- | --- |
| Did an investment rule improve on buy-and-hold? | Daily adjusted closing prices, a strategy, and a fee rate | A trade log, daily portfolio values, total return, and maximum drawdown |
| How risky is this mix of holdings? | Daily returns for each asset and your portfolio weights | Volatility, covariance, and optional one-session tail-loss estimates |
| What range of outcomes does this portfolio model produce? | Asset returns, weights, time horizon, and simulation settings | Portfolio value percentiles by session and the share of paths finishing below the starting value |

![Two QFRE example results. In the zero-fee backtest fixture, buy-and-hold ends at 1,200 and the moving-average rule ends at 660. In the synthetic simulation, the terminal median is 947.625.](qfre-example-results.png)

*Results from separate synthetic examples. The backtest uses the eight-session price fixture with zero fees. The simulation uses the two-asset return fixture and seed 42.*

## Quick start

From the repository root, install the package with Python 3.10 or later. The examples use CSV fixtures in the repository.

```sh
python -m pip install -e ".[test]"
```

### 1. Compare a rule with buy-and-hold

**Question:** Did the moving-average rule improve returns or reduce drawdown over the same dates?

The fixture supplies daily prices. Start both strategies with 1,000 in cash and use a two-session moving average so you can inspect every trade in the short sample.

```sh
qfre tests/fixtures/moving_average.csv --strategy moving-average --window 2 --starting-cash 1000 --compare-buy-and-hold --fee-bps 10 --trades ma-trades.csv --equity ma-equity.csv
```

At **10 basis points per trade**, the moving-average rule returns **−34.20%** with **−40.18% maximum drawdown**. Buy-and-hold returns **+19.88%** with **−40.00% maximum drawdown**. Open `equity_comparison.csv` to see when performance diverged. Check `ma-trades.csv` and `benchmark_trades.csv` to trace the fills and fees. Change `--fee-bps` to `0` to reproduce the backtest in the figure and see what fees changed.

### 2. Measure the risk of a weighted portfolio

**Question:** How much does this portfolio fluctuate when its holdings move together or offset each other?

Give QFRE daily returns for two assets and assign 75% to A and 25% to B.

```sh
python -m qfre.risk tests/fixtures/risk_returns.csv --weight A=0.75 --weight B=0.25
```

Each asset has **10% daily volatility**, while the portfolio has **5%**. Daily sample covariance is **−0.01**, reflecting how the two assets move in opposite directions in this fixture. Rerun with 50/50 weights to see the two series offset exactly in this example.

For a one-session loss estimate, use the tail-risk fixture:

```sh
python -m qfre.risk tests/fixtures/risk_tail_returns.csv --weight A=1 --confidence 0.8125
```

The output shows **6% Value at Risk (VaR)** and about **8.67% Expected Shortfall (ES)**. VaR is the loss threshold at the selected percentile. ES measures the average loss in the worst part of the sample. Here, that tail represents only 1.5 sessions, so one large loss has a strong effect on the result.

### 3. Simulate possible portfolio values

**Question:** What range of values could the same 75/25 portfolio reach after five sessions under the resampling model?

```sh
python -m qfre.simulate tests/fixtures/risk_returns.csv --weight A=0.75 --weight B=0.25 --paths 1000 --horizon 5 --block-size 2 --seed 42 --initial-value 1000 --output simulation_percentiles.csv
```

Across 1,000 paths, the terminal **5th, 50th, and 95th percentiles** are **857.375**, **947.625**, and **1,102.50**. **74.8%** of paths finish below 1,000 in this synthetic run. Use `simulation_percentiles.csv` to see how the range evolves at each session, and keep the seed fixed to reproduce the example. The outcomes depend on the historical sample and block size.

## Real-data case study · SPY

Did a 200-session moving-average rule reduce drawdown relative to buying and holding SPY? Buy-and-hold earned a higher total return in both evaluation periods at every tested fee level. The moving-average rule usually reduced maximum drawdown. In the later period at **10 basis points**, the moving-average drawdown was **−25.02%** versus **−24.55%** for buy-and-hold.

The report lists all six comparisons, trade counts, dataset checksums, and exact reproduction commands. [SPY historical comparison](SPY-COMPARISON.md)

## Input formats and model assumptions

### Backtest

- **Price CSV:** Use `date` and `adjusted_close` columns. Dates use `YYYY-MM-DD`. The CLI sorts sessions and rejects duplicate or invalid dates and missing, nonfinite, or non-positive prices.
- **Strategy and execution:** Buy-and-hold is the default. It signals after the first close and buys fractional units at the next available close. With one input session it stays in cash. Moving-average targets fully invested when the latest close is strictly above the arithmetic mean of the last N closes, including that close. Otherwise it targets cash, including during warm-up. Target changes fill at the next available session's close. The default window is 200 sessions. The minimum is 2, and `--window` applies only to moving-average.
- **Evaluation dates:** `--start-date` and `--end-date` are inclusive. An omitted bound extends to that end of the CSV. Earlier rows can warm up the moving average. Both portfolios start the first evaluation session in cash and can first fill at the following session's close. Equity and trades cover the evaluation sessions.
- **Fees:** `--fee-bps` defaults to zero and accepts finite values from zero up to, but excluding, 10,000. Ten basis points is 0.10% of trade notional. Buys fund the purchase and fee from available cash. Sells deduct fees from gross proceeds.
- **Outputs:** Run `qfre` or `python -m qfre` with the same arguments. Starting cash defaults to 1,000. Default output files are `trades.csv` and `equity.csv`. In comparison mode, `equity_comparison.csv` includes `date`, `strategy_equity`, and `benchmark_equity`. Both that file and `benchmark_trades.csv` are written to the current directory. Maximum drawdown is the largest fall from a running equity peak, shown as a non-positive percentage.

### Risk and simulation

- **Returns CSV:** Use a `date` column and one daily simple return column per asset. Supply one long-only weight per asset, with weights summing to 1. Enter percentages as decimals, so `0.05` means 5%. Fixed weights model rebalancing each session without trading costs.
- **Volatility and covariance:** Sample variance and covariance use `n − 1`. Annualised volatility scales daily volatility by `sqrt(252)`, assuming 252 trading sessions per year.
- **Historical VaR and ES:** Confidence must be a finite decimal strictly between 0 and 1. Loss is the negative of return, so a negative estimate represents a gain. VaR uses the one-based rank `ceil(confidence × sample size)` in ascending losses. ES averages the worst `(1 − confidence) × sample size` observations, including fractional weight on the next observation when needed. Ties are counted by rank. Both measures cover one session.
- **Simulation:** Each path samples contiguous blocks with replacement, uniformly from all valid starts, and keeps each session's asset returns together. The final block is trimmed to the horizon. The engine compounds the weighted portfolio returns, and asset returns must be at least −100%. The CSV contains `session`, `p05`, `p50`, and `p95`, starting at session zero. Percentiles use linear interpolation at zero-based position `(path count − 1) × percentile / 100`.

## Tests

```sh
python -m pytest
```
