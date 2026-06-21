from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from etf_trading_data.downloader import DownloadResult, download_incremental_prices
from etf_trading_data.settings import DEFAULT_SETTINGS_PATH, load_settings, parse_ticker_text, save_settings
from etf_trading_data.storage import (
    SUPPORTED_INTERVALS,
    SUPPORTED_PERIODS,
    interval_prices_dir,
    is_intraday_interval,
    load_prices,
    normalize_interval,
    normalize_period,
)
from etf_trading_data.universe import fetch_etf_universe, load_etf_universe, normalize_for_yfinance


PROJECT_ROOT = Path.cwd()
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"


def run_app() -> None:
    st.set_page_config(page_title="ETF Trading Data", layout="wide")
    st.title("ETF Trading Data")
    st.caption("Configuracion, descarga incremental y visualizacion OHLCV por timeframe.")

    settings_path = DEFAULT_SETTINGS_PATH
    settings = load_settings(settings_path)

    data_dir = Path(settings["data_dir"])
    universe_path = data_dir / "metadata" / "etf_universe.csv"
    universe = _load_or_empty_universe(universe_path)

    config_tab, chart_tab = st.tabs(["Configuracion y descarga", "Visualizacion"])
    with config_tab:
        _render_config_tab(settings_path, settings, universe, universe_path)
    with chart_tab:
        _render_chart_tab(settings)


def _render_config_tab(
    settings_path: Path,
    settings: dict,
    universe: pd.DataFrame,
    universe_path: Path,
) -> None:
    st.subheader("Configuracion persistente")
    st.write("Los cambios se guardan en `config/settings.json` y pueden reutilizarse desde la UI o con `--use-settings` en la CLI.")

    col_a, col_b, col_c = st.columns([2, 2, 1])
    with col_a:
        data_dir_text = st.text_input("Directorio de datos", value=settings["data_dir"])
    with col_b:
        log_dir_text = st.text_input("Directorio de logs", value=settings["log_dir"])
    with col_c:
        show_volume = st.checkbox("Mostrar volumen", value=settings["show_volume"])

    interval = st.selectbox(
        "Timeframe / intervalo de descarga",
        SUPPORTED_INTERVALS,
        index=SUPPORTED_INTERVALS.index(settings["interval"]),
    )
    initial_period = st.selectbox(
        "Periodo inicial si no existe CSV local",
        SUPPORTED_PERIODS,
        index=SUPPORTED_PERIODS.index(settings["initial_period"]),
    )
    st.info(
        "yfinance limita el historico intradia: 1m suele estar disponible solo unos 7 dias; "
        "5m/15m/30m/90m unas semanas; 60m/1h puede permitir mas historico, pero no equivale a `max`."
    )

    st.subheader("Seleccion flexible de ETFs")
    if universe.empty:
        st.warning("No se encontro el universo ETF local. Actualizalo para habilitar buscador por nombre/ticker.")
    if st.button("Actualizar universo ETF desde Nasdaq Trader"):
        with st.spinner("Descargando universo ETF..."):
            universe = fetch_etf_universe(universe_path)
        st.success(f"Universo actualizado: {len(universe)} ETFs.")

    selection_label_to_mode = {
        "Seleccion manual": "selected",
        "Lista pegada": "selected",
        "Todos": "all",
        "Primeros N": "limit",
    }
    default_label = "Primeros N" if settings["selection_mode"] == "limit" else "Todos" if settings["selection_mode"] == "all" else "Seleccion manual"
    selection_label = st.radio(
        "Modo de seleccion",
        list(selection_label_to_mode),
        index=list(selection_label_to_mode).index(default_label),
        horizontal=True,
    )

    selected_tickers = list(settings["selected_tickers"])
    pasted_tickers = ""
    limit = int(settings["limit"])

    if selection_label == "Seleccion manual":
        selected_tickers = _render_manual_selector(universe, selected_tickers)
    elif selection_label == "Lista pegada":
        pasted_tickers = st.text_area(
            "Pega tickers separados por espacios, comas, punto y coma o saltos de linea",
            value=" ".join(selected_tickers),
            height=120,
        )
        selected_tickers = parse_ticker_text(pasted_tickers)
        st.caption(f"Detectados: {len(selected_tickers)} tickers.")
    elif selection_label == "Primeros N":
        limit = st.number_input("Limite de ETFs desde el universo ordenado", min_value=1, value=max(limit, 1), step=1)

    selected = _select_symbols(universe, selection_label_to_mode[selection_label], selected_tickers, int(limit))
    st.write(f"Tickers preparados para descarga: **{len(selected)}**")
    if not selected.empty:
        st.dataframe(selected.head(50), use_container_width=True)

    new_settings = {
        "data_dir": data_dir_text,
        "log_dir": log_dir_text,
        "interval": normalize_interval(interval),
        "initial_period": normalize_period(initial_period),
        "selection_mode": selection_label_to_mode[selection_label],
        "selected_tickers": selected_tickers,
        "limit": int(limit),
        "show_volume": show_volume,
    }

    col_save, col_download = st.columns(2)
    with col_save:
        if st.button("Guardar configuracion", use_container_width=True):
            save_settings(new_settings, settings_path)
            st.success(f"Configuracion guardada en {settings_path}.")
    with col_download:
        if st.button("Guardar y descargar seleccion", type="primary", use_container_width=True):
            save_settings(new_settings, settings_path)
            _run_download(selected, Path(data_dir_text), normalize_interval(interval), normalize_period(initial_period))


