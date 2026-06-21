# ETF Trading Data

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-dashboard-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![yfinance](https://img.shields.io/badge/yfinance-market%20data-2E7D32)](https://github.com/ranaroussi/yfinance)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

ETF market data toolkit for trading research with Python, yfinance, Streamlit, candlestick charts, incremental downloads, Nasdaq Trader ETF universe metadata, and clean CSV storage by timeframe.

Proyecto ligero para investigar ETFs de EE. UU.: descarga OHLCV incremental, visualiza velas con Plotly en Streamlit y mantiene datos separados por intervalo (`1d`, `1wk`, `1mo`, `1m`, `5m`, `15m`, `30m`, `60m`, `90m`, `1h`).

## Why Fork This?

- Build a local ETF market data lab without a paid data vendor.
- Prototype trading research workflows with transparent CSV files.
- Explore yfinance limits, incremental updates, and multiple timeframes.
- Use the Streamlit UI for selection, progress, charts, volume, and quick checks.
- Extend the downloader for indicators, backtests, alerts, notebooks, or dashboards.

## Features

- Nasdaq Trader ETF universe ingestion with yfinance-friendly ticker normalization.
- Incremental OHLCV downloader: existing CSVs are updated from the last saved date.
- Separate storage per timeframe, for example `data/prices/1d/SPY.csv`.
- Streamlit dashboard for configuration, ticker search, downloads, candlestick charts, volume, recent rows, and simple metrics.
- CLI for scheduled jobs, partial updates, settings reuse, and smoke tests.
- Windows PowerShell scripts for a bounded smoke test and optional daily Task Scheduler setup.

## Quickstart: Windows PowerShell

```powershell
git clone https://github.com/elpolini/etf-trading-data.git
cd etf-trading-data
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Optional editable install for the `etf-data` command:

```powershell
python -m pip install -e .
```

## Run Streamlit

```powershell
$env:PYTHONPATH = "$PWD\src"
streamlit run streamlit_app.py
```

From the app you can refresh the ETF universe, search ETFs by ticker/name, choose a selection mode, set the interval and initial period, download with progress feedback, and chart local OHLCV files.

## CLI Examples

Bounded smoke test without downloading a full universe:

```powershell
$env:PYTHONPATH = "$PWD\src"
python -m etf_trading_data --tickers SPY QQQ --interval 1d --period 5d --limit 2
```

Timeframe examples:

```powershell
python -m etf_trading_data --tickers SPY QQQ --interval 1wk --period 10y
python -m etf_trading_data --tickers SPY QQQ --interval 1mo --period max
python -m etf_trading_data --tickers SPY QQQ --interval 5m --period 60d
```

Use Streamlit-saved settings:

```powershell
python -m etf_trading_data --use-settings
python -m etf_trading_data --refresh-universe --use-settings
```

Run the included smoke test:

```powershell
.\scripts\smoke_test.ps1
```

## Project Structure

```text
src/etf_trading_data/      Python package: CLI, downloader, storage, settings, Streamlit app
streamlit_app.py           Streamlit entry point
config/settings.json       Small default/local app settings
data/metadata/             ETF universe metadata suitable for version control
data/prices/<interval>/    Ignored generated OHLCV CSVs, one ticker per file
logs/update.log            Ignored CLI/app logs
scripts/                   PowerShell smoke test and daily task helpers
```

Legacy daily CSVs at `data/prices/<TICKER>.csv` are still read as a fallback for `1d`. New updates are written to `data/prices/1d/<TICKER>.csv`.

## Incremental Update Logic

- If `data/prices/<interval>/<TICKER>.csv` does not exist, the downloader requests the configured initial `--period`.
- If a CSV exists, it reads the latest saved timestamp and downloads only the missing range.
- Saved rows are deduplicated by `Date`, sorted ascending, and normalized to OHLCV columns.
- A failed ticker is logged and does not stop the rest of the batch.
- Symbols with dots are converted for yfinance, for example `BRK.B` becomes `BRK-B`.

## Intraday yfinance Limits

yfinance does not provide unlimited intraday history. As a practical rule, `1m` is usually limited to about 7 days; `5m`, `15m`, `30m`, and `90m` have short retention windows; `60m`/`1h` may allow more history but still is not equivalent to `max`.

The downloader caps `period=max` for intraday requests and clamps incremental starts that are too old so requests stay inside yfinance's available windows.

## Daily Windows Task

The helper script `scripts\run_daily_update.ps1` activates `.venv` if present, sets `PYTHONPATH`, and runs:

```powershell
python -m etf_trading_data --refresh-universe --use-settings
```

Register a daily task at 23:00:

```powershell
.\scripts\register_daily_task.ps1
```

Or customize it:

```powershell
.\scripts\register_daily_task.ps1 -TaskName "ETF Daily Update" -At "23:00"
```

The task is not registered automatically because Windows permissions and local policies vary.

## Data and Privacy

Generated price CSVs, logs, virtual environments, caches, build outputs, ZIP archives, and local environment files are ignored. The repository keeps source code, scripts, small configuration defaults, and lightweight ETF metadata.

This project does not require API keys. Review generated files before committing if you add broker integrations, paid feeds, notebooks, or local credentials.

## License

MIT License. See [LICENSE](LICENSE).
