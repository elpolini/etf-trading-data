from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from etf_trading_data.storage import normalize_interval, normalize_period


DEFAULT_SETTINGS_PATH = Path("config") / "settings.json"

DEFAULT_SETTINGS: dict[str, Any] = {
    "data_dir": "data",
    "log_dir": "logs",
    "interval": "1d",
    "initial_period": "max",
    "selection_mode": "selected",
    "selected_tickers": ["SPY", "QQQ"],
    "limit": 20,
    "show_volume": True,
}


def load_settings(path: Path = DEFAULT_SETTINGS_PATH) -> dict[str, Any]:
    settings = deepcopy(DEFAULT_SETTINGS)
    if path.exists():
        with path.open("r", encoding="utf-8") as handle:
            loaded = json.load(handle)
        if not isinstance(loaded, dict):
            raise ValueError(f"Settings file must contain a JSON object: {path}")
        settings.update(loaded)
    return validate_settings(settings)


def save_settings(settings: dict[str, Any], path: Path = DEFAULT_SETTINGS_PATH) -> dict[str, Any]:
    validated = validate_settings(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(validated, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return validated


def validate_settings(settings: dict[str, Any]) -> dict[str, Any]:
    validated = deepcopy(DEFAULT_SETTINGS)
    validated.update(settings)

    validated["data_dir"] = str(validated.get("data_dir") or DEFAULT_SETTINGS["data_dir"])
    validated["log_dir"] = str(validated.get("log_dir") or DEFAULT_SETTINGS["log_dir"])
    validated["interval"] = normalize_interval(str(validated.get("interval") or "1d"))
    validated["initial_period"] = normalize_period(str(validated.get("initial_period") or "max"))

    selection_mode = str(validated.get("selection_mode") or "selected").strip().lower()
    if selection_mode not in {"selected", "all", "limit"}:
        selection_mode = "selected"
    validated["selection_mode"] = selection_mode

    tickers = validated.get("selected_tickers") or []
    if isinstance(tickers, str):
        tickers = parse_ticker_text(tickers)
    validated["selected_tickers"] = sorted({str(ticker).strip().upper() for ticker in tickers if str(ticker).strip()})

    try:
        limit = int(validated.get("limit") or 0)
    except (TypeError, ValueError):
        limit = int(DEFAULT_SETTINGS["limit"])
    validated["limit"] = max(limit, 0)
    validated["show_volume"] = bool(validated.get("show_volume", True))

    return validated


def parse_ticker_text(text: str) -> list[str]:
    cleaned = text.replace(",", " ").replace(";", " ").replace("\n", " ")
    return [part.strip().upper() for part in cleaned.split() if part.strip()]
