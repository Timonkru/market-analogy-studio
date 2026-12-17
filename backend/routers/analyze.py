"""
Analyze endpoint — the core analysis pipeline.
Ported from the Streamlit app.py orchestration logic.
"""

import threading

import numpy as np
from datetime import datetime, timedelta
from fastapi import APIRouter, Request

from engine.data_loader import load_market_data_with_live
from engine.preprocessor import extract_all_day_features, normalize_minmax, detect_today_features
from engine.similarity_engine import (
    find_similar_days, find_today_analogs, compute_outcome_stats, rerank_by_today_start,
    session_context,
)
from engine.calendar_service import create_sample_calendar, tag_days_with_events
from schemas.requests import AnalyzeRequest, AnalyzeTodayRequest
from schemas.responses import (
    AnalyzeResponse, DayFeatures, OHLCCandle, SimilarDay, OutcomeStats, ScenarioTargets,
    TodayAnalog, TodayAnalogsResponse, RestOutcome,
)

router = APIRouter(tags=["analyze"])

# Process cache for the expensive day-feature extraction (Python loop over
# ~3400 days for 13 years of history ≈ 40s). The key contains the last timestamp
# and the row count -> invalidates itself as soon as new data arrives.
_FEATURES_CACHE: dict = {}

# One extraction per market/timeframe at a time. Handlers run in a threadpool
# and the UI sends this request more than once on a cold start (React
# StrictMode double-fires the effect, and switching the period sends another
# one). Without the lock each of them ran the full extraction in parallel,
# all sharing one GIL with the feature build: measured 2026-12-17, DAX cold,
# 213 s per request instead of ~40 s — the "analysis hangs" Timon reported.
_FEATURES_LOCKS: dict = {}
_FEATURES_LOCKS_GUARD = threading.Lock()


def _features_lock(market: str, timeframe: str) -> threading.Lock:
    with _FEATURES_LOCKS_GUARD:
        return _FEATURES_LOCKS.setdefault((market, timeframe), threading.Lock())


def _get_tagged_features(market: str, timeframe: str):
    """All day features incl. event tagging, cached process-wide."""
    df = load_market_data_with_live(market, timeframe, auto_update=False)
    if df is None or df.empty:
        return None
    key = (market, timeframe, len(df), str(df.index[-1]))
    hit = _FEATURES_CACHE.get((market, timeframe))
    if hit and hit[0] == key:
        return hit[1]
    with _features_lock(market, timeframe):
        # Another request may have finished the extraction while we waited.
        hit = _FEATURES_CACHE.get((market, timeframe))
        if hit and hit[0] == key:
            return hit[1]
        all_features = extract_all_day_features(df)
        calendar = create_sample_calendar()
        tag_days_with_events(all_features, calendar)
        _FEATURES_CACHE[(market, timeframe)] = (key, all_features)
        return all_features


def _features_to_day(f: dict) -> DayFeatures:
    """Convert internal feature dict to DayFeatures response model."""
    return DayFeatures(
        date=f["date"],
        open=float(f["open"]),
        high=float(f["high"]),
        low=float(f["low"]),
        close=float(f["close"]),
        change_pct=float(f.get("change_pct", 0)),
        range_pct=float(f.get("range_pct", 0)),
        gap_pct=float(f["gap_pct"]) if f.get("gap_pct") is not None else None,
        direction=int(f.get("direction", 0)),
        weekday=int(f.get("weekday", 0)),
        close_position=float(f.get("close_position", 0.5)),
        volatility=float(f.get("volatility", 0)),
        first_hour_direction=int(f.get("first_hour_direction", 0)),
        first_hour_change_pct=float(f.get("first_hour_change_pct", 0)),
        events=f.get("events", []),
        nearby_events={k: _safe_val(v) for k, v in f.get("nearby_events", {}).items()},
        num_candles=int(f.get("num_candles", 0)),
    )


def _safe_val(v):
    """Convert numpy types to Python types for JSON serialization."""
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating,)):
        return float(v)
    if isinstance(v, np.ndarray):
        return v.tolist()
    return v


