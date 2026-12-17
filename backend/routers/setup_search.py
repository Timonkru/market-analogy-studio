"""
Setup-Search router — endpoints for the chip-based setup filtering engine.

Endpoints (all behind /api):
  GET  /setup-search/anchors    — anchors + predicates available for a market
  POST /setup-search/filter     — apply chips + global filters, return matches
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, HTTPException, Query

from engine import setup_search as ss
from engine import feature_extractor as fe
from engine import auto_refresh as ar
from engine import build_progress as bp
from schemas.requests import SetupSearchRequest
from schemas.responses import (
    AnchorOption,
    AnchorWindow,
    ChipSuggestion,
    ConditionalRow,
    DayContextResponse,
    ExtraMarketSnapshot,
    MatchingDay,
    BothPair,
    BothSection,
    OutcomeBin,
    PredicateOption,
    ReadyAnchor,
    SecondaryResult,
    SetupSearchAnchorsResponse,
    SetupSearchProjection,
    SetupSearchResponse,
    OHLCCandle,
    TodayFeaturesResponse,
    YesterdaySummary,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["setup-search"], prefix="/setup-search")


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────
# One lock per market around the ~40s feature build. Handlers run in a
# threadpool, so without it every concurrent request for a cold market started
# its own rebuild — the same work N times, all writing the same file.
_build_locks: dict[str, threading.Lock] = {}
_build_locks_guard = threading.Lock()


def _build_lock(market: str) -> threading.Lock:
    with _build_locks_guard:
        return _build_locks.setdefault(market, threading.Lock())


# A file rebuilt less than this many seconds ago is served even if the stale
# flag is set again. Without it, auto-refresh (which merges live bars every
# few minutes and re-flags the market) chained one full rebuild into the next
# — from the outside it looked like every page reload restarted the build
# from zero (Timon 2026-07-23). A few minutes of feature lag is the price,
# and the daily features barely move within a session anyway.
_REBUILD_DEBOUNCE_S = 15 * 60


def _older_than_candles(market: str, path: Path) -> bool:
    """True if a candle parquet of the market was written after the features.

    The stale flag of auto_refresh lives in memory only. When the app is
    closed between a refresh and the rebuild it triggered (2026-12-17: the
    window was closed mid-build), the flag is gone on the next start and the
    features silently stay one refresh behind. The file times do not forget.
    """
    built = path.stat().st_mtime
    for tf in ("5min", "15min"):
        src = ss.PROCESSED_DIR / f"{market}_{tf}.parquet"
        if src.exists() and src.stat().st_mtime > built:
            return True
    return False


def _fresh_or_current(market: str, path: Path) -> bool:
    if not path.exists():
        return False
    if not ar.features_are_stale(market) and not _older_than_candles(market, path):
        return True
    return (time.time() - path.stat().st_mtime) < _REBUILD_DEBOUNCE_S


def _ensure_features_built(market: str) -> Path:
    """Return path to {market}_daily.parquet; build it if missing or stale.

    A stale file (auto-refresh pulled new bars) is still served to readers
    until the rebuild has produced its replacement — see auto_refresh.
    """
    path = ss.FEATURES_DIR / f"{market}_daily.parquet"
    if _fresh_or_current(market, path):
        return path

    with _build_lock(market):
        # Another thread may have finished the rebuild while we waited.
        if _fresh_or_current(market, path):
            return path
        logger.info(f"Building daily features for {market}...")
        try:
            fe.build_features(market)
        finally:
            # Success clears itself inside build_features; this catches the
            # failure path so no stale "building" entry survives a crash.
            bp.finish(market)
        if not path.exists():
            raise HTTPException(status_code=500, detail=f"Failed to build features for {market}")
        ar.clear_features_stale(market)
    return path


def _row_to_matching_day(date: pd.Timestamp, row: pd.Series, candles: list[dict]) -> MatchingDay:
    """Convert one features row to a MatchingDay response."""
    def _f(key: str) -> float | None:
        v = row.get(key)
        if v is None or pd.isna(v):
            return None
        try:
            fv = float(v)
        except (TypeError, ValueError):
            return None
        # Filter out NaN/Inf to keep response JSON-compliant
        import math as _math
        if _math.isnan(fv) or _math.isinf(fv):
            return None
        return fv

    def _b(key: str) -> bool | None:
        v = row.get(key)
        if v is None or pd.isna(v):
            return None
        return bool(v)

    def _s(key: str, default: str = "None") -> str:
        v = row.get(key)
        if v is None or (isinstance(v, float) and pd.isna(v)):
            return default
        return str(v)

    def _i(key: str, default: int = 999) -> int:
        v = row.get(key)
        if v is None or pd.isna(v):
            return default
        return int(v)

    return MatchingDay(
        date=date.strftime("%Y-%m-%d"),
        weekday=int(row.get("weekday", 0)),
        day_open=_f("day_open"),
        day_high=_f("day_high"),
        day_low=_f("day_low"),
        day_close=_f("day_close"),
        day_range=_f("day_range"),
        day_bullish=_b("day_bullish"),
        gap_pct=_f("gap_pct"),
        gap_direction=_s("gap_direction", "No Data"),
        events_today=_s("events_today", "None"),
        prev_event=_s("prev_event", "None"),
        prev_event_days=_i("prev_event_days"),
        next_event=_s("next_event", "None"),
        next_event_days=_i("next_event_days"),
        onr_high=_f("onr_high"),
        onr_low=_f("onr_low"),
        archetype=(lambda v: None if v in ("None", "nan", "") else v)(_s("archetype", "None")),
        day_close_above_onr=_b("day_close_above_onr"),
        day_close_below_onr=_b("day_close_below_onr"),
        day_close_inside_onr=_b("day_close_inside_onr"),
        candles=[OHLCCandle(**c) for c in candles],
        match_rank=None,
        yesterday_similarity=None,
    )


# ─────────────────────────────────────────────────────────────────────────────
# GET /setup-search/build-status — progress of a running cold feature build
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/build-status")
def build_status(
    market: str = Query(..., description="Market ID, e.g. DAX"),
):
    """Progress of a running daily-feature build for this market.

    The cold build blocks the data endpoints for 20-240s; the frontend polls
    this while waiting so the user sees a real bar + ETA instead of a blank
    pane (Timon 2026-07-23). Cheap: reads an in-memory dict, no data access.
    """
    s = bp.get(market)
    if s is None:
        return {"building": False}
    return {"building": True, **s}


# ─────────────────────────────────────────────────────────────────────────────
# GET /setup-search/anchors
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/anchors", response_model=SetupSearchAnchorsResponse)
def get_anchors(
    market: str = Query(..., description="Market ID, e.g. DAX"),
):
    """Return available anchors + predicate options for a given market."""
    if market not in ss.MARKET_ANCHORS:
        raise HTTPException(status_code=404, detail=f"Unknown market: {market}")

    _ensure_features_built(market)
    df = ss.load_daily_features(market)

    # Build anchor list for this market
    anchors = [
        AnchorOption(key=k, label=lbl, description=desc)
        for (k, lbl, desc) in ss.MARKET_ANCHORS[market]
    ]

    # Anchor predicates: only those whose column exists for any anchor
    anchor_pred_ids: set[str] = set()
    for k, *_ in ss.MARKET_ANCHORS[market]:
        anchor_pred_ids.update(ss.valid_anchor_predicates(df, k))
    anchor_preds = [
        PredicateOption(id=p, label=ss.ANCHOR_PREDS[p]["label"], scope="anchor")
        for p in sorted(anchor_pred_ids)
    ]

    # Day predicates
    day_pred_ids = ss.valid_day_predicates(df)
    day_preds = [
        PredicateOption(id=p, label=ss.DAY_PREDS[p]["label"], scope="day")
        for p in day_pred_ids
    ]

    return SetupSearchAnchorsResponse(
        market=market,
        anchors=anchors,
        anchor_predicates=anchor_preds,
        day_predicates=day_preds,
        available_events=ss.EVENT_FLAGS,
        gap_threshold_pct=fe.gap_threshold(market),
        big_gap_threshold_pct=fe.BIG_GAP_THRESHOLD_PCT,
    )


def _build_day(market: str, date: pd.Timestamp, row: pd.Series) -> MatchingDay:
    """MatchingDay incl. candles, anchor windows, counts and labels — the
    common construction for primary, secondary and pair days."""
    date_iso = date.strftime("%Y-%m-%d")
    candles = ss.load_session_candles(market, date_iso, timeframe="15min")
    md = _row_to_matching_day(date, row, candles)
    md.anchor_windows = [
        AnchorWindow(**a) for a in ss.compute_anchor_windows(market, date_iso, timeframe="15min")
    ]
    counts = ss.count_session_candles(market, date_iso, timeframe="15min")
    md.eu_candles = counts.get("eu", 0)
    md.us_candles = counts.get("us", 0)
    md.candle_labels = ss.compute_candle_labels(market, candles, date_iso)
    return md


def _projection_model(p: dict) -> SetupSearchProjection | None:
    """dict from ss.compute_projection → response model (None if empty)."""
    if not p or p.get("count", 0) <= 0:
        return None

    def _bin_to_model(b: dict | None) -> OutcomeBin | None:
        return OutcomeBin(**b) if b else None

    return SetupSearchProjection(
        count=int(p["count"]),
        bullish_pct=float(p["bullish_pct"]),
        bearish_pct=float(p["bearish_pct"]),
        range_pct=float(p["range_pct"]),
        avg_change_pct=float(p["avg_change_pct"]),
        median_change_pct=float(p["median_change_pct"]),
        avg_range_pct=float(p["avg_range_pct"]),
        avg_gap_pct=float(p["avg_gap_pct"]),
        best_change_pct=float(p["best_change_pct"]),
        worst_change_pct=float(p["worst_change_pct"]),
        std_change_pct=float(p["std_change_pct"]),
        bull=_bin_to_model(p.get("bull")),
        bear=_bin_to_model(p.get("bear")),
        range_bin=_bin_to_model(p.get("range_bin")),
    )


# Pair cards carry TWO candle sets each; cap so the payload stays sane.
_BOTH_PAIR_CAP = 60


# ─────────────────────────────────────────────────────────────────────────────
# POST /setup-search/filter
# ─────────────────────────────────────────────────────────────────────────────
@router.post("/filter", response_model=SetupSearchResponse)
def filter_setups(
    req: SetupSearchRequest,
):
    """Apply chips + global filters, return matching days + outcome projection."""
    if req.market not in ss.MARKET_ANCHORS:
        raise HTTPException(status_code=404, detail=f"Unknown market: {req.market}")

    _ensure_features_built(req.market)
    df = ss.load_daily_features(req.market)

    # Period restriction (Timon 2026-07-22), same selector as today/training.
    # Cut relative to the MOST RECENT data point, not to the server's "today" —
    # with stale data the window would otherwise come out silently empty.
    # Applied BEFORE n_total: the base rate has to refer to the period actually
    # searched, otherwise "X of Y days" compares against a corpus nobody
    # searched (same reasoning as the training base rates).
    corpus_from = None
    if req.years > 0 and len(df) > 0:
        cutoff = df.index.max() - pd.Timedelta(days=req.years * 365.25)
        df = df[df.index >= cutoff]
    if len(df) > 0:
        corpus_from = df.index.min().strftime("%Y-%m-%d")

    n_total = len(df)

    # Apply chips
    chips = [c.model_dump() for c in req.chips]
    filtered = ss.apply_chips(df, chips)

    # Archetype filter (atlas cohort → setup search cross-link)
    if req.archetypes and "archetype" in filtered.columns:
        filtered = filtered[filtered["archetype"].isin(req.archetypes)]

    # Apply global filters
    filtered = ss.apply_global_filters(
        filtered,
        date_from=req.date_from,
        date_to=req.date_to,
        weekdays=req.weekdays,
        gap=req.gap,
        events=req.events,
        event_proximity=req.event_proximity,
    )

    # ─── Cross-market AND-intersection ────────────────────────────────
    # If the user added extra markets, intersect by date with each one.
    extra_market_dfs: dict[str, pd.DataFrame] = {}
    if req.extra_markets:
        for extra in req.extra_markets:
            if extra.market == req.market or extra.market not in ss.MARKET_ANCHORS:
                continue
            try:
                _ensure_features_built(extra.market)
                extra_df = ss.load_daily_features(extra.market)
                extra_chips = [c.model_dump() for c in extra.chips]
                extra_filtered = ss.apply_chips(extra_df, extra_chips)
                # Keep only primary matches whose date is also in extra_filtered
                common_dates = filtered.index.intersection(extra_filtered.index)
                filtered = filtered.loc[common_dates]
                extra_market_dfs[extra.market] = extra_df
                logger.info(
                    f"Extra market {extra.market}: {len(extra_filtered)} matches "
                    f"→ intersect = {len(common_dates)} days"
                )
            except Exception as e:
                logger.warning(f"Extra market {extra.market} failed: {e}")

    # Exclude TODAY from matches only when today's data is actually for today's date.
    # Today is the day we're forecasting, not a historical sample.
    # Yesterday stays in — it's a valid completed historical example.
    if req.rank_by_yesterday and len(df) >= 1:
        from datetime import datetime
        sorted_idx = df.sort_index().index
        last_idx = sorted_idx[-1]
        last_date = last_idx.date() if hasattr(last_idx, "date") else last_idx
        server_today = datetime.now().date()
        if last_date == server_today:
            filtered = filtered.drop(index=[last_idx], errors="ignore")

    n_matches = len(filtered)

    # Optional re-rank by yesterday-similarity → top picks
    rank_info: dict = {}
    if req.rank_by_yesterday and n_matches >= 1 and len(df) >= 2:
        yesterday_idx = df.sort_index().index[-2]  # "yesterday" = second-to-last
        filtered, rank_info = ss.rerank_by_yesterday(
            filtered, df, yesterday_idx, top_n=req.top_matches
        )

    # Cap output for payload size (with offset for loading more)
    capped = filtered.iloc[req.offset : req.offset + req.max_results]

    # Convert to MatchingDay (with candle data + anchor windows + counts + labels)
    days: list[MatchingDay] = []
    for date, row in capped.iterrows():
        date_iso = date.strftime("%Y-%m-%d")
        candles = ss.load_session_candles(req.market, date_iso, timeframe="15min")
        anchors = ss.compute_anchor_windows(req.market, date_iso, timeframe="15min")
        counts = ss.count_session_candles(req.market, date_iso, timeframe="15min")
        labels = ss.compute_candle_labels(req.market, candles, date_iso)
        md = _row_to_matching_day(date, row, candles)
        md.anchor_windows = [AnchorWindow(**a) for a in anchors]
        md.eu_candles = counts.get("eu", 0)
        md.us_candles = counts.get("us", 0)
        md.candle_labels = labels
        info = rank_info.get(date)
        if info:
            md.match_rank = info.get("rank")
            md.yesterday_similarity = info.get("similarity")

        # Cross-market snapshots
        for extra_market, extra_df in extra_market_dfs.items():
            if date not in extra_df.index:
                continue
            extra_row = extra_df.loc[date]
            extra_candles = ss.load_session_candles(extra_market, date_iso, timeframe="15min")
            ex_open = extra_row.get("day_open")
            ex_close = extra_row.get("day_close")
            ex_high = extra_row.get("day_high")
            ex_low = extra_row.get("day_low")
            change_pct = None
            range_pct = None
            if ex_open is not None and not pd.isna(ex_open) and ex_open != 0:
                if ex_close is not None and not pd.isna(ex_close):
                    change_pct = float((ex_close - ex_open) / ex_open * 100)
                if ex_high is not None and ex_low is not None and not pd.isna(ex_high) and not pd.isna(ex_low):
                    range_pct = float((ex_high - ex_low) / ex_open * 100)
            md.extra_markets[extra_market] = ExtraMarketSnapshot(
                day_bullish=bool(extra_row.get("day_bullish")) if not pd.isna(extra_row.get("day_bullish")) else None,
                day_open=float(ex_open) if ex_open is not None and not pd.isna(ex_open) else None,
                day_close=float(ex_close) if ex_close is not None and not pd.isna(ex_close) else None,
                day_change_pct=change_pct,
                day_range_pct=range_pct,
                gap_direction=str(extra_row.get("gap_direction")) if extra_row.get("gap_direction") is not None and not pd.isna(extra_row.get("gap_direction")) else "No Data",
                candles=[OHLCCandle(**c) for c in extra_candles],
            )
        days.append(md)

    # Projection (follow-up day outcomes)
    projection: SetupSearchProjection | None = None
    if req.include_projection and n_matches > 0:
        projection = _projection_model(ss.compute_projection(filtered, df))

    # Conditional analysis
    cond = ss.compute_conditional(filtered)
    by_gap = [ConditionalRow(**r) for r in cond.get("by_gap", [])]
    by_event = [ConditionalRow(**r) for r in cond.get("by_event", [])]

    # ─── Second market panel (Timon 2026-07-23) ──────────────────────
    # Three result sets: primary alone (above, deliberately NOT narrowed),
    # secondary alone, and the matching-days intersection with paired days.
    # Day-local conditions (chips, gap, archetypes) come from req.second;
    # calendar-global filters (period, weekdays, events) apply to both.
    secondary_result: SecondaryResult | None = None
    both_section: BothSection | None = None
    if (
        req.second is not None
        and req.second.market != req.market
        and req.second.market in ss.MARKET_ANCHORS
    ):
        try:
            _ensure_features_built(req.second.market)
            df2 = ss.load_daily_features(req.second.market)
            if req.years > 0 and len(df2) > 0:
                cutoff2 = df2.index.max() - pd.Timedelta(days=req.years * 365.25)
                df2 = df2[df2.index >= cutoff2]
            n_total2 = len(df2)

            filtered2 = ss.apply_chips(df2, [c.model_dump() for c in req.second.chips])
            if req.second.archetypes and "archetype" in filtered2.columns:
                filtered2 = filtered2[filtered2["archetype"].isin(req.second.archetypes)]
            filtered2 = ss.apply_global_filters(
                filtered2,
                date_from=req.date_from,
                date_to=req.date_to,
                weekdays=req.weekdays,
                gap=req.second.gap,
                events=req.events,
                event_proximity=req.event_proximity,
            )

            days2 = [
                _build_day(req.second.market, d, r)
                for d, r in filtered2.iloc[: req.max_results].iterrows()
            ]
            secondary_result = SecondaryResult(
                market=req.second.market,
                n_matches=len(filtered2),
                n_total=n_total2,
                match_pct=round(100 * len(filtered2) / max(n_total2, 1), 2),
                days=days2,
                projection=(
                    _projection_model(ss.compute_projection(filtered2, df2))
                    if req.include_projection and len(filtered2) > 0
                    else None
                ),
            )

            # Matching days: both conditions held on the same date. The cap
            # keeps the most RECENT pairs; n_both always reports the truth.
            common = filtered.index.intersection(filtered2.index).sort_values()
            pairs = [
                BothPair(
                    date=d.strftime("%Y-%m-%d"),
                    primary=_build_day(req.market, d, filtered.loc[d]),
                    secondary=_build_day(req.second.market, d, filtered2.loc[d]),
                )
                for d in common[-_BOTH_PAIR_CAP:]
            ]
            both1 = filtered.loc[filtered.index.isin(common)]
            both2 = filtered2.loc[filtered2.index.isin(common)]
            both_section = BothSection(
                n_both=len(common),
                pairs=pairs,
                projection_primary=(
                    _projection_model(ss.compute_projection(both1, df))
                    if req.include_projection and len(common) > 0
                    else None
                ),
                projection_secondary=(
                    _projection_model(ss.compute_projection(both2, df2))
                    if req.include_projection and len(common) > 0
                    else None
                ),
            )
        except Exception as e:
            logger.warning(f"Second market {req.second.market} failed: {e}", exc_info=True)

    return SetupSearchResponse(
        market=req.market,
        n_matches=n_matches,
        n_total=n_total,
        match_pct=round(100 * n_matches / max(n_total, 1), 2),
        days=days,
        projection=projection,
        by_gap=by_gap,
        by_event=by_event,
        corpus_from=corpus_from,
        corpus_years=req.years,
        secondary=secondary_result,
        both=both_section,
    )


# ─────────────────────────────────────────────────────────────────────────────
# GET /setup-search/day-context — one day with before/after for detail charts
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/day-context", response_model=DayContextResponse)
def day_context(
    market: str = Query(..., description="Market ID"),
    date: str = Query(..., description="Trading day YYYY-MM-DD"),
    timeframe: str = Query("15min", description="'15min' or '5min'"),
):
    """Session candles of one day incl. previous-day and next-day session —
    for the slideshow detail view (Timon 2026-07-19: 'before and after like
    in a normal chart') with 15min/5min switching."""
    if timeframe not in ("15min", "5min"):
        raise HTTPException(status_code=422, detail="timeframe must be 15min or 5min")
    try:
        df = ss.load_daily_features(market)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"No daily features for {market}")

    idx = df.sort_index().index
    ts = pd.Timestamp(date)
    pos_arr = idx.get_indexer([ts])
    if pos_arr[0] == -1:
        raise HTTPException(status_code=404, detail=f"{date} not in the corpus of {market}")
    pos = int(pos_arr[0])

    prev_date = idx[pos - 1].strftime("%Y-%m-%d") if pos > 0 else None
    next_date = idx[pos + 1].strftime("%Y-%m-%d") if pos + 1 < len(idx) else None

    row = df.loc[ts]

    def _f(key: str):
        v = row.get(key)
        if v is None or pd.isna(v):
            return None
        return float(v)

    arch = row.get("archetype")
    bounds = ss.cash_session_bounds(market, date)

    return DayContextResponse(
        market=market,
        date=date,
        timeframe=timeframe,
        prev_date=prev_date,
        next_date=next_date,
        prev_candles=[OHLCCandle(**c) for c in
                      (ss.load_session_candles(market, prev_date, timeframe=timeframe) if prev_date else [])],
        day_candles=[OHLCCandle(**c) for c in ss.load_session_candles(market, date, timeframe=timeframe)],
        next_candles=[OHLCCandle(**c) for c in
                      (ss.load_session_candles(market, next_date, timeframe=timeframe) if next_date else [])],
        anchor_windows=[AnchorWindow(**a) for a in ss.compute_anchor_windows(market, date, timeframe=timeframe)],
        onr_high=_f("onr_high"),
        onr_low=_f("onr_low"),
        archetype=str(arch) if arch is not None and not (isinstance(arch, float) and pd.isna(arch)) else None,
        session_close_iso=bounds[1].isoformat() if bounds else None,
    )


