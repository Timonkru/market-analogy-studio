/**
 * Zugang „Training" — Auge-Trainer-Prinzip (wie KasseRL-Tages-Atlas TESTEN):
 * Historischer Tag verdeckt bis zur gewählten Kerze, Nutzer entscheidet
 * Long/Short/Chop, Auflösung mit Rest des Tages, Test-Wahrheit, Archetyp und
 * Basisraten als ehrlichem Benchmark. Score lokal (localStorage), je Markt
 * und je Wahrheits-Klasse aufgeschlüsselt.
 */

import { useCallback, useEffect, useState } from 'react'
import type { TrainingRoundResponse } from './api'
import { getTrainingRound } from './api'
import CandleChart from './CandleChart'
import {
  ArchBadge,
  fmtDate,
  fmtNum,
  fmtPct,
  loadTrainingStats,
  pctClass,
  recordAnswer,
  resetTrainingStats,
  saveTrainingStats,
  type TrainingStats,
} from './shared'

const CORE_MARKETS = ['DAX', 'NQ', 'DOW', 'GOLD']
const WD = ['Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag']

const TRUTH_LABELS: Record<string, string> = { L: 'Long', S: 'Short', C: 'Chop' }
const TRUTHS = ['L', 'S', 'C']

// Zeitraum-Auswahl: alte Kursniveaus trainieren das Auge nicht (Timon)
const PERIODS: { label: string; years: number }[] = [
  { label: '1 J', years: 1 },
  { label: '2 J', years: 2 },
  { label: '3 J', years: 3 },
  { label: '5 J', years: 5 },
  { label: 'alles', years: 0 },
]

