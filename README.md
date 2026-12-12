# QFRE

QFRE runs a single-asset buy-and-hold backtest from a daily CSV with `date` and
`adjusted_close` columns. Dates use `YYYY-MM-DD`. QFRE rejects duplicate or invalid
dates and missing, nonfinite, or non-positive adjusted closes. It sorts sessions by date.

The signal occurs after the first close. At the next available session's close,
the strategy invests all starting cash in fractional units with zero fees and holds
the position through the final close. If the input contains only one session, the
portfolio stays in cash and the trade log contains only its header.

Install with the test extra and run the fixture with Python 3.10 or later.

```sh
python -m pip install -e ".[test]"
qfre tests/fixtures/daily.csv --starting-cash 1000 --trades trades.csv --equity equity.csv
python -m pytest
```

You can also run `python -m qfre` with the same arguments. Starting cash defaults
to 1000, and the default output files are `trades.csv` and `equity.csv` in the
current directory. The CLI prints total return relative to starting cash and the
largest percentage decline from a running equity peak, reported as a non-positive
percentage.