def _render_chart_tab(settings: dict) -> None:
    st.subheader("Visualizacion de precios")
    data_dir = Path(settings["data_dir"])
    prices_dir = data_dir / "prices"

    col_a, col_b = st.columns([1, 1])
    with col_a:
        interval = st.selectbox(
            "Timeframe visualizado",
            SUPPORTED_INTERVALS,
            index=SUPPORTED_INTERVALS.index(settings["interval"]),
            key="chart_interval",
        )
    with col_b:
        available_symbols = _available_price_symbols(prices_dir, interval, settings["selected_tickers"])
        if not available_symbols:
            st.warning("Todavia no hay CSVs disponibles para este intervalo.")
            return
        ticker = st.selectbox("Ticker", available_symbols)

    frame = load_prices(prices_dir, ticker, interval)
    if frame.empty:
        st.warning("No hay datos para el ticker/timeframe seleccionado.")
        return

    frame = frame.copy()
    frame["_Date"] = pd.to_datetime(frame["Date"], errors="coerce")
    frame = frame.dropna(subset=["_Date"])
    if frame.empty:
        st.warning("El CSV no contiene fechas validas.")
        return

    min_date = frame["_Date"].min().date()
    max_date = frame["_Date"].max().date()
    selected_range = st.date_input("Rango de fechas", value=(min_date, max_date), min_value=min_date, max_value=max_date)
    if isinstance(selected_range, tuple) and len(selected_range) == 2:
        start_date, end_date = selected_range
        frame = frame[(frame["_Date"].dt.date >= start_date) & (frame["_Date"].dt.date <= end_date)]

    if frame.empty:
        st.warning("No hay filas dentro del rango seleccionado.")
        return

    _render_metrics(frame, interval)
    _render_candlestick(frame, ticker, interval, settings["show_volume"])

    with st.expander("Ultimas filas"):
        st.dataframe(frame.drop(columns=["_Date"]).tail(50), use_container_width=True)

    if st.button("Refrescar este ticker"):
        selected = pd.DataFrame(
            {"symbol": [ticker], "yfinance_symbol": [normalize_for_yfinance(ticker)]}
        )
        _run_download(selected, data_dir, interval, settings["initial_period"])


def _render_manual_selector(universe: pd.DataFrame, selected_tickers: list[str]) -> list[str]:
    search = st.text_input("Buscar por ticker o nombre")
    if universe.empty:
        options = sorted(set(selected_tickers))
        return st.multiselect("ETFs", options=options, default=options)

    filtered = universe.copy()
    if search.strip():
        term = search.strip().lower()
        mask = (
            filtered["symbol"].astype(str).str.lower().str.contains(term, na=False)
            | filtered.get("name", pd.Series("", index=filtered.index)).astype(str).str.lower().str.contains(term, na=False)
        )
        filtered = filtered[mask]

    options = sorted(set(filtered["symbol"].astype(str).tolist()) | set(selected_tickers))
    name_by_symbol = dict(zip(universe["symbol"].astype(str), universe.get("name", pd.Series("", index=universe.index)).astype(str)))
    default = [ticker for ticker in selected_tickers if ticker in options]
    return st.multiselect(
        "ETFs",
        options=options,
        default=default,
        format_func=lambda symbol: f"{symbol} - {name_by_symbol.get(symbol, '')}".strip(" -"),
    )


def _select_symbols(universe: pd.DataFrame, selection_mode: str, tickers: list[str], limit: int) -> pd.DataFrame:
    if selection_mode == "all":
        return _universe_symbols(universe)
    if selection_mode == "limit":
        return _universe_symbols(universe).head(limit)
    return _symbols_from_tickers(tickers, universe)


def _universe_symbols(universe: pd.DataFrame) -> pd.DataFrame:
    if universe.empty:
        return pd.DataFrame(columns=["symbol", "yfinance_symbol"])
    return universe[["symbol", "yfinance_symbol"]].drop_duplicates(subset=["symbol"]).sort_values("symbol").reset_index(drop=True)


def _symbols_from_tickers(tickers: list[str], universe: pd.DataFrame) -> pd.DataFrame:
    normalized = sorted({ticker.strip().upper() for ticker in tickers if ticker.strip()})
    if not normalized:
        return pd.DataFrame(columns=["symbol", "yfinance_symbol"])

    selected = pd.DataFrame({"symbol": normalized})
    if not universe.empty:
        metadata = universe[["symbol", "yfinance_symbol"]].drop_duplicates(subset=["symbol"])
        selected = selected.merge(metadata, on="symbol", how="left")
    else:
        selected["yfinance_symbol"] = pd.NA
    selected["yfinance_symbol"] = selected["yfinance_symbol"].fillna(selected["symbol"].map(normalize_for_yfinance))
    return selected[["symbol", "yfinance_symbol"]]


