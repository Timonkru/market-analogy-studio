/**
 * Zugang „Training" — Auge-Trainer-Prinzip (wie KasseRL-Tages-Atlas TESTEN):
 * Historischer Tag verdeckt bis Ende der 7. 15min-Kerze, Nutzer entscheidet
 * Long/Short/Chop, Auflösung mit Rest des Tages, Test-Wahrheit, Archetyp und
 * Basisraten als ehrlichem Benchmark. Score lokal (localStorage).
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
  saveTrainingStats,
  type TrainingStats,
} from './shared'

const CORE_MARKETS = ['DAX', 'NQ', 'DOW', 'GOLD']
const WD = ['Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag']

const TRUTH_LABELS: Record<string, string> = { L: 'Long', S: 'Short', C: 'Chop' }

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
  const [stats, setStats] = useState<TrainingStats>(() => loadTrainingStats())

  const nextRound = useCallback((market: string) => {
    setRound(null)
    setGuess(null)
    setError(null)
    setLoading(true)
    getTrainingRound(market)
      .then(setRound)
      .catch((e) => setError(String(e.message ?? e)))
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    nextRound(selected)
  }, [selected, nextRound])

  const answer = (g: string) => {
    if (!round || guess) return
    setGuess(g)
    const correct = g === round.truth
    const s: TrainingStats = {
      total: stats.total + 1,
      correct: stats.correct + (correct ? 1 : 0),
      streak: correct ? stats.streak + 1 : 0,
      bestStreak: Math.max(stats.bestStreak, correct ? stats.streak + 1 : 0),
    }
    setStats(s)
    saveTrainingStats(s)
  }

  const revealed = guess != null
  const correct = revealed && round && guess === round.truth

  // Kombinierter Chart: Overnight-Kerzen (abgeblendet) + Session
  const base = round?.onr_candles.length ?? 0
  const combined = round ? [...round.onr_candles, ...round.candles] : []

  return (
    <>
      <div className="view-title">Training</div>
      <div className="view-sub">
        Tag verdeckt bis Ende der 7. Kerze — wie endet er ab hier? Bewertet wird
        gegen die mechanische Test-Wahrheit des Tages-Atlas.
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
              Quote{' '}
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
              {revealed
                ? `${fmtDate(round.date)}`
                : `verdeckter ${WD[round.weekday] ?? 'Tag'}`}
              {round.gap_direction !== 'No Data' && ` · ${round.gap_direction}`}
              {round.events_today !== 'None' && ` · ${round.events_today}`}
            </span>
          )}
        </h3>

        {error && <div className="notice">Runde nicht ladbar: {error}</div>}
        {loading && <div className="placeholder">ziehe zufälligen Tag …</div>}

        {round && (
          <>
            {!revealed && (
              <div className="chart-toolbar" style={{ justifyContent: 'flex-start', gap: 8 }}>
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
              </div>
            )}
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
                  <button className="btn" onClick={() => nextRound(selected)}>
                    Nächster Tag
                  </button>
                </div>
              </>
            )}

            <div className="hint-line">
              Basisraten {round.market} (n={round.base_rates.n}): Long{' '}
              {fmtNum(round.base_rates.long_pct, 1)} % · Short{' '}
              {fmtNum(round.base_rates.short_pct, 1)} % · Chop{' '}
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
    </>
  )
}