# ─────────────────────────────────────────────────────────────────────────────
# GET /setup-search/today-features
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/today-features", response_model=TodayFeaturesResponse)
def today_features_endpoint(
    market: str = Query(..., description="Market ID, e.g. DAX"),
    timeframe: str = Query("15min", description="'15min' or '5min' (chart view)"),
):
    """Return today's anchor candle properties + suggested auto-chips + yesterday summary."""
    if market not in ss.MARKET_ANCHORS:
        raise HTTPException(status_code=404, detail=f"Unknown market: {market}")

    # Auto-refresh stale data (rate-limited, only triggers if last bar > 15min old).
    # If new bars were added, features cache is invalidated → rebuilds below.
    try:
        ar.refresh_market_if_stale(market)
    except Exception as e:
        logger.warning(f"Auto-refresh failed for {market}: {e}")

    _ensure_features_built(market)
    df = ss.load_daily_features(market)
    payload = ss.today_features(df, market)

    yest_model: YesterdaySummary | None = None
    if payload.get("yesterday"):
        yest_model = YesterdaySummary(**payload["yesterday"])

    from datetime import datetime
    current_date = datetime.now().strftime("%Y-%m-%d")
    is_today = payload["date"] == current_date

    # Today's chart data: load the candles + anchor windows for the latest day in the data
    today_candles_raw = []
    today_labels_raw: list[str] = []
    today_anchors_raw = []
    today_counts = {"eu": 0, "us": 0}
    today_open = today_high = today_low = today_close = None
    today_onr_h = today_onr_l = None
    today_gap_pct = None
    today_gap_dir = "No Data"
    if payload.get("date"):
        try:
            # include_overnight: the Today chart shows the trading day from its
            # open (ONR visible), like the analog charts — not from session open.
            today_candles_raw = ss.load_session_candles(
                market, payload["date"], timeframe=timeframe, include_overnight=True
            )
            today_labels_raw = ss.compute_candle_labels(market, today_candles_raw, payload["date"])
            today_anchors_raw = ss.compute_anchor_windows(market, payload["date"], timeframe=timeframe)
            today_counts = ss.count_session_candles(market, payload["date"], timeframe=timeframe)
            # Pull day-level values from the last row of features
            if not df.empty:
                last_row = df.sort_index().iloc[-1]
                def _f(k: str):
                    v = last_row.get(k)
                    if v is None or (isinstance(v, float) and (v != v)):  # NaN check
                        return None
                    try:
                        fv = float(v)
                        import math as _math
                        if _math.isnan(fv) or _math.isinf(fv):
                            return None
                        return fv
                    except Exception:
                        return None
                today_open = _f("day_open")
                today_high = _f("day_high")
                today_low = _f("day_low")
                today_close = _f("day_close")
                today_onr_h = _f("onr_high")
                today_onr_l = _f("onr_low")
                today_gap_pct = _f("gap_pct")
                gap_dir_raw = last_row.get("gap_direction")
                if gap_dir_raw is not None and str(gap_dir_raw) != "nan":
                    today_gap_dir = str(gap_dir_raw)
        except Exception as e:
            logger.warning(f"Today chart data unavailable for {market}: {e}")

    # Which session the day values above belong to, and whether its close is
    # final. Judged from the candles, not only from the clock: with lagging
    # data the clock says "closed" while day_close is still the last printed
    # candle. Final = the day is over, or the last cash candle is on file and
    # the clock is far enough past the close for that candle to be complete.
    sess_open_iso = sess_close_iso = None
    sess_closed = not is_today
    bounds = ss.cash_session_bounds(market, payload.get("date") or "")
    if bounds is not None:
        sess_start, sess_end = bounds
        sess_open_iso, sess_close_iso = sess_start.isoformat(), sess_end.isoformat()
        if is_today and today_candles_raw:
            try:
                last_ts = pd.Timestamp(today_candles_raw[-1]["timestamp"])
                now = pd.Timestamp.now(tz=sess_end.tz)
                slack = pd.Timedelta(minutes=15)
                sess_closed = bool(last_ts >= sess_end - slack and now >= sess_end + slack)
            except Exception as e:
                logger.warning(f"Session state undetermined for {market}: {e}")

    return TodayFeaturesResponse(
        market=payload["market"],
        date=payload["date"],
        current_date=current_date,
        is_today=is_today,
        has_data=payload["has_data"],
        anchors=[ReadyAnchor(**a) for a in payload["anchors"]],
        day_properties=payload["day_properties"],
        suggested_chips=[ChipSuggestion(**c) for c in payload["suggested_chips"]],
        yesterday=yest_model,
        today_candles=[OHLCCandle(**c) for c in today_candles_raw],
        today_candle_labels=today_labels_raw,
        today_anchor_windows=[AnchorWindow(**a) for a in today_anchors_raw],
        today_eu_candles=today_counts.get("eu", 0),
        today_us_candles=today_counts.get("us", 0),
        today_day_open=today_open,
        today_day_high=today_high,
        today_day_low=today_low,
        today_day_close=today_close,
        today_onr_high=today_onr_h,
        today_onr_low=today_onr_l,
        today_gap_pct=today_gap_pct,
        today_gap_direction=today_gap_dir,
        today_session_open_iso=sess_open_iso,
        today_session_close_iso=sess_close_iso,
        today_session_closed=sess_closed,
    )
