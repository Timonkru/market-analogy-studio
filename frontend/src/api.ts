/**
 * API-Client — Typen spiegeln backend/schemas/*.py.
 * Alle Aufrufe laufen über den Vite-Proxy (/api → :8020).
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
}

async function jsonOrThrow(r: Response) {
  if (!r.ok) {
    let detail = `${r.status}`
    try {
      const body = await r.json()
      if (body.detail) detail = `${r.status}: ${body.detail}`
    } catch {
      /* Körper nicht lesbar — Status reicht */
    }
    throw new Error(detail)
  }
  return r.json()
}

export function getMarkets(): Promise<{ markets: MarketInfo[] }> {
  return fetch('/api/markets').then(jsonOrThrow)
}

export function getTodayFeatures(market: string): Promise<TodayFeaturesResponse> {
  return fetch(`/api/setup-search/today-features?market=${encodeURIComponent(market)}`).then(
    jsonOrThrow,
  )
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
