"""Request schemas for the Market Analogy Engine API."""

from pydantic import BaseModel, Field


class AnalyzeRequest(BaseModel):
    market: str = Field(..., description="Market ID, e.g. 'DAX', 'NQ', 'EURUSD'")
    timeframe: str = Field("15min", description="'15min' or '5min'")
    reference_date: str | None = Field(None, description="Reference date YYYY-MM-DD, null = auto (latest - 1)")
    weights: dict[str, float] = Field(
        default={"pattern": 0.50, "context": 0.20, "market": 0.15, "events": 0.15},
        description="Similarity dimension weights (auto-normalized to sum=1)",
    )
    top_n: int = Field(10, ge=3, le=20, description="Number of similar days to return")
    overlay_count: int = Field(3, ge=1, le=5, description="Number of overlays to show")
    today_rerank: bool = Field(True, description="Re-rank by today's opening candles")
    today_weight: float = Field(0.30, ge=0.0, le=1.0, description="Weight for today reranking")
    use_live_data: bool = Field(True, description="Fetch latest data from yfinance")


class AnalyzeTodayRequest(BaseModel):
    """Today analogy: today's (partial) day as reference, previous day only context."""
    market: str = Field(..., description="Market ID, e.g. 'DAX'")
    timeframe: str = Field("15min", description="'15min' or '5min'")
    top_n: int = Field(10, ge=3, le=20)
    years: float = Field(
        0,
        ge=0,
        le=30,
        description="Only search for analogs in the last N years (0 = whole corpus). "
        "Same period selector as training (Timon 2026-07-22).",
    )


class OverviewRequest(BaseModel):
    markets: list[str] | None = Field(None, description="List of market IDs, null = all available")
    timeframe: str = Field("15min", description="'15min' or '5min'")
    use_live_data: bool = Field(True, description="Fetch latest data from yfinance")


# ─── Setup-Search Engine ─────────────────────────────────────────────────────

class ChipFilter(BaseModel):
    """One filter chip: anchor + predicate.
    anchor can be 'day' (whole day) or an anchor key like 'eu1_15m', 'us2_5m', etc.
    predicate is one of the predefined IDs: 'bullish', 'bearish', 'above_onr', etc.
    """
    anchor: str = Field(..., description="Anchor key, e.g. 'eu1_15m', 'us2_5m', or 'day'")
    pred: str = Field(..., description="Predicate ID, e.g. 'bullish', 'above_onr', 'strong_body'")


class ExtraMarketFilter(BaseModel):
    """One additional market filter — applied as AND-intersection with the primary market.
    Only chips are filterable per extra market (global filters apply to primary only)."""
    market: str = Field(..., description="Market ID, e.g. 'DOW'")
    chips: list[ChipFilter] = Field(default_factory=list, description="Filter chips for this market")


class SecondMarketFilter(BaseModel):
    """Second market panel (Timon 2026-07-23): own day-local conditions —
    chips, gap, archetypes. Calendar-global filters (period, weekdays,
    events) always apply to BOTH markets and live on the main request."""
    market: str = Field(..., description="Market ID, e.g. 'FTSE'")
    chips: list[ChipFilter] = Field(default_factory=list)
    gap: str = Field("Any")
    archetypes: list[str] = Field(default_factory=list)


class SetupSearchRequest(BaseModel):
    market: str = Field(..., description="Market ID, e.g. 'DAX'")
    chips: list[ChipFilter] = Field(default_factory=list, description="Active filter chips")
    # Global filters
    date_from: str | None = Field(None, description="From date YYYY-MM-DD")
    date_to: str | None = Field(None, description="To date YYYY-MM-DD")
    years: float = Field(
        0,
        ge=0,
        le=30,
        description="Only search the last N years (0 = whole corpus). Same period "
        "selector as today/training (Timon 2026-07-22).",
    )
    weekdays: list[int] | None = Field(None, description="Allowed weekdays (0=Mon, 4=Fri); null = all")
    gap: str = Field("Any", description="'Any' | 'Gap Up' | 'Gap Down' | 'No Gap' | 'Big Gap Up' | 'Big Gap Down'")
    archetypes: list[str] = Field(
        default_factory=list,
        description="Archetype filter (TREND_UP, TREND_DOWN, V_REV_UP, V_REV_DOWN, WHIPSAW, CHOP, NORMAL); empty = all",
    )
    events: list[str] = Field(default_factory=list, description="Event tags to filter, e.g. ['FOMC', 'NFP']")
    event_proximity: str = Field(
        "Any",
        description="'Any' | 'Day of event' | 'Day BEFORE' | 'Day AFTER' | 'Within +/-2 days' | 'Quiet (no event +/-3d)'",
    )
    # Output controls
    include_projection: bool = Field(True, description="Compute follow-up day outcome stats")
    max_results: int = Field(200, ge=1, le=2000, description="Cap on number of matching days returned")
    offset: int = Field(0, ge=0, description="Match offset for loading more (paging)")
    # Auto-suggest: re-rank matches by similarity of their prev-day to YESTERDAY
    rank_by_yesterday: bool = Field(False, description="Re-rank matches by yesterday-similarity for top picks")
    top_matches: int = Field(5, ge=1, le=20, description="How many top matches to flag")
    # Cross-market filter: only return days where ALL extra markets also satisfy their chips
    extra_markets: list[ExtraMarketFilter] = Field(
        default_factory=list, description="Additional markets filtered with AND-intersection"
    )
    # Second market panel — returns THREE result sets (primary alone,
    # secondary alone, matching days where both hold). Unlike extra_markets
    # it does NOT narrow the primary list.
    second: SecondMarketFilter | None = Field(None)


class SetupSearchAnchorsRequest(BaseModel):
    market: str = Field(..., description="Market ID")
