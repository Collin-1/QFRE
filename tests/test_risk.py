import subprocess
import sys
from decimal import Decimal
from pathlib import Path
from statistics import variance

import pytest

from qfre.risk import analyze_risk, historical_tail_risk, main, read_returns


FIXTURE = Path(__file__).parent / "fixtures" / "risk_returns.csv"
TAIL_FIXTURE = FIXTURE.with_name("risk_tail_returns.csv")


@pytest.mark.parametrize(("weight_a", "portfolio_returns", "daily_volatility"), [
    ("0.75", ("-0.05", "0", "0.05"), "0.05"),
    ("0.50", ("0", "0", "0"), "0"),
])
def test_sample_risk_matches_the_hand_calculated_fixture(weight_a, portfolio_returns, daily_volatility):
    weight_a = Decimal(weight_a)
    weights = {"B": 1 - weight_a, "A": weight_a}
    result = analyze_risk(read_returns(FIXTURE), weights)
    asset_variance = Decimal("0.01")
    assert result.covariance == {
        "A": {"A": asset_variance, "B": -asset_variance},
        "B": {"A": -asset_variance, "B": asset_variance},
    }
    annualization = Decimal(252).sqrt()
    for asset in ("A", "B"):
        assert result.asset_volatility[asset].daily == Decimal("0.10")
        assert result.asset_volatility[asset].annualized == Decimal("0.10") * annualization
    assert list(result.portfolio_returns.values()) == list(map(Decimal, portfolio_returns))
    assert result.portfolio_volatility.daily == Decimal(daily_volatility)
    assert result.portfolio_volatility.annualized == Decimal(daily_volatility) * annualization

    covariance_variance = sum(
        weights[left] * result.covariance[left][right] * weights[right]
        for left in weights for right in weights
    )
    assert variance(result.portfolio_returns.values()) == covariance_variance
    assert result.portfolio_volatility.daily ** 2 == covariance_variance


def test_risk_cli_prints_statistics_and_dated_returns():
    run = subprocess.run(
        [sys.executable, "-m", "qfre.risk", str(FIXTURE), "--weight", "A=0.75", "--weight", "B=0.25"],
        capture_output=True,
        text=True,
        check=True,
    )
    assets, covariance, portfolio, returns = run.stdout.strip().split("\n\n")
    assert assets.splitlines()[2].startswith("A,0.1,")
    assert assets.splitlines()[3].startswith("B,0.1,")
    assert covariance.splitlines() == ["Daily sample covariance", "asset,A,B", "A,0.01,-0.01", "B,-0.01,0.01"]
    assert portfolio.splitlines()[2].startswith("0.05,")
    assert returns.splitlines() == [
        "Daily portfolio returns", "date,portfolio_return",
        "2024-01-08,-0.05", "2024-01-09,0", "2024-01-10,0.05",
    ]


@pytest.mark.parametrize(("confidence", "tail_observations", "var", "es"), [
    ("0.75", "2", "0.04", Decimal("0.08")),
    ("0.8125", "1.5", "0.06", Decimal(13) / 150),
])
def test_historical_tail_risk_with_whole_and_fractional_tails(confidence, tail_observations, var, es):
    losses = ("0.10", "0.06", "0.04", "0.02", "0.01", "0", "-0.02", "-0.04")
    result = historical_tail_risk((-Decimal(loss) for loss in losses), Decimal(confidence))

    assert result.confidence == Decimal(confidence)
    assert result.sample_size == 8
    assert result.tail_observations == Decimal(tail_observations)
    assert result.value_at_risk == Decimal(var)
    assert result.expected_shortfall == es


def test_tail_ties_are_counted_by_rank():
    losses = ("0", "0.01", "0.04", "0.04", "0.04", "0.10")
    result = historical_tail_risk((-Decimal(loss) for loss in losses), Decimal("0.625"))

    assert result.tail_observations == Decimal("2.25")
    assert result.value_at_risk == Decimal("0.04")
    assert result.expected_shortfall == Decimal(1) / 15


