"""
Data Loader - Parquet-Cache, yfinance Live-Daten
Adapted for FastAPI: no CSV upload, configurable data directory.
"""

import os
import pandas as pd
import numpy as np
from pathlib import Path
from typing import Optional
from datetime import datetime, timedelta
from functools import lru_cache
import logging

logger = logging.getLogger(__name__)

# yfinance symbol mapping (market name -> yfinance ticker)
YFINANCE_SYMBOLS = {
    # Indizes
    "DAX": "^GDAXI",
    "FTSE": "^FTSE",
    "NQ": "NQ=F",
    "DOW": "YM=F",
    # Forex Majors
    "EURUSD": "EURUSD=X",
    "GBPUSD": "GBPUSD=X",
    "USDJPY": "USDJPY=X",
    "AUDUSD": "AUDUSD=X",
    "USDCHF": "USDCHF=X",
    "USDCAD": "USDCAD=X",
    # Commodities
    "GOLD": "GC=F",
    "OIL": "CL=F",
}

# Configurable data directory (set from main.py or env)
# Default = data/ im Repo-Root (api/engine/ -> api/ -> Repo). Konsolidierung
# 2026-07-19: die API liest dieselben Daten wie die Desktop-App — EINE Quelle,
# vom taeglichen update_data-Task gefuettert. CWD-unabhaengig aufgeloest, weil
# load_dotenv() in main.py erst NACH den Router-Imports laeuft (Import-Zeit!).
DATA_DIR = Path(os.getenv("DATA_DIR", str(Path(__file__).resolve().parent.parent.parent / "data")))
PROCESSED_DIR = DATA_DIR / "processed"


def _ensure_dirs():
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)


# ── In-memory parquet cache ──────────────────────────────────────────────────
# Reading a multi-hundred-MB parquet on every request is the main perf killer
# (the setup-search filter alone reads each file 2× per matched day → 400+
# reads). We cache the parsed DataFrame keyed by path + mtime + size, so a
# refreshed file (auto-refresh / new download) automatically invalidates it.

@lru_cache(maxsize=128)
def _read_parquet_cached(path_str: str, mtime: float, size: int) -> pd.DataFrame:
    df = pd.read_parquet(path_str, engine="pyarrow")
    if isinstance(df.index, pd.DatetimeIndex):
        df = df.sort_index()
    return df


def read_parquet_cached(path) -> Optional[pd.DataFrame]:
    """Cached parquet read. Returns the SHARED cached DataFrame (do not mutate
    in place — call .copy() first if you need to modify it). None if missing."""
    p = Path(path)
    if not p.exists():
        return None
    st = p.stat()
    return _read_parquet_cached(str(p), st.st_mtime, st.st_size)


def save_parquet(df: pd.DataFrame, market: str, timeframe: str = "5min") -> Path:
    """Save DataFrame as Parquet for fast reloading."""
    _ensure_dirs()
    path = PROCESSED_DIR / f"{market}_{timeframe}.parquet"
    df.to_parquet(path, engine="pyarrow")
    logger.info(f"Saved {len(df)} candles to {path}")
    return path


def load_parquet(market: str, timeframe: str = "5min") -> Optional[pd.DataFrame]:
    """Load cached Parquet data if available (in-memory cached by file mtime).

    Returns a private copy so callers may freely mutate the result.
    """
    _ensure_dirs()
    path = PROCESSED_DIR / f"{market}_{timeframe}.parquet"
    df = read_parquet_cached(path)
    if df is not None:
        return df.copy()
    return None


def aggregate_timeframe(df: pd.DataFrame, target: str = "15min") -> pd.DataFrame:
    """Aggregate 5-min candles to 15-min (or other timeframe)."""
    agg_rules = {
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
        "volume": "sum",
    }
    cols = {k: v for k, v in agg_rules.items() if k in df.columns}
    resampled = df.resample(target).agg(cols).dropna(subset=["open"])
    return resampled


def get_available_markets() -> list[str]:
    """List markets that have cached Parquet data."""
    _ensure_dirs()
    markets = set()
    for f in PROCESSED_DIR.glob("*.parquet"):
        market = f.stem.rsplit("_", 1)[0]
        markets.add(market)
    return sorted(markets)


# Cache of merged/aggregated market data — the 5min→15min resample is costly
# and was repeated on every /api/markets call (15 markets × 2 tf).
_MARKET_DATA_CACHE: dict[str, tuple[tuple, pd.DataFrame]] = {}


def _market_files_signature(market: str, timeframe: str) -> tuple:
    """mtime signature of the parquet files that feed load_market_data — used
    to invalidate the merged-data cache when source files change."""
    tfs = {timeframe, "5min"} if timeframe == "15min" else {timeframe}
    sig = []
    for tf in sorted(tfs):
        p = PROCESSED_DIR / f"{market}_{tf}.parquet"
        sig.append(p.stat().st_mtime if p.exists() else 0.0)
    return tuple(sig)


