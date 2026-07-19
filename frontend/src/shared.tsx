/**
 * Shared result language: formatters + archetype badges + modal.
 * One place for everything that has to look the same in every way in.
 */

import { useEffect, useState, type ReactNode } from 'react'
import type { DayContextResponse } from './api'
import { getDayContext } from './api'
import CandleChart from './CandleChart'

export const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

export const ARCHETYPES = [
  'TREND_UP',
  'TREND_DOWN',
  'V_REV_UP',
  'V_REV_DOWN',
  'WHIPSAW',
  'CHOP',
  'NORMAL',
] as const

export const ARCH_LABELS: Record<string, string> = {
  TREND_UP: 'Trend ↑',
  TREND_DOWN: 'Trend ↓',
  V_REV_UP: 'V-Rev ↑',
  V_REV_DOWN: 'V-Rev ↓',
  WHIPSAW: 'Whipsaw',
  CHOP: 'Chop',
  NORMAL: 'Normal',
}

export function fmtDate(iso: string | undefined | null): string {
  if (!iso) return '–'
  const d = new Date(iso)
  if (isNaN(d.getTime())) return iso
  return `${WEEKDAYS[(d.getDay() + 6) % 7]} ${d.toLocaleDateString('de-DE', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  })}`
}

export function fmtNum(v: number | null | undefined, digits = 2): string {
  if (v == null || isNaN(v)) return '–'
  return v.toLocaleString('de-DE', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
}

export function fmtPct(v: number | null | undefined, digits = 2): string {
  if (v == null || isNaN(v)) return '–'
  const s = v > 0 ? '+' : ''
  return `${s}${fmtNum(v, digits)} %`
}

export function pctClass(v: number | null | undefined): string {
  if (v == null || isNaN(v) || Math.abs(v) < 0.005) return ''
  return v > 0 ? 'pos' : 'neg'
}

/**
 * Slideshow detail (same click behaviour in every way in):
 * slides in inline, shows the day WITH previous/next day context
 * (dimmed, session boundary lines), 15m/5m toggle, ◀ ▶ navigation.
 */
export function SlideshowPanel({
  market,
  dates,
  index,
  onIndex,
  onClose,
  splitFor,
  renderFacts,
}: {
  market: string
  dates: string[]
  index: number
  onIndex: (i: number) => void
  onClose: () => void
  /** "now" line: overlap candle count (15min) per index — live days only. */
  splitFor?: (i: number) => number | undefined
  renderFacts?: (i: number) => ReactNode
}) {
  const [tf, setTf] = useState<'15min' | '5min'>('15min')
  const [ctx, setCtx] = useState<DayContextResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  const date = dates[index]

  useEffect(() => {
    if (!date) return
    let stale = false
    setLoading(true)
    setError(null)
    getDayContext(market, date, tf)
      .then((d) => !stale && setCtx(d))
      .catch((e) => !stale && setError(String(e.message ?? e)))
      .finally(() => !stale && setLoading(false))
    return () => {
      stale = true
    }
  }, [market, date, tf])

  const candles = ctx ? [...ctx.prev_candles, ...ctx.day_candles, ...ctx.next_candles] : []
  const focusRange: [number, number] | undefined = ctx
    ? [ctx.prev_candles.length, ctx.prev_candles.length + ctx.day_candles.length]
    : undefined
  const split15 = splitFor?.(index)
  const splitAbs =
    ctx && split15 != null
      ? ctx.prev_candles.length + (tf === '5min' ? split15 * 3 : split15)
      : undefined

  return (
    <div className="slide-panel">
      <div className="slide-head">
        <button
          className="btn ghost small"
          onClick={() => onIndex(index - 1)}
          disabled={index <= 0}
        >
          ◀
        </button>
        <span className="slide-pos">
          {index + 1} / {dates.length}
        </span>
        <button
          className="btn ghost small"
          onClick={() => onIndex(index + 1)}
          disabled={index >= dates.length - 1}
        >
          ▶
        </button>
        <span className="slide-title">
          {fmtDate(date)}
          {ctx?.archetype && <ArchBadge archetype={ctx.archetype} />}
        </span>
        <span className="spacer" />
        <span className="tf-toggle">
          {(['15min', '5min'] as const).map((t) => (
            <button
              key={t}
              className={`chip toggle ${tf === t ? 'accent' : ''}`}
              onClick={() => setTf(t)}
            >
              {t === '15min' ? '15m' : '5m'}
            </button>
          ))}
        </span>
        <button className="modal-close static" onClick={onClose} title="close">
          ×
        </button>
      </div>

      <div className="slide-body">
        <div className="slide-chart">
          {error ? (
            <div className="notice">Chart could not be loaded: {error}</div>
          ) : !ctx || loading ? (
            <div className="chart-empty">loading {tf} …</div>
          ) : (
            <CandleChart
              candles={candles}
              focusRange={focusRange}
              splitIndex={splitAbs}
              onrHigh={ctx.onr_high}
              onrLow={ctx.onr_low}
              windows={ctx.anchor_windows}
              height={260}
              interactive
              title={`${ctx.prev_date ? `${fmtDate(ctx.prev_date)}  ·  ` : ''}${fmtDate(
                ctx.date,
              )}${ctx.next_date ? `  ·  ${fmtDate(ctx.next_date)}` : ''}`}
            />
          )}
        </div>
        {renderFacts && <div className="slide-facts">{renderFacts(index)}</div>}
      </div>
    </div>
  )
}

/** Simple overlay modal (chart zoom everywhere). */
export function Modal({
  onClose,
  children,
}: {
  onClose: () => void
  children: ReactNode
}) {
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-box" onClick={(e) => e.stopPropagation()}>
        <button className="modal-close" onClick={onClose} title="close">
          ×
        </button>
        {children}
      </div>
    </div>
  )
}

