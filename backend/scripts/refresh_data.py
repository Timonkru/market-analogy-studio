"""
Refresh local Parquet caches from yfinance live data.

Pulls the most recent ~60 days for each market & timeframe, merges with
existing Parquet history, and writes back. Then deletes daily-features so they
get rebuilt on next API request.

Run:
    python scripts/refresh_data.py            # all markets
    python scripts/refresh_data.py DAX NQ     # specific markets
"""

import sys
from pathlib import Path

# Allow running this script from project root
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import logging
import pandas as pd

from engine.data_loader import (
    fetch_yfinance_data,
    load_parquet,
    save_parquet,
    YFINANCE_SYMBOLS,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("refresh")


FEATURES_DIR = ROOT / "data" / "features"


def refresh_one(market: str, timeframe: str) -> tuple[int, str | None]:
    """Returns (new_bars_added, latest_date_iso) or (0, None) on failure."""
    df_live = fetch_yfinance_data(market, timeframe)
    if df_live is None or df_live.empty:
        return 0, None

    df_local = load_parquet(market, timeframe)

    # Match timezone of existing parquet (UTC-aware)
    if df_local is not None and not df_local.empty and df_local.index.tz is not None:
        target_tz = df_local.index.tz
        if df_live.index.tz is None:
            # yfinance returns UTC-naive — localize to UTC
            df_live.index = df_live.index.tz_localize("UTC")
        df_live.index = df_live.index.tz_convert(target_tz)

    if df_local is None or df_local.empty:
        save_parquet(df_live, market, timeframe)
        return len(df_live), str(df_live.index[-1].date())

    combined = pd.concat([df_local, df_live])
    combined = combined[~combined.index.duplicated(keep="last")]
    combined = combined.sort_index()

    new_bars = len(combined) - len(df_local)
    save_parquet(combined, market, timeframe)
    return new_bars, str(combined.index[-1].date())


def refresh_market(market: str) -> dict:
    """Refresh both timeframes for a market and clear its features cache."""
    out = {"market": market, "tf": {}}

    for tf in ("5min", "15min"):
        try:
            n, last = refresh_one(market, tf)
            out["tf"][tf] = {"new_bars": n, "latest": last}
            logger.info(f"[{market}@{tf}] +{n} bars, latest={last}")
        except Exception as e:
            logger.error(f"[{market}@{tf}] failed: {e}")
            out["tf"][tf] = {"new_bars": 0, "latest": None, "error": str(e)}

    # Invalidate features cache so it rebuilds on next API request
    feat_path = FEATURES_DIR / f"{market}_daily.parquet"
    if feat_path.exists():
        feat_path.unlink()
        out["features_cleared"] = True
        logger.info(f"[{market}] cleared daily features cache")
    else:
        out["features_cleared"] = False

    return out


def main():
    markets = sys.argv[1:] if len(sys.argv) > 1 else list(YFINANCE_SYMBOLS.keys())
    print(f"Refreshing {len(markets)} markets: {', '.join(markets)}")

    results = []
    for m in markets:
        if m not in YFINANCE_SYMBOLS:
            logger.warning(f"Skipping {m} — no yfinance symbol")
            continue
        results.append(refresh_market(m))

    print("\n=== Summary ===")
    for r in results:
        latest_15 = r["tf"].get("15min", {}).get("latest")
        new_15 = r["tf"].get("15min", {}).get("new_bars", 0)
        print(f"  {r['market']:8s}  15min: +{new_15:4d} bars, latest={latest_15}")


if __name__ == "__main__":
    main()
