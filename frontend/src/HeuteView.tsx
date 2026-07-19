/**
 * Way in "Today" — Timon's logic (correction 19.07.2026):
 * TODAY is the reference. The historical days with the largest OVERLAP with the
 * candles printed today are searched automatically; the previous day only
 * enters as context. There is no "next day" — the analog day itself shows how
 * days like this carried on (rest of the day from the overlap point).
 */

import { useCallback, useEffect, useState } from 'react'
import type {
  MarketInfo,
  TodayAnalog,
  TodayAnalogsResponse,
  TodayFeaturesResponse,
} from './api'
import { getTodayFeatures, postAnalyzeToday } from './api'
import CandleChart, { Sparkline } from './CandleChart'
import {
  ARCH_LABELS,
  ArchBadge,
  SlideshowPanel,
  fmtDate,
  fmtNum,
  fmtPct,
  loadTrainingStats,
  pctClass,
} from './shared'

const CORE_MARKETS = ['DAX', 'NQ', 'DOW', 'GOLD']

// Readable labels for the engine's predicate ids (the rest is shown raw)
const PRED_LABELS: Record<string, string> = {
  bullish: 'bullish',
  bearish: 'bearish',
  above_onr: 'above ONR',
  below_onr: 'below ONR',
  inside_onr: 'inside ONR',
  strong_body: 'strong body',
  insidebar: 'insidebar',
}

