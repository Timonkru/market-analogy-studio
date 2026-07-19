/**
 * Way in "Training" — the eye-trainer principle (how to TEST the KasseRL day
 * atlas): a historical day is hidden from the chosen candle on, the user calls
 * Long/Short/Chop, then the rest of the day is revealed together with the test
 * truth, the archetype and the base rates as the honest benchmark. Score is
 * local (localStorage), broken down per market and per truth class.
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
const WD = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

const TRUTH_LABELS: Record<string, string> = { L: 'Long', S: 'Short', C: 'Chop' }
const TRUTHS = ['L', 'S', 'C']

// Period selector: old price levels do not train the eye (Timon)
const PERIODS: { label: string; years: number }[] = [
  { label: '1 Y', years: 1 },
  { label: '2 Y', years: 2 },
  { label: '3 Y', years: 3 },
  { label: '5 Y', years: 5 },
  { label: 'all', years: 0 },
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

  // Combined chart: overnight candles (dimmed) + session
  const base = round?.onr_candles.length ?? 0
  const combined = round ? [...round.onr_candles, ...round.candles] : []

  const played = Object.keys(stats.byMarket).filter((m) => stats.byMarket[m].total > 0)

  return (
    <>
      <div className="view-title">Training</div>
      <div className="view-sub">
        Day hidden from the chosen candle on — how does it end from here? Scored
        against the mechanical test truth of the day atlas.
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
          <option value="">more markets …</option>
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
              Overall{' '}
              <strong>{fmtNum((100 * stats.correct) / stats.total, 1)} %</strong> (
              {stats.correct}/{stats.total}) · Streak {stats.streak} · Best{' '}
              {stats.bestStreak}
            </>
          ) : (
            'no rounds yet'
          )}
        </span>
      </div>

      <section className="stage wide">
        <h3>
          ROUND
          {round && (
            <span className="status-chip">
              {revealed ? `${fmtDate(round.date)}` : `hidden ${WD[round.weekday] ?? 'day'}`}
              {round.gap_direction !== 'No Data' && ` · ${round.gap_direction}`}
              {round.events_today !== 'None' && ` · ${round.events_today}`}
            </span>
          )}
        </h3>

        <div className="chart-toolbar" style={{ justifyContent: 'flex-start', gap: 14 }}>
          <span className="toolbar-group">
            <span className="block-label" style={{ margin: 0 }}>
              Period:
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
                Visible through candle:
              </span>
              <span className="tf-toggle">
                {[2, 7].map((c) => (
                  <button
                    key={c}
                    className={`chip toggle ${cut === c ? 'accent' : ''}`}
                    onClick={() => setCut(c)}
                  >
                    {c === 2 ? '2nd' : `${c}th`}
                  </button>
                ))}
              </span>
            </span>
          )}
        </div>

        {error && <div className="notice">Round could not be loaded: {error}</div>}
        {loading && <div className="placeholder">drawing a random day …</div>}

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
                  ? `${round.market} · ${fmtDate(round.date)} · overnight + session`
                  : `${round.market} · overnight + session through the ${
                      cut === 2 ? '2nd' : `${cut}th`
                    } candle — rest hidden`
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
                  Long = close in the upper extreme (CLV ≥ 0.62) + break above the
                  2nd/7th high · Short is the mirror image · otherwise Chop
                </span>
              </div>
            ) : (
              <>
                <div className={`training-result ${correct ? 'ok' : 'bad'}`}>
                  {correct ? 'Correct' : 'Wrong'} — your call:{' '}
                  {TRUTH_LABELS[guess!]} · truth: {TRUTH_LABELS[round.truth]}
                  {round.archetype && (
                    <>
                      {' '}
                      · <ArchBadge archetype={round.archetype} />
                    </>
                  )}
                  {round.day_change_pct != null && (
                    <span className={pctClass(round.day_change_pct)}>
                      {' '}
                      · day {fmtPct(round.day_change_pct)}
                    </span>
                  )}
                </div>
                <div className="actions">
                  <button className="btn" onClick={() => nextRound(selected, years)}>
                    Next day
                  </button>
                </div>
              </>
            )}

            <div className="hint-line">
              Base rates {round.market}
              {years > 0 ? ` (last ${years} y` : ' (full corpus'}, n=
              {round.base_rates.n}): Long {fmtNum(round.base_rates.long_pct, 1)} % ·
              Short {fmtNum(round.base_rates.short_pct, 1)} % · Chop{' '}
              {fmtNum(round.base_rates.chop_pct, 1)} % — “always{' '}
              {round.base_rates.chop_pct >= round.base_rates.long_pct &&
              round.base_rates.chop_pct >= round.base_rates.short_pct
                ? 'Chop'
                : round.base_rates.long_pct >= round.base_rates.short_pct
                  ? 'Long'
                  : 'Short'}
              ” is the honest benchmark for your hit rate. The test truth is ONE
              mechanical definition, not a setup R.
            </div>
          </>
        )}
      </section>

      <section className="stage wide">
        <h3>
          YOUR EYE <span className="status-chip">by market and outcome</span>
        </h3>
        {played.length === 0 ? (
          <div className="placeholder">
            No rounds played yet — this is where you will see which markets and
            which outcomes your eye gets right.
          </div>
        ) : (
          <>
            <div className="table-scroll">
              <table className="outcome-table">
                <thead>
                  <tr>
                    <th>Market</th>
                    <th>Hit rate</th>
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
                              <span className="warn-n" title="n < 20 — not reliable">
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
                Reset statistics
              </button>
            </div>
            <div className="hint-line">
              The Long/Short/Chop columns show your hit rate per actual outcome —
              that is where you see which day types your eye misses. Markets with
              n&nbsp;&lt;&nbsp;20 are flagged: too little for a verdict. The
              yardstick stays the market's base rate, not 50 %.
            </div>
          </>
        )}
      </section>
    </>
  )
}
