"""Response schemas for the Market Analogy Engine API."""

from pydantic import BaseModel, Field
from typing import Any


# --- Building blocks ---

class OHLCCandle(BaseModel):
    timestamp: str
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0


class DayFeatures(BaseModel):
    date: str
    open: float
    high: float
    low: float
    close: float
    change_pct: float
    range_pct: float
    gap_pct: float | None = None
    direction: int
    weekday: int
    close_position: float = 0.5
    volatility: float = 0.0
    first_hour_direction: int = 0
    first_hour_change_pct: float = 0.0
    events: list[str] = []
    nearby_events: dict[str, Any] = {}
    num_candles: int = 0


class SimilarDay(BaseModel):
    rank: int
    match_date: str
    match_features: DayFeatures
    match_candles: list[OHLCCandle]
    match_closes_normalized: list[float]
    next_day_date: str
    next_day_features: DayFeatures
    next_day_candles: list[OHLCCandle]
    next_day_closes_normalized: list[float]
    total_score: float
    pattern_score: float
    context_score: float
    market_score: float
    event_score: float
    similarity_pct: float
    today_match_pct: float | None = None
    n_candles_compared: int | None = None
    original_rank: int | None = None
    # Archetype badges (day-atlas classifier, taken from the daily features)
    match_archetype: str | None = None
    next_archetype: str | None = None


class ScenarioTargets(BaseModel):
    count: int
    avg_change_pct: float
    median_change_pct: float
    avg_range_pct: float
    avg_high_pct: float
    avg_low_pct: float
    target_close: float | None = None
    target_high: float | None = None
    target_low: float | None = None
    target_close_pts: float | None = None
    target_high_pts: float | None = None
    target_low_pts: float | None = None
    range_pts: float | None = None


class OutcomeStats(BaseModel):
    count: int
    bullish_pct: float = 0.0
    bearish_pct: float = 0.0
    range_pct: float = 0.0
    avg_change_pct: float = 0.0
    median_change_pct: float = 0.0
    avg_range_pct: float = 0.0
    avg_gap_pct: float = 0.0
    best_change_pct: float = 0.0
    worst_change_pct: float = 0.0
    std_change_pct: float = 0.0
    targets: dict[str, ScenarioTargets] = {}


# --- Top-level responses ---

class AnalyzeResponse(BaseModel):
    market: str
    timeframe: str
    reference_day: DayFeatures
    reference_candles: list[OHLCCandle]
    reference_closes_normalized: list[float]
    today: DayFeatures | None = None
    today_candles: list[OHLCCandle] | None = None
    similar_days: list[SimilarDay]
    outcome_stats: OutcomeStats
    ref_open_target: float
    computed_at: str
    reference_archetype: str | None = None
    today_archetype: str | None = None


class MarketInfo(BaseModel):
    id: str
    name: str
    timezone: str = "UTC"
    trading_hours: list[str] = []
    timeframes: list[str] = []
    date_range: dict[str, list[str] | None] = {}


class MarketsResponse(BaseModel):
    markets: list[MarketInfo]


class MarketOverviewItem(BaseModel):
    market: str
    status: str  # "ok", "insufficient_data", "error", "no_matches"
    ref_date: str | None = None
    ref_change: float | None = None
    top_match_date: str | None = None
    similarity_pct: float | None = None
    ft_date: str | None = None
    ft_change: float | None = None
    ft_direction: str | None = None
    bullish_pct: float | None = None
    bearish_pct: float | None = None
    range_pct: float | None = None
    avg_change: float | None = None
    today_date: str | None = None
    today_candles: int | None = None
    today_match_pct: float | None = None
    ref_closes_norm: list[float] | None = None
    match_closes_norm: list[float] | None = None
    ft_closes_norm: list[float] | None = None
    today_closes_norm: list[float] | None = None
    error_message: str | None = None


class OverviewResponse(BaseModel):
    markets: list[MarketOverviewItem]
    computed_at: str


class HealthResponse(BaseModel):
    status: str
    markets_loaded: int
    last_data_update: str | None = None


# ─── Setup-Search Engine ─────────────────────────────────────────────────────

class AnchorOption(BaseModel):
    """One available anchor for a market."""
    key: str = Field(..., description="Anchor ID, e.g. 'eu1_15m'")
    label: str = Field(..., description="Human label, e.g. 'EU 1st 15min'")
    description: str = Field(..., description="Time window, e.g. '09:00–09:15'")


class PredicateOption(BaseModel):
    """One available predicate for an anchor or 'day'."""
    id: str = Field(..., description="Predicate ID")
    label: str = Field(..., description="Human label")
    scope: str = Field(..., description="'anchor' or 'day'")