def _features_to_candles(f: dict) -> list[OHLCCandle]:
    """Convert feature dict OHLCV arrays to list of OHLCCandle."""
    timestamps = f.get("timestamps", [])
    opens = f.get("opens", np.array([]))
    highs = f.get("highs", np.array([]))
    lows = f.get("lows", np.array([]))
    closes = f.get("closes", np.array([]))
    volumes = f.get("volumes", np.zeros(len(closes)))

    candles = []
    for i in range(len(closes)):
        ts = timestamps[i] if i < len(timestamps) else ""
        candles.append(OHLCCandle(
            timestamp=str(ts),
            open=float(opens[i]),
            high=float(highs[i]),
            low=float(lows[i]),
            close=float(closes[i]),
            volume=float(volumes[i]) if i < len(volumes) else 0.0,
        ))
    return candles


def _normalize_weights(weights: dict[str, float]) -> dict[str, float]:
    """Normalize weights to sum to 1.0."""
    total = sum(weights.values())
    if total <= 0:
        return {"pattern": 0.50, "context": 0.20, "market": 0.15, "events": 0.15}
    return {k: v / total for k, v in weights.items()}


def _stats_to_response(stats: dict) -> OutcomeStats:
    """Convert compute_outcome_stats result to OutcomeStats response."""
    if stats.get("count", 0) == 0:
        return OutcomeStats(count=0)

    targets_raw = stats.get("targets", {})
    targets = {}
    for key in ["bull", "bear", "range"]:
        if key in targets_raw:
            t = targets_raw[key]
            targets[key] = ScenarioTargets(
                count=int(t["count"]),
                avg_change_pct=_sf(t.get("avg_change_pct", 0)),
                median_change_pct=_sf(t.get("median_change_pct", 0)),
                avg_range_pct=_sf(t.get("avg_range_pct", 0)),
                avg_high_pct=_sf(t.get("avg_high_pct", 0)),
                avg_low_pct=_sf(t.get("avg_low_pct", 0)),
                target_close=_sf(t.get("target_close")),
                target_high=_sf(t.get("target_high")),
                target_low=_sf(t.get("target_low")),
                target_close_pts=_sf(t.get("target_close_pts")),
                target_high_pts=_sf(t.get("target_high_pts")),
                target_low_pts=_sf(t.get("target_low_pts")),
                range_pts=_sf(t.get("range_pts")),
            )

    return OutcomeStats(
        count=int(stats["count"]),
        bullish_pct=_sf(stats.get("bullish_pct", 0)),
        bearish_pct=_sf(stats.get("bearish_pct", 0)),
        range_pct=_sf(stats.get("range_pct", 0)),
        avg_change_pct=_sf(stats.get("avg_change_pct", 0)),
        median_change_pct=_sf(stats.get("median_change_pct", 0)),
        avg_range_pct=_sf(stats.get("avg_range_pct", 0)),
        avg_gap_pct=_sf(stats.get("avg_gap_pct", 0)),
        best_change_pct=_sf(stats.get("best_change_pct", 0)),
        worst_change_pct=_sf(stats.get("worst_change_pct", 0)),
        std_change_pct=_sf(stats.get("std_change_pct", 0)),
        targets=targets,
    )


# The anchor candles whose DIRECTION a candidate must reproduce (Timon
# 2026-07-22: "the rest is debatable, these factors are not").
ANCHOR_KEYS = ["eu1_15m", "eu2_15m", "eu7_15m", "us1_15m", "us2_15m", "us7_15m"]