def load_market_data(market: str, timeframe: str = "15min") -> Optional[pd.DataFrame]:
    """
    Load market data, combining all available sources for maximum history.
    For 15min: merge native M15 data with aggregated M5 data.

    Result is cached in memory (keyed by source-file mtimes) and returned as a
    private copy so callers may mutate it freely.
    """
    sig = _market_files_signature(market, timeframe)
    key = f"{market}_{timeframe}"
    cached = _MARKET_DATA_CACHE.get(key)
    if cached is not None and cached[0] == sig:
        return cached[1].copy()

    frames = []

    # Load native timeframe data
    df_native = load_parquet(market, timeframe)
    if df_native is not None:
        frames.append(df_native)

    # Also load 5min and aggregate if requesting 15min
    if timeframe == "15min":
        df_5m = load_parquet(market, "5min")
        if df_5m is not None:
            df_5m_agg = aggregate_timeframe(df_5m, "15min")
            frames.append(df_5m_agg)

    if not frames:
        return None

    if len(frames) == 1:
        combined = frames[0]
    else:
        # Merge: combine all, drop duplicates, keep most complete data
        combined = pd.concat(frames)
        combined = combined[~combined.index.duplicated(keep="last")]
        combined = combined.sort_index()
        logger.info(f"Combined {len(combined)} candles for {market} @ {timeframe}")

    _MARKET_DATA_CACHE[key] = (sig, combined)
    return combined.copy()


def fetch_yfinance_data(market: str, timeframe: str = "15min") -> Optional[pd.DataFrame]:
    """
    Fetch recent intraday data from yfinance as live fallback.
    Returns up to ~60 days of 15min data for supported markets.
    """
    ticker = YFINANCE_SYMBOLS.get(market)
    if ticker is None:
        logger.warning(f"No yfinance symbol for market '{market}'")
        return None

    try:
        import yfinance as yf
    except ImportError:
        logger.warning("yfinance not installed, skipping live data")
        return None

    yf_interval = "15m" if timeframe == "15min" else "5m"
    yf_period = "60d"

    try:
        df = yf.download(ticker, period=yf_period, interval=yf_interval, progress=False)
    except Exception as e:
        logger.warning(f"yfinance download failed for {ticker}: {e}")
        return None

    if df is None or df.empty:
        logger.warning(f"No yfinance data for {ticker} @ {yf_interval}")
        return None

    # yfinance v1.x returns MultiIndex columns for single ticker, flatten
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    df.columns = [c.lower() for c in df.columns]
    keep = [c for c in ["open", "high", "low", "close", "volume"] if c in df.columns]
    df = df[keep].copy()

    if df.index.tz is not None:
        df.index = df.index.tz_localize(None)

    df = df.dropna(subset=["open", "high", "low", "close"])

    if "volume" not in df.columns:
        df["volume"] = 0

    logger.info(f"yfinance: {len(df)} candles for {market} ({ticker}) @ {yf_interval}")
    return df


def load_market_data_with_live(
    market: str,
    timeframe: str = "15min",
    auto_update: bool = True,
) -> Optional[pd.DataFrame]:
    """
    Load market data with automatic yfinance live fallback.
    """
    df_local = load_market_data(market, timeframe)

    if not auto_update:
        return df_local

    if df_local is not None and not df_local.empty:
        last_ts = df_local.index[-1]
        last_naive = last_ts.tz_localize(None) if last_ts.tzinfo else last_ts
        age_minutes = (datetime.now() - last_naive).total_seconds() / 60
        if age_minutes < 20:
            return df_local

    df_live = fetch_yfinance_data(market, timeframe)
    if df_live is None or df_live.empty:
        return df_local

    if df_local is None or df_local.empty:
        logger.info(f"Using only yfinance data for {market} @ {timeframe}")
        return df_live

    if df_local.index.tz is not None and df_live.index.tz is None:
        df_local.index = df_local.index.tz_localize(None)
    elif df_local.index.tz is None and df_live.index.tz is not None:
        df_live.index = df_live.index.tz_localize(None)

    combined = pd.concat([df_local, df_live])
    combined = combined[~combined.index.duplicated(keep="last")]
    combined = combined.sort_index()

    new_bars = len(combined) - len(df_local)
    if new_bars > 0:
        logger.info(f"Added {new_bars} new bars from yfinance for {market} @ {timeframe}")

    return combined


def get_timeframe_daterange(market: str, timeframe: str) -> tuple[str, str] | None:
    """Return (start_date, end_date) strings for a market/timeframe combo."""
    df = load_market_data(market, timeframe)
    if df is None or df.empty:
        return None
    return (str(df.index[0].date()), str(df.index[-1].date()))
