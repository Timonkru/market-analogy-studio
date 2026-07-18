/**
 * Zugang „Heute" — der Kernfluss nach UI_SPEC:
 * HEUTE (Zustand) → ZWILLINGE (DTW-Karten) → AUSGANG (Archetyp-/Szenario-Statistik).
 *
 * Semantik der Referenz (wichtig, von der Engine so gebaut):
 *  - Handelstag läuft (is_today): Referenz = GESTERN, Zwillinge werden nach dem
 *    heutigen Start neu gewichtet → Ausgang = Verteilung für HEUTE.
 *  - Markt geschlossen: Referenz = letzter voller Handelstag → Ausgang =
 *    Verteilung für den FOLGETAG (nächste Session).
 */

import { useCallback, useEffect, useState } from 'react'
import type {
  AnalyzeResponse,
  MarketInfo,
  SimilarDay,
  TodayFeaturesResponse,
} from './api'
import { getTodayFeatures, postAnalyze } from './api'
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

  const [analysis, setAnalysis] = useState<AnalyzeResponse | null>(null)
  const [analyzing, setAnalyzing] = useState(false)
  const [analysisError, setAnalysisError] = useState<string | null>(null)
  const [selectedTwin, setSelectedTwin] = useState<SimilarDay | null>(null)

  useEffect(() => {
    setTodayF(null)
    setTodayError(null)
    setAnalysis(null)
    setSelectedTwin(null)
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
    return () => {
      stale = true
    }
  }, [selected])

  const runAnalysis = useCallback(() => {
    if (!todayF) return
    setAnalyzing(true)
    setAnalysisError(null)
    setSelectedTwin(null)
    postAnalyze({
      market: selected,
      reference_date: todayF.is_today ? null : todayF.date,
      today_rerank: todayF.is_today,
    })
      .then((d) => setAnalysis(d))
      .catch((e) => setAnalysisError(String(e.message ?? e)))
      .finally(() => setAnalyzing(false))
  }, [todayF, selected])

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
        … und wie sind solche Tage historisch ausgegangen. Kontext, keine Prognose.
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

              {live && todayF.suggested_chips.length > 0 && (
                <div className="anchor-block">
                  <div className="block-label">Auto-Suggest (Startfilter)</div>
                  <div className="chips">
                    {todayF.suggested_chips.map((c, i) => (
                      <span key={i} className="chip accent">
                        {c.anchor}: {PRED_LABELS[c.pred] ?? c.pred}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {!live && (
                <div className="hint-line">
                  Anker-Zustand und Auto-Suggest erscheinen hier live während des
                  Handelstags.
                </div>
              )}

              {live && todayF.yesterday && (
                <div className="hint-line">
                  Vortag ({fmtDate(todayF.yesterday.date)}):{' '}
                  <span className={pctClass(todayF.yesterday.day_change_pct)}>
                    {fmtPct(todayF.yesterday.day_change_pct)}
                  </span>
                  {todayF.yesterday.gap_direction !== 'No Data' &&
                    ` · ${todayF.yesterday.gap_direction}`}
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
        </h3>

        {!analysis && (
          <div className="actions" style={{ marginTop: 0 }}>
            <button className="btn" onClick={runAnalysis} disabled={!todayF || analyzing}>
              {analyzing ? 'DTW-Vergleich läuft …' : 'Zwillinge finden'}
            </button>
            <button
              className="btn ghost"
              disabled
              title="Kommt mit Credits — bewusst noch inaktiv"
            >
              Get AI Context
            </button>
            {analyzing && (
              <span className="note">
                vergleicht alle Handelstage seit {'2021'} — dauert wenige Sekunden
              </span>
            )}
          </div>
        )}
        {analysisError && (
          <div className="notice" style={{ marginTop: 10 }}>
            Analyse fehlgeschlagen: {analysisError}
          </div>
        )}

        {analysis && (
          <>
            <div className="twin-meta">
              Referenztag: <strong>{fmtDate(analysis.reference_day.date)}</strong> (
              <span className={pctClass(analysis.reference_day.change_pct)}>
                {fmtPct(analysis.reference_day.change_pct)}
              </span>
              )
              <ArchBadge
                archetype={analysis.reference_archetype}
                onClick={
                  analysis.reference_archetype
                    ? () => onOpenAtlas(analysis.reference_archetype!)
                    : undefined
                }
                title="Archetyp des Referenztags — Klick öffnet den Atlas"
              />
              · {analysis.similar_days.length} ähnlichste Tage
              {live && ' · neu gewichtet nach dem heutigen Start'}
              <button className="btn ghost small" onClick={runAnalysis} disabled={analyzing}>
                {analyzing ? 'läuft …' : 'neu berechnen'}
              </button>
            </div>

            <div className="twin-strip">
              {analysis.similar_days.map((t) => (
                <button
                  key={t.rank}
                  className={`twin-card ${selectedTwin?.rank === t.rank ? 'selected' : ''}`}
                  onClick={() => setSelectedTwin(selectedTwin?.rank === t.rank ? null : t)}
                >
                  <div className="twin-head">
                    <span className="rank">#{t.rank}</span>
                    <span className="date">{fmtDate(t.match_date)}</span>
                  </div>
                  <ArchBadge archetype={t.match_archetype} />
                  <Sparkline
                    values={t.match_closes_normalized}
                    reference={analysis.reference_closes_normalized}
                  />
                  <div className="twin-foot">
                    <span className="sim">{fmtNum(t.similarity_pct, 1)} % ähnlich</span>
                    <span className={`next ${pctClass(t.next_day_features.change_pct)}`}>
                      Folgetag {fmtPct(t.next_day_features.change_pct)}
                    </span>
                  </div>
                  {t.match_features.events.length > 0 && (
                    <div className="twin-events">{t.match_features.events.join(' · ')}</div>
                  )}
                </button>
              ))}
            </div>
            <div className="hint-line">
              Karte anklicken für Intraday-Detail. Grau = Referenztag, blau =
              Zwilling. Badge = Archetyp des Zwillingstags (Tages-Atlas).
            </div>

            {selectedTwin && (
              <div className="twin-detail">
                <div className="detail-charts">
                  <CandleChart
                    candles={selectedTwin.match_candles}
                    height={190}
                    title={`Zwilling · ${fmtDate(selectedTwin.match_date)}${
                      selectedTwin.match_archetype
                        ? ` · ${ARCH_LABELS[selectedTwin.match_archetype] ?? selectedTwin.match_archetype}`
                        : ''
                    }`}
                  />
                  <CandleChart
                    candles={selectedTwin.next_day_candles}
                    height={190}
                    title={`Folgetag · ${fmtDate(selectedTwin.next_day_date)}${
                      selectedTwin.next_archetype
                        ? ` · ${ARCH_LABELS[selectedTwin.next_archetype] ?? selectedTwin.next_archetype}`
                        : ''
                    }`}
                  />
                </div>
                <div className="detail-facts">
                  <dl className="kv">
                    <dt>Ähnlichkeit</dt>
                    <dd>{fmtNum(selectedTwin.similarity_pct, 1)} %</dd>
                    <dt>Pattern-Score</dt>
                    <dd>{fmtNum(selectedTwin.pattern_score, 3)}</dd>
                    <dt>Kontext-Score</dt>
                    <dd>{fmtNum(selectedTwin.context_score, 3)}</dd>
                    <dt>Zwilling Gap</dt>
                    <dd className={pctClass(selectedTwin.match_features.gap_pct)}>
                      {fmtPct(selectedTwin.match_features.gap_pct)}
                    </dd>
                    <dt>Zwilling Tag</dt>
                    <dd className={pctClass(selectedTwin.match_features.change_pct)}>
                      {fmtPct(selectedTwin.match_features.change_pct)}
                    </dd>
                    <dt>Zwilling Range</dt>
                    <dd>{fmtNum(selectedTwin.match_features.range_pct)} %</dd>
                    <dt>Folgetag</dt>
                    <dd className={pctClass(selectedTwin.next_day_features.change_pct)}>
                      {fmtPct(selectedTwin.next_day_features.change_pct)}
                    </dd>
                    <dt>Events</dt>
                    <dd>
                      {selectedTwin.match_features.events.length
                        ? selectedTwin.match_features.events.join(', ')
                        : 'keine'}
                    </dd>
                  </dl>
                  {selectedTwin.match_archetype && (
                    <div className="actions" style={{ marginTop: 12 }}>
                      <button
                        className="btn ghost small"
                        onClick={() => onOpenAtlas(selectedTwin.match_archetype!)}
                      >
                        alle {ARCH_LABELS[selectedTwin.match_archetype] ?? ''}-Tage im Atlas →
                      </button>
                    </div>
                  )}
                </div>
              </div>
            )}
          </>
        )}

        {!analysis && !analyzing && !analysisError && (
          <div className="hint-line" style={{ marginTop: 10 }}>
            Findet die {`10`} ähnlichsten historischen Tage (DTW über Kursform +
            Kontext + Events){live ? ', neu gewichtet nach dem heutigen Start' : ''}.
          </div>
        )}
      </section>

      {/* ---------- Stufe 3: AUSGANG ---------- */}
      <section className="stage wide">
        <h3>
          <span className="step">3</span>AUSGANG
          {analysis && (
            <span className="status-chip">
              {live ? 'Verteilung für heute' : 'Verteilung für den Folgetag'}
            </span>
          )}
        </h3>

        {!analysis ? (
          <div className="placeholder">
            Erscheint nach „Zwillinge finden": wie die{' '}
            {live ? 'heutigen Analogtage' : 'Folgetage der Zwillinge'} endeten —
            Bull/Bear/Range-Quote, Archetyp-Gruppierung, Szenario-Targets.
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
  analysis: AnalyzeResponse
  onOpenAtlas: (archetype: string) => void
}) {
  const s = analysis.outcome_stats

  // Archetyp-Gruppierung der Folgetage (UI_SPEC: "6 Trend (avg +1,2%) ...")
  const archGroups = (() => {
    const g = new Map<string, { count: number; sum: number }>()
    for (const t of analysis.similar_days) {
      const a = t.next_archetype ?? 'unklassifiziert'
      const e = g.get(a) ?? { count: 0, sum: 0 }
      e.count += 1
      e.sum += t.next_day_features.change_pct
      g.set(a, e)
    }
    return [...g.entries()].sort((x, y) => y[1].count - x[1].count)
  })()
  const scenarios: { key: string; label: string; cls: string }[] = [
    { key: 'bull', label: 'Bull', cls: 'pos' },
    { key: 'bear', label: 'Bear', cls: 'neg' },
    { key: 'range', label: 'Range', cls: '' },
  ]
  const present = scenarios.filter((sc) => s.targets[sc.key])

  return (
    <>
      <div className="outcome-summary">
        {present.map((sc) => {
          const t = s.targets[sc.key]
          return (
            <span key={sc.key}>
              <strong className={sc.cls}>{t.count}</strong> von {s.count}{' '}
              {sc.label === 'Range' ? 'blieben Range' : `endeten ${sc.label}`}
              {'  '}
            </span>
          )
        })}
        · Ø {fmtPct(s.avg_change_pct)} · Median {fmtPct(s.median_change_pct)} ·
        Spanne {fmtPct(s.worst_change_pct)} … {fmtPct(s.best_change_pct)}
      </div>

      <div className="outcome-bar">
        {present.map((sc) => (
          <div
            key={sc.key}
            className={`seg ${sc.key}`}
            style={{ flexGrow: s.targets[sc.key].count }}
            title={`${sc.label}: ${s.targets[sc.key].count}/${s.count}`}
          >
            {sc.label} {s.targets[sc.key].count}
          </div>
        ))}
      </div>

      {archGroups.length > 0 && (
        <div className="arch-groups">
          <span className="block-label" style={{ margin: 0 }}>
            Nach Archetyp:
          </span>
          {archGroups.map(([a, g]) => (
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
      )}

      <div className="table-scroll">
        <table className="outcome-table">
          <thead>
            <tr>
              <th>Szenario</th>
              <th>n</th>
              <th>Ø Chg</th>
              <th>Median</th>
              <th>Ø Range</th>
              <th>Ø High</th>
              <th>Ø Low</th>
              <th>→ Close</th>
              <th>→ High</th>
              <th>→ Low</th>
            </tr>
          </thead>
          <tbody>
            {present.map((sc) => {
              const t = s.targets[sc.key]
              const weak = t.count < 5
              return (
                <tr key={sc.key} className={weak ? 'weak' : ''}>
                  <td>{sc.label}</td>
                  <td>
                    {t.count}
                    {weak && <span className="warn-n" title="n < 5 — nicht belastbar"> ⚠</span>}
                  </td>
                  <td className={pctClass(t.avg_change_pct)}>{fmtPct(t.avg_change_pct)}</td>
                  <td className={pctClass(t.median_change_pct)}>{fmtPct(t.median_change_pct)}</td>
                  <td>{fmtNum(t.avg_range_pct)} %</td>
                  <td>{fmtPct(t.avg_high_pct)}</td>
                  <td>{fmtPct(t.avg_low_pct)}</td>
                  <td>{fmtNum(t.target_close)}</td>
                  <td>{fmtNum(t.target_high)}</td>
                  <td>{fmtNum(t.target_low)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      <div className="hint-line">
        Targets auf Basis Open {fmtNum(analysis.ref_open_target)}. Statistik über
        die {s.count} ähnlichsten Tage — kleine, selektierte Stichprobe; das ist
        historischer Kontext, kein Erwartungswert. Szenarien mit n&nbsp;&lt;&nbsp;5
        sind markiert.
      </div>
    </>
  )
}
