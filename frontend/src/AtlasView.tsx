/**
 * Zugang „Atlas" — die vollständige Archetyp-Galerie zum Blättern und Lernen.
 * Klassifikator identisch zum KasseRL-Tages-Atlas (Feature-Spalte im Backend);
 * Sortierung nach Typikalität: die klarsten Fälle zuerst.
 */

import { useEffect, useState } from 'react'
import type { AtlasDay, AtlasResponse } from './api'
import { getAtlas } from './api'
import CandleChart from './CandleChart'
import { ARCHETYPES, ARCH_LABELS, SlideshowPanel, fmtDate, fmtNum, fmtPct, pctClass } from './shared'

const CORE_MARKETS = ['DAX', 'NQ', 'DOW', 'GOLD']
const PAGE = 24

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

  useEffect(() => {
    setData(null)
    setDays([])
    setError(null)
    setSelIdx(null)
    setLoading(true)
    let stale = false
    getAtlas(selected, archetype, 0, PAGE)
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
  }, [selected, archetype])

  const loadMore = () => {
    if (!data) return
    setLoading(true)
    getAtlas(selected, archetype, days.length, PAGE)
      .then((d) => setDays([...days, ...d.days]))
      .catch((e) => setError(String(e.message ?? e)))
      .finally(() => setLoading(false))
  }

  return (
    <>
      <div className="view-title">Atlas</div>
      <div className="view-sub">
        Archetypen blättern, das Auge schulen — die klarsten Fälle zuerst.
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
      </div>

      {data && (
        <div className="twin-meta">
          {data.n_category} von {data.n_total} klassifizierten Tagen sind{' '}
          <strong>{ARCH_LABELS[archetype]}</strong> (
          {fmtNum((100 * data.n_category) / Math.max(data.n_total, 1), 1)} % Basisrate)
          <button className="btn ghost small" onClick={() => onRefine(archetype)}>
            mit Filtern verfeinern →
          </button>
        </div>
      )}

      {error && <div className="notice">Atlas nicht ladbar: {error}</div>}
      {loading && days.length === 0 && (
        <div className="notice loading">Lade Galerie …</div>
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
            title="Klick öffnet das Detail oben"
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
              <span className="typ" title="Typikalität — wie klar der Tag seinen Archetyp zeigt">
                T {fmtNum(d.typicality, 2)}
              </span>
            </div>
          </button>
        ))}
      </div>

      {data && days.length < data.n_category && (
        <div className="actions">
          <button className="btn ghost" onClick={loadMore} disabled={loading}>
            {loading ? 'lade …' : `mehr laden (${days.length} / ${data.n_category})`}
          </button>
        </div>
      )}

      <div className="hint-line">
        Klassifikator identisch zum Tages-Atlas (Effizienz, CLV, Range/ATR,
        Extrem-Timing, Doppel-Break) — Schwellen heuristisch, kalibriert auf
        Index-Cash-Sessions. Deskriptiv, kein Backtest.
      </div>
    </>
  )
}

function AtlasFacts({ day }: { day: AtlasDay }) {
  return (
    <dl className="kv">
      <dt>Archetyp</dt>
      <dd>{ARCH_LABELS[day.archetype] ?? day.archetype}</dd>
      <dt>Tag</dt>
      <dd className={pctClass(day.day_change_pct)}>{fmtPct(day.day_change_pct)}</dd>
      <dt>Range</dt>
      <dd>{fmtNum(day.day_range_pct)} %</dd>
      <dt>Gap</dt>
      <dd>{day.gap_direction !== 'No Data' ? day.gap_direction : '–'}</dd>
      <dt>Events</dt>
      <dd>{day.events_today !== 'None' ? day.events_today : 'keine'}</dd>
      <dt>Typikalität</dt>
      <dd>{fmtNum(day.typicality, 2)}</dd>
    </dl>
  )
}
