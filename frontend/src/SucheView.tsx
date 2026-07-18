/**
 * Zugang „Setup-Suche" — der Regel-Zugang: alle Tage mit Bedingung X+Y
 * als präzise, testbare Kohorte.
 *
 * Bedienung (Timon 19.07.): Anker wählen → Eigenschaften direkt ANKREUZEN
 * (Mehrfachauswahl pro Kerze, kein Neu-Auswählen). Treffer als Karten-Raster
 * mit sichtbarer Chart-Vorschau; Klick vergrößert (Zeit + Preis-Skala).
 */

import { useEffect, useState } from 'react'
import type {
  AnchorsResponse,
  ChipFilter,
  MatchingDay,
  SetupSearchResponse,
} from './api'
import { getAnchors, postFilter } from './api'
import CandleChart from './CandleChart'
import {
  ARCHETYPES,
  ARCH_LABELS,
  ArchBadge,
  SlideshowPanel,
  fmtDate,
  fmtNum,
  fmtPct,
  pctClass,
} from './shared'

const CORE_MARKETS = ['DAX', 'NQ', 'DOW', 'GOLD']
const PAGE = 60
const GAPS = ['Any', 'Gap Up', 'Gap Down', 'No Gap', 'Big Gap Up', 'Big Gap Down']
const GAP_LABELS: Record<string, string> = { Any: 'egal' }
const PROXIMITIES = [
  'Any',
  'Day of event',
  'Day BEFORE',
  'Day AFTER',
  'Within +/-2 days',
  'Quiet (no event +/-3d)',
]
const PROX_LABELS: Record<string, string> = {
  Any: 'egal',
  'Day of event': 'Event-Tag',
  'Day BEFORE': 'Tag davor',
  'Day AFTER': 'Tag danach',
  'Within +/-2 days': '±2 Tage',
  'Quiet (no event +/-3d)': 'ruhig (±3 Tage kein Event)',
}
const WD = ['Mo', 'Di', 'Mi', 'Do', 'Fr']

