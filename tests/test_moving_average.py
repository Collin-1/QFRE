import csv
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from qfre.__main__ import main
from qfre.backtest import Close, Target
from qfre.strategies import MovingAverage


FIXTURE = Path(__file__).parent / "fixtures" / "moving_average.csv"


def test_moving_average_warms_up_and_targets_cash_on_equality():
    strategy = MovingAverage(window=3)
    closes = [
        Close(date(2024, 1, day), Decimal(price))
        for day, price in zip((8, 9, 10, 11, 12), (100, 120, 110, 130, 120), strict=True)
    ]
    assert [strategy(close) for close in closes] == [
        Target.CASH, Target.CASH, Target.CASH, Target.INVESTED, Target.CASH,
    ]


def test_moving_average_cli_fills_at_the_next_close(tmp_path, capsys):
    trades = tmp_path / "trades.csv"
    equity = tmp_path / "equity.csv"
    assert main([
        str(FIXTURE), "--strategy", "moving-average", "--window", "2",
        "--starting-cash", "1000", "--trades", str(trades), "--equity", str(equity),
    ]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "Total return: -34.00%", "Maximum drawdown: -40.00%",
    ]
    with trades.open(newline="", encoding="utf-8") as file:
        assert list(csv.reader(file)) == [
            ["signal_date", "fill_date", "side", "price", "units", "notional", "fee"],
            ["2024-01-05", "2024-01-08", "BUY", "125", "8", "1000", "0"],
            ["2024-01-09", "2024-01-10", "SELL", "75", "8", "600", "0"],
            ["2024-01-11", "2024-01-12", "BUY", "120", "5", "600", "0"],
        ]
    with equity.open(newline="", encoding="utf-8") as file:
        assert [(row["date"], Decimal(row["equity"])) for row in csv.DictReader(file)] == [
            ("2024-01-04", 1000),
            ("2024-01-05", 1000),
            ("2024-01-08", 1000),
            ("2024-01-09", 720),
            ("2024-01-10", 600),
            ("2024-01-11", 600),
            ("2024-01-12", 600),
            ("2024-01-16", 660),
        ]


def test_moving_average_cli_defaults_to_200_sessions(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    first = date(2024, 1, 1)
    sessions = [first + timedelta(days=offset) for offset in range(201)]
    prices = Path("prices.csv")
    prices.write_text(
        "date,adjusted_close\n" + "".join(
            f"{session},{price}\n" for price, session in enumerate(sessions, start=100)
        ),
        encoding="utf-8",
    )

    assert main([str(prices), "--strategy", "moving-average"]) == 0
    with Path("trades.csv").open(newline="", encoding="utf-8") as file:
        [trade] = list(csv.DictReader(file))
    assert trade["signal_date"] == sessions[199].isoformat()
    assert trade["fill_date"] == sessions[200].isoformat()


@pytest.mark.parametrize(("options", "message"), [
    (["--window", "2"], "--window requires --strategy moving-average"),
    (["--strategy", "buy-and-hold", "--window", "2"], "--window requires --strategy moving-average"),
    (["--strategy", "moving-average", "--window", "1"], "moving-average window must be at least 2"),
])
def test_cli_rejects_invalid_windows(options, message, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as error:
        main([str(FIXTURE), *options])
    assert error.value.code == 2
    assert message in capsys.readouterr().err
