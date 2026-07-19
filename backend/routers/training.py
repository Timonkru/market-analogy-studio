"""
Training router — eye trainer (access point 4 of the UI_SPEC).

QUESTION: play a historical day hidden (up to the end of the 7th 15min candle),
the user decides long/short/chop, resolution with archetype + the actual
outcome.

Test truth = 15min port of the mechanical 3-class definition from
KasseRL/tages_atlas_build.py v2:
  LONG  = CLV >= 0.62 AND (high after the 2nd close > 2nd high OR
          high after the 7th close > 7th high)
  SHORT = CLV <= 0.38 AND (mirrored, with lows)
  CHOP  = otherwise.
Base rates are delivered along with it (honest benchmark: "always chop" is the
comparison line). Caveats: ONE mechanical definition of "how the day ended",
no setup R; 15min port instead of the original M5 (same thresholds).
"""

import logging
import random

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException, Query

from engine import setup_search as ss
from engine.feature_extractor import MARKET_CFG, localize
from schemas.responses import AnchorWindow, OHLCCandle, TrainingBaseRates, TrainingRoundResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["training"], prefix="/training")

CUT = 7           # end of the 7th 15min candle
MIN_BARS = 13     # like the day atlas: enough remaining horizon, else not a test day

# Base-rate cache per market: (parquet_len, rates)
_BASE_RATES_CACHE: dict = {}


def _classify(h: np.ndarray, l: np.ndarray, o: np.ndarray, c: np.ndarray) -> str | None:
    """Test truth of a session day from 15min arrays. None = not testable."""
    nb = len(c)
    if nb < MIN_BARS:
        return None
    H, L = float(h.max()), float(l.min())
    rng = H - L
    if rng <= 0:
        return None
    clv = (float(c[-1]) - L) / rng
    r2h, r2l = float(h[1]), float(l[1])
    r7h, r7l = float(h[6]), float(l[6])
    brk_up = bool(h[2:].max() > r2h or h[7:].max() > r7h)
    brk_dn = bool(l[2:].min() < r2l or l[7:].min() < r7l)
    if clv >= 0.62 and brk_up:
        return "L"
    if clv <= 0.38 and brk_dn:
        return "S"
    return "C"


def _onr_candles(market: str, date_iso: str, prev_date_iso: str | None) -> list[dict]:
    """Overnight candles (ONR window: prev session_close -> today's open)
    from the 15min parquet, in the window of the feature definition (MARKET_CFG)."""
    cfg = MARKET_CFG.get(market)
    if cfg is None or prev_date_iso is None:
        return []
    df = ss.read_parquet_cached(ss.PROCESSED_DIR / f"{market}_15min.parquet")
    if df is None or df.empty:
        return []
    loc = df.tz_convert(cfg["tz"])
    onr_start = localize(prev_date_iso, *cfg["onr_prev"], loc.index.tz)
    end_offset = cfg.get("onr_end_offset", 0)
    onr_end_date = prev_date_iso if end_offset == -1 else date_iso
    onr_end = localize(onr_end_date, *cfg["onr_today"], loc.index.tz)
    if pd.isna(onr_start) or pd.isna(onr_end) or onr_end <= onr_start:
        return []
    win = loc.loc[(loc.index >= onr_start) & (loc.index < onr_end)]
    return [
        {
            "timestamp": ts.isoformat(),
            "open": float(r["open"]),
            "high": float(r["high"]),
            "low": float(r["low"]),
            "close": float(r["close"]),
            "volume": float(r.get("volume", 0.0)),
        }
        for ts, r in win.iterrows()
    ]