class SetupSearchAnchorsResponse(BaseModel):
    market: str
    anchors: list[AnchorOption]
    anchor_predicates: list[PredicateOption]  # apply to anchor candles
    day_predicates: list[PredicateOption]     # apply to whole-day
    available_events: list[str]               # e.g. ['FOMC', 'NFP', 'CPI', ...]
    # Gap filter definition for THIS market, shown verbatim in the UI —
    # a filter whose threshold is invisible is not testable.
    gap_threshold_pct: float = 0.10
    big_gap_threshold_pct: float = 0.50


class MatchingDay(BaseModel):
    """One filtered day with its anchor & whole-day features + OHLC."""
    date: str
    weekday: int
    day_open: float | None = None
    day_high: float | None = None
    day_low: float | None = None
    day_close: float | None = None
    day_range: float | None = None
    day_bullish: bool | None = None
    gap_pct: float | None = None
    gap_direction: str | None = None
    events_today: str = "None"
    prev_event: str = "None"
    prev_event_days: int = 999
    next_event: str = "None"
    next_event_days: int = 999
    onr_high: float | None = None
    onr_low: float | None = None
    archetype: str | None = None
    day_close_above_onr: bool | None = None
    day_close_below_onr: bool | None = None
    day_close_inside_onr: bool | None = None
    candles: list[OHLCCandle] = []  # day-session candles for charting
    candle_labels: list[str] = []   # per-candle session-position label (1,2,...) — EU yellow, US blue
    anchor_windows: list["AnchorWindow"] = []  # highlights for chart (EU/US/Gold/FX)
    eu_candles: int = 0    # count of candles inside EU session window
    us_candles: int = 0    # count of candles inside US session window
    # Top-match ranking (only set when rank_by_yesterday=true)
    match_rank: int | None = None              # 1 = best match, 2 = second best, ...
    yesterday_similarity: float | None = None  # 0..1, higher = more similar prev-day to yesterday
    # Cross-market context: present when extra_markets were filtered
    extra_markets: dict[str, "ExtraMarketSnapshot"] = {}


class AnchorWindow(BaseModel):
    """One anchor highlight for the chart (yellow=15min, blue=5min)."""
    label: str
    start_iso: str
    duration_min: int


class ExtraMarketSnapshot(BaseModel):
    """Compact summary + candles of an additional market on the same date."""
    day_bullish: bool | None = None
    day_open: float | None = None
    day_close: float | None = None
    day_change_pct: float | None = None
    day_range_pct: float | None = None
    gap_direction: str = "No Data"
    candles: list[OHLCCandle] = []


class OutcomeBin(BaseModel):
    """Stats for one outcome bucket (bull / bear / range) on the follow-up day."""
    count: int
    pct: float
    avg_change_pct: float
    avg_range_pct: float
    avg_high_pct: float
    avg_low_pct: float
    median_change_pct: float


class SetupSearchProjection(BaseModel):
    """Outcome stats computed from the FOLLOW-UP day of each matched day."""
    count: int = 0
    bullish_pct: float = 0.0
    bearish_pct: float = 0.0
    range_pct: float = 0.0
    avg_change_pct: float = 0.0
    median_change_pct: float = 0.0
    avg_range_pct: float = 0.0
    avg_gap_pct: float = 0.0
    best_change_pct: float = 0.0
    worst_change_pct: float = 0.0
    std_change_pct: float = 0.0
    bull: OutcomeBin | None = None
    bear: OutcomeBin | None = None
    range_bin: OutcomeBin | None = None


class ConditionalRow(BaseModel):
    """One row of the conditional analysis (bullish % by gap or event)."""
    label: str
    n: int
    bull_pct: float
    avg_range: float | None = None


class SecondaryResult(BaseModel):
    """Second market alone — same shape of numbers as the primary block."""
    market: str
    n_matches: int
    n_total: int
    match_pct: float
    days: list[MatchingDay]
    projection: SetupSearchProjection | None = None


class BothPair(BaseModel):
    """One matching day on which BOTH markets satisfied their conditions."""
    date: str
    primary: MatchingDay
    secondary: MatchingDay


class BothSection(BaseModel):
    """Intersection cohort. Projections are computed on the INTERSECTION
    days, per market — 'how did market X go on when both setups held'."""
    n_both: int
    pairs: list[BothPair]
    projection_primary: SetupSearchProjection | None = None
    projection_secondary: SetupSearchProjection | None = None


