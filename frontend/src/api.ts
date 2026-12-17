/**
 * API client — types mirror backend/schemas/*.py.
 * All calls go through the Vite proxy (/api → :8020).
 */

export interface MarketInfo {
  id: string
  name: string
  timezone: string
  trading_hours: string[]
  timeframes: string[]
  date_range: Record<string, [string, string] | null>
}

export interface OHLCCandle {
  timestamp: string
  open: number
  high: number
  low: number
  close: number
  volume: number
}

export interface DayFeatures {
  date: string
  open: number
  high: number
  low: number
  close: number
  change_pct: number
  range_pct: number
  gap_pct: number | null
  direction: number
  weekday: number
  close_position: number
  volatility: number
  first_hour_direction: number
  first_hour_change_pct: number
  events: string[]
  num_candles: number
}

export interface SimilarDay {
  rank: number
  match_date: string
  match_features: DayFeatures
  match_candles: OHLCCandle[]
  match_closes_normalized: number[]
  next_day_date: string
  next_day_features: DayFeatures
  next_day_candles: OHLCCandle[]
  next_day_closes_normalized: number[]
  total_score: number
  pattern_score: number
  context_score: number
  market_score: number
  event_score: number
  similarity_pct: number
  today_match_pct: number | null
  match_archetype: string | null
  next_archetype: string | null
}

export interface ScenarioTargets {
  count: number
  avg_change_pct: number
  median_change_pct: number
  avg_range_pct: number
  avg_high_pct: number
  avg_low_pct: number
  target_close: number | null
  target_high: number | null
  target_low: number | null
  target_close_pts: number | null
  target_high_pts: number | null
  target_low_pts: number | null
}

export interface OutcomeStats {
  count: number
  bullish_pct: number
  bearish_pct: number
  range_pct: number
  avg_change_pct: number
  median_change_pct: number
  avg_range_pct: number
  best_change_pct: number
  worst_change_pct: number
  std_change_pct: number
  targets: Record<string, ScenarioTargets>
}

export interface AnalyzeResponse {
  market: string
  timeframe: string
  reference_day: DayFeatures
  reference_candles: OHLCCandle[]
  reference_closes_normalized: number[]
  today: DayFeatures | null
  today_candles: OHLCCandle[] | null
  similar_days: SimilarDay[]
  outcome_stats: OutcomeStats
  ref_open_target: number
  computed_at: string
  reference_archetype: string | null
  today_archetype: string | null
}

export interface ReadyAnchor {
  key: string
  label: string
  description: string
  is_printed: boolean
  properties: string[]
}

export interface YesterdaySummary {
  date: string
  day_open: number | null
  day_close: number | null
  day_change_pct: number | null
  day_range_pct: number | null
  day_bullish: boolean | null
  gap_direction: string
  gap_pct: number | null
}

export interface AnchorWindow {
  label: string
  start_iso: string
  duration_min: number
}

export interface TodayFeaturesResponse {
  market: string
  date: string
  current_date: string
  is_today: boolean
  has_data: boolean
  anchors: ReadyAnchor[]
  day_properties: string[]
  suggested_chips: { anchor: string; pred: string }[]
  yesterday: YesterdaySummary | null
  today_candles: OHLCCandle[]
  today_candle_labels: string[]
  today_anchor_windows: AnchorWindow[]
  today_day_open: number | null
  today_day_high: number | null
  today_day_low: number | null
  today_day_close: number | null
  today_onr_high: number | null
  today_onr_low: number | null
  today_gap_pct: number | null
  today_gap_direction: string
  /** Bounds of the cash session that open/close/day/gap above refer to. The
   *  chart runs longer, so the numbers are labelled with these times. */
  today_session_open_iso: string | null
  today_session_close_iso: string | null
  /** Cash session over — today_day_close is final, not the last candle. */
  today_session_closed: boolean
}

async function jsonOrThrow(r: Response) {
  if (!r.ok) {
    let detail = `${r.status}`
    try {
      const body = await r.json()
      if (body.detail) detail = `${r.status}: ${body.detail}`
    } catch {
      /* body not readable — status is enough */
    }
    throw new Error(detail)
  }
  return r.json()
}

export function getMarkets(): Promise<{ markets: MarketInfo[] }> {
  return fetch('/api/markets').then(jsonOrThrow)
}

export function getTodayFeatures(
  market: string,
  timeframe: '15min' | '5min' = '15min',
): Promise<TodayFeaturesResponse> {
  const p = new URLSearchParams({ market, timeframe })
  return fetch(`/api/setup-search/today-features?${p}`).then(jsonOrThrow)
}

/** Progress of a running cold feature build (20-240s per market). Polled
 *  while a data request is in flight so the wait shows a bar + ETA. */
export interface BuildStatus {
  building: boolean
  done?: number
  total?: number
  pct?: number
  eta_seconds?: number | null
}

export function getBuildStatus(market: string): Promise<BuildStatus> {
  const p = new URLSearchParams({ market })
  return fetch(`/api/setup-search/build-status?${p}`).then(jsonOrThrow)
}

