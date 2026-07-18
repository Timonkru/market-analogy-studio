/**
 * Zugang „Heute" — Timons Logik (Korrektur 19.07.2026):
 * HEUTE ist die Referenz. Automatisch werden die historischen Tage mit der
 * größten ÜBERSCHNEIDUNG zu den heute gedruckten Kerzen gesucht; der Vortag
 * geht nur als Kontext ein. Es gibt keinen „Folgetag" — der Analog-Tag selbst
 * zeigt, wie solche Tage weiterliefen (Rest des Tages ab Überschneidungspunkt).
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
import { ARCH_LABELS, ArchBadge, fmtDate, fmtNum, fmtPct, pctClass } from './shared'

const CORE_MARKETS = ['DAX', 'NQ', 'DOW', 'GOLD']

// Deutsche Labels für Prädikat-IDs der Engine (Rest wird roh angezeigt)
const PRED_LABELS: Record<string, string> = {
  bullish: 'bullisch',
  bearish: 'bärisch',
  above_onr: 'über ONR',
  below_onr: 'unter ONR',
  inside_onr: 'in ONR',
  strong_body: 'starker Body',
  insidebar: 'Insidebar',
}

export default function HeuteView({
  markets,
  selected,
  onSelect,
  onOpenAtlas,
}: {
  markets: MarketInfo[]
  selected: string
  onSelect: (id: string) => void
  onOpenAtlas: (archetype: string) => void
}) {
  const [todayF, setTodayF] = useState<TodayFeaturesResponse | null>(null)
  const [todayLoading, setTodayLoading] = useState(false)
  const [todayError, setTodayError] = useState<string | null>(null)

  const [analysis, setAnalysis] = useState<TodayAnalogsResponse | null>(null)
  const [analyzing, setAnalyzing] = useState(false)
  const [analysisError, setAnalysisError] = useState<string | null>(null)
  const [selectedAnalog, setSelectedAnalog] = useState<TodayAnalog | null>(null)

  const runAnalysis = useCallback((market: string) => {
    setAnalyzing(true)
    setAnalysisError(null)
    setSelectedAnalog(null)
    postAnalyzeToday(market)
      .then((d) => setAnalysis(d))
      .catch((e) => setAnalysisError(String(e.message ?? e)))
      .finally(() => setAnalyzing(false))
  }, [])

  useEffect(() => {
    setTodayF(null)
    setTodayError(null)
    setAnalysis(null)
    setSelectedAnalog(null)
    setAnalysisError(null)
    setTodayLoading(true)
    let stale = false
    getTodayFeatures(selected)
      .then((d) => {
        if (!stale) setTodayF(d)
      })
      .catch((e) => {
        if (!stale) setTodayError(String(e.message ?? e))
      })
      .finally(() => {
        if (!stale) setTodayLoading(false)
      })
    // Zwillinge automatisch suchen — kein Extra-Klick nötig (Timon 19.07.)
    runAnalysis(selected)
    return () => {
      stale = true
    }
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
      <div className="view-title">Was für ein Tag ist heute?</div>
      <div className="view-sub">
        Automatisch die Tage mit der größten Überschneidung zu heute — der Vortag
        ist nur Referenz. Kontext, keine Prognose.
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
          <option value="">weitere Märkte …</option>
          {others.map((id) => (
            <option key={id} value={id}>
              {id}
            </option>
          ))}
        </select>
      </div>

      {/* ---------- Stufe 1: HEUTE ---------- */}
      <section className="stage wide">
        <h3>
          <span className="step">1</span>HEUTE
          {todayF && (
            <span className={`status-chip ${live ? 'live' : ''}`}>
              {live ? 'Handelstag läuft' : 'Markt geschlossen — letzter Handelstag'}
            </span>
          )}
          {analysis?.today_archetype && (
            <ArchBadge
              archetype={analysis.today_archetype}
              onClick={() => onOpenAtlas(analysis.today_archetype!)}
              title="Archetyp des heutigen Tages — Klick öffnet den Atlas"
            />
          )}
        </h3>

        {todayLoading ? (
          <div className="placeholder">
            Lade Tageszustand … (beim ersten Aufruf eines Marktes werden die
            Tages-Features einmalig berechnet, das kann eine Minute dauern)
          </div>
        ) : todayError ? (
          <div className="notice">Tageszustand nicht ladbar: {todayError}</div>
        ) : todayF ? (
          <div className="heute-grid">
            <div>
              <dl className="kv">
                <dt>Datum</dt>
                <dd>{fmtDate(todayF.date)}</dd>
                <dt>Gap</dt>
                <dd className={pctClass(todayF.today_gap_pct)}>
                  {todayF.today_gap_direction !== 'No Data'
                    ? `${todayF.today_gap_direction} (${fmtPct(todayF.today_gap_pct)})`
                    : '–'}
                </dd>
                <dt>Open</dt>
                <dd>{fmtNum(todayF.today_day_open)}</dd>
                <dt>{live ? 'Letzter Kurs' : 'Close'}</dt>
                <dd>{fmtNum(todayF.today_day_close)}</dd>
                <dt>Tag</dt>
                <dd className={pctClass(dayChg)}>{fmtPct(dayChg)}</dd>
                <dt>ONR</dt>
                <dd>
                  {fmtNum(todayF.today_onr_low)} – {fmtNum(todayF.today_onr_high)}
                </dd>
              </dl>

              {live && todayF.anchors.some((a) => a.is_printed) && (
                <div className="anchor-block">
                  <div className="block-label">Gedruckte Anker-Kerzen</div>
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
                  Vortag als Referenz ({fmtDate(analysis.prev.date)}):{' '}
                  <span className={pctClass(analysis.prev.change_pct)}>
                    {fmtPct(analysis.prev.change_pct)}
                  </span>
                </div>
              )}
            </div>

            <CandleChart
              candles={todayF.today_candles}
              onrHigh={todayF.today_onr_high}
              onrLow={todayF.today_onr_low}
              windows={todayF.today_anchor_windows}
              height={210}
              title={`${selected} · 15min · ${fmtDate(todayF.date)}`}
            />
          </div>
        ) : null}
      </section>

      {/* ---------- Stufe 2: ZWILLINGE ---------- */}
      <section className="stage wide">
        <h3>
          <span className="step">2</span>ZWILLINGE
          {analysis && (
            <span className="status-chip">
              größte Überschneidung über {analysis.today_n_candles} Kerzen
            </span>
          )}
        </h3>

        {analyzing && (
          <div className="placeholder">
            Vergleiche die heute gedruckten Kerzen mit allen Handelstagen …
          </div>
        )}
        {analysisError && (
          <div className="notice">Analyse fehlgeschlagen: {analysisError}</div>
        )}

        {analysis && !analyzing && (
          <>
            <div className="twin-meta">
              {analysis.analogs.length} Tage mit der größten Überschneidung zu{' '}
              <strong>{fmtDate(analysis.today.date)}</strong>
              <button
                className="btn ghost small"
                onClick={() => runAnalysis(selected)}
                disabled={analyzing}
              >
                neu berechnen
              </button>
              <button
                className="btn ghost small"
                disabled
                title="Kommt mit Credits — bewusst noch inaktiv"
              >
                Get AI Context
              </button>
            </div>

            <div className="twin-strip">
              {analysis.analogs.map((t) => (
                <button
                  key={t.rank}
                  className={`twin-card ${selectedAnalog?.rank === t.rank ? 'selected' : ''}`}
                  onClick={() =>
                    setSelectedAnalog(selectedAnalog?.rank === t.rank ? null : t)
                  }
                >
                  <div className="twin-head">
                    <span className="rank">#{t.rank}</span>
                    <span className="date">{fmtDate(t.date)}</span>
                  </div>
                  <ArchBadge archetype={t.archetype} />
                  <Sparkline
                    values={t.closes_normalized}
                    splitIndex={t.n_candles_compared}
                  />
                  <div className="twin-foot">
                    <span className="sim">{fmtNum(t.overlap_pct, 1)} % Überschn.</span>
                    {analysis.today_is_complete ? (
                      <span className={`next ${pctClass(t.day_change_pct)}`}>
                        Tag {fmtPct(t.day_change_pct)}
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
              Karte anklicken für Intraday-Detail. Gestrichelte Linie = bis hier
              reicht die Überschneidung mit heute; dahinter zeigt der Tag, wie es
              damals weiterging.
            </div>

            {selectedAnalog && (
              <div className="twin-detail">
                <div className="detail-charts">
                  <CandleChart
                    candles={selectedAnalog.candles}
                    height={220}
                    splitIndex={selectedAnalog.n_candles_compared}
                    title={`Zwilling · ${fmtDate(selectedAnalog.date)}${
                      selectedAnalog.archetype
                        ? ` · ${ARCH_LABELS[selectedAnalog.archetype] ?? selectedAnalog.archetype}`
                        : ''
                    }`}
                  />
                </div>
                <div className="detail-facts">
                  <dl className="kv">
                    <dt>Überschneidung</dt>
                    <dd>{fmtNum(selectedAnalog.overlap_pct, 1)} %</dd>
                    <dt>Vortag-Ähnlichkeit</dt>
                    <dd>{fmtNum(selectedAnalog.prev_similarity_pct, 1)} %</dd>
                    <dt>Gap</dt>
                    <dd className={pctClass(selectedAnalog.features.gap_pct)}>
                      {fmtPct(selectedAnalog.features.gap_pct)}
                    </dd>
                    <dt>Tag gesamt</dt>
                    <dd className={pctClass(selectedAnalog.day_change_pct)}>
                      {fmtPct(selectedAnalog.day_change_pct)}
                    </dd>
                    <dt>Range</dt>
                    <dd>{fmtNum(selectedAnalog.features.range_pct)} %</dd>
                    {!analysis.today_is_complete && (
                      <>
                        <dt>Rest ab „jetzt"</dt>
                        <dd className={pctClass(selectedAnalog.rest_change_pct)}>
                          {fmtPct(selectedAnalog.rest_change_pct)}
                        </dd>
                        <dt>Rest Hoch/Tief</dt>
                        <dd>
                          {fmtPct(selectedAnalog.rest_high_pct)} /{' '}
                          {fmtPct(selectedAnalog.rest_low_pct)}
                        </dd>
                      </>
                    )}
                    <dt>Events</dt>
                    <dd>
                      {selectedAnalog.features.events.length
                        ? selectedAnalog.features.events.join(', ')
                        : 'keine'}
                    </dd>
                  </dl>
                  {selectedAnalog.archetype && (
                    <div className="actions" style={{ marginTop: 12 }}>
                      <button
                        className="btn ghost small"
                        onClick={() => onOpenAtlas(selectedAnalog.archetype!)}
                      >
                        alle {ARCH_LABELS[selectedAnalog.archetype] ?? ''}-Tage im Atlas →
                      </button>
                    </div>
                  )}
                </div>
              </div>
            )}
          </>
        )}
      </section>

      {/* ---------- Stufe 3: AUSGANG ---------- */}
      <section className="stage wide">
        <h3>
          <span className="step">3</span>AUSGANG
          {analysis && (
            <span className="status-chip">
              {analysis.today_is_complete
                ? 'so endeten diese Tage'
                : 'Rest des Tages ab jetzt'}
            </span>
          )}
        </h3>

        {!analysis || analyzing ? (
          <div className="placeholder">
            Erscheint automatisch: wie die Analog-Tage{' '}
            {live ? 'ab dem Überschneidungspunkt weiterliefen' : 'endeten'} —
            Verteilung, Archetyp-Gruppierung, Targets.
          </div>
        ) : (
          <OutcomePanel analysis={analysis} onOpenAtlas={onOpenAtlas} />
        )}
      </section>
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
  // Archetyp-Gruppierung der Analog-Tage selbst
  const archGroups = (() => {
    const g = new Map<string, { count: number; sum: number }>()
    for (const t of analysis.analogs) {
      const a = t.archetype ?? 'unklassifiziert'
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
          Ab dem Überschneidungspunkt: <strong className="pos">{r.bull}</strong> von{' '}
          {r.count} liefen weiter hoch, <strong className="neg">{r.bear}</strong>{' '}
          runter, {r.range_n} blieben Range · Ø {fmtPct(r.avg_change_pct)} · Median{' '}
          {fmtPct(r.median_change_pct)} · Spanne {fmtPct(r.worst_change_pct)} …{' '}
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
                <th>Ø Rest</th>
                <th>Ø Rest-Hoch</th>
                <th>Ø Rest-Tief</th>
                <th>→ Close</th>
                <th>→ High</th>
                <th>→ Low</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>ab {fmtNum(analysis.current_price)}</td>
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
          Statistik über die {r.count} Tage mit der größten Überschneidung —
          kleine, selektierte Stichprobe; historischer Kontext, kein
          Erwartungswert.
        </div>
      </>
    )
  }

  // Tag komplett: die Analog-Tage selbst SIND der Ausgang
  const chgs = analysis.analogs.map((t) => t.day_change_pct)
  const bull = chgs.filter((c) => c > 0.15).length
  const bear = chgs.filter((c) => c < -0.15).length
  const rng = chgs.length - bull - bear
  const avg = chgs.reduce((a, b) => a + b, 0) / Math.max(chgs.length, 1)

  return (
    <>
      <div className="outcome-summary">
        Der Tag ist abgeschlossen — die Zwillinge zeigen seinen Charakter:{' '}
        <strong className="pos">{bull}</strong> von {chgs.length} solcher Tage
        endeten Bull, <strong className="neg">{bear}</strong> Bear, {rng} Range ·
        Ø {fmtPct(avg)}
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
        {analysis.analogs.length} ähnlichste Tage — kleine, selektierte
        Stichprobe; historischer Kontext, kein Erwartungswert. An Live-Tagen
        erscheint hier zusätzlich die Rest-des-Tages-Statistik mit Targets.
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
        Nach Archetyp:
      </span>
      {groups.map(([a, g]) => (
        <span key={a} className="arch-group">
          {a === 'unklassifiziert' ? (
            <span className="arch-badge">unklass.</span>
          ) : (
            <ArchBadge
              archetype={a}
              onClick={() => onOpenAtlas(a)}
              title="Klick öffnet den Atlas mit diesem Archetyp"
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
