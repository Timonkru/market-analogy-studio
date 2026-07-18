"""Markets endpoint — list available markets with metadata."""

from fastapi import APIRouter, Request, Depends

from auth.supabase_jwt import require_pro_access, AuthUser
from engine.data_loader import get_available_markets, get_timeframe_daterange
from schemas.responses import MarketsResponse, MarketInfo

router = APIRouter(tags=["markets"])


@router.get("/markets", response_model=MarketsResponse)
async def list_markets(
    request: Request,
    user: AuthUser = Depends(require_pro_access),
):
    """List available markets with date ranges and metadata."""
    config = request.app.state.config
    available = get_available_markets()
    market_configs = config.get("markets", {})
    timeframes = config.get("timeframes", {}).get("available", ["15min", "5min"])

    items = []
    for market_id in available:
        mc = market_configs.get(market_id, {})

        # Get date ranges for each timeframe
        date_ranges = {}
        for tf in timeframes:
            dr = get_timeframe_daterange(market_id, tf)
            date_ranges[tf] = list(dr) if dr else None

        items.append(MarketInfo(
            id=market_id,
            name=mc.get("name", market_id),
            timezone=mc.get("timezone", "UTC"),
            trading_hours=mc.get("trading_hours", []),
            timeframes=[tf for tf in timeframes if date_ranges.get(tf) is not None],
            date_range=date_ranges,
        ))

    return MarketsResponse(markets=items)
