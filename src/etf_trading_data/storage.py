from __future__ import annotations

from pathlib import Path

import pandas as pd


PRICE_COLUMNS = ["Date", "Open", "High", "Low", "Close", "Adj Close", "Volume"]
SUPPORTED_INTERVALS = ("1m", "5m", "15m", "30m", "60m", "90m", "1h", "1d", "1wk", "1mo")
SUPPORTED_PERIODS = ("1d", "5d", "7d", "30d", "60d", "90d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "ytd", "max")
INTRADAY_INTERVALS = {"1m", "5m", "15m", "30m", "60m", "90m", "1h"}


def normalize_interval(interval: str) -> str:
    normalized = str(interval or "1d").strip().lower()
    if normalized not in SUPPORTED_INTERVALS:
        supported = ", ".join(SUPPORTED_INTERVALS)
        raise ValueError(f"Unsupported interval '{interval}'. Supported intervals: {supported}")
    return normalized


def normalize_period(period: str) -> str:
    normalized = str(period or "max").strip().lower()
    if normalized not in SUPPORTED_PERIODS:
        supported = ", ".join(SUPPORTED_PERIODS)
        raise ValueError(f"Unsupported period '{period}'. Supported periods: {supported}")
    return normalized


def is_intraday_interval(interval: str) -> bool:
    return normalize_interval(interval) in INTRADAY_INTERVALS


def interval_prices_dir(prices_dir: Path, interval: str) -> Path:
    return prices_dir / normalize_interval(interval)


def price_file_path(prices_dir: Path, symbol: str, interval: str) -> Path:
    return interval_prices_dir(prices_dir, interval) / f"{safe_filename(symbol)}.csv"


def legacy_daily_price_file_path(prices_dir: Path, symbol: str) -> Path:
    return prices_dir / f"{safe_filename(symbol)}.csv"


def load_prices(prices_dir: Path, symbol: str, interval: str) -> pd.DataFrame:
    interval = normalize_interval(interval)
    path = price_file_path(prices_dir, symbol, interval)
    if not path.exists() and interval == "1d":
        path = legacy_daily_price_file_path(prices_dir, symbol)

    if not path.exists():
        return pd.DataFrame(columns=PRICE_COLUMNS)

    frame = pd.read_csv(path)
    if "Date" not in frame.columns:
        return pd.DataFrame(columns=PRICE_COLUMNS)
    return merge_prices(pd.DataFrame(columns=PRICE_COLUMNS), frame, interval)


def save_prices(prices_dir: Path, symbol: str, interval: str, frame: pd.DataFrame) -> Path:
    path = price_file_path(prices_dir, symbol, interval)
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)
    return path


def clean_download(frame: pd.DataFrame, interval: str) -> pd.DataFrame:
    if frame is None or frame.empty:
        return pd.DataFrame(columns=PRICE_COLUMNS)

    cleaned = frame.copy()
    if isinstance(cleaned.columns, pd.MultiIndex):
        if "Open" in cleaned.columns.get_level_values(0):
            cleaned.columns = cleaned.columns.get_level_values(0)
        else:
            cleaned.columns = cleaned.columns.get_level_values(-1)

    cleaned = cleaned.reset_index()
    if "Datetime" in cleaned.columns and "Date" not in cleaned.columns:
        cleaned = cleaned.rename(columns={"Datetime": "Date"})

    if "Date" not in cleaned.columns:
        return pd.DataFrame(columns=PRICE_COLUMNS)

    cleaned["Date"] = format_datetime_column(cleaned["Date"], interval)
    cleaned = cleaned.dropna(subset=["Date"])

    for column in PRICE_COLUMNS:
        if column not in cleaned.columns:
            cleaned[column] = pd.NA

    return cleaned[PRICE_COLUMNS]


def merge_prices(existing: pd.DataFrame, new_rows: pd.DataFrame, interval: str) -> pd.DataFrame:
    frames = [frame for frame in (existing, new_rows) if frame is not None and not frame.empty]
    if not frames:
        return pd.DataFrame(columns=PRICE_COLUMNS)
    combined = pd.concat(frames, ignore_index=True)
    if combined.empty:
        return pd.DataFrame(columns=PRICE_COLUMNS)

    combined["Date"] = format_datetime_column(combined["Date"], interval)
    combined = combined.dropna(subset=["Date"])
    combined = combined.drop_duplicates(subset=["Date"], keep="last")
    combined["_sort_date"] = pd.to_datetime(combined["Date"], errors="coerce")
    combined = combined.dropna(subset=["_sort_date"])
    combined = combined.sort_values("_sort_date").drop(columns=["_sort_date"]).reset_index(drop=True)

    for column in PRICE_COLUMNS:
        if column not in combined.columns:
            combined[column] = pd.NA

    return combined[PRICE_COLUMNS]


def latest_timestamp(frame: pd.DataFrame) -> pd.Timestamp | None:
    if frame.empty or "Date" not in frame.columns:
        return None
    values = pd.to_datetime(frame["Date"], errors="coerce")
    if values.dropna().empty:
        return None
    return values.max()


def format_datetime_column(values: pd.Series, interval: str) -> pd.Series:
    parsed = pd.to_datetime(values, errors="coerce", utc=True)
    if is_intraday_interval(interval):
        return parsed.dt.tz_convert(None).dt.strftime("%Y-%m-%d %H:%M:%S")
    return parsed.dt.strftime("%Y-%m-%d")


def safe_filename(symbol: str) -> str:
    return (
        symbol.strip()
        .replace("/", "-")
        .replace("\\", "-")
        .replace(":", "-")
        .replace("*", "-")
        .replace("?", "-")
        .replace('"', "-")
        .replace("<", "-")
        .replace(">", "-")
        .replace("|", "-")
    )
