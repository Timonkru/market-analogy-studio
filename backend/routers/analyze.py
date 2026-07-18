"""
Analyze endpoint — the core analysis pipeline.
Ported from the Streamlit app.py orchestration logic.
"""

import numpy as np
from datetime import datetime
from fastapi import APIRouter, Request, Depends

from auth.supabase_jwt import require_pro_access, AuthUser
from engine.data_loader import load_market_data_with_live
from engine.preprocessor import extract_all_day_features, normalize_minmax, detect_today_features
from engine.similarity_engine import (
    find_similar_days, find_today_analogs, compute_outcome_stats, rerank_by_today_start,
)
from engine.calendar_service import create_sample_calendar, tag_days_with_events
from schemas.requests import AnalyzeRequest, AnalyzeTodayRequest
from schemas.responses import (
    AnalyzeResponse, DayFeatures, OHLCCandle, SimilarDay, OutcomeStats, ScenarioTargets,
    TodayAnalog, TodayAnalogsResponse, RestOutcome,
)

router = APIRouter(tags=["analyze"])

# Prozess-Cache fuer die teure Tages-Feature-Extraktion (Python-Loop ueber
# ~3400 Tage bei 13 Jahren Historie ≈ 40s). Key enthaelt letzten Timestamp
# und Zeilenzahl -> invalidiert sich selbst, sobald neue Daten da sind.
_FEATURES_CACHE: dict = {}


def _get_tagged_features(market: str, timeframe: str):
    """Alle Tages-Features inkl. Event-Tagging, prozessweit gecacht."""
    df = load_market_data_with_live(market, timeframe, auto_update=False)
    if df is None or df.empty:
        return None
    key = (market, timeframe, len(df), str(df.index[-1]))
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


def _sf(v) -> float | None:
    """Safe float conversion (handles numpy types and None)."""
    if v is None:
        return None
    return round(float(v), 4)


@router.post("/analyze/today", response_model=TodayAnalogsResponse)
async def analyze_today(
    req: AnalyzeTodayRequest,
    request: Request,
    user: AuthUser = Depends(require_pro_access),
):
    """Timons Heute-Logik: der heutige (Teil-)Tag ist die Referenz.

    Automatisch die historischen Tage mit der groessten Ueberschneidung zu den
    heute gedruckten Kerzen finden. Der Vortag geht nur als Kontext ein.
    Kein Folgetag: der Analog-Tag selbst zeigt, wie es weiterging.
    """
    all_features = _get_tagged_features(req.market, req.timeframe)
    if all_features is None:
        from fastapi import HTTPException
        raise HTTPException(404, f"No data available for {req.market} @ {req.timeframe}")
    if len(all_features) < 30:
        from fastapi import HTTPException
        raise HTTPException(400, f"Insufficient data: only {len(all_features)} trading days")

    today = all_features[-1]
    prev_day = all_features[-2] if len(all_features) >= 2 else None

    results = find_today_analogs(today, prev_day, all_features, top_n=req.top_n)

    # Archetyp-Lookup (Daily-Features); leer = keine Badges, kein Hard-Fail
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
        logging.getLogger(__name__).warning(f"Archetyp-Lookup fehlgeschlagen: {e}")

    current_price = float(today["closes"][-1])

    # Tag komplett = Datum liegt vor dem Server-Heute. Dann gibt es keinen
    # echten Resthorizont mehr — die 0-9 Kerzen Tageslaengen-Differenz der
    # Analogtage waeren nur Rauschen, keine Rest-Statistik.
    is_complete = today["date"] != datetime.now().strftime("%Y-%m-%d")

    analogs: list[TodayAnalog] = []
    rest_changes: list[float] = []
    rest_highs: list[float] = []
    rest_lows: list[float] = []
    for i, r in enumerate(results):
        cand = r["candidate"]
        n = r["n_candles_compared"]
        closes = cand["closes"]
        highs = cand["highs"]
        lows = cand["lows"]
        rest_n = len(closes) - n

        rest_chg = rest_hi = rest_lo = None
        if not is_complete and rest_n > 0:
            p_at = float(closes[n - 1])
            if p_at != 0:
                rest_chg = (float(closes[-1]) - p_at) / p_at * 100
                rest_hi = (float(np.max(highs[n:])) - p_at) / p_at * 100
                rest_lo = (float(np.min(lows[n:])) - p_at) / p_at * 100
                rest_changes.append(rest_chg)
                rest_highs.append(rest_hi)
                rest_lows.append(rest_lo)

        analogs.append(TodayAnalog(
            rank=i + 1,
            date=cand["date"],
            features=_features_to_day(cand),
            candles=_features_to_candles(cand),
            closes_normalized=normalize_minmax(closes).tolist(),
            archetype=arch_by_date.get(cand["date"]),
            overlap_pct=r["overlap_pct"],
            n_candles_compared=n,
            prev_similarity_pct=round(max(0.0, 1.0 - r["prev_dist"]) * 100, 1),
            day_change_pct=float(cand.get("change_pct", 0)),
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
        computed_at=datetime.now().isoformat(),
    )


@router.post("/analyze", response_model=AnalyzeResponse)
async def run_analysis(
    req: AnalyzeRequest,
    request: Request,
    user: AuthUser = Depends(require_pro_access),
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

    # 10. Archetyp-Lookup aus den Daily-Features (Tages-Atlas-Klassifikator).
    # Fehlen die Features, bleiben die Badges einfach leer — kein Hard-Fail.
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
        logging.getLogger(__name__).warning(f"Archetyp-Lookup fehlgeschlagen: {e}")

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
