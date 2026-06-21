from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import yfinance as yf

from etf_trading_data.storage import (
    clean_download,
    is_intraday_interval,
    latest_timestamp,
    load_prices,
    merge_prices,
    normalize_interval,
    normalize_period,
    save_prices,
)


INTRADAY_RETENTION_DAYS = {
    "1m": 7,
    "5m": 60,
    "15m": 60,
    "30m": 60,
    "60m": 730,
    "90m": 60,
    "1h": 730,
}


@dataclass(frozen=True)
class DownloadResult:
    symbol: str
    yfinance_symbol: str
    status: str
    rows_added: int = 0
    error: str | None = None
    interval: str = "1d"


def download_incremental_prices(
    symbols: pd.DataFrame,
    prices_dir: Path,
    logger: logging.Logger,
    interval: str = "1d",
    period: str = "max",
) -> list[DownloadResult]:
    """Download or update one OHLCV CSV per ETF without stopping on individual failures."""
    interval = normalize_interval(interval)
    period = normalize_period(period)
    prices_dir.mkdir(parents=True, exist_ok=True)
    results: list[DownloadResult] = []

    for row in symbols.to_dict("records"):
        symbol = str(row["symbol"]).strip()
        yfinance_symbol = str(row.get("yfinance_symbol") or symbol).strip()

        try:
            result = _download_one(symbol, yfinance_symbol, prices_dir, logger, interval, period)
        except Exception as exc:  # noqa: BLE001 - keep the batch alive for bad tickers.
            logger.exception("Error updating %s (%s): %s", symbol, yfinance_symbol, exc)
            result = DownloadResult(symbol, yfinance_symbol, "error", error=str(exc), interval=interval)
        results.append(result)

    return results


def _download_one(
    symbol: str,
    yfinance_symbol: str,
    prices_dir: Path,
    logger: logging.Logger,
    interval: str,
    period: str,
) -> DownloadResult:
    existing = load_prices(prices_dir, symbol, interval)

    if existing.empty:
        requested_period = _initial_period_for_interval(interval, period, logger)
        logger.info(
            "Downloading initial history for %s (%s), interval=%s, period=%s",
            symbol,
            yfinance_symbol,
            interval,
            requested_period,
        )
        downloaded = yf.download(
            yfinance_symbol,
            period=requested_period,
            interval=interval,
            auto_adjust=False,
            progress=False,
            threads=False,
        )
    else:
        last_timestamp = latest_timestamp(existing)
        if last_timestamp is None:
            start_date = None
        elif is_intraday_interval(interval):
            start_date = _clamp_intraday_start(last_timestamp.date(), interval, symbol, logger)
        elif interval in {"1wk", "1mo"}:
            start_date = last_timestamp.date()
        else:
            start_date = last_timestamp.date() + timedelta(days=1)
        today = date.today()

        if start_date is not None and start_date > today:
            logger.info("Skipping %s; already up to date through %s", symbol, last_timestamp)
            return DownloadResult(symbol, yfinance_symbol, "up_to_date", interval=interval)

        logger.info("Updating %s (%s), interval=%s, from %s", symbol, yfinance_symbol, interval, start_date)
        download_kwargs = {
            "tickers": yfinance_symbol,
            "interval": interval,
            "auto_adjust": False,
            "progress": False,
            "threads": False,
        }
        if start_date is None:
            download_kwargs["period"] = _initial_period_for_interval(interval, period, logger)
        else:
            download_kwargs["start"] = start_date.isoformat()
            download_kwargs["end"] = (today + timedelta(days=1)).isoformat()
        downloaded = yf.download(**download_kwargs)

    cleaned = clean_download(downloaded, interval)
    if cleaned.empty:
        logger.warning("No new rows returned for %s (%s)", symbol, yfinance_symbol)
        return DownloadResult(symbol, yfinance_symbol, "no_data", interval=interval)

    combined = merge_prices(existing, cleaned, interval)
    previous_rows = len(existing)
    save_prices(prices_dir, symbol, interval, combined)

    rows_added = max(len(combined) - previous_rows, 0)
    logger.info("Saved %s rows for %s at interval=%s (%s new)", len(combined), symbol, interval, rows_added)
    return DownloadResult(symbol, yfinance_symbol, "updated", rows_added=rows_added, interval=interval)


def _initial_period_for_interval(interval: str, period: str, logger: logging.Logger) -> str:
    if not is_intraday_interval(interval) or period != "max":
        return period

    days = INTRADAY_RETENTION_DAYS.get(interval, 60)
    capped_period = f"{days}d"
    logger.warning(
        "yfinance limits intraday history. Using period=%s instead of max for interval=%s.",
        capped_period,
        interval,
    )
    return capped_period


def _clamp_intraday_start(last_date: date, interval: str, symbol: str, logger: logging.Logger) -> date:
    retention_days = INTRADAY_RETENTION_DAYS.get(interval, 60)
    earliest_allowed = date.today() - timedelta(days=retention_days)
    if last_date < earliest_allowed:
        logger.warning(
            "Clamping %s interval=%s incremental start from %s to %s due to yfinance intraday limits.",
            symbol,
            interval,
            last_date,
            earliest_allowed,
        )
        return earliest_allowed
    return last_date
