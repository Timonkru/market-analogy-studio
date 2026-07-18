"""
Overview endpoint — multi-market overview.
Ported from app.py compute_market_overview logic.
"""

import numpy as np
import logging
from datetime import datetime
from fastapi import APIRouter, Request, Depends

from auth.supabase_jwt import require_pro_access, AuthUser
from engine.data_loader import load_market_data_with_live, get_available_markets
from engine.preprocessor import extract_all_day_features, normalize_minmax, detect_today_features
from engine.similarity_engine import find_similar_days, compute_outcome_stats, rerank_by_today_start
from engine.calendar_service import create_sample_calendar, tag_days_with_events
from schemas.requests import OverviewRequest
from schemas.responses import OverviewResponse, MarketOverviewItem

router = APIRouter(tags=["overview"])
logger = logging.getLogger(__name__)


def _safe_float(v) -> float | None:
    if v is None:
        return None
    return round(float(v), 2)


def _analyze_single_market(
    market: str,
    timeframe: str,
    use_live: bool,
    config: dict,
) -> MarketOverviewItem:
    """Run analysis for a single market and return overview data."""
    try:
        df = load_market_data_with_live(market, timeframe, auto_update=use_live)
        if df is None or df.empty:
            return MarketOverviewItem(market=market, status="no_data")

        all_features = extract_all_day_features(df)
        if len(all_features) < 5:
            return MarketOverviewItem(market=market, status="insufficient_data")

        # Tag with events
        calendar = create_sample_calendar()
        tag_days_with_events(all_features, calendar)

        # Reference day = second-to-last
        ref_day = all_features[-2]

        # Find top matches (use top 5 for stats)
        sim_config = config.get("similarity", {})
        results = find_similar_days(
            ref_day,
            all_features,
            top_n=5,
            dtw_window=sim_config.get("dtw_window", 5),
            weekday_tolerance=sim_config.get("prefilter", {}).get("weekday_tolerance", 1),
            max_candidates=sim_config.get("candidate_limit", 200),
        )

        if not results:
            return MarketOverviewItem(market=market, status="no_matches", ref_date=ref_day["date"])

        # Detect today
        today = detect_today_features(all_features, ref_day["date"])
        if today is not None:
            results = rerank_by_today_start(results, today, today_weight=0.30)

        # Stats from top 5
        stats = compute_outcome_stats(results)

        # Top match
        top = results[0]
        candidate = top["candidate"]
        next_day = top.get("next_day", {})
        ft_change = next_day.get("change_pct", 0)

        # Determine direction
        if ft_change > 0.15:
            ft_dir = "Bull"
        elif ft_change < -0.15:
            ft_dir = "Bear"
        else:
            ft_dir = "Range"

        # Normalized closes for mini overlay chart
        ref_norm = normalize_minmax(ref_day["closes"]).tolist()
        match_norm = normalize_minmax(candidate["closes"]).tolist()
        ft_norm = normalize_minmax(next_day["closes"]).tolist() if next_day and "closes" in next_day else None
        today_norm = normalize_minmax(today["closes"]).tolist() if today else None

        return MarketOverviewItem(
            market=market,
            status="ok",
            ref_date=ref_day["date"],
            ref_change=_safe_float(ref_day.get("change_pct")),
            top_match_date=candidate["date"],
            similarity_pct=round(max(0, (1 - float(top["total_score"]))) * 100, 1),
            ft_date=next_day.get("date"),
            ft_change=_safe_float(ft_change),
            ft_direction=ft_dir,
            bullish_pct=_safe_float(stats.get("bullish_pct")),
            bearish_pct=_safe_float(stats.get("bearish_pct")),
            range_pct=_safe_float(stats.get("range_pct")),
            avg_change=_safe_float(stats.get("avg_change_pct")),
            today_date=today["date"] if today else None,
            today_candles=today["num_candles"] if today else None,
            today_match_pct=_safe_float(top.get("today_match_pct")),
            ref_closes_norm=ref_norm,
            match_closes_norm=match_norm,
            ft_closes_norm=ft_norm,
            today_closes_norm=today_norm,
        )

    except Exception as e:
        logger.error(f"Overview error for {market}: {e}", exc_info=True)
        return MarketOverviewItem(market=market, status="error", error_message=str(e))


@router.post("/overview", response_model=OverviewResponse)
async def get_overview(
    req: OverviewRequest,
    request: Request,
    user: AuthUser = Depends(require_pro_access),
):
    """Multi-market overview with compact analysis per market."""
    config = request.app.state.config

    # Determine which markets to analyze
    if req.markets:
        market_ids = req.markets
    else:
        market_ids = get_available_markets()

    items = []
    for market_id in market_ids:
        item = _analyze_single_market(market_id, req.timeframe, req.use_live_data, config)
        items.append(item)

    return OverviewResponse(
        markets=items,
        computed_at=datetime.now().isoformat(),
    )