export default function HeuteView({
  markets,
  selected,
  onSelect,
  onOpenAtlas,
  onOpenTraining,
}: {
  markets: MarketInfo[]
  selected: string
  onSelect: (id: string) => void
  onOpenAtlas: (archetype: string) => void
  onOpenTraining: () => void
}) {
  const [todayF, setTodayF] = useState<TodayFeaturesResponse | null>(null)
  const [todayLoading, setTodayLoading] = useState(false)
  const [todayError, setTodayError] = useState<string | null>(null)
  const [tf1, setTf1] = useState<'15min' | '5min'>('15min')

  const [analysis, setAnalysis] = useState<TodayAnalogsResponse | null>(null)
  const [analyzing, setAnalyzing] = useState(false)
  const [analysisError, setAnalysisError] = useState<string | null>(null)
  const [selIdx, setSelIdx] = useState<number | null>(null)

  const runAnalysis = useCallback((market: string) => {
    setAnalyzing(true)
    setAnalysisError(null)
    setSelIdx(null)
    postAnalyzeToday(market)
      .then((d) => setAnalysis(d))
      .catch((e) => setAnalysisError(String(e.message ?? e)))
      .finally(() => setAnalyzing(false))
  }, [])

  // Today's state (the chart follows the 15m/5m toggle)
  useEffect(() => {
    setTodayError(null)
    setTodayLoading(true)
    let stale = false
    getTodayFeatures(selected, tf1)
      .then((d) => {
        if (!stale) setTodayF(d)
      })
      .catch((e) => {
        if (!stale) setTodayError(String(e.message ?? e))
      })
      .finally(() => {
        if (!stale) setTodayLoading(false)
      })
    return () => {
      stale = true
    }
  }, [selected, tf1])

  // Find analogs automatically — no extra click needed (Timon 19.07.)
  useEffect(() => {
    setTodayF(null)
    setAnalysis(null)
    runAnalysis(selected)
  }, [selected, runAnalysis])

  const others = markets
    .map((m) => m.id)
    .filter((id) => !CORE_MARKETS.includes(id))
    .sort()

  const live = todayF?.is_today ?? false
  const dayChg =
    todayF?.today_day_open && todayF?.today_day_close
      ? ((todayF.today_day_close - todayF.today_day_open) / todayF.today_day_open) * 100
      : null

  return (
    <>
      <div className="view-title">What kind of day is today?</div>
      <div className="view-sub">
        Automatically the days with the largest overlap with today — the previous
        day is only a reference. Context, not a forecast.
      </div>

      <div className="market-row">
        {CORE_MARKETS.filter((id) => markets.some((m) => m.id === id)).map((id) => (
          <button
            key={id}
            className={`pill ${selected === id ? 'active' : ''}`}
            onClick={() => onSelect(id)}
          >
            {id}
          </button>
        ))}
        <select
          value={CORE_MARKETS.includes(selected) ? '' : selected}
          onChange={(e) => e.target.value && onSelect(e.target.value)}
        >
          <option value="">more markets …</option>
          {others.map((id) => (
            <option key={id} value={id}>
              {id}
            </option>
          ))}
        </select>
      </div>

      {/* ---------- Stage 1: TODAY ---------- */}
      <section className="stage wide">
        <h3>
          <span className="step">1</span>TODAY
          {todayF && (
            <span className={`status-chip ${live ? 'live' : ''}`}>
              {live ? 'trading day in progress' : 'market closed — last trading day'}
            </span>
          )}
          {analysis?.today_archetype && (
            <ArchBadge
              archetype={analysis.today_archetype}
              onClick={() => onOpenAtlas(analysis.today_archetype!)}
              title="Archetype of today — click opens the Atlas"
            />
          )}
        </h3>

        {todayLoading ? (
          <div className="placeholder">
            Loading day state … (the first time a market is opened its day
            features are computed once, which can take a minute)
          </div>
        ) : todayError ? (
          <div className="notice">Day state could not be loaded: {todayError}</div>
        ) : todayF ? (
          <div className="heute-grid">
            <div>
              <dl className="kv">
                <dt>Date</dt>
                <dd>{fmtDate(todayF.date)}</dd>
                <dt>Gap</dt>
                <dd className={pctClass(todayF.today_gap_pct)}>
                  {todayF.today_gap_direction !== 'No Data'
                    ? `${todayF.today_gap_direction} (${fmtPct(todayF.today_gap_pct)})`
                    : '–'}
                </dd>
                <dt>Open</dt>
                <dd>{fmtNum(todayF.today_day_open)}</dd>
                <dt>{live ? 'Last price' : 'Close'}</dt>
                <dd>{fmtNum(todayF.today_day_close)}</dd>
                <dt>Day</dt>
                <dd className={pctClass(dayChg)}>{fmtPct(dayChg)}</dd>
                <dt>ONR</dt>
                <dd>
                  {fmtNum(todayF.today_onr_low)} – {fmtNum(todayF.today_onr_high)}
                </dd>
              </dl>

              {live && todayF.anchors.some((a) => a.is_printed) && (
                <div className="anchor-block">
                  <div className="block-label">Printed anchor candles</div>
                  <div className="chips">
                    {todayF.anchors
                      .filter((a) => a.is_printed)
                      .map((a) => (
                        <span key={a.key} className="chip" title={a.description}>
                          {a.label}
                          {a.properties.length > 0 && (
                            <em>
                              {' '}
                              — {a.properties.map((p) => PRED_LABELS[p] ?? p).join(', ')}
                            </em>
                          )}
                        </span>
                      ))}
                  </div>
                </div>
              )}

              {analysis?.prev && (
                <div className="hint-line">
                  Previous day as reference ({fmtDate(analysis.prev.date)}):{' '}
                  <span className={pctClass(analysis.prev.change_pct)}>
                    {fmtPct(analysis.prev.change_pct)}
                  </span>
                </div>
              )}

              <TrainingStatsBox market={selected} onOpenTraining={onOpenTraining} />
            </div>

            <div>
              <div className="chart-toolbar">
                <span className="tf-toggle">
                  {(['15min', '5min'] as const).map((t) => (
                    <button
                      key={t}
                      className={`chip toggle ${tf1 === t ? 'accent' : ''}`}
                      onClick={() => setTf1(t)}
                    >
                      {t === '15min' ? '15m' : '5m'}
                    </button>
                  ))}
                </span>
              </div>
              <CandleChart
                candles={todayF.today_candles}
                onrHigh={todayF.today_onr_high}
                onrLow={todayF.today_onr_low}
                windows={todayF.today_anchor_windows}
                height={210}
                interactive
                title={`Today · ${selected} · ${tf1} · ${fmtDate(todayF.date)}`}
              />
            </div>

            <div>
              {/* Placeholder row = same height as the 15m/5m toolbar on the
                  left, so both charts start on the same line. */}
              <div className="chart-toolbar">
                <span className="toolbar-spacer" />
              </div>
              {analysis?.analogs[0] ? (
                <>
                  <CandleChart
                    candles={analysis.analogs[0].candles}
                    height={210}
                    interactive
                    splitIndex={
                      analysis.today_is_complete
                        ? undefined
                        : analysis.analogs[0].n_candles_compared
                    }
                    title={`Analog #1 · ${fmtDate(analysis.analogs[0].date)} · ${fmtNum(
                      analysis.analogs[0].overlap_pct,
                      1,
                    )} % overlap`}
                  />
                  <div className="hero-line" style={{ marginTop: 6 }}>
                    <ArchBadge archetype={analysis.analogs[0].archetype} />
                    <span
                      className={`next ${pctClass(
                        analysis.today_is_complete
                          ? analysis.analogs[0].day_change_pct
                          : analysis.analogs[0].rest_change_pct,
                      )}`}
                    >
                      {analysis.today_is_complete
                        ? `Day ${fmtPct(analysis.analogs[0].day_change_pct)}`
                        : `Rest ${fmtPct(analysis.analogs[0].rest_change_pct)}`}
                    </span>
                    <button className="btn ghost small" onClick={() => setSelIdx(0)}>
                      Detail with before/after →
                    </button>
                  </div>
                </>
              ) : (
                <div className="placeholder">
                  {analyzing ? 'searching the day with the largest overlap …' : '–'}
                </div>
              )}
            </div>
          </div>
        ) : null}
      </section>

      {/* ---------- Stage 2: ANALOGS ---------- */}
      <section className="stage wide">
        <h3>
          <span className="step">2</span>ANALOGS
          {analysis && (
            <span className="status-chip">
              largest overlap across {analysis.today_n_candles} candles
            </span>
          )}
        </h3>

        {analyzing && (
          <div className="placeholder">
            Comparing the candles printed today against every trading day …
          </div>
        )}
        {analysisError && (
          <div className="notice">Analysis failed: {analysisError}</div>
        )}

        {analysis && !analyzing && (
          <>
            <div className="twin-meta">
              the {analysis.analogs.length} most similar days
              <button
                className="btn ghost small"
                onClick={() => runAnalysis(selected)}
                disabled={analyzing}
              >
                recompute
              </button>
              <button
                className="btn ghost small"
                disabled
                title="Coming with credits — deliberately still inactive"
              >
                Get AI Context
              </button>
            </div>

            <div className="twin-strip">
              {analysis.analogs.map((t, i) => (
                <button
                  key={t.rank}
                  className={`twin-card ${selIdx === i ? 'selected' : ''}`}
                  onClick={() => setSelIdx(selIdx === i ? null : i)}
                >
                  <div className="twin-head">
                    <span className="rank">#{t.rank}</span>
                    <span className="date">{fmtDate(t.date)}</span>
                  </div>
                  <ArchBadge archetype={t.archetype} />
                  <Sparkline
                    values={t.closes_normalized}
                    splitIndex={
                      analysis.today_is_complete ? undefined : t.n_candles_compared
                    }
                  />
                  <div className="twin-foot">
                    <span className="sim">{fmtNum(t.overlap_pct, 1)} % overlap</span>
                    {analysis.today_is_complete ? (
                      <span className={`next ${pctClass(t.day_change_pct)}`}>
                        Day {fmtPct(t.day_change_pct)}
                      </span>
                    ) : (
                      <span className={`next ${pctClass(t.rest_change_pct)}`}>
                        Rest {fmtPct(t.rest_change_pct)}
                      </span>
                    )}
                  </div>
                  {t.features.events.length > 0 && (
                    <div className="twin-events">{t.features.events.join(' · ')}</div>
                  )}
                </button>
              ))}
            </div>
            <div className="hint-line">
              Clicking a card opens the detail with previous/next day context and
              a 15m/5m toggle.
              {!analysis.today_is_complete &&
                ' Dashed line = the overlap with today reaches this far.'}
            </div>

            {selIdx != null && analysis.analogs[selIdx] && (
              <SlideshowPanel
                market={selected}
                dates={analysis.analogs.map((t) => t.date)}
                index={selIdx}
                onIndex={setSelIdx}
                onClose={() => setSelIdx(null)}
                splitFor={
                  analysis.today_is_complete
                    ? undefined
                    : (i) => analysis.analogs[i]?.n_candles_compared
                }
                renderFacts={(i) => (
                  <AnalogFacts
                    t={analysis.analogs[i]}
                    complete={analysis.today_is_complete}
                    onOpenAtlas={onOpenAtlas}
                  />
                )}
              />
            )}
          </>
        )}
      </section>

      {/* ---------- Stage 3: OUTCOME ---------- */}
      <section className="stage wide">
        <h3>
          <span className="step">3</span>OUTCOME
          {analysis && (
            <span className="status-chip">
              {analysis.today_is_complete
                ? 'how these days ended'
                : 'rest of the day from now'}
            </span>
          )}
        </h3>

        {!analysis || analyzing ? (
          <div className="placeholder">
            Appears automatically: how the analog days{' '}
            {live ? 'carried on from the overlap point' : 'ended'} —
            distribution, archetype grouping, targets.
          </div>
        ) : (
          <OutcomePanel analysis={analysis} onOpenAtlas={onOpenAtlas} />
        )}
      </section>
    </>
  )
}