class SetupSearchResponse(BaseModel):
    market: str
    n_matches: int
    n_total: int
    match_pct: float
    days: list[MatchingDay]
    projection: SetupSearchProjection | None = None
    by_gap: list[ConditionalRow] = []      # bullish % per gap direction
    by_event: list[ConditionalRow] = []    # bullish % per event flag
    # Period the search ran on — n_total and match_pct refer to THIS window.
    corpus_from: str | None = None
    corpus_years: float = 0                # 0 = whole corpus
    # Second-market panel (Timon 2026-07-23): market 2 alone + the
    # matching-days intersection. None when no second market was requested.
    secondary: SecondaryResult | None = None
    both: BothSection | None = None


# ─── Auto-Suggest / Today-Features ───────────────────────────────────────────

class ChipSuggestion(BaseModel):
    """A single suggested chip filter (anchor + predicate)."""
    anchor: str
    pred: str


class ReadyAnchor(BaseModel):
    """One anchor candle that is already printed today, with its properties."""
    key: str
    label: str
    description: str
    is_printed: bool
    # Predicate IDs that are TRUE for this anchor today (e.g. ["bullish", "above_onr", "strong_body"])
    properties: list[str] = []


class YesterdaySummary(BaseModel):
    date: str
    day_open: float | None = None
    day_close: float | None = None
    day_change_pct: float | None = None
    day_range_pct: float | None = None
    day_bullish: bool | None = None
    gap_direction: str = "No Data"
    gap_pct: float | None = None


class TodayFeaturesResponse(BaseModel):
    market: str
    date: str                       # Date of the latest available data
    current_date: str = ""          # Server's current calendar date (ISO)
    is_today: bool = True           # True if `date` == server today
    has_data: bool
    anchors: list[ReadyAnchor] = []
    day_properties: list[str] = []
    # Suggested chips combining the most informative properties of printed anchors
    suggested_chips: list[ChipSuggestion] = []
    yesterday: YesterdaySummary | None = None
    # Today's chart data (for reference display at the top of the UI)
    today_candles: list[OHLCCandle] = []
    today_candle_labels: list[str] = []
    today_anchor_windows: list[AnchorWindow] = []
    today_eu_candles: int = 0
    today_us_candles: int = 0
    today_day_open: float | None = None
    today_day_high: float | None = None
    today_day_low: float | None = None
    today_day_close: float | None = None
    today_onr_high: float | None = None
    today_onr_low: float | None = None
    today_gap_pct: float | None = None
    today_gap_direction: str = "No Data"
    # Bounds of the cash session that today_day_open / today_day_close /
    # today_gap_pct refer to. The chart runs longer than this session, so the
    # UI labels the numbers with these times and marks the close on the chart.
    today_session_open_iso: str | None = None
    today_session_close_iso: str | None = None
    # True once the cash session is over, i.e. today_day_close is final and
    # no longer just the last printed candle.
    today_session_closed: bool = False


# ─── Today analogs (TODAY is the reference, not a next day) ─────────────────

class TodayAnalog(BaseModel):
    """A historical day with high overlap with today."""
    rank: int
    date: str
    features: DayFeatures
    candles: list[OHLCCandle]
    closes_normalized: list[float]
    archetype: str | None = None
    overlap_pct: float                  # overlap of the first n session candles
    n_candles_compared: int             # candles compared, counted from session open
    split_index: int = 0                # marker position in THIS day's candle array
    overlap_end_ts: str | None = None   # clock time the overlap reaches to
    gap_pct: float | None = None        # the gap the ranking used (see today_gap_basis)
    onr_pct: float | None = None        # overnight range, None = no overnight data
    onr_rel: str | None = None          # above | below | inside
    anchor_eu_dist: float | None = None  # 0 = identical EU 15min anchor candle
    anchor_us_dist: float | None = None
    # EU/US anchor bands for the chart — the analog is judged on these candles,
    # so they have to be visible on it, exactly as on today's chart.
    anchor_windows: list[AnchorWindow] = []
    prev_similarity_pct: float          # previous-day context (reference only)
    day_change_pct: float               # cash session open -> close (array fallback)
    session_close_iso: str | None = None  # cash close of this day, marked on its chart
    rest_change_pct: float | None = None  # from the overlap point to the close
    rest_high_pct: float | None = None
    rest_low_pct: float | None = None
    rest_candles: int = 0


