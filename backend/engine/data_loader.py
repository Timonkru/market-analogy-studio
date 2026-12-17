"""
Data loader - parquet cache, yfinance live data
Adapted for FastAPI: no CSV upload, configurable data directory.
"""

import os
import time
import pandas as pd
import numpy as np
import pyarrow.parquet as pq
from pathlib import Path
from typing import Optional
from datetime import datetime, timedelta
from functools import lru_cache
import logging

logger = logging.getLogger(__name__)

# yfinance symbol mapping (market name -> yfinance ticker)
YFINANCE_SYMBOLS = {
    # Indices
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
# Default = data/ in the repo root (api/engine/ -> api/ -> repo). Consolidation
# 2026-07-19: the API reads the same data as the desktop app — ONE source,
# fed by the daily update_data task. Resolved independently of the CWD, because
# load_dotenv() in main.py only runs AFTER the router imports (import time!).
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
    try:
        return _read_parquet_cached(str(p), st.st_mtime, st.st_size)
    except Exception as e:
        # 2026-12-11: a truncated file (FTSE_5min.parquet, 4 bytes after an aborted
        # update) raised here and took /api/markets down with a 500, which the UI
        # reports as "Backend unreachable". One broken file must not kill the app:
        # treat it as missing; the other timeframe of that market still loads.
        logger.error(f"Unreadable parquet {p.name} ({st.st_size} bytes), treated as missing: {e}")
        return None


def save_parquet(df: pd.DataFrame, market: str, timeframe: str = "5min") -> Path:
    """Save DataFrame as Parquet for fast reloading.

    Atomic (2026-12-17): written to a temp file and renamed. Writing straight
    to the target exposed a half-written file to every concurrent reader — the
    feature build of a parallel request died on it with "Parquet magic bytes
    not found in footer" (500 on /today-features) — and closing the app during
    the write left a truncated parquet behind.
    """
    _ensure_dirs()
    path = PROCESSED_DIR / f"{market}_{timeframe}.parquet"
    tmp = path.with_suffix(".parquet.tmp")
    df.to_parquet(tmp, engine="pyarrow")
    for attempt in range(5):
        try:
            os.replace(tmp, path)
            break
        except PermissionError:
            # Windows: the target is briefly locked while another thread reads it.
            if attempt == 4:
                raise
            time.sleep(0.2)
    logger.info(f"Saved {len(df)} candles to {path}")
    return path


def merge_live_bars(df_local: pd.DataFrame, df_live: pd.DataFrame) -> pd.DataFrame:
    """Append live (yfinance) bars to the local history WITHOUT rewriting it.

    The local parquet is the canonical series (Dukascopy, fed by the daily
    update task). Live bars exist only to bridge the gap between its last bar
    and now. The old merge was `concat(...).duplicated(keep="last")` over the
    whole live frame: yfinance delivers 60 trading days, so every refresh
    replaced the canonical bars of the last 60 days with cash-index bars
    (found 2026-12-17: 59 DAX days rewritten in one refresh).

    Rule: only live bars at or after the last local timestamp are taken. "At"
    is included on purpose — the newest bar of an earlier refresh was still
    forming when it was fetched and must be replaced by its final version.
    Both frames must share the same index convention (both tz-aware or both
    naive UTC).
    """
    if df_local is None or df_local.empty:
        return df_live
    if df_live is None or df_live.empty:
        return df_local
    tail = df_live[df_live.index >= df_local.index[-1]]
    if tail.empty:
        return df_local
    combined = pd.concat([df_local, tail])
    combined = combined[~combined.index.duplicated(keep="last")]
    return combined.sort_index()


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


# ── Live-fetch throttle ──────────────────────────────────────────────────────
# The local parquet files are refreshed once per weekday (07:15 task), so
# outside that window every request sees "data older than 20 min" and would
# fire a fresh yfinance download — per market, inside the request. One stalled
# HTTP call then stalls the whole view. We remember the last attempt per
# market/timeframe and skip re-fetching within the cooldown.
YF_TIMEOUT_SECONDS = 8
YF_RETRY_COOLDOWN_SECONDS = 300
_YF_LAST_ATTEMPT: dict[str, datetime] = {}


def fetch_yfinance_data(market: str, timeframe: str = "15min") -> Optional[pd.DataFrame]:
    """
    Fetch recent intraday data from yfinance as live fallback.
    Returns up to ~60 days of 15min data for supported markets.
    """
    ticker = YFINANCE_SYMBOLS.get(market)
    if ticker is None:
        logger.warning(f"No yfinance symbol for market '{market}'")
        return None

    key = f"{market}_{timeframe}"
    last = _YF_LAST_ATTEMPT.get(key)
    if last is not None and (datetime.now() - last).total_seconds() < YF_RETRY_COOLDOWN_SECONDS:
        return None
    _YF_LAST_ATTEMPT[key] = datetime.now()

    try:
        import yfinance as yf
    except ImportError:
        logger.warning("yfinance not installed, skipping live data")
        return None

    yf_interval = "15m" if timeframe == "15min" else "5m"
    yf_period = "60d"

    try:
        df = yf.download(
            ticker,
            period=yf_period,
            interval=yf_interval,
            progress=False,
            timeout=YF_TIMEOUT_SECONDS,
        )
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

    # Contract of this function: the returned index is NAIVE UTC.
    # yfinance (1.x) returns intraday bars in the EXCHANGE timezone (^GDAXI:
    # Europe/Berlin). The old code only dropped the tz, so Berlin wall-clock
    # time was later stamped as UTC: every live bar landed 1 h (winter) / 2 h
    # (summer) late, the 09:00 session-open bar did not exist, and the feature
    # build no longer recognised those days as trading days (found 2026-12-17:
    # "last trading day" stuck on 15.12. with data through 17.12.).
    if df.index.tz is not None:
        df.index = df.index.tz_convert("UTC").tz_localize(None)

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
        # Bars are stored in UTC — compare against UTC now, not the local
        # clock (that overstated the age by the UTC offset).
        last_utc = last_ts.tz_convert("UTC") if last_ts.tzinfo else last_ts.tz_localize("UTC")
        age_minutes = (pd.Timestamp.now(tz="UTC") - last_utc).total_seconds() / 60
        if age_minutes < 20:
            return df_local

    df_live = fetch_yfinance_data(market, timeframe)
    if df_live is None or df_live.empty:
        return df_local

    if df_local is None or df_local.empty:
        logger.info(f"Using only yfinance data for {market} @ {timeframe}")
        return df_live

    # fetch_yfinance_data returns naive UTC; bring the local side to the same
    # convention (tz_convert first, so a non-UTC local index cannot shift).
    if df_local.index.tz is not None:
        df_local.index = df_local.index.tz_convert("UTC").tz_localize(None)

    # Live bars only bridge the gap after the last local bar (merge_live_bars).
    combined = merge_live_bars(df_local, df_live)

    new_bars = len(combined) - len(df_local)
    if new_bars > 0:
        logger.info(f"Added {new_bars} new bars from yfinance for {market} @ {timeframe}")

    return combined


def _parquet_index_range(path: Path) -> tuple[pd.Timestamp, pd.Timestamp] | None:
    """First/last index timestamp of a parquet file, read from the row-group
    statistics in the footer — WITHOUT decoding any data.

    /api/markets needs nothing but these two timestamps per file. Loading the
    frames for that meant reading ~458 MB across 16 markets × 2 timeframes on
    every cold call (measured 53 s, blocking the whole API). The footer path
    measures 0.11 s for all 32 files and returns identical dates.
    """
    if not path.exists():
        return None
    try:
        pf = pq.ParquetFile(path)
        index_cols = (pf.schema_arrow.pandas_metadata or {}).get("index_columns") or []
        index_col = next((c for c in index_cols if isinstance(c, str)), None)
        if index_col is None:
            return None

        md = pf.metadata
        names = [md.row_group(0).column(i).path_in_schema for i in range(md.num_columns)]
        if index_col not in names:
            return None
        col_idx = names.index(index_col)

        lo = hi = None
        for g in range(md.num_row_groups):
            stats = md.row_group(g).column(col_idx).statistics
            if stats is None or not stats.has_min_max:
                return None  # no usable statistics -> caller falls back
            lo = stats.min if lo is None or stats.min < lo else lo
            hi = stats.max if hi is None or stats.max > hi else hi
        if lo is None or hi is None:
            return None
        return (pd.Timestamp(lo), pd.Timestamp(hi))
    except Exception as e:
        logger.warning(f"Parquet footer read failed for {path.name}: {e}")
        return None


def get_timeframe_daterange(market: str, timeframe: str) -> tuple[str, str] | None:
    """Return (start_date, end_date) strings for a market/timeframe combo."""
    _ensure_dirs()

    # 15min data is merged from the native M15 file plus aggregated M5, so the
    # range is the union of both sources — same semantics as load_market_data.
    sources = [timeframe, "5min"] if timeframe == "15min" else [timeframe]

    lo = hi = None
    footer_ok = False
    for tf in dict.fromkeys(sources):
        rng = _parquet_index_range(PROCESSED_DIR / f"{market}_{tf}.parquet")
        if rng is None:
            continue
        footer_ok = True
        lo = rng[0] if lo is None or rng[0] < lo else lo
        hi = rng[1] if hi is None or rng[1] > hi else hi

    if footer_ok and lo is not None and hi is not None:
        return (str(lo.date()), str(hi.date()))

    # Fallback: no statistics in the footer — pay for the full load.
    df = load_market_data(market, timeframe)
    if df is None or df.empty:
        return None
    return (str(df.index[0].date()), str(df.index[-1].date()))