// ─── Training stats (localStorage — local, no backend state) ────────────────

export interface MarketStat {
  total: number
  correct: number
  /** Hits per truth class: where the eye is good and where it is not */
  byTruth: Record<string, { total: number; correct: number }>
}

export interface TrainingStats {
  total: number
  correct: number
  streak: number
  bestStreak: number
  /** Market id → statistics (Timon 19.07.: "where is my eye good") */
  byMarket: Record<string, MarketStat>
}

const TRAINING_KEY = 'mas-training-stats'

const emptyStats = (): TrainingStats => ({
  total: 0,
  correct: 0,
  streak: 0,
  bestStreak: 0,
  byMarket: {},
})

export function loadTrainingStats(): TrainingStats {
  try {
    const raw = localStorage.getItem(TRAINING_KEY)
    if (raw) {
      const s = JSON.parse(raw)
      return {
        total: s.total ?? 0,
        correct: s.correct ?? 0,
        streak: s.streak ?? 0,
        bestStreak: s.bestStreak ?? 0,
        byMarket: s.byMarket ?? {},
      }
    }
  } catch {
    /* corrupt entry → start fresh */
  }
  return emptyStats()
}

export function saveTrainingStats(s: TrainingStats) {
  localStorage.setItem(TRAINING_KEY, JSON.stringify(s))
}

export function resetTrainingStats(): TrainingStats {
  const s = emptyStats()
  saveTrainingStats(s)
  return s
}

/** Book one answered round (overall + per market + per class). */
export function recordAnswer(
  prev: TrainingStats,
  market: string,
  truth: string,
  correct: boolean,
): TrainingStats {
  const m: MarketStat = prev.byMarket[market]
    ? {
        total: prev.byMarket[market].total,
        correct: prev.byMarket[market].correct,
        byTruth: { ...prev.byMarket[market].byTruth },
      }
    : { total: 0, correct: 0, byTruth: {} }

  m.total += 1
  m.correct += correct ? 1 : 0
  const t = m.byTruth[truth] ?? { total: 0, correct: 0 }
  m.byTruth[truth] = { total: t.total + 1, correct: t.correct + (correct ? 1 : 0) }

  const streak = correct ? prev.streak + 1 : 0
  return {
    total: prev.total + 1,
    correct: prev.correct + (correct ? 1 : 0),
    streak,
    bestStreak: Math.max(prev.bestStreak, streak),
    byMarket: { ...prev.byMarket, [market]: m },
  }
}

/** Archetype badge — quiet outline, direction via glyph, no colour riot. */
export function ArchBadge({
  archetype,
  onClick,
  title,
}: {
  archetype: string | null | undefined
  onClick?: () => void
  title?: string
}) {
  if (!archetype) return null
  const label = ARCH_LABELS[archetype] ?? archetype
  const cls =
    archetype === 'TREND_UP' || archetype === 'V_REV_UP'
      ? 'up'
      : archetype === 'TREND_DOWN' || archetype === 'V_REV_DOWN'
        ? 'down'
        : ''
  if (onClick) {
    return (
      <button className={`arch-badge clickable ${cls}`} onClick={onClick} title={title}>
        {label}
      </button>
    )
  }
  return (
    <span className={`arch-badge ${cls}`} title={title}>
      {label}
    </span>
  )
}
