import subprocess
import sys
from decimal import Decimal
from pathlib import Path
from statistics import variance

import pytest

from qfre.risk import analyze_risk, main, read_returns


FIXTURE = Path(__file__).parent / "fixtures" / "risk_returns.csv"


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