class RestOutcome(BaseModel):
    """How the analog days went on from the overlap point."""
    count: int
    bull: int = 0
    bear: int = 0
    range_n: int = 0
    avg_change_pct: float = 0.0
    median_change_pct: float = 0.0
    best_change_pct: float = 0.0
    worst_change_pct: float = 0.0
    avg_high_pct: float = 0.0
    avg_low_pct: float = 0.0
    target_close: float | None = None   # points, computed from the current price
    target_high: float | None = None
    target_low: float | None = None


class TodayAnalogsResponse(BaseModel):
    market: str
    timeframe: str
    today: DayFeatures
    today_candles: list[OHLCCandle]
    today_closes_normalized: list[float]
    today_n_candles: int
    today_is_complete: bool             # no remaining horizon left
    today_archetype: str | None = None
    prev: DayFeatures | None = None     # the previous day — reference only
    current_price: float
    analogs: list[TodayAnalog]
    rest_outcome: RestOutcome | None = None
    # Search pool the analogs were drawn from — without it the period selector
    # would silently change the result (n belongs next to every number).
    corpus_days: int = 0
    corpus_from: str | None = None
    corpus_years: float = 0             # 0 = whole corpus
    # Today's session-boundary context. onr None = today has no overnight data,
    # then the overnight component scored neutral for every candidate.
    today_gap_pct: float | None = None
    # "cash"    = cash open vs previous cash close, read from the daily features
    #             (same number as stage 1 and Setup Search);
    # "session" = fallback while today has no feature row yet: display-session
    #             open vs previous display-session close.
    today_gap_basis: str = "session"
    # Previous day's cash-session change (features); None = not in the features.
    prev_change_pct: float | None = None
    today_onr_pct: float | None = None
    today_onr_rel: str | None = None    # above | below | inside the overnight range
    # Anchor precondition: which anchor candles a day HAD to reproduce, which
    # were skipped as near-dojis, and how many days survived it.
    anchor_required: dict[str, bool] = {}
    anchor_skipped_doji: list[str] = []
    cohort_days: int = 0
    # Which score components today could actually supply, already renormalised.
    # A component missing here did NOT influence the ranking.
    active_weights: dict[str, float] = {}
    computed_at: str


# ─── Day context (before/after chart, slideshow detail) ─────────────────────

class DayContextResponse(BaseModel):
    """A trading day with previous-day and next-day session for the context chart."""
    market: str
    date: str
    timeframe: str
    prev_date: str | None = None
    next_date: str | None = None
    prev_candles: list[OHLCCandle] = []
    day_candles: list[OHLCCandle] = []
    next_candles: list[OHLCCandle] = []
    anchor_windows: list[AnchorWindow] = []
    onr_high: float | None = None
    onr_low: float | None = None
    archetype: str | None = None
    session_close_iso: str | None = None  # cash close of `date`, marked on the chart


# ─── Atlas (archetype gallery) ───────────────────────────────────────────────

class AtlasDay(BaseModel):
    """One day of the archetype gallery."""
    date: str
    weekday: int
    archetype: str
    typicality: float
    day_change_pct: float | None = None
    day_range_pct: float | None = None
    gap_direction: str = "No Data"
    events_today: str = "None"
    candles: list[OHLCCandle] = []


class AtlasResponse(BaseModel):
    market: str
    archetype: str                    # requested category
    counts: dict[str, int] = {}       # base rates: days per archetype (whole corpus)
    n_total: int = 0                  # classified days in total
    n_category: int = 0               # days in the requested category
    days: list[AtlasDay] = []         # sorted by typicality (clearest first)
    offset: int = 0
    limit: int = 0


# ─── Training (eye trainer) ──────────────────────────────────────────────────

class TrainingBaseRates(BaseModel):
    """Honest benchmark: class distribution of the test truth in the corpus."""
    n: int
    long_n: int
    short_n: int
    chop_n: int
    long_pct: float
    short_pct: float
    chop_pct: float


class TrainingRoundResponse(BaseModel):
    market: str
    date: str                     # the frontend only shows the date on resolution
    weekday: int
    candles: list[OHLCCandle]     # full session; the frontend hides everything from the cut on
    onr_candles: list[OHLCCandle] = []  # overnight candles BEFORE the session
    onr_high: float | None = None
    onr_low: float | None = None
    anchor_windows: list[AnchorWindow] = []
    cut_index: int                # default cut = end of the 7th 15min candle
    truth: str                    # 'L' | 'S' | 'C' (mechanical test truth)
    archetype: str | None = None
    day_change_pct: float | None = None
    gap_direction: str = "No Data"
    events_today: str = "None"
    base_rates: TrainingBaseRates


# Resolve forward reference for MatchingDay.extra_markets
MatchingDay.model_rebuild()

