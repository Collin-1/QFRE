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


def test_moving_average_cli_fills_at_the_next_close(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    trades = tmp_path / "trades.csv"
    equity = tmp_path / "equity.csv"
    assert main([
        str(FIXTURE), "--strategy", "moving-average", "--window", "2",
        "--starting-cash", "1000", "--trades", str(trades), "--equity", str(equity),
    ]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "Total return: -34.00%", "Maximum drawdown: -40.00%",
    ]
    assert set(tmp_path.iterdir()) == {trades, equity}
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


def test_cli_compares_moving_average_with_buy_and_hold(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main([
        str(FIXTURE), "--strategy", "moving-average", "--window", "2",
        "--starting-cash", "1000", "--compare-buy-and-hold",
        "--trades", "ma-trades.csv", "--equity", "ma-equity.csv",
    ]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "Moving-average strategy", "Total return: -34.00%", "Maximum drawdown: -40.00%", "",
        "Buy-and-hold benchmark", "Total return: 20.00%", "Maximum drawdown: -40.00%",
    ]
    assert {path.name for path in tmp_path.iterdir()} == {
        "ma-trades.csv", "ma-equity.csv", "equity_comparison.csv", "benchmark_trades.csv",
    }

    with Path("equity_comparison.csv").open(newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        assert reader.fieldnames == ["date", "strategy_equity", "benchmark_equity"]
        comparison = [
            (row["date"], Decimal(row["strategy_equity"]), Decimal(row["benchmark_equity"]))
            for row in reader
        ]
    assert comparison == [
        ("2024-01-04", 1000, 1000),
        ("2024-01-05", 1000, 1000),
        ("2024-01-08", 1000, Decimal(125000) / 110),
        ("2024-01-09", 720, Decimal(90000) / 110),
        ("2024-01-10", 600, Decimal(75000) / 110),
        ("2024-01-11", 600, Decimal(100000) / 110),
        ("2024-01-12", 600, Decimal(120000) / 110),
        ("2024-01-16", 660, 1200),
    ]
    with Path("ma-equity.csv").open(newline="", encoding="utf-8") as file:
        assert [(row["date"], Decimal(row["equity"])) for row in csv.DictReader(file)] == [
            (session, equity) for session, equity, _ in comparison
        ]
    with Path("ma-trades.csv").open(newline="", encoding="utf-8") as file:
        strategy_trades = csv.DictReader(file)
        assert [(row["fill_date"], row["side"]) for row in strategy_trades] == [
            ("2024-01-08", "BUY"), ("2024-01-10", "SELL"), ("2024-01-12", "BUY"),
        ]
    with Path("benchmark_trades.csv").open(newline="", encoding="utf-8") as file:
        benchmark_trades = csv.DictReader(file)
        assert benchmark_trades.fieldnames == strategy_trades.fieldnames
        assert list(benchmark_trades) == [{
            "signal_date": "2024-01-04", "fill_date": "2024-01-05", "side": "BUY",
            "price": "110", "units": str(Decimal(1000) / 110), "notional": "1000", "fee": "0",
        }]


def test_cli_charges_proportional_fees_in_both_comparison_trade_logs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main([
        str(FIXTURE), "--strategy", "moving-average", "--window", "2",
        "--compare-buy-and-hold", "--starting-cash", "1000", "--fee-bps", "10.5",
    ]) == 0

    fee_rate = Decimal("0.00105")
    for path, sides in (
        ("trades.csv", ["BUY", "SELL", "BUY"]),
        ("benchmark_trades.csv", ["BUY"]),
    ):
        with Path(path).open(newline="", encoding="utf-8") as file:
            trades = list(csv.DictReader(file))
        assert [trade["side"] for trade in trades] == sides
        for trade in trades:
            assert Decimal(trade["fee"]) == Decimal(trade["notional"]) * fee_rate > 0

    with Path("equity_comparison.csv").open(newline="", encoding="utf-8") as file:
        _, benchmark_fill, strategy_fill, *_ = csv.DictReader(file)
    expected_buy_notional = Decimal(1000) / (1 + fee_rate)
    assert Decimal(benchmark_fill["benchmark_equity"]) == expected_buy_notional
    assert Decimal(strategy_fill["strategy_equity"]) == expected_buy_notional


@pytest.mark.parametrize(("warmup_close", "expected_strategy_fills"), [
    (110, [("2024-01-08", "2024-01-09")]),
    (150, []),
])
def test_cli_uses_earlier_prices_but_only_trades_in_evaluation_period(
    warmup_close, expected_strategy_fills, tmp_path, monkeypatch,
):
    monkeypatch.chdir(tmp_path)
    prices = Path("prices.csv")
    prices.write_text(
        "date,adjusted_close\n"
        f"2024-01-04,100\n2024-01-05,{warmup_close}\n"
        "2024-01-08,125\n2024-01-09,90\n2024-01-10,75\n",
        encoding="utf-8",
    )

    assert main([
        str(prices), "--strategy", "moving-average", "--window", "2", "--compare-buy-and-hold",
        "--start-date", "2024-01-08", "--end-date", "2024-01-09",
    ]) == 0

    for path, expected_fills in (
        ("trades.csv", expected_strategy_fills),
        ("benchmark_trades.csv", [("2024-01-08", "2024-01-09")]),
    ):
        with Path(path).open(newline="", encoding="utf-8") as file:
            trades = list(csv.DictReader(file))
        assert [(trade["signal_date"], trade["fill_date"]) for trade in trades] == expected_fills
        assert all(trade["side"] == "BUY" and Decimal(trade["price"]) == 90 for trade in trades)

    for path, equity_columns in (
        ("equity.csv", ("equity",)),
        ("equity_comparison.csv", ("strategy_equity", "benchmark_equity")),
    ):
        with Path(path).open(newline="", encoding="utf-8") as file:
            equity = list(csv.DictReader(file))
        assert [row["date"] for row in equity] == ["2024-01-08", "2024-01-09"]
        assert all(Decimal(equity[0][column]) == 1000 for column in equity_columns)


@pytest.mark.parametrize(("options", "message"), [
    (["--start-date", "2024-02-30"], "must be a valid date in YYYY-MM-DD form"),
    (["--start-date", "2024-01-09", "--end-date", "2024-01-08"], "start date must be on or before end date"),
    (["--end-date", "2024-01-01"], "evaluation period contains no closing prices"),
])
def test_cli_rejects_invalid_evaluation_periods(options, message, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as error:
        main([str(FIXTURE), *options])
    assert error.value.code == 2
    assert message in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("options", [[], ["--strategy", "buy-and-hold"]])
def test_cli_rejects_comparison_with_buy_and_hold(options, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as error:
        main([str(FIXTURE), *options, "--compare-buy-and-hold"])
    assert error.value.code == 2
    assert "--compare-buy-and-hold requires --strategy moving-average" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


def test_cli_rejects_a_comparison_output_path_collision(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    path = Path("equity_comparison.csv")
    path.write_text("existing data", encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        main([
            str(FIXTURE), "--strategy", "moving-average", "--window", "2",
            "--compare-buy-and-hold", "--trades", str(path),
        ])
    assert error.value.code == 2
    assert "input and output CSV paths must be distinct" in capsys.readouterr().err
    assert path.read_text(encoding="utf-8") == "existing data"
    assert set(tmp_path.iterdir()) == {tmp_path / path}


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
