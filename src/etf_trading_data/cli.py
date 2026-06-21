from __future__ import annotations

import argparse
import logging
import sys
from copy import deepcopy
from pathlib import Path

import pandas as pd

from etf_trading_data.downloader import DownloadResult, download_incremental_prices
from etf_trading_data.settings import DEFAULT_SETTINGS, DEFAULT_SETTINGS_PATH, load_settings
from etf_trading_data.storage import SUPPORTED_INTERVALS, SUPPORTED_PERIODS
from etf_trading_data.universe import fetch_etf_universe, load_etf_universe, normalize_for_yfinance


PROJECT_ROOT = Path.cwd()
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_LOG_DIR = PROJECT_ROOT / "logs"


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    settings = load_settings(args.settings) if args.use_settings else deepcopy(DEFAULT_SETTINGS)
    data_dir = _resolve_configured_path(args.data_dir, settings["data_dir"], DEFAULT_DATA_DIR, args.use_settings)
    log_dir = _resolve_configured_path(args.log_dir, settings["log_dir"], DEFAULT_LOG_DIR, args.use_settings)
    interval = args.interval or (settings["interval"] if args.use_settings else "1d")
    period = args.period or (settings["initial_period"] if args.use_settings else "max")
    logger = _configure_logging(log_dir, args.log_level)

    universe_path = data_dir / "metadata" / "etf_universe.csv"
    prices_dir = data_dir / "prices"

    try:
        selected = _select_symbols(args, universe_path, logger, settings if args.use_settings else None)
        if selected.empty:
            logger.warning("No tickers selected; nothing to download.")
            return 0

        logger.info("Starting download: tickers=%s, interval=%s, initial_period=%s", len(selected), interval, period)
        results = download_incremental_prices(selected, prices_dir, logger, interval=interval, period=period)
        _log_summary(results, logger)
        return 0
    except Exception as exc:  # noqa: BLE001 - CLI should log a readable top-level failure.
        logger.exception("Update failed: %s", exc)
        return 1


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download US ETF OHLCV data incrementally with Nasdaq Trader and yfinance.",
    )
    parser.add_argument(
        "--tickers",
        nargs="+",
        help="Optional explicit ticker list for tests or partial updates, e.g. --tickers SPY QQQ.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        help="Limit the number of selected tickers after filtering.",
    )
    parser.add_argument(
        "--interval",
        choices=SUPPORTED_INTERVALS,
        help="yfinance interval/timeframe to download, e.g. 1d, 1wk, 1mo, 5m, 1h.",
    )
    parser.add_argument(
        "--period",
        choices=SUPPORTED_PERIODS,
        help="Initial yfinance period when no local CSV exists, e.g. max, 10y, 1y, 6mo.",
    )
    parser.add_argument(
        "--refresh-universe",
        action="store_true",
        help="Force a fresh download of the Nasdaq Trader ETF universe.",
    )
    parser.add_argument(
        "--settings",
        type=Path,
        default=DEFAULT_SETTINGS_PATH,
        help="Local settings JSON path. Default: ./config/settings.json.",
    )
    parser.add_argument(
        "--use-settings",
        action="store_true",
        help="Use saved settings for tickers, paths, interval, period, and limit unless overridden.",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        help="Directory for metadata and price CSV files. Default: ./data.",
    )
    parser.add_argument(
        "--log-dir",
        type=Path,
        help="Directory for update.log. Default: ./logs.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Console and file logging level.",
    )
    return parser.parse_args(argv)


def _select_symbols(
    args: argparse.Namespace,
    universe_path: Path,
    logger: logging.Logger,
    settings: dict | None = None,
) -> pd.DataFrame:
    configured_tickers = None
    if settings and settings["selection_mode"] == "selected":
        configured_tickers = settings["selected_tickers"]

    tickers = args.tickers or configured_tickers
    if tickers:
        logger.info("Using explicit ticker list: %s", ", ".join(tickers))
        selected = pd.DataFrame(
            {
                "symbol": [ticker.upper() for ticker in tickers],
                "yfinance_symbol": [normalize_for_yfinance(ticker.upper()) for ticker in tickers],
            }
        )

        if args.refresh_universe or not universe_path.exists():
            logger.info("Refreshing ETF universe metadata in %s", universe_path)
            fetch_etf_universe(universe_path)
    else:
        if args.refresh_universe or not universe_path.exists():
            logger.info("Downloading ETF universe metadata to %s", universe_path)
            universe = fetch_etf_universe(universe_path)
        else:
            logger.info("Loading ETF universe metadata from %s", universe_path)
            universe = load_etf_universe(universe_path)
        selected = universe[["symbol", "yfinance_symbol"]].copy()

    selected = selected.drop_duplicates(subset=["symbol"], keep="first")
    if not args.tickers:
        selected = selected.sort_values("symbol")
    selected = selected.reset_index(drop=True)

    configured_limit = None
    if settings and settings["selection_mode"] == "limit":
        configured_limit = settings["limit"]
    limit = args.limit if args.limit is not None else configured_limit
    if limit is not None and limit > 0:
        selected = selected.head(limit)
        logger.info("Limited update to %s ticker(s)", len(selected))

    return selected


def _resolve_configured_path(
    explicit_path: Path | None,
    settings_value: str,
    default_path: Path,
    use_settings: bool,
) -> Path:
    if explicit_path is not None:
        return explicit_path.resolve()
    if use_settings:
        return Path(settings_value).resolve()
    return default_path.resolve()


def _configure_logging(log_dir: Path, level_name: str) -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("etf_trading_data")
    logger.setLevel(getattr(logging, level_name))
    logger.handlers.clear()
    logger.propagate = False

    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    file_handler = logging.FileHandler(log_dir / "update.log", encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger


def _log_summary(results: list[DownloadResult], logger: logging.Logger) -> None:
    counts: dict[str, int] = {}
    for result in results:
        counts[result.status] = counts.get(result.status, 0) + 1

    logger.info("Finished update: %s", ", ".join(f"{key}={value}" for key, value in sorted(counts.items())))

    failed = [result for result in results if result.status == "error"]
    if failed:
        logger.warning("Tickers with errors: %s", ", ".join(result.symbol for result in failed))