def _anchor_context(fdf) -> dict[str, dict]:
    """Per-date EU/US anchor candles + ONR relation, read from the daily
    features — the SAME source Setup Search uses, so both views agree on what
    an anchor candle is (Timon's premise #1, 2026-07-22)."""
    if fdf is None or len(fdf) == 0:
        return {}

    def _f(row, key):
        v = row.get(key)
        if v is None:
            return None
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        return None if np.isnan(f) else f

    def _anchor(row, pfx):
        if row.get(f"{pfx}_missing") is True:
            return None
        o, c = _f(row, f"{pfx}_o"), _f(row, f"{pfx}_c")
        rng = _f(row, f"{pfx}_range")
        if o is None or c is None or not o:
            return None
        return {
            "bullish": bool(row.get(f"{pfx}_bullish")),
            "body_ratio": _f(row, f"{pfx}_body_ratio"),
            "close_pos": _f(row, f"{pfx}_close_pos"),
            "range_pct": (rng / o * 100) if rng is not None else None,
        }

    prefixes = tuple(f"{k}_" for k in ANCHOR_KEYS)
    day_cols = ("gap_pct", "day_open", "day_close")
    cols = [
        c for c in fdf.columns
        if c.startswith(prefixes) or c.startswith("onr_") or c in day_cols
    ]
    out: dict[str, dict] = {}
    for date, row in fdf[cols].to_dict("index").items():
        hi, lo = _f(row, "onr_high"), _f(row, "onr_low")
        close = _f(row, "eu1_15m_c")
        onr_rel = onr_pos = None
        if hi is not None and lo is not None and close is not None and hi > lo:
            onr_rel = "above" if close > hi else "below" if close < lo else "inside"
            onr_pos = (close - lo) / (hi - lo)
        anchors = {k: _anchor(row, k) for k in ANCHOR_KEYS}
        # Cash-session day values — the corpus definition (see
        # setup_search.cash_session_bounds). The Today view reads gap and day
        # change from here so that it shows the same numbers as its own
        # stage 1, Setup Search and the Atlas.
        d_open, d_close = _f(row, "day_open"), _f(row, "day_close")
        out[date.strftime("%Y-%m-%d")] = {
            "anchors": anchors,
            "eu": anchors["eu1_15m"],
            "us": anchors["us1_15m"],
            "onr_rel": onr_rel,
            "onr_pos": onr_pos,
            "gap_pct": _f(row, "gap_pct"),
            "day_change_pct": (
                (d_close - d_open) / d_open * 100 if d_open and d_close is not None else None
            ),
        }
    return out


def _session_close_iso(market: str, date_iso: str) -> str | None:
    """Cash close of one day as ISO timestamp — the chart marker position."""
    try:
        from engine import setup_search as ss
        bounds = ss.cash_session_bounds(market, date_iso)
        return bounds[1].isoformat() if bounds else None
    except Exception:
        return None


def _anchor_windows(market: str, date_iso: str):
    """EU/US anchor bands for one day — same helper the today chart, the
    slideshow and training already use, so the bands sit identically."""
    try:
        from engine import setup_search as ss
        from schemas.responses import AnchorWindow as _AW
        return [_AW(**a) for a in ss.compute_anchor_windows(market, date_iso, timeframe="15min")]
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(f"Anchor windows failed for {date_iso}: {e}")
        return []


def _candle_ts(day: dict, idx: int) -> str | None:
    """ISO timestamp of one candle — lets the UI label the marker with the real
    clock time instead of calling it "now"."""
    ts = day.get("timestamps")
    if ts is None or idx < 0 or idx >= len(ts):
        return None
    return str(ts[idx])


def _sf(v) -> float | None:
    """Safe float conversion (handles numpy types and None)."""
    if v is None:
        return None
    return round(float(v), 4)