export default function TrainingView({
  markets,
  selected,
  onSelect,
}: {
  markets: string[]
  selected: string
  onSelect: (id: string) => void
}) {
  const [round, setRound] = useState<TrainingRoundResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [guess, setGuess] = useState<string | null>(null)
  const [cut, setCut] = useState<number>(7)
  const [years, setYears] = useState<number>(3)
  const [stats, setStats] = useState<TrainingStats>(() => loadTrainingStats())

  const nextRound = useCallback((market: string, y: number) => {
    setRound(null)
    setGuess(null)
    setError(null)
    setLoading(true)
    getTrainingRound(market, y)
      .then(setRound)
      .catch((e) => setError(String(e.message ?? e)))
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    nextRound(selected, years)
  }, [selected, years, nextRound])

  const answer = (g: string) => {
    if (!round || guess) return
    setGuess(g)
    const s = recordAnswer(stats, round.market, round.truth, g === round.truth)
    setStats(s)
    saveTrainingStats(s)
  }

  const revealed = guess != null
  const correct = revealed && round && guess === round.truth

  // Kombinierter Chart: Overnight-Kerzen (abgeblendet) + Session
  const base = round?.onr_candles.length ?? 0
  const combined = round ? [...round.onr_candles, ...round.candles] : []

  const played = Object.keys(stats.byMarket).filter((m) => stats.byMarket[m].total > 0)

  return (
    <>
      <div className="view-title">Training</div>
      <div className="view-sub">
        Tag verdeckt bis zur gewählten Kerze — wie endet er ab hier? Bewertet
        wird gegen die mechanische Test-Wahrheit des Tages-Atlas.
      </div>

      <div className="market-row">
        {CORE_MARKETS.filter((id) => markets.includes(id)).map((id) => (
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
          {markets
            .filter((id) => !CORE_MARKETS.includes(id))
            .sort()
            .map((id) => (
              <option key={id} value={id}>
                {id}
              </option>
            ))}
        </select>
        <span className="spacer" />
        <span className="training-score">
          {stats.total > 0 ? (
            <>
              Gesamt{' '}
              <strong>{fmtNum((100 * stats.correct) / stats.total, 1)} %</strong> (
              {stats.correct}/{stats.total}) · Serie {stats.streak} · Beste{' '}
              {stats.bestStreak}
            </>
          ) : (
            'noch keine Runden'
          )}
        </span>
      </div>

      <section className="stage wide">
        <h3>
          RUNDE
          {round && (
            <span className="status-chip">
              {revealed ? `${fmtDate(round.date)}` : `verdeckter ${WD[round.weekday] ?? 'Tag'}`}
              {round.gap_direction !== 'No Data' && ` · ${round.gap_direction}`}
              {round.events_today !== 'None' && ` · ${round.events_today}`}
            </span>
          )}
        </h3>

        <div className="chart-toolbar" style={{ justifyContent: 'flex-start', gap: 14 }}>
          <span className="toolbar-group">
            <span className="block-label" style={{ margin: 0 }}>
              Zeitraum:
            </span>
            <span className="tf-toggle">
              {PERIODS.map((p) => (
                <button
                  key={p.years}
                  className={`chip toggle ${years === p.years ? 'accent' : ''}`}
                  onClick={() => setYears(p.years)}
                >
                  {p.label}
                </button>
              ))}
            </span>
          </span>
          {!revealed && (
            <span className="toolbar-group">
              <span className="block-label" style={{ margin: 0 }}>
                Sichtbar bis Kerze:
              </span>
              <span className="tf-toggle">
                {[2, 7].map((c) => (
                  <button
                    key={c}
                    className={`chip toggle ${cut === c ? 'accent' : ''}`}
                    onClick={() => setCut(c)}
                  >
                    {c}.
                  </button>
                ))}
              </span>
            </span>
          )}
        </div>

        {error && <div className="notice">Runde nicht ladbar: {error}</div>}
        {loading && <div className="placeholder">ziehe zufälligen Tag …</div>}

        {round && (
          <>
            <CandleChart
              candles={combined}
              focusRange={[base, combined.length]}
              hideFrom={revealed ? undefined : base + cut}
              onrHigh={round.onr_high}
              onrLow={round.onr_low}
              windows={round.anchor_windows}
              height={250}
              maxHeightPx={430}
              interactive={revealed}
              splitIndex={revealed ? base + cut : undefined}
              title={
                revealed
                  ? `${round.market} · ${fmtDate(round.date)} · Overnight + Session`
                  : `${round.market} · Overnight + Session bis Ende der ${cut}. Kerze — Rest verdeckt`
              }
            />

            {!revealed ? (
              <div className="actions">
                <button className="btn" onClick={() => answer('L')}>
                  Long
                </button>
                <button className="btn" onClick={() => answer('S')}>
                  Short
                </button>
                <button className="btn ghost" onClick={() => answer('C')}>
                  Chop
                </button>
                <span className="note">
                  Long = Close im oberen Extrem (CLV ≥ 0,62) + Break über 2nd/7th-High
                  · Short spiegelbildlich · sonst Chop
                </span>
              </div>
            ) : (
              <>
                <div className={`training-result ${correct ? 'ok' : 'bad'}`}>
                  {correct ? 'Richtig' : 'Falsch'} — deine Antwort:{' '}
                  {TRUTH_LABELS[guess!]} · Wahrheit: {TRUTH_LABELS[round.truth]}
                  {round.archetype && (
                    <>
                      {' '}
                      · <ArchBadge archetype={round.archetype} />
                    </>
                  )}
                  {round.day_change_pct != null && (
                    <span className={pctClass(round.day_change_pct)}>
                      {' '}
                      · Tag {fmtPct(round.day_change_pct)}
                    </span>
                  )}
                </div>
                <div className="actions">
                  <button className="btn" onClick={() => nextRound(selected, years)}>
                    Nächster Tag
                  </button>
                </div>
              </>
            )}

            <div className="hint-line">
              Basisraten {round.market}
              {years > 0 ? ` (letzte ${years} J` : ' (ganzer Korpus'}, n=
              {round.base_rates.n}): Long {fmtNum(round.base_rates.long_pct, 1)} % ·
              Short {fmtNum(round.base_rates.short_pct, 1)} % · Chop{' '}
              {fmtNum(round.base_rates.chop_pct, 1)} % — „immer{' '}
              {round.base_rates.chop_pct >= round.base_rates.long_pct &&
              round.base_rates.chop_pct >= round.base_rates.short_pct
                ? 'Chop'
                : round.base_rates.long_pct >= round.base_rates.short_pct
                  ? 'Long'
                  : 'Short'}
              " ist der ehrliche Benchmark für deine Quote. Test-Wahrheit ist EINE
              mechanische Definition, kein Setup-R.
            </div>
          </>
        )}
      </section>

      <section className="stage wide">
        <h3>
          DEIN AUGE <span className="status-chip">nach Markt und Ausgang</span>
        </h3>
        {played.length === 0 ? (
          <div className="placeholder">
            Noch keine Runden gespielt — hier erscheint, in welchen Märkten und
            bei welchen Ausgängen dein Auge trifft.
          </div>
        ) : (
          <>
            <div className="table-scroll">
              <table className="outcome-table">
                <thead>
                  <tr>
                    <th>Markt</th>
                    <th>Quote</th>
                    <th>n</th>
                    {TRUTHS.map((t) => (
                      <th key={t}>{TRUTH_LABELS[t]}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {played
                    .map((m) => ({ m, s: stats.byMarket[m] }))
                    .sort((a, b) => b.s.total - a.s.total)
                    .map(({ m, s }) => {
                      const weak = s.total < 20
                      return (
                        <tr key={m} className={weak ? 'weak' : ''}>
                          <td>{m}</td>
                          <td>{fmtNum((100 * s.correct) / s.total, 1)} %</td>
                          <td>
                            {s.total}
                            {weak && (
                              <span className="warn-n" title="n < 20 — nicht belastbar">
                                {' '}
                                ⚠
                              </span>
                            )}
                          </td>
                          {TRUTHS.map((t) => {
                            const b = s.byTruth[t]
                            return (
                              <td key={t}>
                                {b && b.total > 0
                                  ? `${fmtNum((100 * b.correct) / b.total, 0)} % (${b.correct}/${b.total})`
                                  : '–'}
                              </td>
                            )
                          })}
                        </tr>
                      )
                    })}
                </tbody>
              </table>
            </div>
            <div className="actions">
              <button
                className="btn ghost small"
                onClick={() => setStats(resetTrainingStats())}
              >
                Statistik zurücksetzen
              </button>
            </div>
            <div className="hint-line">
              Die Spalten Long/Short/Chop zeigen deine Trefferquote je
              tatsächlichem Ausgang — dort siehst du, welche Tagestypen dein Auge
              verpasst. Märkte mit n&nbsp;&lt;&nbsp;20 sind markiert: zu wenig für
              ein Urteil. Vergleichsmaßstab bleibt die Basisrate des Marktes, nicht
              50 %.
            </div>
          </>
        )}
      </section>
    </>
  )
}
