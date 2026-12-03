/**
 * Way in "Atlas" — the full archetype gallery for browsing and learning.
 * Classifier identical to the KasseRL day atlas (feature column in the backend);
 * sorted by typicality: the clearest cases first.
 */

import { useEffect, useState } from 'react'
import type { AtlasDay, AtlasResponse } from './api'
import { getAtlas } from './api'
import CandleChart from './CandleChart'
import { ARCHETYPES, ARCH_LABELS, SlideshowPanel, fmtDate, fmtNum, fmtPct, pctClass } from './shared'

const CORE_MARKETS = ['DAX', 'NQ', 'DOW', 'GOLD']
const PAGE = 24

// Period selector — same options as Today/Training (Timon 2026-07-23). The
// base rates shown belong to the selected window, not the whole corpus.
const PERIODS: { label: string; years: number }[] = [
  { label: '1 Y', years: 1 },
  { label: '2 Y', years: 2 },
  { label: '3 Y', years: 3 },
  { label: '5 Y', years: 5 },
  { label: 'all', years: 0 },
]

export default function AtlasView({
  markets,
  selected,
  onSelect,
  archetype,
  onArchetype,
  onRefine,
}: {
  markets: string[]
  selected: string
  onSelect: (id: string) => void
  archetype: string
  onArchetype: (a: string) => void
  onRefine: (archetype: string) => void
}) {
  const [data, setData] = useState<AtlasResponse | null>(null)
  const [days, setDays] = useState<AtlasDay[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [selIdx, setSelIdx] = useState<number | null>(null)
  const [years, setYears] = useState<number>(0)

  useEffect(() => {
    setData(null)
    setDays([])
    setError(null)
    setSelIdx(null)
    setLoading(true)
    let stale = false
    getAtlas(selected, archetype, 0, PAGE, years)
      .then((d) => {
        if (stale) return
        setData(d)
        setDays(d.days)
      })
      .catch((e) => !stale && setError(String(e.message ?? e)))
      .finally(() => !stale && setLoading(false))
    return () => {
      stale = true
    }
  }, [selected, archetype, years])

  const loadMore = () => {
    if (!data) return
    setLoading(true)
    getAtlas(selected, archetype, days.length, PAGE, years)
      .then((d) => setDays([...days, ...d.days]))
      .catch((e) => setError(String(e.message ?? e)))
      .finally(() => setLoading(false))
  }

  return (
    <>
      <div className="view-title">Atlas</div>
      <div className="view-sub">
        Browse archetypes, train the eye — the clearest cases first.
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
      </div>

      <div className="chips" style={{ marginBottom: 16 }}>
        {ARCHETYPES.map((a) => (
          <button
            key={a}
            className={`chip toggle ${archetype === a ? 'accent' : ''}`}
            onClick={() => onArchetype(a)}
          >
            {ARCH_LABELS[a]}
            {data?.counts[a] != null && <em> {data.counts[a]}</em>}
          </button>
        ))}
        <span className="tf-toggle" style={{ marginLeft: 'auto' }}>
          {PERIODS.map((p) => (
            <button
              key={p.years}
              className={`chip toggle ${years === p.years ? 'accent' : ''}`}
              onClick={() => setYears(p.years)}
              title="Period the gallery and base rates are drawn from"
            >
              {p.label}
            </button>
          ))}
        </span>
      </div>

      {data && (
        <div className="twin-meta">
          {data.n_category} of {data.n_total} classified days
          {years > 0 ? ` (last ${years} y)` : ''} are{' '}
          <strong>{ARCH_LABELS[archetype]}</strong> (
          {fmtNum((100 * data.n_category) / Math.max(data.n_total, 1), 1)} % base rate)
          <button className="btn ghost small" onClick={() => onRefine(archetype)}>
            Refine with filters →
          </button>
        </div>
      )}

      {error && <div className="notice">Atlas could not be loaded: {error}</div>}
      {loading && days.length === 0 && (
        <div className="notice loading">Loading gallery …</div>
      )}

      {selIdx != null && days[selIdx] && (
        <div className="stage wide" style={{ marginBottom: 14 }}>
          <SlideshowPanel
            market={selected}
            dates={days.map((d) => d.date)}
            index={selIdx}
            onIndex={setSelIdx}
            onClose={() => setSelIdx(null)}
            renderFacts={(i) => <AtlasFacts day={days[i]} />}
          />
        </div>
      )}

      <div className="atlas-grid">
        {days.map((d, i) => (
          <button
            key={d.date}
            className={`atlas-card clickable ${selIdx === i ? 'selected' : ''}`}
            onClick={() => setSelIdx(selIdx === i ? null : i)}
            title="Click opens the detail above"
          >
            <div className="atlas-head">
              <span className="date">{fmtDate(d.date)}</span>
              <span className={`chg ${pctClass(d.day_change_pct)}`}>
                {fmtPct(d.day_change_pct)}
              </span>
            </div>
            <CandleChart candles={d.candles} height={110} compact />
            <div className="atlas-foot">
              {d.gap_direction !== 'No Data' && <span>{d.gap_direction}</span>}
              {d.events_today !== 'None' && <span className="ev">{d.events_today}</span>}
              <span className="typ" title="Typicality — how clearly the day shows its archetype">
                T {fmtNum(d.typicality, 2)}
              </span>
            </div>
          </button>
        ))}
      </div>

      {data && days.length < data.n_category && (
        <div className="actions">
          <button className="btn ghost" onClick={loadMore} disabled={loading}>
            {loading ? 'loading …' : `load more (${days.length} / ${data.n_category})`}
          </button>
        </div>
      )}

      <div className="hint-line">
        Classifier identical to the day atlas (efficiency, CLV, range/ATR,
        extreme timing, double break) — thresholds are heuristic, calibrated on
        index cash sessions. Descriptive, not a backtest.
      </div>
    </>
  )
}

function AtlasFacts({ day }: { day: AtlasDay }) {
  return (
    <dl className="kv">
      <dt>Archetype</dt>
      <dd>{ARCH_LABELS[day.archetype] ?? day.archetype}</dd>
      <dt>Day</dt>
      <dd className={pctClass(day.day_change_pct)}>{fmtPct(day.day_change_pct)}</dd>
      <dt>Range</dt>
      <dd>{fmtNum(day.day_range_pct)} %</dd>
      <dt>Gap</dt>
      <dd>{day.gap_direction !== 'No Data' ? day.gap_direction : '–'}</dd>
      <dt>Events</dt>
      <dd>{day.events_today !== 'None' ? day.events_today : 'none'}</dd>
      <dt>Typicality</dt>
      <dd>{fmtNum(day.typicality, 2)}</dd>
    </dl>
  )
}