@router.post("/analyze/today", response_model=TodayAnalogsResponse)
def analyze_today(
    req: AnalyzeTodayRequest,
    request: Request,
):
    """Timon's Today logic: today's (partial) day is the reference.

    Automatically find the historical days with the largest overlap with the
    candles printed today. The previous day only enters as context.
    No next day: the analog day itself shows how it went on.
    """
    import logging
    log = logging.getLogger(__name__)

    # Same live refresh the day-state endpoint runs, behind the same lock: the
    # UI calls both in parallel, and both must look at the same candles.
    # Before 2026-12-17 only /today-features refreshed, so the two stages of
    # the Today view could describe different days.
    try:
        from engine import auto_refresh as ar
        ar.refresh_market_if_stale(req.market)
    except Exception as e:
        log.warning(f"Auto-refresh failed for {req.market}: {e}")

    all_features = _get_tagged_features(req.market, req.timeframe)
    if all_features is None:
        from fastapi import HTTPException
        raise HTTPException(404, f"No data available for {req.market} @ {req.timeframe}")
    if len(all_features) < 30:
        from fastapi import HTTPException
        raise HTTPException(400, f"Insufficient data: only {len(all_features)} trading days")

    today = all_features[-1]
    prev_day = all_features[-2] if len(all_features) >= 2 else None

    # Period restriction (Timon 2026-07-22), same selector as training: search
    # for analogs only in the last N years. The cutoff is relative to the MOST
    # RECENT data point, not to the server's "today" — with stale data the
    # window would otherwise silently come out empty (same reasoning as
    # routers/training.py). Slicing off a tail keeps the days adjacent, so the
    # previous-day context of each candidate stays intact.
    candidates = all_features
    if req.years > 0:
        cutoff = (
            datetime.strptime(all_features[-1]["date"], "%Y-%m-%d")
            - timedelta(days=req.years * 365.25)
        ).strftime("%Y-%m-%d")
        candidates = [d for d in all_features if d["date"] >= cutoff]

    # Anchor both sides on the market's session open (Timon 2026-07-22).
    from engine.setup_search import MARKET_SESSION
    session = MARKET_SESSION.get(req.market)

    # Daily features carry the archetypes AND the anchor candles / ONR that the
    # ranking is built on, so they are loaded BEFORE the search. Missing ones
    # are not fatal: badges stay empty and the affected score components drop
    # out (see find_today_analogs), rather than the request failing.
    arch_by_date: dict[str, str] = {}
    ctx_by_date: dict[str, dict] = {}
    try:
        from engine import setup_search as ss
        # Wait for a pending rebuild instead of reading the file it is about
        # to replace: the old file has no row for today, so today's anchor
        # candles were missing from the first ranking after every refresh
        # ("Required pattern: none" although the anchors were printed).
        try:
            from routers.setup_search import _ensure_features_built
            _ensure_features_built(req.market)
        except Exception as e:
            log.warning(f"Feature rebuild failed for {req.market}, using the existing file: {e}")
        fdf = ss.load_daily_features(req.market)
        if "archetype" in fdf.columns:
            arch_by_date = {
                d.strftime("%Y-%m-%d"): str(v)
                for d, v in fdf["archetype"].dropna().items()
            }
        ctx_by_date = _anchor_context(fdf)
    except Exception as e:
        log.warning(f"Daily-feature lookup failed: {e}")

    results = find_today_analogs(
        today, prev_day, candidates,
        top_n=req.top_n, session=session, ctx_by_date=ctx_by_date,
    )
    today_ctx = ctx_by_date.get(today["date"], {})
    # Same rule as inside find_today_analogs: the cash gap from the features
    # when today has one, otherwise the display-session gap for everybody.
    session_gap, today_onr = session_context(today, prev_day, session)
    cash_gap = today_ctx.get("gap_pct")
    today_gap = cash_gap if cash_gap is not None else session_gap
    gap_basis = "cash" if cash_gap is not None else "session"
    prev_ctx = ctx_by_date.get(prev_day["date"], {}) if prev_day else {}
    active_weights = results[0]["active_weights"] if results else {}

    current_price = float(today["closes"][-1])

    # Day complete = the date is before the server's today. Then there is no
    # real remaining horizon left — the 0-9 candle day-length difference of the
    # analog days would be pure noise, not remainder statistics.
    is_complete = today["date"] != datetime.now().strftime("%Y-%m-%d")

    analogs: list[TodayAnalog] = []
    rest_changes: list[float] = []
    rest_highs: list[float] = []
    rest_lows: list[float] = []
    for i, r in enumerate(results):
        cand = r["candidate"]
        n = r["n_candles_compared"]
        # Absolute position in the candidate's own candle array. Differs from n
        # whenever the candidate carries overnight candles before its session
        # open — using n here read the remainder off the wrong candle.
        split = r["split_index"]
        closes = cand["closes"]
        highs = cand["highs"]
        lows = cand["lows"]
        rest_n = len(closes) - split

        rest_chg = rest_hi = rest_lo = None
        if not is_complete and rest_n > 0:
            p_at = float(closes[split - 1])
            if p_at != 0:
                rest_chg = (float(closes[-1]) - p_at) / p_at * 100
                rest_hi = (float(np.max(highs[split:])) - p_at) / p_at * 100
                rest_lo = (float(np.min(lows[split:])) - p_at) / p_at * 100
                rest_changes.append(rest_chg)
                rest_highs.append(rest_hi)
                rest_lows.append(rest_lo)

        # Cash session open -> close, like every other "day" number in the app.
        # The array value (first to last candle of the UTC day) is only the
        # fallback for days missing from the feature file.
        cash_chg = (ctx_by_date.get(cand["date"]) or {}).get("day_change_pct")

        analogs.append(TodayAnalog(
            rank=i + 1,
            date=cand["date"],
            features=_features_to_day(cand),
            candles=_features_to_candles(cand),
            closes_normalized=normalize_minmax(closes).tolist(),
            archetype=arch_by_date.get(cand["date"]),
            overlap_pct=r["overlap_pct"],
            n_candles_compared=n,
            split_index=split,
            overlap_end_ts=_candle_ts(cand, split - 1),
            gap_pct=_sf(r.get("gap_pct")),
            onr_pct=_sf(r.get("onr_pct")),
            onr_rel=r.get("onr_rel"),
            anchor_eu_dist=_sf(r.get("anchor_eu_dist")),
            anchor_us_dist=_sf(r.get("anchor_us_dist")),
            anchor_windows=_anchor_windows(req.market, cand["date"]),
            prev_similarity_pct=round(max(0.0, 1.0 - r["prev_dist"]) * 100, 1),
            day_change_pct=float(cash_chg if cash_chg is not None else cand.get("change_pct", 0)),
            session_close_iso=_session_close_iso(req.market, cand["date"]),
            rest_change_pct=_sf(rest_chg),
            rest_high_pct=_sf(rest_hi),
            rest_low_pct=_sf(rest_lo),
            rest_candles=max(rest_n, 0),
        ))

    rest_outcome = None
    if rest_changes:
        arr = np.array(rest_changes)
        thr = 0.15
        rest_outcome = RestOutcome(
            count=len(arr),
            bull=int((arr > thr).sum()),
            bear=int((arr < -thr).sum()),
            range_n=int(((arr >= -thr) & (arr <= thr)).sum()),
            avg_change_pct=_sf(arr.mean()) or 0.0,
            median_change_pct=_sf(float(np.median(arr))) or 0.0,
            best_change_pct=_sf(arr.max()) or 0.0,
            worst_change_pct=_sf(arr.min()) or 0.0,
            avg_high_pct=_sf(float(np.mean(rest_highs))) or 0.0,
            avg_low_pct=_sf(float(np.mean(rest_lows))) or 0.0,
            target_close=_sf(current_price * (1 + arr.mean() / 100)),
            target_high=_sf(current_price * (1 + float(np.mean(rest_highs)) / 100)),
            target_low=_sf(current_price * (1 + float(np.mean(rest_lows)) / 100)),
        )

    return TodayAnalogsResponse(
        market=req.market,
        timeframe=req.timeframe,
        today=_features_to_day(today),
        today_candles=_features_to_candles(today),
        today_closes_normalized=normalize_minmax(today["closes"]).tolist(),
        today_n_candles=len(today["closes"]),
        today_is_complete=is_complete,
        today_archetype=arch_by_date.get(today["date"]),
        prev=_features_to_day(prev_day) if prev_day else None,
        current_price=current_price,
        analogs=analogs,
        rest_outcome=rest_outcome,
        # Candidates minus today itself — that is the pool actually searched.
        corpus_days=max(0, len(candidates) - 1),
        corpus_from=candidates[0]["date"] if candidates else None,
        corpus_years=req.years,
        today_gap_pct=_sf(today_gap),
        today_gap_basis=gap_basis,
        prev_change_pct=_sf(prev_ctx.get("day_change_pct")),
        today_onr_pct=_sf(today_onr),
        today_onr_rel=today_ctx.get("onr_rel"),
        anchor_required=(results[0].get("anchor_required") if results else {}) or {},
        anchor_skipped_doji=(results[0].get("anchor_skipped_doji") if results else []) or [],
        cohort_days=(results[0].get("cohort_days") if results else 0) or 0,
        active_weights={k: round(v, 3) for k, v in active_weights.items() if v > 0},
        computed_at=datetime.now().isoformat(),
    )