export default function SucheView({
  markets,
  selected,
  onSelect,
  presetArchetypes,
  clearPreset,
}: {
  markets: string[]
  selected: string
  onSelect: (id: string) => void
  presetArchetypes: string[] | null
  clearPreset: () => void
}) {
  const [anchors, setAnchors] = useState<AnchorsResponse | null>(null)
  const [anchorsError, setAnchorsError] = useState<string | null>(null)

  // Filterzustand
  const [chips, setChips] = useState<ChipFilter[]>([])
  const [activeAnchor, setActiveAnchor] = useState('day')
  const [gap, setGap] = useState('Any')
  const [weekdays, setWeekdays] = useState<number[]>([])
  const [archetypes, setArchetypes] = useState<string[]>(presetArchetypes ?? [])
  const [events, setEvents] = useState<string[]>([])
  const [proximity, setProximity] = useState('Any')

  const [result, setResult] = useState<SetupSearchResponse | null>(null)
  const [days, setDays] = useState<MatchingDay[]>([])
  const [searching, setSearching] = useState(false)
  const [loadingMore, setLoadingMore] = useState(false)
  const [searchError, setSearchError] = useState<string | null>(null)
  const [selIdx, setSelIdx] = useState<number | null>(null)

  useEffect(() => {
    if (presetArchetypes) {
      setArchetypes(presetArchetypes)
      clearPreset()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [presetArchetypes])

  useEffect(() => {
    setAnchors(null)
    setAnchorsError(null)
    setChips([])
    setResult(null)
    setDays([])
    setSelIdx(null)
    getAnchors(selected)
      .then((a) => {
        setAnchors(a)
        setActiveAnchor('day')
      })
      .catch((e) => setAnchorsError(String(e.message ?? e)))
  }, [selected])

  const predsForAnchor = (anchorKey: string) =>
    anchorKey === 'day' ? (anchors?.day_predicates ?? []) : (anchors?.anchor_predicates ?? [])

  const anchorLabel = (key: string) =>
    key === 'day' ? 'Tag' : (anchors?.anchors.find((a) => a.key === key)?.label ?? key)

  const predLabel = (chip: ChipFilter) => {
    const pool = [...(anchors?.day_predicates ?? []), ...(anchors?.anchor_predicates ?? [])]
    return pool.find((p) => p.id === chip.pred)?.label ?? chip.pred
  }

  const hasChip = (anchor: string, pred: string) =>
    chips.some((c) => c.anchor === anchor && c.pred === pred)

  const toggleChip = (anchor: string, pred: string) => {
    if (hasChip(anchor, pred)) {
      setChips(chips.filter((c) => !(c.anchor === anchor && c.pred === pred)))
    } else {
      setChips([...chips, { anchor, pred }])
    }
  }

  const query = (offset: number) => ({
    market: selected,
    chips,
    weekdays: weekdays.length ? weekdays : null,
    gap,
    archetypes,
    events,
    event_proximity: proximity,
    max_results: PAGE,
    offset,
  })

  const runSearch = () => {
    setSearching(true)
    setSearchError(null)
    setSelIdx(null)
    postFilter(query(0))
      .then((r) => {
        setResult(r)
        setDays(r.days)
      })
      .catch((e) => setSearchError(String(e.message ?? e)))
      .finally(() => setSearching(false))
  }

  const loadMore = () => {
    setLoadingMore(true)
    postFilter(query(days.length))
      .then((r) => setDays((d) => [...d, ...r.days]))
      .catch((e) => setSearchError(String(e.message ?? e)))
      .finally(() => setLoadingMore(false))
  }

  const toggle = <T,>(arr: T[], v: T, set: (a: T[]) => void) =>
    set(arr.includes(v) ? arr.filter((x) => x !== v) : [...arr, v])

  return (
    <>
      <div className="view-title">Setup-Suche</div>
      <div className="view-sub">
        Alle Tage mit Bedingung X + Y — als präzise, testbare Kohorte.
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

      {anchorsError && <div className="notice">Filter nicht ladbar: {anchorsError}</div>}

      {anchors && (
        <section className="stage wide">
          <h3>FILTER</h3>

          <div className="filter-grid">
            <div className="filter-block span2">
              <div className="block-label">
                Bedingungen — Anker wählen, Eigenschaften ankreuzen
              </div>
              <div className="chips" style={{ marginBottom: 8 }}>
                <button
                  className={`chip toggle ${activeAnchor === 'day' ? 'accent' : ''}`}
                  onClick={() => setActiveAnchor('day')}
                >
                  Tag
                </button>
                {anchors.anchors.map((a) => (
                  <button
                    key={a.key}
                    className={`chip toggle ${activeAnchor === a.key ? 'accent' : ''}`}
                    onClick={() => setActiveAnchor(a.key)}
                    title={a.description}
                  >
                    {a.label}
                    {chips.some((c) => c.anchor === a.key) && <em> ✓</em>}
                  </button>
                ))}
              </div>
              <div className="pred-checks">
                {predsForAnchor(activeAnchor).map((p) => (
                  <label key={p.id} className="pred-check">
                    <input
                      type="checkbox"
                      checked={hasChip(activeAnchor, p.id)}
                      onChange={() => toggleChip(activeAnchor, p.id)}
                    />
                    {p.label}
                  </label>
                ))}
              </div>
              {chips.length > 0 && (
                <div className="chips" style={{ marginTop: 10 }}>
                  {chips.map((c, i) => (
                    <span key={i} className="chip accent">
                      {anchorLabel(c.anchor)}: {predLabel(c)}
                      <button
                        className="chip-x"
                        onClick={() => setChips(chips.filter((_, j) => j !== i))}
                        title="entfernen"
                      >
                        ×
                      </button>
                    </span>
                  ))}
                </div>
              )}
            </div>

            <div className="filter-block">
              <div className="block-label">Gap</div>
              <select value={gap} onChange={(e) => setGap(e.target.value)}>
                {GAPS.map((g) => (
                  <option key={g} value={g}>
                    {GAP_LABELS[g] ?? g}
                  </option>
                ))}
              </select>
              <div className="block-label">Wochentage</div>
              <div className="chips">
                {WD.map((w, i) => (
                  <button
                    key={w}
                    className={`chip toggle ${weekdays.includes(i) ? 'accent' : ''}`}
                    onClick={() => toggle(weekdays, i, setWeekdays)}
                  >
                    {w}
                  </button>
                ))}
              </div>
              <div className="block-label">Archetyp (Tages-Atlas)</div>
              <div className="chips">
                {ARCHETYPES.map((a) => (
                  <button
                    key={a}
                    className={`chip toggle ${archetypes.includes(a) ? 'accent' : ''}`}
                    onClick={() => toggle(archetypes, a, setArchetypes)}
                  >
                    {ARCH_LABELS[a]}
                  </button>
                ))}
              </div>
            </div>

            <div className="filter-block">
              <div className="block-label">Events</div>
              <div className="chips">
                {anchors.available_events.map((ev) => (
                  <button
                    key={ev}
                    className={`chip toggle ${events.includes(ev) ? 'accent' : ''}`}
                    onClick={() => toggle(events, ev, setEvents)}
                  >
                    {ev}
                  </button>
                ))}
              </div>
              <div className="block-label">Event-Nähe</div>
              <select value={proximity} onChange={(e) => setProximity(e.target.value)}>
                {PROXIMITIES.map((p) => (
                  <option key={p} value={p}>
                    {PROX_LABELS[p] ?? p}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="actions">
            <button className="btn" onClick={runSearch} disabled={searching}>
              {searching ? 'suche …' : 'Suchen'}
            </button>
            {result && !searching && (
              <span className="note">
                {result.n_matches} von {result.n_total} Tagen (
                {fmtNum(result.match_pct, 1)} %)
              </span>
            )}
          </div>
          {searchError && (
            <div className="notice" style={{ marginTop: 10 }}>
              Suche fehlgeschlagen: {searchError}
            </div>
          )}
        </section>
      )}

      {result && (
        <>
          {result.projection && result.projection.count > 0 && (
            <section className="stage wide">
              <h3>
                AUSGANG <span className="status-chip">Folgetage der Treffer</span>
              </h3>
              <ProjectionPanel r={result} />
            </section>
          )}

          {selIdx != null && days[selIdx] && (
            <section className="stage wide">
              <h3>DETAIL</h3>
              <SlideshowPanel
                market={selected}
                dates={days.map((d) => d.date)}
                index={selIdx}
                onIndex={setSelIdx}
                onClose={() => setSelIdx(null)}
                renderFacts={(i) => <DayFacts day={days[i]} />}
              />
            </section>
          )}

          <section className="stage wide">
            <h3>
              TREFFER{' '}
              <span className="status-chip">
                {days.length} von {result.n_matches} geladen
              </span>
            </h3>
            {days.length === 0 ? (
              <div className="placeholder">Keine Tage erfüllen alle Bedingungen.</div>
            ) : (
              <>
                <div className="atlas-grid">
                  {days.map((d, i) => {
                    const chg =
                      d.day_open && d.day_close
                        ? ((d.day_close - d.day_open) / d.day_open) * 100
                        : null
                    return (
                      <button
                        key={d.date}
                        className={`atlas-card clickable ${selIdx === i ? 'selected' : ''}`}
                        onClick={() => setSelIdx(selIdx === i ? null : i)}
                        title="Klick öffnet das Detail oben"
                      >
                        <div className="atlas-head">
                          <span className="date">{fmtDate(d.date)}</span>
                          <span className={`chg ${pctClass(chg)}`}>{fmtPct(chg)}</span>
                        </div>
                        <CandleChart candles={d.candles} height={110} compact />
                        <div className="atlas-foot">
                          <ArchBadge archetype={d.archetype} />
                          {d.gap_direction && d.gap_direction !== 'No Data' && (
                            <span>{d.gap_direction}</span>
                          )}
                          {d.events_today !== 'None' && (
                            <span className="ev">{d.events_today}</span>
                          )}
                        </div>
                      </button>
                    )
                  })}
                </div>
                {days.length < result.n_matches && (
                  <div className="actions">
                    <button className="btn ghost" onClick={loadMore} disabled={loadingMore}>
                      {loadingMore
                        ? 'lade …'
                        : `mehr laden (${days.length} / ${result.n_matches})`}
                    </button>
                  </div>
                )}
              </>
            )}
          </section>
        </>
      )}

    </>
  )
}

function DayFacts({ day }: { day: MatchingDay }) {
  const chg =
    day.day_open && day.day_close ? ((day.day_close - day.day_open) / day.day_open) * 100 : null
  return (
    <dl className="kv">
      <dt>Tag</dt>
      <dd className={pctClass(chg)}>{fmtPct(chg)}</dd>
      <dt>Open / Close</dt>
      <dd>
        {fmtNum(day.day_open)} / {fmtNum(day.day_close)}
      </dd>
      <dt>Gap</dt>
      <dd className={pctClass(day.gap_pct)}>
        {day.gap_direction && day.gap_direction !== 'No Data'
          ? `${day.gap_direction} (${fmtPct(day.gap_pct)})`
          : '–'}
      </dd>
      <dt>ONR</dt>
      <dd>
        {fmtNum(day.onr_low)} – {fmtNum(day.onr_high)}
      </dd>
      <dt>Events</dt>
      <dd>{day.events_today !== 'None' ? day.events_today : 'keine'}</dd>
    </dl>
  )
}

function ProjectionPanel({ r }: { r: SetupSearchResponse }) {
  const p = r.projection!
  const bins: { key: 'bull' | 'bear' | 'range_bin'; label: string; cls: string }[] = [
    { key: 'bull', label: 'Bull', cls: 'bull' },
    { key: 'bear', label: 'Bear', cls: 'bear' },
    { key: 'range_bin', label: 'Range', cls: 'range' },
  ]
  const present = bins.filter((b) => p[b.key])
  return (
    <>
      <div className="outcome-summary">
        {present.map((b) => {
          const bin = p[b.key]!
          return (
            <span key={b.key}>
              <strong className={b.cls === 'bull' ? 'pos' : b.cls === 'bear' ? 'neg' : ''}>
                {bin.count}
              </strong>{' '}
              von {p.count} {b.label === 'Range' ? 'blieben Range' : `endeten ${b.label}`}{' '}
            </span>
          )
        })}
        · Ø {fmtPct(p.avg_change_pct)} · Median {fmtPct(p.median_change_pct)} · Spanne{' '}
        {fmtPct(p.worst_change_pct)} … {fmtPct(p.best_change_pct)}
      </div>
      <div className="outcome-bar">
        {present.map((b) => (
          <div
            key={b.key}
            className={`seg ${b.cls}`}
            style={{ flexGrow: p[b.key]!.count }}
            title={`${b.label}: ${p[b.key]!.count}/${p.count}`}
          >
            {b.label} {p[b.key]!.count}
          </div>
        ))}
      </div>

      {(r.by_gap.length > 0 || r.by_event.length > 0) && (
        <div className="cond-grid">
          {r.by_gap.length > 0 && (
            <CondTable title="Bullisch-Quote nach Gap" rows={r.by_gap} />
          )}
          {r.by_event.length > 0 && (
            <CondTable title="Bullisch-Quote nach Event" rows={r.by_event} />
          )}
        </div>
      )}

      <div className="hint-line">
        Projektion über die Folgetage aller {p.count} Treffer. Zeilen mit
        n&nbsp;&lt;&nbsp;10 sind nicht belastbar.
      </div>
    </>
  )
}

function CondTable({ title, rows }: { title: string; rows: ConditionalRowT[] }) {
  return (
    <div className="table-scroll">
      <div className="block-label">{title}</div>
      <table className="outcome-table">
        <thead>
          <tr>
            <th></th>
            <th>n</th>
            <th>Bull %</th>
            <th>Ø Range</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.label} className={row.n < 10 ? 'weak' : ''}>
              <td>{row.label}</td>
              <td>
                {row.n}
                {row.n < 10 && <span className="warn-n" title="n < 10 — nicht belastbar"> ⚠</span>}
              </td>
              <td>{fmtNum(row.bull_pct, 1)} %</td>
              <td>{row.avg_range != null ? `${fmtNum(row.avg_range)} %` : '–'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

interface ConditionalRowT {
  label: string
  n: number
  bull_pct: number
  avg_range: number | null
}