// ─── Today analogy (today = the reference) ──────────────────────────────────

export interface TodayAnalog {
  rank: number
  date: string
  features: DayFeatures
  candles: OHLCCandle[]
  closes_normalized: number[]
  archetype: string | null
  overlap_pct: number
  n_candles_compared: number
  /** Marker position inside THIS day's own candle array (candles/closes_normalized). */
  split_index: number
  /** Clock time the overlap reaches to — the marker is labelled with it. */
  overlap_end_ts: string | null
  gap_pct: number | null
  onr_pct: number | null
  onr_rel: string | null
  anchor_eu_dist: number | null
  anchor_us_dist: number | null
  anchor_windows: AnchorWindow[]
  prev_similarity_pct: number
  /** Cash session open → close, same definition as stage 1 / Atlas. */
  day_change_pct: number
  /** Cash close of this day — marked on its chart. */
  session_close_iso: string | null
  rest_change_pct: number | null
  rest_high_pct: number | null
  rest_low_pct: number | null
  rest_candles: number
}

export interface RestOutcome {
  count: number
  bull: number
  bear: number
  range_n: number
  avg_change_pct: number
  median_change_pct: number
  best_change_pct: number
  worst_change_pct: number
  avg_high_pct: number
  avg_low_pct: number
  target_close: number | null
  target_high: number | null
  target_low: number | null
}

export interface TodayAnalogsResponse {
  market: string
  timeframe: string
  today: DayFeatures
  today_candles: OHLCCandle[]
  today_closes_normalized: number[]
  today_n_candles: number
  today_is_complete: boolean
  today_archetype: string | null
  prev: DayFeatures | null
  current_price: number
  analogs: TodayAnalog[]
  rest_outcome: RestOutcome | null
  corpus_days: number
  corpus_from: string | null
  corpus_years: number
  today_gap_pct: number | null
  /** 'cash' = cash open vs previous cash close (same number as stage 1);
   *  'session' = fallback while today has no feature row yet. */
  today_gap_basis: 'cash' | 'session'
  /** Previous day's cash-session change; null = not in the features. */
  prev_change_pct: number | null
  today_onr_pct: number | null
  today_onr_rel: string | null
  /** Anchor candles a day HAD to reproduce (hard precondition). */
  anchor_required: Record<string, boolean>
  /** Anchors left out of the precondition because they are near-dojis. */
  anchor_skipped_doji: string[]
  /** Days that satisfied the precondition — the cohort the analogs come from. */
  cohort_days: number
  /** Score components that actually ranked today, already renormalised.
   *  A component missing here did NOT influence the order. */
  active_weights: Record<string, number>
  computed_at: string
}

export function postAnalyzeToday(
  market: string,
  topN = 10,
  years = 0,
): Promise<TodayAnalogsResponse> {
  return fetch('/api/analyze/today', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ market, timeframe: '15min', top_n: topN, years }),
  }).then(jsonOrThrow)
}

// ─── Setup Search ────────────────────────────────────────────────────────────

export interface AnchorOption {
  key: string
  label: string
  description: string
}

export interface PredicateOption {
  id: string
  label: string
  scope: 'anchor' | 'day'
}

export interface AnchorsResponse {
  market: string
  anchors: AnchorOption[]
  anchor_predicates: PredicateOption[]
  day_predicates: PredicateOption[]
  available_events: string[]
  /** Gap filter definition for this market — shown verbatim in the UI. */
  gap_threshold_pct: number
  big_gap_threshold_pct: number
}

export interface ChipFilter {
  anchor: string
  pred: string
}

export interface MatchingDay {
  date: string
  weekday: number
  day_open: number | null
  day_close: number | null
  day_range: number | null
  day_bullish: boolean | null
  gap_pct: number | null
  gap_direction: string | null
  events_today: string
  archetype: string | null
  onr_high: number | null
  onr_low: number | null
  candles: OHLCCandle[]
  anchor_windows: AnchorWindow[]
  match_rank: number | null
  yesterday_similarity: number | null
}

export interface OutcomeBin {
  count: number
  pct: number
  avg_change_pct: number
  avg_range_pct: number
  avg_high_pct: number
  avg_low_pct: number
  median_change_pct: number
}

export interface SetupSearchProjection {
  count: number
  bullish_pct: number
  bearish_pct: number
  range_pct: number
  avg_change_pct: number
  median_change_pct: number
  avg_range_pct: number
  best_change_pct: number
  worst_change_pct: number
  std_change_pct: number
  bull: OutcomeBin | null
  bear: OutcomeBin | null
  range_bin: OutcomeBin | null
}

export interface ConditionalRow {
  label: string
  n: number
  bull_pct: number
  avg_range: number | null
}

export interface SecondaryResult {
  market: string
  n_matches: number
  n_total: number
  match_pct: number
  days: MatchingDay[]
  projection: SetupSearchProjection | null
}

export interface BothPair {
  date: string
  primary: MatchingDay
  secondary: MatchingDay
}

