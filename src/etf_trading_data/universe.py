from __future__ import annotations

from io import StringIO
from pathlib import Path

import pandas as pd
import requests


NASDAQ_LISTED_URL = "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt"
OTHER_LISTED_URL = "https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt"


def normalize_for_yfinance(symbol: str) -> str:
    """Convert exchange symbols to the format most commonly expected by yfinance."""
    return symbol.strip().replace(".", "-")


def fetch_etf_universe(output_path: Path, timeout: int = 30) -> pd.DataFrame:
    """Download Nasdaq Trader listings, filter ETFs, and persist the ETF universe."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    frames = [
        _load_nasdaq_listed(timeout=timeout),
        _load_other_listed(timeout=timeout),
    ]

    universe = pd.concat(frames, ignore_index=True)
    universe = universe.drop_duplicates(subset=["symbol"], keep="first")
    universe = universe.sort_values("symbol").reset_index(drop=True)
    universe.to_csv(output_path, index=False)
    return universe


def load_etf_universe(path: Path) -> pd.DataFrame:
    """Load a previously saved ETF universe CSV."""
    return pd.read_csv(path, dtype=str).fillna("")


def _load_nasdaq_listed(timeout: int) -> pd.DataFrame:
    raw = _download_pipe_file(NASDAQ_LISTED_URL, timeout=timeout)
    filtered = _filter_etfs(raw)

    result = pd.DataFrame(
        {
            "symbol": filtered["Symbol"].astype(str).str.strip(),
            "yfinance_symbol": filtered["Symbol"].astype(str).map(normalize_for_yfinance),
            "name": _column(filtered, "Security Name").str.strip(),
            "source": "nasdaqlisted",
            "exchange": "NASDAQ",
            "market_category": _column(filtered, "Market Category").str.strip(),
            "test_issue": _column(filtered, "Test Issue").str.strip(),
            "etf": _column(filtered, "ETF").str.strip(),
        }
    )
    return result


def _load_other_listed(timeout: int) -> pd.DataFrame:
    raw = _download_pipe_file(OTHER_LISTED_URL, timeout=timeout)
    filtered = _filter_etfs(raw)

    symbol_column = "ACT Symbol"
    result = pd.DataFrame(
        {
            "symbol": filtered[symbol_column].astype(str).str.strip(),
            "yfinance_symbol": filtered[symbol_column].astype(str).map(normalize_for_yfinance),
            "name": _column(filtered, "Security Name").str.strip(),
            "source": "otherlisted",
            "exchange": _column(filtered, "Exchange").str.strip(),
            "market_category": "",
            "test_issue": _column(filtered, "Test Issue").str.strip(),
            "etf": _column(filtered, "ETF").str.strip(),
        }
    )
    return result


def _download_pipe_file(url: str, timeout: int) -> pd.DataFrame:
    response = requests.get(url, timeout=timeout)
    response.raise_for_status()

    content = "\n".join(
        line for line in response.text.splitlines() if line and not line.startswith("File Creation Time")
    )
    return pd.read_csv(StringIO(content), sep="|", dtype=str).fillna("")


def _filter_etfs(frame: pd.DataFrame) -> pd.DataFrame:
    filtered = frame.copy()
    if "ETF" in filtered.columns:
        filtered = filtered[filtered["ETF"].astype(str).str.upper().eq("Y")]
    if "Test Issue" in filtered.columns:
        filtered = filtered[filtered["Test Issue"].astype(str).str.upper().eq("N")]
    return filtered


def _column(frame: pd.DataFrame, name: str) -> pd.Series:
    if name in frame.columns:
        return frame[name].astype(str)
    return pd.Series([""] * len(frame), index=frame.index, dtype=str)
