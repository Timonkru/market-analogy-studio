"""
Auto-refresh logic for market data.

When a Today-Features request comes in for a market whose Parquet is older than
`MAX_STALE_MINUTES`, we pull fresh yfinance data, merge into the parquet, and
invalidate the daily-features cache so it gets rebuilt on the next request.

In-memory rate-limit: we never attempt to refresh the same market more than
once per `MIN_REFRESH_INTERVAL_SEC` (regardless of success), to protect yfinance
from being hammered and to keep request latency bounded.
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path

import pandas as pd

from engine.data_loader import (
    fetch_yfinance_data,
    load_parquet,
    save_parquet,
    YFINANCE_SYMBOLS,
)

logger = logging.getLogger(__name__)

DATA_DIR = Path(os.getenv("DATA_DIR", str(Path(__file__).parent.parent / "data")))
PROCESSED_DIR = DATA_DIR / "processed"
FEATURES_DIR = DATA_DIR / "features"

# Refresh thresholds
MAX_STALE_MINUTES = 15           # data older than this triggers a refresh attempt
MIN_REFRESH_INTERVAL_SEC = 60    # rate-limit: never refresh more than once per minute per market

# In-memory state: market -> unix timestamp of last refresh attempt (success or fail)
_last_refresh_ts: dict[str, float] = {}

# Markets whose daily features no longer match the parquet. Consumed (and
# cleared) by routers.setup_search._ensure_features_built, which owns the
# rebuild and the lock around it.
_stale_features: set[str] = set()


def mark_features_stale(market: str) -> None:
    _stale_features.add(market)


def features_are_stale(market: str) -> bool:
    return market in _stale_features


def clear_features_stale(market: str) -> None:
    _stale_features.discard(market)


def _data_age_minutes(market: str, timeframe: str = "15min") -> float | None:
    """Return age of the latest bar in the local parquet (in minutes), or None."""
    df = load_parquet(market, timeframe)
    if df is None or df.empty:
        return None
    last_ts = df.index[-1]
    last_naive = last_ts.tz_localize(None) if hasattr(last_ts, "tz") and last_ts.tz else last_ts
    age_sec = (pd.Timestamp.now() - last_naive).total_seconds()
    return age_sec / 60


def _merge_and_save(market: str, timeframe: str, df_live: pd.DataFrame) -> int:
    """Merge live bars into the parquet, return number of NEW bars added."""
    df_local = load_parquet(market, timeframe)

    # Match local TZ
    if df_local is not None and not df_local.empty and df_local.index.tz is not None:
        target_tz = df_local.index.tz
        if df_live.index.tz is None:
            df_live.index = df_live.index.tz_localize("UTC")
        df_live.index = df_live.index.tz_convert(target_tz)

    if df_local is None or df_local.empty:
        save_parquet(df_live, market, timeframe)
        return len(df_live)

    combined = pd.concat([df_local, df_live])
    combined = combined[~combined.index.duplicated(keep="last")]
    combined = combined.sort_index()

    new_bars = len(combined) - len(df_local)
    if new_bars > 0:
        save_parquet(combined, market, timeframe)
    return new_bars


def refresh_market_if_stale(market: str) -> bool:
    """Refresh `market`'s parquets from yfinance if the last bar is older than
    MAX_STALE_MINUTES. Rate-limited to MIN_REFRESH_INTERVAL_SEC.

    Returns True if a refresh ran (regardless of how many bars were added).
    Side-effect: invalidates the daily-features parquet if any new bars were
    added (next API request will rebuild it).
    """
    if market not in YFINANCE_SYMBOLS:
        return False

    # Rate-limit
    now = time.time()
    last = _last_refresh_ts.get(market, 0)
    if now - last < MIN_REFRESH_INTERVAL_SEC:
        return False

    # Stale check (use 15min as the proxy)
    age = _data_age_minutes(market, "15min")
    if age is not None and age < MAX_STALE_MINUTES:
        return False  # fresh enough

    _last_refresh_ts[market] = now
    logger.info(f"[{market}] data age={age:.1f}min - attempting yfinance refresh")

    total_new = 0
    for tf in ("5min", "15min"):
        try:
            df_live = fetch_yfinance_data(market, tf)
            if df_live is None or df_live.empty:
                continue
            n_new = _merge_and_save(market, tf, df_live)
            total_new += n_new
            logger.info(f"[{market}@{tf}] +{n_new} new bars")
        except Exception as e:
            logger.warning(f"[{market}@{tf}] refresh failed: {e}")

    # Mark features stale if we added new bars. We deliberately do NOT delete
    # the parquet: the rebuild takes ~40s, and during that window every reader
    # (atlas, training, archetype badges) found no file at all — a hard failure
    # for a cache miss. The stale file stays readable and is swapped out
    # atomically once the rebuild finishes.
    if total_new > 0:
        mark_features_stale(market)
        logger.info(f"[{market}] marked features stale (rebuild on next access)")

    return True
