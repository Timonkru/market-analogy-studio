/**
 * Shared result language: formatters + archetype badges + modal.
 * One place for everything that has to look the same in every way in.
 */

import { useEffect, useState, type ReactNode } from 'react'
import type { BuildStatus, DayContextResponse } from './api'
import { getBuildStatus, getDayContext } from './api'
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

function fmtEta(s: number): string {
  if (s < 60) return `~${s} s`
  const m = Math.floor(s / 60)
  const rest = s % 60
  return `~${m}:${String(rest).padStart(2, '0')} min`
}

/** Seconds since `active` turned true (0 while inactive). A wait that shows
 *  nothing but a static sentence is indistinguishable from a hang — on
 *  2026-12-17 a 3.5 minute cold start was reported as "something is broken". */
export function useElapsed(active: boolean): number {
  const [sec, setSec] = useState(0)
  useEffect(() => {
    setSec(0)
    if (!active) return
    const t0 = Date.now()
    const id = setInterval(() => setSec(Math.round((Date.now() - t0) / 1000)), 1000)
    return () => clearInterval(id)
  }, [active])
  return sec
}

function fmtElapsed(s: number): string {
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')} min`
}

/**
 * Loading pane for requests that may trigger the cold feature build
 * (20-240s per market, Timon 2026-07-23: a blank pane looked broken).
 * Polls /build-status while `active`; if a build is running it shows a real
 * progress bar with day count + ETA, otherwise a loading note with the
 * elapsed time. `hint` is shown once the wait exceeds a few seconds.
 */
export function LoadingPane({ market, active, label, hint }: {
  market: string
  active: boolean
  label: string
  hint?: string
}) {
  const [status, setStatus] = useState<BuildStatus | null>(null)
  const elapsed = useElapsed(active)

  useEffect(() => {
    if (!active) {
      setStatus(null)
      return
    }
    let stale = false
    const poll = () =>
      getBuildStatus(market)
        .then((s) => {
          if (!stale) setStatus(s)
        })
        .catch(() => {}) // status is best-effort; the data request itself reports errors
    poll()
    const id = setInterval(poll, 1500)
    return () => {
      stale = true
      clearInterval(id)
    }
  }, [market, active])

  if (!active) return null

  if (!status?.building) {
    return (
      <div className="placeholder">
        {label} … {elapsed >= 3 && <span style={{ fontFamily: 'var(--mono)' }}>{fmtElapsed(elapsed)}</span>}
        {hint && elapsed >= 6 && <div style={{ marginTop: 6, fontSize: 12 }}>{hint}</div>}
      </div>
    )
  }

  const pct = status.pct ?? 0
  return (
    <div className="placeholder">
      <div style={{ marginBottom: 8 }}>
        Building the daily features for {market} — happens once per market
        (and after fresh data), then it is served from cache.
      </div>
      <div
        style={{
          height: 6,
          borderRadius: 3,
          background: 'var(--line, #2a3138)',
          overflow: 'hidden',
          maxWidth: 420,
        }}
      >
        <div
          style={{
            width: `${pct}%`,
            height: '100%',
            background: 'var(--accent)',
            transition: 'width 1.5s linear',
          }}
        />
      </div>
      <div style={{ marginTop: 6, fontFamily: 'var(--mono)', fontSize: 12 }}>
        {status.done} / {status.total} days ({pct.toFixed(0)} %)
        {status.eta_seconds != null && ` · ${fmtEta(status.eta_seconds)} remaining`}
        {` · waiting ${fmtElapsed(elapsed)}`}
      </div>
    </div>
  )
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
              sessionCloseIso={ctx.session_close_iso}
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