def test_all_gain_sample_keeps_negative_var_and_expected_shortfall():
    returns = map(Decimal, ("0.04", "0.03", "0.02", "0.01"))
    result = historical_tail_risk(returns, Decimal("0.50"))

    assert result.value_at_risk == Decimal("-0.03")
    assert result.expected_shortfall == Decimal("-0.015")


@pytest.mark.parametrize("confidence", ["-0.1", "0", "1", "1.1", "NaN", "Infinity", "invalid"])
def test_cli_rejects_invalid_confidence(confidence, capsys):
    with pytest.raises(SystemExit) as error:
        main([str(TAIL_FIXTURE), "--weight", "A=1", "--confidence", confidence])
    assert error.value.code == 2
    output = capsys.readouterr()
    assert "confidence must be" in output.err
    assert not output.out


@pytest.mark.parametrize(("fixture", "weights", "confidence", "expected"), [
    (TAIL_FIXTURE, ["--weight", "A=1"], "0.8125", ("8", "1.5", "0.06", Decimal(13) / 150)),
    (FIXTURE, ["--weight", "A=0.75", "--weight", "B=0.25"], "0.95", ("3", "0.15", "0.05", Decimal("0.05"))),
])
def test_risk_cli_appends_tail_statistics_from_portfolio_returns(fixture, weights, confidence, expected):
    args = [sys.executable, "-m", "qfre.risk", str(fixture), *weights]
    baseline = subprocess.run(args, capture_output=True, text=True, check=True)
    run = subprocess.run([*args, "--confidence", confidence], capture_output=True, text=True, check=True)

    assert run.stdout.startswith(baseline.stdout)
    heading, header, row = run.stdout[len(baseline.stdout):].strip().splitlines()
    assert heading == "One-session historical VaR and Expected Shortfall"
    assert header == "confidence,sample_size,tail_observations,var,expected_shortfall"
    level, size, count, var, es = row.split(",")
    assert (level, size, count, var, Decimal(es)) == (confidence, *expected)


@pytest.mark.parametrize(("contents", "message"), [
    ("date,A,B\n2024-01-08,0,0\n2024-01-08,0,0\n", "duplicate date"),
    ("date,A,B\n2024-02-30,0,0\n", "invalid date"),
    ("date,A,B\n2024-01-08,0,\n", "'B' return must be a finite decimal"),
    ("date,A,B\n2024-01-08,0\n", "'B' return must be a finite decimal"),
    ("date,A,B\n2024-01-08,NaN,0\n", "'A' return must be a finite decimal"),
    ("date,A,B\n2024-01-08,0,Infinity\n", "'B' return must be a finite decimal"),
    ("date,A,B\n2024-01-08,0,0\n", "at least two trading sessions"),
    ("date,A,A\n2024-01-08,0,0\n", "column names must be unique"),
    ("date\n2024-01-08\n", "at least one asset column"),
])
def test_rejects_invalid_return_data(contents, message, tmp_path):
    path = tmp_path / "returns.csv"
    path.write_text(contents, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        read_returns(path)


@pytest.mark.parametrize(("options", "message"), [
    (["A=1"], "weights must match the asset columns"),
    (["A=0.75", "C=0.25"], "weights must match the asset columns"),
    (["A=0.75", "B=0.25", "C=0"], "weights must match the asset columns"),
    (["A=0.5", "A=0.5"], "each asset must have exactly one weight"),
    (["A=-0.1", "B=1.1"], "weights must be finite and between 0 and 1"),
    (["A=NaN", "B=1"], "weights must be finite and between 0 and 1"),
    (["A=0.75", "B=0.30"], "weights must sum to 1"),
    (["A=0.75", "B=invalid"], "weight must be a decimal number"),
])
def test_risk_cli_rejects_invalid_weights(options, message, capsys):
    args = [str(FIXTURE)]
    for option in options:
        args.extend(("--weight", option))
    with pytest.raises(SystemExit) as error:
        main(args)
    assert error.value.code == 2
    result = capsys.readouterr()
    assert message in result.err
    assert not result.out
