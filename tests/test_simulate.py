import csv
import subprocess
import sys
from decimal import Decimal
from pathlib import Path
from random import Random
from unittest.mock import Mock, call

import pytest

from qfre.risk import read_returns
from qfre.simulate import main, sample_session_indices, simulate, value_percentile


FIXTURE = Path(__file__).parent / "fixtures" / "risk_returns.csv"


def test_blocks_preserve_order_and_truncate_the_final_block():
    rng = Mock(spec=Random)
    rng.randrange.side_effect = [2, 0, 2]
    assert list(sample_session_indices(4, 5, 2, rng)) == [2, 3, 0, 1, 2]
    assert rng.randrange.call_args_list == [call(3), call(3), call(3)]


def test_constant_returns_compound_on_every_path(tmp_path):
    prices = tmp_path / "returns.csv"
    prices.write_text("date,A\n2024-01-08,0.01\n2024-01-09,0.01\n", encoding="utf-8")
    result = simulate(
        read_returns(prices), {"A": Decimal(1)}, paths=9, horizon=2, block_size=2,
        seed=42, initial_value=Decimal(1000),
    )
    assert result.percentiles_by_session == [(Decimal(value),) * 3 for value in ("1000", "1010", "1020.10")]
    assert result.fraction_below_initial == 0


def test_equal_and_opposite_assets_stay_flat_when_rows_are_sampled_together():
    result = simulate(
        read_returns(FIXTURE), {"A": Decimal("0.5"), "B": Decimal("0.5")},
        paths=51, horizon=5, block_size=2, seed=42, initial_value=Decimal(1000),
    )
    assert result.percentiles_by_session == [(Decimal(1000),) * 3] * 6
    assert result.fraction_below_initial == 0


def test_value_percentiles_interpolate_between_paths():
    values = [Decimal(1000), Decimal(1200)]
    assert [value_percentile(values, level) for level in (5, 50, 95)] == [1010, 1100, 1190]


def test_cli_is_reproducible_and_exports_every_session(tmp_path):
    output = tmp_path / "percentiles.csv"
    args = [
        sys.executable, "-m", "qfre.simulate", str(FIXTURE), "--weight", "A=0.75", "--weight", "B=0.25",
        "--paths", "50", "--horizon", "5", "--block-size", "2", "--seed", "42", "--initial-value", "1000",
        "--output", str(output),
    ]
    first = subprocess.run(args, check=True, capture_output=True, text=True)
    first_csv = output.read_bytes()
    second = subprocess.run(args, check=True, capture_output=True, text=True)
    assert first.stdout == second.stdout
    assert first_csv == output.read_bytes()
    assert first.stdout.splitlines()[:6] == [
        "Seed: 42", "Horizon: 5", "Paths: 50", "Block size: 2", "Initial value: 1000",
        'Weights: {"A": "0.75", "B": "0.25"}',
    ]
    with output.open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    assert [int(row["session"]) for row in rows] == list(range(6))
    assert rows[0] == {"session": "0", "p05": "1000", "p50": "1000", "p95": "1000"}
    for key in ("p05", "p50", "p95"):
        assert f"Terminal value {key}: {rows[-1][key]}" in first.stdout
    assert Decimal(rows[-1]["p05"]) < Decimal(rows[-1]["p95"])
    assert "Fraction below initial value: " in first.stdout


def test_total_loss_stays_at_zero_and_counts_as_below_initial(tmp_path):
    source = tmp_path / "returns.csv"
    source.write_text("date,A\n2024-01-08,-1\n2024-01-09,0.2\n", encoding="utf-8")
    result = simulate(
        read_returns(source), {"A": Decimal(1)}, paths=1, horizon=2, block_size=2,
        seed=42, initial_value=Decimal(1000),
    )
    assert result.percentiles_by_session[1:] == [(0, 0, 0), (0, 0, 0)]
    assert result.fraction_below_initial == 1


@pytest.mark.parametrize(("option", "value", "message"), [
    ("--paths", "0", "must be positive"),
    ("--horizon", "-1", "must be positive"),
    ("--block-size", "0", "must be positive"),
    ("--block-size", "4", "cannot exceed the historical sample size"),
    ("--initial-value", "0", "must be finite and positive"),
    ("--initial-value", "NaN", "must be finite and positive"),
])
def test_cli_rejects_invalid_settings(option, value, message, tmp_path, capsys):
    output = tmp_path / "percentiles.csv"
    options = {"--paths": "5", "--horizon": "2", "--block-size": "2", "--seed": "42", "--initial-value": "1000"}
    options[option] = value
    args = [str(FIXTURE), "--weight", "A=0.75", "--weight", "B=0.25", "--output", str(output)]
    for name, setting in options.items():
        args.extend((name, setting))
    with pytest.raises(SystemExit) as exc:
        main(args)
    assert exc.value.code == 2
    assert message in capsys.readouterr().err
    assert not output.exists()


def test_rejects_returns_below_total_loss_even_for_zero_weight_asset(tmp_path):
    source = tmp_path / "returns.csv"
    source.write_text("date,A,B\n2024-01-08,0,-1.01\n2024-01-09,0.01,0\n", encoding="utf-8")
    with pytest.raises(ValueError, match="at least -100%"):
        simulate(
            read_returns(source), {"A": Decimal(1), "B": Decimal(0)}, paths=1, horizon=2,
            block_size=2, seed=42, initial_value=Decimal(1000),
        )
