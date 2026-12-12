import csv
import subprocess
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from qfre.backtest import Close, buy_and_hold, read_closes


FIXTURE = Path(__file__).parent / "fixtures" / "daily.csv"


def test_fixture_cli(tmp_path):
    trades = tmp_path / "trades.csv"
    equity = tmp_path / "equity.csv"
    run = subprocess.run(
        [
            sys.executable, "-m", "qfre", str(FIXTURE), "--starting-cash", "1000",
            "--trades", str(trades), "--equity", str(equity),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    assert run.stdout.splitlines() == ["Total return: -1.00%", "Maximum drawdown: -10.00%"]
    with trades.open(newline="", encoding="utf-8") as file:
        [trade] = list(csv.DictReader(file))
    assert trade == {
        "signal_date": "2024-01-04",
        "fill_date": "2024-01-05",
        "side": "BUY",
        "price": "110",
        "units": str(Decimal(1000) / 110),
        "notional": "1000",
        "fee": "0",
    }
    with equity.open(newline="", encoding="utf-8") as file:
        assert [(row["date"], Decimal(row["equity"])) for row in csv.DictReader(file)] == [
            ("2024-01-04", 1000),
            ("2024-01-05", 1000),
            ("2024-01-08", 900),
            ("2024-01-09", 990),
        ]


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ("2024-01-04,100\n2024-01-04,110\n", "duplicate date"),
        ("2024-01-04,\n", "finite positive price"),
        ("2024-01-04\n", "finite positive price"),
        ("2024-01-04,0\n", "finite positive price"),
        ("2024-01-04,-1\n", "finite positive price"),
        ("2024-01-04,NaN\n", "finite positive price"),
        ("2024-01-04,Infinity\n", "finite positive price"),
        ("2024-01-04,unknown\n", "finite positive price"),
        ("2024-02-30,100\n", "invalid date"),
        ("20240104,100\n", "invalid date"),
        (",100\n", "invalid date"),
        ("", "at least one closing price"),
    ],
)
def test_rejects_invalid_prices_csv(tmp_path, rows, message):
    path = tmp_path / "prices.csv"
    path.write_text("date,adjusted_close\n" + rows, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        read_closes(path)


def test_sorts_sessions_and_measures_drawdown_from_running_peak(tmp_path):
    path = tmp_path / "prices.csv"
    path.write_text(
        "date,adjusted_close\n2024-01-09,150\n2024-01-08,200\n"
        "2024-01-04,90\n2024-01-05,100\n",
        encoding="utf-8",
    )
    result = buy_and_hold(read_closes(path), Decimal(1000))
    assert result.trade.fill_date == date(2024, 1, 5)
    assert result.total_return == Decimal("0.50")
    assert result.maximum_drawdown == Decimal("-0.25")


def test_single_session_leaves_cash_uninvested():
    result = buy_and_hold([Close(date(2024, 1, 4), Decimal(100))], Decimal(1000))
    assert result.trade is None
    assert [row.equity for row in result.equity] == [1000]
    assert result.total_return == result.maximum_drawdown == 0