@router.post("/analyze", response_model=AnalyzeResponse)
def run_analysis(
    req: AnalyzeRequest,
    request: Request,
):
    """Run the full similarity analysis pipeline."""
    config = request.app.state.config

    # 1. Load market data
    df = load_market_data_with_live(req.market, req.timeframe, auto_update=req.use_live_data)
    if df is None or df.empty:
        from fastapi import HTTPException
        raise HTTPException(404, f"No data available for {req.market} @ {req.timeframe}")

    # 2. Extract features for all days
    all_features = extract_all_day_features(df)
    if len(all_features) < 5:
        from fastapi import HTTPException
        raise HTTPException(400, f"Insufficient data: only {len(all_features)} trading days")

    # 3. Tag with economic events
    calendar = create_sample_calendar()
    tag_days_with_events(all_features, calendar)

    # 4. Determine reference day
    if req.reference_date:
        ref_day = next((f for f in all_features if f["date"] == req.reference_date), None)
        if ref_day is None:
            from fastapi import HTTPException
            raise HTTPException(404, f"Reference date {req.reference_date} not found in data")
    else:
        # Default: second-to-last day (yesterday)
        ref_day = all_features[-2] if len(all_features) >= 2 else all_features[-1]

    # 5. Normalize weights
    weights = _normalize_weights(req.weights)

    # 6. Find similar days
    sim_config = config.get("similarity", {})
    results = find_similar_days(
        ref_day,
        all_features,
        weights=weights,
        dtw_window=sim_config.get("dtw_window", 5),
        top_n=req.top_n,
        weekday_tolerance=sim_config.get("prefilter", {}).get("weekday_tolerance", 1),
        max_candidates=sim_config.get("candidate_limit", 200),
    )

    # 7. Detect today and optionally rerank
    today_features = detect_today_features(all_features, ref_day["date"])

    if req.today_rerank and today_features is not None:
        results = rerank_by_today_start(results, today_features, today_weight=req.today_weight)

    # 8. Determine ref_open for point targets
    if today_features is not None:
        ref_open = float(today_features["open"])
    elif ref_day.get("prev_close"):
        ref_open = float(ref_day["prev_close"])
    else:
        ref_open = float(ref_day["close"])

    # 9. Compute outcome statistics
    stats = compute_outcome_stats(results, ref_open=ref_open)

    # 10. Archetype lookup from the daily features (day atlas classifier).
    # If the features are missing, the badges simply stay empty — no hard fail.
    arch_by_date: dict[str, str] = {}
    try:
        from engine import setup_search as ss
        fdf = ss.load_daily_features(req.market)
        if "archetype" in fdf.columns:
            arch_by_date = {
                d.strftime("%Y-%m-%d"): str(v)
                for d, v in fdf["archetype"].dropna().items()
            }
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(f"Archetype lookup failed: {e}")

    # 11. Build response
    similar_days_response = []
    for i, r in enumerate(results):
        candidate = r["candidate"]
        next_day = r.get("next_day", {})

        similar_days_response.append(SimilarDay(
            rank=i + 1,
            match_date=candidate["date"],
            match_features=_features_to_day(candidate),
            match_candles=_features_to_candles(candidate),
            match_closes_normalized=normalize_minmax(candidate["closes"]).tolist(),
            next_day_date=next_day.get("date", ""),
            next_day_features=_features_to_day(next_day) if next_day else DayFeatures(date="", open=0, high=0, low=0, close=0, change_pct=0, range_pct=0, direction=0, weekday=0),
            next_day_candles=_features_to_candles(next_day) if next_day else [],
            next_day_closes_normalized=normalize_minmax(next_day["closes"]).tolist() if next_day and "closes" in next_day else [],
            total_score=_sf(r["total_score"]) or 0.0,
            pattern_score=_sf(r["pattern_score"]) or 0.0,
            context_score=_sf(r["context_score"]) or 0.0,
            market_score=_sf(r["market_score"]) or 0.0,
            event_score=_sf(r["event_score"]) or 0.0,
            similarity_pct=round(max(0, (1 - float(r["total_score"]))) * 100, 1),
            today_match_pct=_sf(r.get("today_match_pct")),
            n_candles_compared=r.get("n_candles_compared"),
            original_rank=r.get("original_rank"),
            match_archetype=arch_by_date.get(candidate["date"]),
            next_archetype=arch_by_date.get(next_day.get("date", "")),
        ))

    return AnalyzeResponse(
        market=req.market,
        timeframe=req.timeframe,
        reference_day=_features_to_day(ref_day),
        reference_candles=_features_to_candles(ref_day),
        reference_closes_normalized=normalize_minmax(ref_day["closes"]).tolist(),
        today=_features_to_day(today_features) if today_features else None,
        today_candles=_features_to_candles(today_features) if today_features else None,
        similar_days=similar_days_response,
        outcome_stats=_stats_to_response(stats),
        ref_open_target=ref_open,
        computed_at=datetime.now().isoformat(),
        reference_archetype=arch_by_date.get(ref_day["date"]),
        today_archetype=arch_by_date.get(today_features["date"]) if today_features else None,
    )
