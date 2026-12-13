# SPY historical comparison

The 200-session moving average had a lower maximum drawdown than buy-and-hold in
development at all three fee levels. In the holdout, its drawdown was slightly
larger at 10 bps. Buy-and-hold had the higher total return in all six runs.

| Evaluation period (inclusive) | Fee (bps) | Strategy | Total return | Maximum drawdown | Trades |
|---|---:|---|---:|---:|---:|
| Development, 2016-01-01 to 2021-12-31 | 0 | Moving average | 123.29% | −15.10% | 23 |
| Development, 2016-01-01 to 2021-12-31 | 0 | Buy-and-hold | 163.26% | −33.72% | 1 |
| Development, 2016-01-01 to 2021-12-31 | 5 | Moving average | 120.74% | −15.61% | 23 |
| Development, 2016-01-01 to 2021-12-31 | 5 | Buy-and-hold | 163.12% | −33.72% | 1 |
| Development, 2016-01-01 to 2021-12-31 | 10 | Moving average | 118.22% | −16.11% | 23 |
| Development, 2016-01-01 to 2021-12-31 | 10 | Buy-and-hold | 162.99% | −33.72% | 1 |
| Holdout, 2022-01-01 to 2025-12-31 | 0 | Moving average | 25.86% | −23.43% | 29 |
| Holdout, 2022-01-01 to 2025-12-31 | 0 | Buy-and-hold | 50.96% | −24.47% | 1 |
| Holdout, 2022-01-01 to 2025-12-31 | 5 | Moving average | 24.04% | −24.23% | 29 |
| Holdout, 2022-01-01 to 2025-12-31 | 5 | Buy-and-hold | 50.88% | −24.51% | 1 |
| Holdout, 2022-01-01 to 2025-12-31 | 10 | Moving average | 22.26% | −25.02% | 29 |
| Holdout, 2022-01-01 to 2025-12-31 | 10 | Buy-and-hold | 50.81% | −24.55% | 1 |

## Data and assumptions

The source is a Yahoo Finance daily SPY snapshot downloaded from the `etf-insight`
repository on 2026-12-13. The run uses the provider's `Adj Close` values as prices
for signals, fills, and equity marks. The source publisher's checksum matches the
download after converting its LF line endings to CRLF. [Source provenance](https://github.com/Setooooo/etf-insight/blob/master/data/SOURCE.md) · [Source CSV](https://github.com/Setooooo/etf-insight/blob/master/data/raw/SPY.csv)

| File | SHA-256 |
|---|---|
| `SPY-source.csv` (downloaded bytes) | `fc9bfeae3ad120f4535628aa17e4de697b24185ee1c010bb3f21934b680cbb6d` |
| `spy.csv` (QFRE input) | `cc61fbc8052f276cbf32db340823be0be19aac2d347b451821fc19b663789c46` |

- The normalized CSV uses `Date` and `Adj Close` from 2015-01-01 through
  2025-12-31. Development contains 1,511 sessions from 2016-01-04 through
  2021-12-31, with 252 prior sessions available for warm-up. Holdout contains
  1,003 sessions from 2022-01-03 through 2025-12-31, with 1,763 prior sessions.
- Each run starts both portfolios with $1,000 in cash and zero holdings. The first
  eligible signal comes after the first evaluation close. Fills occur at the
  next session's adjusted close. The moving average includes the signal-day close
  and invests only when that close is strictly above the 200-session mean.
- Fees apply to the notional of each fill. The model uses fractional units,
  zero cash interest, and zero additional slippage. Adjusted prices reflect
  distributions, so the model credits no separate dividends. Open positions are
  marked at the final close. Trade counts include filled orders only, and maximum
  drawdown is measured from the running equity peak within each period.

## Reproduce the runs

Run this PowerShell block from the repository root. It stores the dataset and each
run's four CSV outputs in a temporary directory outside Git.

```powershell
python -m pip install -e '.[test]'
$runRoot = Join-Path ([System.IO.Path]::GetTempPath()) ('qfre-spy-' + [guid]::NewGuid().ToString('N').Substring(0,8))
New-Item -ItemType Directory -Path $runRoot | Out-Null
Push-Location -LiteralPath $runRoot
try {
    curl.exe --fail --silent --show-error --location --output SPY-source.csv 'https://raw.githubusercontent.com/Setooooo/etf-insight/refs/heads/master/data/raw/SPY.csv'
    if ($LASTEXITCODE -ne 0) { throw 'SPY download failed' }
    @'
import csv
import hashlib
from pathlib import Path

raw = Path('SPY-source.csv')
expected = 'fc9bfeae3ad120f4535628aa17e4de697b24185ee1c010bb3f21934b680cbb6d'
assert hashlib.sha256(raw.read_bytes()).hexdigest() == expected
with raw.open(encoding='utf-8', newline='') as source:
    rows = [(row['Date'], row['Adj Close']) for row in csv.DictReader(source)
            if '2015-01-01' <= row['Date'] <= '2025-12-31']
with Path('spy.csv').open('w', encoding='utf-8', newline='') as target:
    writer = csv.writer(target, lineterminator='\n')
    writer.writerow(['date', 'adjusted_close'])
    writer.writerows(rows)
'@ | python -
    if ($LASTEXITCODE -ne 0) { throw 'SPY normalization failed' }
    Get-FileHash -LiteralPath spy.csv -Algorithm SHA256
    $periods = @(
        @{ Name = 'development'; Start = '2016-01-01'; End = '2021-12-31' },
        @{ Name = 'holdout'; Start = '2022-01-01'; End = '2025-12-31' }
    )
    foreach ($period in $periods) {
        foreach ($fee in 0, 5, 10) {
            $run = New-Item -ItemType Directory -Path "$($period.Name)-$fee"
            Push-Location -LiteralPath $run.FullName
            try {
                Write-Output "$($period.Name) $fee bps"
                qfre ../spy.csv --strategy moving-average --window 200 --compare-buy-and-hold --starting-cash 1000 --start-date $period.Start --end-date $period.End --fee-bps $fee
                if ($LASTEXITCODE -ne 0) { throw 'QFRE comparison failed' }
                Write-Output "Moving-average trades: $(@(Import-Csv trades.csv).Count)"
                Write-Output "Buy-and-hold trades: $(@(Import-Csv benchmark_trades.csv).Count)"
            } finally { Pop-Location }
        }
    }
} finally { Pop-Location }
Write-Output $runRoot
```