function TrainingStatsBox({
  market,
  onOpenTraining,
}: {
  market: string
  onOpenTraining: () => void
}) {
  const s = loadTrainingStats()
  const m = s.byMarket[market]
  return (
    <div className="training-slot" style={{ marginTop: 14 }}>
      <div className="block-label">TRAINING</div>
      {s.total === 0 ? (
        <div className="hint-line" style={{ marginTop: 0 }}>
          No rounds played yet.
        </div>
      ) : (
        <dl className="kv">
          <dt>{market}</dt>
          <dd>
            {m && m.total > 0
              ? `${fmtNum((100 * m.correct) / m.total, 1)} % (${m.correct}/${m.total})`
              : 'not practised yet'}
          </dd>
          <dt>Overall</dt>
          <dd>
            {fmtNum((100 * s.correct) / s.total, 1)} % ({s.correct}/{s.total})
          </dd>
          <dt>Streak</dt>
          <dd>{s.streak}</dd>
          <dt>Best streak</dt>
          <dd>{s.bestStreak}</dd>
        </dl>
      )}
      <div className="actions" style={{ marginTop: 8 }}>
        <button className="btn ghost small" onClick={onOpenTraining}>
          Open Training →
        </button>
      </div>
    </div>
  )
}

function AnalogFacts({
  t,
  complete,
  onOpenAtlas,
}: {
  t: TodayAnalog
  complete: boolean
  onOpenAtlas: (archetype: string) => void
}) {
  return (
    <>
      <dl className="kv">
        <dt>Overlap</dt>
        <dd>{fmtNum(t.overlap_pct, 1)} %</dd>
        <dt>Previous day similarity</dt>
        <dd>{fmtNum(t.prev_similarity_pct, 1)} %</dd>
        <dt>Gap</dt>
        <dd className={pctClass(t.features.gap_pct)}>{fmtPct(t.features.gap_pct)}</dd>
        <dt>Day total</dt>
        <dd className={pctClass(t.day_change_pct)}>{fmtPct(t.day_change_pct)}</dd>
        <dt>Range</dt>
        <dd>{fmtNum(t.features.range_pct)} %</dd>
        {!complete && (
          <>
            <dt>Rest from “now”</dt>
            <dd className={pctClass(t.rest_change_pct)}>{fmtPct(t.rest_change_pct)}</dd>
            <dt>Rest high/low</dt>
            <dd>
              {fmtPct(t.rest_high_pct)} / {fmtPct(t.rest_low_pct)}
            </dd>
          </>
        )}
        <dt>Events</dt>
        <dd>{t.features.events.length ? t.features.events.join(', ') : 'none'}</dd>
      </dl>
      {t.archetype && (
        <div className="actions" style={{ marginTop: 12 }}>
          <button className="btn ghost small" onClick={() => onOpenAtlas(t.archetype!)}>
            all {ARCH_LABELS[t.archetype] ?? ''} days in the Atlas →
          </button>
        </div>
      )}
    </>
  )
}