def _base_rates(market: str, years: float = 0) -> TrainingBaseRates:
    """Class distribution in the DRAWN period (the benchmark has to match the
    sampling space), cached per (parquet state, period)."""
    df = ss.read_parquet_cached(ss.PROCESSED_DIR / f"{market}_15min.parquet")
    sess = ss.MARKET_SESSION.get(market)
    if df is None or df.empty or sess is None:
        raise HTTPException(status_code=404, detail=f"No data for {market}")

    key = (len(df), years)
    cache_key = (market, years)
    hit = _BASE_RATES_CACHE.get(cache_key)
    if hit and hit[0] == key:
        return hit[1]

    if years > 0:
        cutoff = df.index.max() - pd.Timedelta(days=int(years * 365.25))
        df = df[df.index >= cutoff]

    loc = df.tz_convert(sess["tz"])
    t = loc.index
    start_min = sess["start"][0] * 60 + sess["start"][1]
    end_min = sess["end"][0] * 60 + sess["end"][1]
    mins = t.hour * 60 + t.minute
    mask = (mins >= start_min) & (mins < end_min) & (t.dayofweek < 5)
    day_df = loc.loc[mask]

    counts = {"L": 0, "S": 0, "C": 0}
    for _, g in day_df.groupby(day_df.index.date):
        truth = _classify(g["high"].values, g["low"].values, g["open"].values, g["close"].values)
        if truth:
            counts[truth] += 1
    n = sum(counts.values())
    rates = TrainingBaseRates(
        n=n,
        long_n=counts["L"],
        short_n=counts["S"],
        chop_n=counts["C"],
        long_pct=round(100 * counts["L"] / max(n, 1), 1),
        short_pct=round(100 * counts["S"] / max(n, 1), 1),
        chop_pct=round(100 * counts["C"] / max(n, 1), 1),
    )
    _BASE_RATES_CACHE[cache_key] = (key, rates)
    return rates


@router.get("/round", response_model=TrainingRoundResponse)
async def training_round(
    market: str = Query(..., description="Market ID, e.g. DAX"),
    years: float = Query(
        0,
        ge=0,
        le=30,
        description="Only draw days from the last N years (0 = whole corpus). "
        "Timon's point 2026-07-19: old price levels do not train the eye.",
    ),
):
    """Random testable day (uniform over the period) + test truth."""
    try:
        fdf = ss.load_daily_features(market)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"No daily features for {market}")

    if years > 0 and len(fdf) > 0:
        # Cut relative to the MOST RECENT data point, not to "today" — otherwise
        # the period would be silently empty when the data is stale.
        cutoff = fdf.index.max() - pd.Timedelta(days=int(years * 365.25))
        fdf = fdf[fdf.index >= cutoff]

    dates = [d for d in fdf.index if not pd.isna(fdf.loc[d].get("day_open"))]
    if len(dates) < 30:
        raise HTTPException(
            status_code=400,
            detail=f"Too few trading days in the selected period ({len(dates)})",
        )

    # Up to 12 attempts to draw a testable day (short sessions dropped)
    for _ in range(12):
        d = random.choice(dates)
        date_iso = d.strftime("%Y-%m-%d")
        candles = ss.load_session_candles(market, date_iso, timeframe="15min")
        if len(candles) < MIN_BARS:
            continue
        h = np.array([c["high"] for c in candles])
        l = np.array([c["low"] for c in candles])
        o = np.array([c["open"] for c in candles])
        c_ = np.array([c["close"] for c in candles])
        truth = _classify(h, l, o, c_)
        if truth is None:
            continue

        row = fdf.loc[d]
        arch = row.get("archetype")
        # Day % from the DISPLAYED session candles — has to match the chart and
        # the test truth (feature day_close ends earlier, 17:30 vs 22:00)
        chg = float((c_[-1] - o[0]) / o[0] * 100) if o[0] != 0 else None
        gap = row.get("gap_direction")
        events = row.get("events_today")

        def _fnum(key: str):
            v = row.get(key)
            if v is None or pd.isna(v):
                return None
            return float(v)

        idx_sorted = fdf.sort_index().index
        pos = int(idx_sorted.get_indexer([d])[0])
        prev_iso = idx_sorted[pos - 1].strftime("%Y-%m-%d") if pos > 0 else None

        return TrainingRoundResponse(
            market=market,
            date=date_iso,
            weekday=int(row.get("weekday", d.weekday())),
            candles=[OHLCCandle(**c) for c in candles],
            onr_candles=[OHLCCandle(**c) for c in _onr_candles(market, date_iso, prev_iso)],
            onr_high=_fnum("onr_high"),
            onr_low=_fnum("onr_low"),
            anchor_windows=[AnchorWindow(**a) for a in ss.compute_anchor_windows(market, date_iso, timeframe="15min")],
            cut_index=CUT,
            truth=truth,
            archetype=str(arch) if arch is not None and not (isinstance(arch, float) and pd.isna(arch)) else None,
            day_change_pct=round(chg, 4) if chg is not None else None,
            gap_direction=str(gap) if gap is not None and not pd.isna(gap) else "No Data",
            events_today=str(events) if events is not None and not (isinstance(events, float) and pd.isna(events)) else "None",
            base_rates=_base_rates(market, years),
        )

    raise HTTPException(status_code=500, detail="No testable day found (12 attempts)")