def _run_download(selected: pd.DataFrame, data_dir: Path, interval: str, period: str) -> None:
    if selected.empty:
        st.warning("No hay tickers seleccionados para descargar.")
        return

    prices_dir = data_dir / "prices"
    logger = _streamlit_logger()
    progress = st.progress(0)
    status = st.empty()
    results: list[DownloadResult] = []

    for index, row in enumerate(selected.to_dict("records"), start=1):
        symbol = str(row["symbol"])
        status.write(f"Descargando {symbol} ({index}/{len(selected)})...")
        one = pd.DataFrame([row])
        results.extend(download_incremental_prices(one, prices_dir, logger, interval=interval, period=period))
        progress.progress(index / len(selected))

    _render_download_summary(results)


def _render_download_summary(results: list[DownloadResult]) -> None:
    updated = [result for result in results if result.status == "updated"]
    errors = [result for result in results if result.status == "error"]
    rows_added = sum(result.rows_added for result in results)
    st.success(f"Descarga finalizada: {len(updated)} actualizados, {len(errors)} errores, {rows_added} filas nuevas.")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "ticker": result.symbol,
                    "interval": result.interval,
                    "status": result.status,
                    "filas_nuevas": result.rows_added,
                    "error": result.error or "",
                }
                for result in results
            ]
        ),
        use_container_width=True,
    )


def _render_metrics(frame: pd.DataFrame, interval: str) -> None:
    close = pd.to_numeric(frame["Close"], errors="coerce").dropna()
    latest_date = frame["_Date"].max()
    last_close = close.iloc[-1] if not close.empty else None
    previous_close = close.iloc[-2] if len(close) >= 2 else None
    absolute_change = (last_close - previous_close) if last_close is not None and previous_close is not None else None
    percent_change = (absolute_change / previous_close * 100) if absolute_change is not None and previous_close else None

    col_a, col_b, col_c, col_d = st.columns(4)
    col_a.metric("Ultimo cierre", _format_number(last_close))
    col_b.metric("Variacion", _format_number(absolute_change), _format_percent(percent_change))
    col_c.metric(
        "Fecha mas reciente",
        latest_date.strftime("%Y-%m-%d %H:%M") if is_intraday_interval(interval) else latest_date.strftime("%Y-%m-%d"),
    )
    col_d.metric("Filas", f"{len(frame):,}")


def _render_candlestick(frame: pd.DataFrame, ticker: str, interval: str, show_volume: bool) -> None:
    rows = 2 if show_volume else 1
    heights = [0.75, 0.25] if show_volume else [1.0]
    fig = make_subplots(rows=rows, cols=1, shared_xaxes=True, vertical_spacing=0.03, row_heights=heights)
    fig.add_trace(
        go.Candlestick(
            x=frame["_Date"],
            open=pd.to_numeric(frame["Open"], errors="coerce"),
            high=pd.to_numeric(frame["High"], errors="coerce"),
            low=pd.to_numeric(frame["Low"], errors="coerce"),
            close=pd.to_numeric(frame["Close"], errors="coerce"),
            name=ticker,
        ),
        row=1,
        col=1,
    )
    if show_volume:
        fig.add_trace(
            go.Bar(x=frame["_Date"], y=pd.to_numeric(frame["Volume"], errors="coerce"), name="Volumen"),
            row=2,
            col=1,
        )
    fig.update_layout(title=f"{ticker} - {interval}", xaxis_rangeslider_visible=False, height=750)
    st.plotly_chart(fig, use_container_width=True)


def _load_or_empty_universe(path: Path) -> pd.DataFrame:
    if path.exists():
        return load_etf_universe(path)
    return pd.DataFrame(columns=["symbol", "yfinance_symbol", "name"])


def _available_price_symbols(prices_dir: Path, interval: str, configured_tickers: list[str]) -> list[str]:
    symbols = set(configured_tickers)
    interval_dir = interval_prices_dir(prices_dir, interval)
    if interval_dir.exists():
        symbols.update(path.stem for path in interval_dir.glob("*.csv"))
    if interval == "1d" and prices_dir.exists():
        symbols.update(path.stem for path in prices_dir.glob("*.csv"))
    return sorted(symbols)


def _streamlit_logger() -> logging.Logger:
    logger = logging.getLogger("etf_trading_data.streamlit")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.addHandler(logging.StreamHandler())
    return logger


def _format_number(value: float | None) -> str:
    if value is None or pd.isna(value):
        return "n/d"
    return f"{value:,.2f}"


def _format_percent(value: float | None) -> str | None:
    if value is None or pd.isna(value):
        return None
    return f"{value:,.2f}%"


if __name__ == "__main__":
    run_app()