export interface BothSection {
  n_both: number
  pairs: BothPair[]
  projection_primary: SetupSearchProjection | null
  projection_secondary: SetupSearchProjection | null
}

export interface SetupSearchResponse {
  market: string
  n_matches: number
  n_total: number
  match_pct: number
  days: MatchingDay[]
  projection: SetupSearchProjection | null
  by_gap: ConditionalRow[]
  by_event: ConditionalRow[]
  /** Period the search ran on — n_total and match_pct refer to THIS window. */
  corpus_from: string | null
  corpus_years: number
  /** Second-market panel: market 2 alone + matching-days intersection. */
  secondary: SecondaryResult | null
  both: BothSection | null
}

export interface SecondMarketFilter {
  market: string
  chips: ChipFilter[]
  gap: string
  archetypes: string[]
}

export interface SetupSearchQuery {
  market: string
  chips: ChipFilter[]
  weekdays: number[] | null
  gap: string
  archetypes: string[]
  events: string[]
  event_proximity: string
  date_from?: string | null
  date_to?: string | null
  years?: number
  max_results?: number
  offset?: number
  second?: SecondMarketFilter | null
}

export function getAnchors(market: string): Promise<AnchorsResponse> {
  return fetch(`/api/setup-search/anchors?market=${encodeURIComponent(market)}`).then(jsonOrThrow)
}

export function postFilter(q: SetupSearchQuery): Promise<SetupSearchResponse> {
  return fetch('/api/setup-search/filter', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      market: q.market,
      chips: q.chips,
      weekdays: q.weekdays,
      gap: q.gap,
      archetypes: q.archetypes,
      events: q.events,
      event_proximity: q.event_proximity,
      date_from: q.date_from ?? null,
      date_to: q.date_to ?? null,
      years: q.years ?? 0,
      include_projection: true,
      max_results: q.max_results ?? 60,
      offset: q.offset ?? 0,
      second: q.second ?? null,
    }),
  }).then(jsonOrThrow)
}

// ─── Atlas ───────────────────────────────────────────────────────────────────

export interface AtlasDay {
  date: string
  weekday: number
  archetype: string
  typicality: number
  day_change_pct: number | null
  day_range_pct: number | null
  gap_direction: string
  events_today: string
  candles: OHLCCandle[]
}

export interface AtlasResponse {
  market: string
  archetype: string
  counts: Record<string, number>
  n_total: number
  n_category: number
  days: AtlasDay[]
  offset: number
  limit: number
}

export function getAtlas(
  market: string,
  archetype: string,
  offset = 0,
  limit = 24,
  years = 0,
): Promise<AtlasResponse> {
  const p = new URLSearchParams({
    market,
    archetype,
    offset: String(offset),
    limit: String(limit),
    years: String(years),
  })
  return fetch(`/api/atlas/gallery?${p}`).then(jsonOrThrow)
}

// ─── Day context (slideshow detail with before/after + 15m/5m) ──────────────

export interface DayContextResponse {
  market: string
  date: string
  timeframe: string
  prev_date: string | null
  next_date: string | null
  prev_candles: OHLCCandle[]
  day_candles: OHLCCandle[]
  next_candles: OHLCCandle[]
  anchor_windows: AnchorWindow[]
  onr_high: number | null
  onr_low: number | null
  archetype: string | null
  /** Cash close of `date` — marked on the chart. */
  session_close_iso: string | null
}

export function getDayContext(
  market: string,
  date: string,
  timeframe: '15min' | '5min',
): Promise<DayContextResponse> {
  const p = new URLSearchParams({ market, date, timeframe })
  return fetch(`/api/setup-search/day-context?${p}`).then(jsonOrThrow)
}

// ─── Training ───────────────────────────────────────────────────────────────

export interface TrainingBaseRates {
  n: number
  long_n: number
  short_n: number
  chop_n: number
  long_pct: number
  short_pct: number
  chop_pct: number
}

export interface TrainingRoundResponse {
  market: string
  date: string
  weekday: number
  candles: OHLCCandle[]
  onr_candles: OHLCCandle[]
  onr_high: number | null
  onr_low: number | null
  anchor_windows: AnchorWindow[]
  cut_index: number
  truth: string
  archetype: string | null
  day_change_pct: number | null
  gap_direction: string
  events_today: string
  base_rates: TrainingBaseRates
}

export function getTrainingRound(
  market: string,
  years = 0,
): Promise<TrainingRoundResponse> {
  const p = new URLSearchParams({ market, years: String(years) })
  return fetch(`/api/training/round?${p}`).then(jsonOrThrow)
}

export function postAnalyze(opts: {
  market: string
  reference_date?: string | null
  today_rerank: boolean
  top_n?: number
}): Promise<AnalyzeResponse> {
  return fetch('/api/analyze', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      market: opts.market,
      timeframe: '15min',
      reference_date: opts.reference_date ?? null,
      top_n: opts.top_n ?? 10,
      today_rerank: opts.today_rerank,
      use_live_data: false,
    }),
  }).then(jsonOrThrow)
}
