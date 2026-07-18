"""
Setup-Search router — endpoints for the chip-based setup filtering engine.

Endpoints (all behind /api):
  GET  /setup-search/anchors    — anchors + predicates available for a market
  POST /setup-search/filter     — apply chips + global filters, return matches
"""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query

from auth.supabase_jwt import require_pro_access, AuthUser
from engine import setup_search as ss
from engine import feature_extractor as fe
from engine import auto_refresh as ar
from schemas.requests import SetupSearchRequest
from schemas.responses import (
    AnchorOption,
    AnchorWindow,
    ChipSuggestion,
    ConditionalRow,
    DayContextResponse,
    ExtraMarketSnapshot,
    MatchingDay,
    OutcomeBin,
    PredicateOption,
    ReadyAnchor,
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
def _ensure_features_built(market: str) -> Path:
    """Return path to {market}_daily.parquet; build it if missing."""
    path = ss.FEATURES_DIR / f"{market}_daily.parquet"
    if path.exists():
        return path
    # Lazy build
    logger.info(f"Building daily features for {market}...")
    fe.build_features(market)
    if not path.exists():
        raise HTTPException(status_code=500, detail=f"Failed to build features for {market}")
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
# GET /setup-search/anchors
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/anchors", response_model=SetupSearchAnchorsResponse)
async def get_anchors(
    market: str = Query(..., description="Market ID, e.g. DAX"),
    user: AuthUser = Depends(require_pro_access),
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
    )


# ─────────────────────────────────────────────────────────────────────────────
# POST /setup-search/filter
# ─────────────────────────────────────────────────────────────────────────────
@router.post("/filter", response_model=SetupSearchResponse)
async def filter_setups(
    req: SetupSearchRequest,
    user: AuthUser = Depends(require_pro_access),
):
    """Apply chips + global filters, return matching days + outcome projection."""
    if req.market not in ss.MARKET_ANCHORS:
        raise HTTPException(status_code=404, detail=f"Unknown market: {req.market}")

    _ensure_features_built(req.market)
    df = ss.load_daily_features(req.market)
    n_total = len(df)

    # Apply chips
    chips = [c.model_dump() for c in req.chips]
    filtered = ss.apply_chips(df, chips)

    # Archetyp-Filter (Atlas-Kohorte → Setup-Suche-Querverbindung)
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

    # Cap output for payload size (mit Offset fuer Nachladen)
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
        p = ss.compute_projection(filtered, df)
        if p.get("count", 0) > 0:
            def _bin_to_model(b: dict | None) -> OutcomeBin | None:
                if not b:
                    return None
                return OutcomeBin(**b)

            projection = SetupSearchProjection(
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

    # Conditional analysis
    cond = ss.compute_conditional(filtered)
    by_gap = [ConditionalRow(**r) for r in cond.get("by_gap", [])]
    by_event = [ConditionalRow(**r) for r in cond.get("by_event", [])]

    return SetupSearchResponse(
        market=req.market,
        n_matches=n_matches,
        n_total=n_total,
        match_pct=round(100 * n_matches / max(n_total, 1), 2),
        days=days,
        projection=projection,
        by_gap=by_gap,
        by_event=by_event,
    )


# ─────────────────────────────────────────────────────────────────────────────
# GET /setup-search/day-context — ein Tag mit Vorher/Nachher fuer Detail-Charts
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/day-context", response_model=DayContextResponse)
async def day_context(
    market: str = Query(..., description="Markt-ID"),
    date: str = Query(..., description="Handelstag YYYY-MM-DD"),
    timeframe: str = Query("15min", description="'15min' oder '5min'"),
    user: AuthUser = Depends(require_pro_access),
):
    """Session-Kerzen eines Tages inkl. Vortag- und Folgetag-Session —
    fuer die Slideshow-Detailansicht (Timon 19.07.: 'vorher nachher wie
    in einem normalen Chart') mit 15min/5min-Umschaltung."""
    if timeframe not in ("15min", "5min"):
        raise HTTPException(status_code=422, detail="timeframe muss 15min oder 5min sein")
    try:
        df = ss.load_daily_features(market)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"Keine Daily-Features für {market}")

    idx = df.sort_index().index
    ts = pd.Timestamp(date)
    pos_arr = idx.get_indexer([ts])
    if pos_arr[0] == -1:
        raise HTTPException(status_code=404, detail=f"{date} nicht im Korpus von {market}")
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
    )


# ─────────────────────────────────────────────────────────────────────────────
# GET /setup-search/today-features
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/today-features", response_model=TodayFeaturesResponse)
async def today_features_endpoint(
    market: str = Query(..., description="Market ID, e.g. DAX"),
    timeframe: str = Query("15min", description="'15min' oder '5min' (Chart-Ansicht)"),
    user: AuthUser = Depends(require_pro_access),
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
            today_candles_raw = ss.load_session_candles(market, payload["date"], timeframe=timeframe)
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
    )