function OutcomePanel({
  analysis,
  onOpenAtlas,
}: {
  analysis: TodayAnalogsResponse
  onOpenAtlas: (archetype: string) => void
}) {
  // Archetype grouping of the analog days themselves
  const archGroups = (() => {
    const g = new Map<string, { count: number; sum: number }>()
    for (const t of analysis.analogs) {
      const a = t.archetype ?? 'unclassified'
      const e = g.get(a) ?? { count: 0, sum: 0 }
      e.count += 1
      e.sum += analysis.today_is_complete
        ? t.day_change_pct
        : (t.rest_change_pct ?? 0)
      g.set(a, e)
    }
    return [...g.entries()].sort((x, y) => y[1].count - x[1].count)
  })()

  const r = analysis.rest_outcome

  if (!analysis.today_is_complete && r) {
    return (
      <>
        <div className="outcome-summary">
          From the overlap point on: <strong className="pos">{r.bull}</strong> of{' '}
          {r.count} carried on higher, <strong className="neg">{r.bear}</strong>{' '}
          lower, {r.range_n} stayed range · Ø {fmtPct(r.avg_change_pct)} · median{' '}
          {fmtPct(r.median_change_pct)} · range {fmtPct(r.worst_change_pct)} …{' '}
          {fmtPct(r.best_change_pct)}
        </div>
        <div className="outcome-bar">
          {r.bull > 0 && (
            <div className="seg bull" style={{ flexGrow: r.bull }}>
              Bull {r.bull}
            </div>
          )}
          {r.bear > 0 && (
            <div className="seg bear" style={{ flexGrow: r.bear }}>
              Bear {r.bear}
            </div>
          )}
          {r.range_n > 0 && (
            <div className="seg range" style={{ flexGrow: r.range_n }}>
              Range {r.range_n}
            </div>
          )}
        </div>

        <ArchGroupsRow groups={archGroups} onOpenAtlas={onOpenAtlas} />

        <div className="table-scroll">
          <table className="outcome-table">
            <thead>
              <tr>
                <th></th>
                <th>Ø rest</th>
                <th>Ø rest high</th>
                <th>Ø rest low</th>
                <th>→ Close</th>
                <th>→ High</th>
                <th>→ Low</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>from {fmtNum(analysis.current_price)}</td>
                <td className={pctClass(r.avg_change_pct)}>{fmtPct(r.avg_change_pct)}</td>
                <td>{fmtPct(r.avg_high_pct)}</td>
                <td>{fmtPct(r.avg_low_pct)}</td>
                <td>{fmtNum(r.target_close)}</td>
                <td>{fmtNum(r.target_high)}</td>
                <td>{fmtNum(r.target_low)}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div className="hint-line">
          Statistics over the {r.count} days with the largest overlap — a small,
          selected sample; historical context, not an expected value.
        </div>
      </>
    )
  }

  // Day complete: the analog days themselves ARE the outcome
  const chgs = analysis.analogs.map((t) => t.day_change_pct)
  const bull = chgs.filter((c) => c > 0.15).length
  const bear = chgs.filter((c) => c < -0.15).length
  const rng = chgs.length - bull - bear
  const avg = chgs.reduce((a, b) => a + b, 0) / Math.max(chgs.length, 1)

  return (
    <>
      <div className="outcome-summary">
        The day is complete — the analogs show its character:{' '}
        <strong className="pos">{bull}</strong> of {chgs.length} such days ended
        Bull, <strong className="neg">{bear}</strong> Bear, {rng} Range · Ø{' '}
        {fmtPct(avg)}
      </div>
      <div className="outcome-bar">
        {bull > 0 && (
          <div className="seg bull" style={{ flexGrow: bull }}>
            Bull {bull}
          </div>
        )}
        {bear > 0 && (
          <div className="seg bear" style={{ flexGrow: bear }}>
            Bear {bear}
          </div>
        )}
        {rng > 0 && (
          <div className="seg range" style={{ flexGrow: rng }}>
            Range {rng}
          </div>
        )}
      </div>
      <ArchGroupsRow groups={archGroups} onOpenAtlas={onOpenAtlas} />
      <div className="hint-line">
        {analysis.analogs.length} most similar days — a small, selected sample;
        historical context, not an expected value. On live days the rest-of-day
        statistics with targets appear here as well.
      </div>
    </>
  )
}

function ArchGroupsRow({
  groups,
  onOpenAtlas,
}: {
  groups: [string, { count: number; sum: number }][]
  onOpenAtlas: (archetype: string) => void
}) {
  if (!groups.length) return null
  return (
    <div className="arch-groups">
      <span className="block-label" style={{ margin: 0 }}>
        By archetype:
      </span>
      {groups.map(([a, g]) => (
        <span key={a} className="arch-group">
          {a === 'unclassified' ? (
            <span className="arch-badge">unclass.</span>
          ) : (
            <ArchBadge
              archetype={a}
              onClick={() => onOpenAtlas(a)}
              title="Click opens the Atlas filtered to this archetype"
            />
          )}
          <span className="arch-group-stats">
            {g.count}× · Ø {fmtPct(g.sum / g.count)}
          </span>
        </span>
      ))}
    </div>
  )
}
