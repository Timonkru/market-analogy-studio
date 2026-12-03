/**
 * Way in "Setup Search" — the rule-based way in: every day matching condition
 * X+Y as a precise, testable cohort.
 *
 * Handling (Timon 19.07.): pick an anchor → TICK the properties directly
 * (multi-select per candle, no re-selecting). Matches as a card grid with a
 * visible chart preview; a click enlarges it (time + price scale).
 */

import { useEffect, useState } from 'react'
import type {
  AnchorsResponse,
  ChipFilter,
  MatchingDay,
  SetupSearchProjection,
  SetupSearchResponse,
} from './api'
import { getAnchors, postFilter } from './api'
import CandleChart from './CandleChart'
import {
  ARCHETYPES,
  ARCH_LABELS,
  ArchBadge,
  LoadingPane,
  SlideshowPanel,
  fmtDate,
  fmtNum,
  fmtPct,
  pctClass,
} from './shared'

const CORE_MARKETS = ['DAX', 'NQ', 'DOW', 'GOLD']
const PAGE = 60
const GAPS = ['Any', 'Gap Up', 'Gap Down', 'No Gap', 'Big Gap Up', 'Big Gap Down']
const GAP_LABELS: Record<string, string> = { Any: 'any' }
const PROXIMITIES = [
  'Any',
  'Day of event',
  'Day BEFORE',
  'Day AFTER',
  'Within +/-2 days',
  'Quiet (no event +/-3d)',
]
const PROX_LABELS: Record<string, string> = {
  Any: 'any',
  'Day of event': 'event day',
  'Day BEFORE': 'day before',
  'Day AFTER': 'day after',
  'Within +/-2 days': '±2 days',
  'Quiet (no event +/-3d)': 'quiet (no event ±3 days)',
}
const WD = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri']

// Same period selector as today/training (Timon 2026-07-22). Restricting the
// corpus also moves the base rate — n_total follows the window, so "X of Y"
// stays a statement about the period actually searched.
const PERIODS: { label: string; years: number }[] = [
  { label: '1 Y', years: 1 },
  { label: '2 Y', years: 2 },
  { label: '3 Y', years: 3 },
  { label: '5 Y', years: 5 },
  { label: 'all', years: 0 },
]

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

  // Filter state
  const [chips, setChips] = useState<ChipFilter[]>([])
  const [activeAnchor, setActiveAnchor] = useState('day')
  const [gap, setGap] = useState('Any')
  const [weekdays, setWeekdays] = useState<number[]>([])
  const [archetypes, setArchetypes] = useState<string[]>(presetArchetypes ?? [])
  const [events, setEvents] = useState<string[]>([])
  const [proximity, setProximity] = useState('Any')
  const [years, setYears] = useState(0)

  // Second market panel (Timon 23.07.): own day-local conditions (chips,
  // gap, archetype). Period, weekdays and events apply to BOTH markets —
  // they are calendar filters, not market properties.
  const [secondOn, setSecondOn] = useState(false)
  const [market2, setMarket2] = useState('')
  const [anchors2, setAnchors2] = useState<AnchorsResponse | null>(null)
  const [chips2, setChips2] = useState<ChipFilter[]>([])
  const [activeAnchor2, setActiveAnchor2] = useState('day')
  const [gap2, setGap2] = useState('Any')
  const [archetypes2, setArchetypes2] = useState<string[]>([])

  const [result, setResult] = useState<SetupSearchResponse | null>(null)
  const [days, setDays] = useState<MatchingDay[]>([])
  const [searching, setSearching] = useState(false)
  const [loadingMore, setLoadingMore] = useState(false)
  const [searchError, setSearchError] = useState<string | null>(null)
  const [selIdx, setSelIdx] = useState<number | null>(null)
  // Detail slideshow for secondary/pair days — carries its own market+days,
  // independent of the primary slideshow above the MATCHES grid.
  const [slide2, setSlide2] = useState<{
    market: string
    days: MatchingDay[]
    idx: number
  } | null>(null)

  useEffect(() => {
    if (!secondOn || !market2) return
    setAnchors2(null)
    setChips2([])
    setActiveAnchor2('day')
    getAnchors(market2)
      .then(setAnchors2)
      .catch(() => setAnchors2(null))
  }, [secondOn, market2])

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

  // Helpers take the anchor set as a parameter so both panels share them.
  const predsForAnchor = (anchorKey: string, a: AnchorsResponse | null = anchors) =>
    anchorKey === 'day' ? (a?.day_predicates ?? []) : (a?.anchor_predicates ?? [])

  const anchorLabel = (key: string, a: AnchorsResponse | null = anchors) =>
    key === 'day' ? 'Day' : (a?.anchors.find((x) => x.key === key)?.label ?? key)

  const predLabel = (chip: ChipFilter, a: AnchorsResponse | null = anchors) => {
    const pool = [...(a?.day_predicates ?? []), ...(a?.anchor_predicates ?? [])]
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

  const hasChip2 = (anchor: string, pred: string) =>
    chips2.some((c) => c.anchor === anchor && c.pred === pred)

  const toggleChip2 = (anchor: string, pred: string) => {
    if (hasChip2(anchor, pred)) {
      setChips2(chips2.filter((c) => !(c.anchor === anchor && c.pred === pred)))
    } else {
      setChips2([...chips2, { anchor, pred }])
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
    years,
    max_results: PAGE,
    offset,
    second:
      secondOn && market2 && market2 !== selected
        ? { market: market2, chips: chips2, gap: gap2, archetypes: archetypes2 }
        : null,
  })

  const runSearch = () => {
    setSearching(true)
    setSearchError(null)
    setSelIdx(null)
    setSlide2(null)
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
      <div className="view-title">Setup Search</div>
      <div className="view-sub">
        Every day matching condition X + Y — as a precise, testable cohort.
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

      {anchorsError && <div className="notice">Filters could not be loaded: {anchorsError}</div>}

      <LoadingPane
        market={selected}
        active={!anchors && !anchorsError}
        label="Loading filters"
      />

      {anchors && (
        <section className="stage wide">
          <h3>FILTER</h3>

          <div className="filter-grid">
            <div className="filter-block span2">
              <div className="block-label">
                Conditions — pick an anchor, tick the properties
              </div>
              <div className="chips" style={{ marginBottom: 8 }}>
                <button
                  className={`chip toggle ${activeAnchor === 'day' ? 'accent' : ''}`}
                  onClick={() => setActiveAnchor('day')}
                >
                  Day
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
                        title="remove"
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
              {/* The threshold IS the filter — hiding it would make every
                  gap cohort untestable. Values come from the backend, the
                  same constants the filter itself applies. */}
              {anchors && (
                <div className="hint-line" style={{ marginTop: 4 }}>
                  Gap = session open vs previous session close.
                  Up/Down: &gt; {anchors.gap_threshold_pct.toFixed(2)} % ·
                  Big: &gt; {anchors.big_gap_threshold_pct.toFixed(2)} % ·
                  No Gap: within ±{anchors.gap_threshold_pct.toFixed(2)} %
                </div>
              )}
              <div className="block-label">Period</div>
              <div className="chips">
                {PERIODS.map((p) => (
                  <button
                    key={p.years}
                    className={`chip toggle ${years === p.years ? 'accent' : ''}`}
                    onClick={() => setYears(p.years)}
                    title="Restricts the corpus — the base rate follows it"
                  >
                    {p.label}
                  </button>
                ))}
              </div>
              <div className="block-label">Weekdays</div>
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
              <div className="block-label">Archetype (day atlas)</div>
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
              <div className="block-label">Event proximity</div>
              <select value={proximity} onChange={(e) => setProximity(e.target.value)}>
                {PROXIMITIES.map((p) => (
                  <option key={p} value={p}>
                    {PROX_LABELS[p] ?? p}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {secondOn && (
            <div
              className="filter-grid"
              style={{ marginTop: 14, paddingTop: 12, borderTop: '1px solid var(--line, #2a3138)' }}
            >
              <div className="filter-block span2">
                <div className="block-label">
                  Second market — conditions of its own
                  <button
                    className="btn ghost small"
                    style={{ marginLeft: 10 }}
                    onClick={() => {
                      setSecondOn(false)
                      setChips2([])
                    }}
                  >
                    × remove
                  </button>
                </div>
                <div className="chips" style={{ marginBottom: 8 }}>
                  {markets
                    .filter((id) => id !== selected)
                    .map((id) => (
                      <button
                        key={id}
                        className={`chip toggle ${market2 === id ? 'accent' : ''}`}
                        onClick={() => setMarket2(id)}
                      >
                        {id}
                      </button>
                    ))}
                </div>
                {market2 && !anchors2 && <div className="placeholder">Loading anchors …</div>}
                {anchors2 && (
                  <>
                    <div className="chips">
                      <button
                        className={`chip toggle ${activeAnchor2 === 'day' ? 'accent' : ''}`}
                        onClick={() => setActiveAnchor2('day')}
                      >
                        Day
                      </button>
                      {anchors2.anchors.map((a) => (
                        <button
                          key={a.key}
                          className={`chip toggle ${activeAnchor2 === a.key ? 'accent' : ''}`}
                          onClick={() => setActiveAnchor2(a.key)}
                          title={a.description}
                        >
                          {a.label}
                          {chips2.some((c) => c.anchor === a.key) && <em> ✓</em>}
                        </button>
                      ))}
                    </div>
                    <div className="pred-checks">
                      {predsForAnchor(activeAnchor2, anchors2).map((p) => (
                        <label key={p.id} className="pred-check">
                          <input
                            type="checkbox"
                            checked={hasChip2(activeAnchor2, p.id)}
                            onChange={() => toggleChip2(activeAnchor2, p.id)}
                          />
                          {p.label}
                        </label>
                      ))}
                    </div>
                    {chips2.length > 0 && (
                      <div className="chips" style={{ marginTop: 10 }}>
                        {chips2.map((c, i) => (
                          <span key={i} className="chip accent">
                            {anchorLabel(c.anchor, anchors2)}: {predLabel(c, anchors2)}
                            <button
                              className="chip-x"
                              onClick={() => setChips2(chips2.filter((_, j) => j !== i))}
                              title="remove"
                            >
                              ×
                            </button>
                          </span>
                        ))}
                      </div>
                    )}
                  </>
                )}
                <div className="hint-line" style={{ marginTop: 8 }}>
                  No conditions = every day counts — the matching days below
                  then simply show {market2 || 'market 2'} on the{' '}
                  {selected} match days. Period, weekdays &amp; events above
                  apply to both markets.
                </div>
              </div>

              <div className="filter-block">
                <div className="block-label">Gap ({market2 || '—'})</div>
                <select value={gap2} onChange={(e) => setGap2(e.target.value)}>
                  {GAPS.map((g) => (
                    <option key={g} value={g}>
                      {GAP_LABELS[g] ?? g}
                    </option>
                  ))}
                </select>
                <div className="block-label">Archetype ({market2 || '—'})</div>
                <div className="chips">
                  {ARCHETYPES.map((a) => (
                    <button
                      key={a}
                      className={`chip toggle ${archetypes2.includes(a) ? 'accent' : ''}`}
                      onClick={() => toggle(archetypes2, a, setArchetypes2)}
                    >
                      {ARCH_LABELS[a]}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}

          <div className="actions">
            <button className="btn" onClick={runSearch} disabled={searching}>
              {searching ? 'searching …' : 'Search'}
            </button>
            {!secondOn && (
              <button
                className="btn ghost"
                onClick={() => {
                  setSecondOn(true)
                  if (!market2 || market2 === selected) {
                    setMarket2(markets.find((m) => m !== selected) ?? '')
                  }
                }}
                title="Compare a second market — shows both alone plus the days where both setups held"
              >
                + second market
              </button>
            )}
            {result && !searching && (
              <span className="note">
                {result.n_matches} of {result.n_total} days (
                {fmtNum(result.match_pct, 1)} %)
                {/* The base rate refers to the searched window, so the window
                    is named right next to it. */}
                {result.corpus_years > 0
                  ? ` — last ${result.corpus_years} y, since ${fmtDate(result.corpus_from)}`
                  : ' — full corpus'}
              </span>
            )}
          </div>
          {searchError && (
            <div className="notice" style={{ marginTop: 10 }}>
              Search failed: {searchError}
            </div>
          )}
        </section>
      )}

      {result && (
        <>
          {result.projection && result.projection.count > 0 && (
            <section className="stage wide">
              <h3>
                OUTCOME <span className="status-chip">next days of the matches</span>
              </h3>
              <ProjectionPanel p={result.projection} cond={result} />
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
              MATCHES{' '}
              <span className="status-chip">
                {days.length} of {result.n_matches} loaded
              </span>
            </h3>
            {days.length === 0 ? (
              <div className="placeholder">No days meet all conditions.</div>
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
                        title="Click opens the detail above"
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
                        ? 'loading …'
                        : `load more (${days.length} / ${result.n_matches})`}
                    </button>
                  </div>
                )}
              </>
            )}
          </section>

          {/* Detail slideshow for secondary/pair cards — own market context */}
          {slide2 && slide2.days[slide2.idx] && (
            <section className="stage wide">
              <h3>DETAIL — {slide2.market}</h3>
              <SlideshowPanel
                market={slide2.market}
                dates={slide2.days.map((d) => d.date)}
                index={slide2.idx}
                onIndex={(i) => setSlide2({ ...slide2, idx: i })}
                onClose={() => setSlide2(null)}
                renderFacts={(i) => <DayFacts day={slide2.days[i]} />}
              />
            </section>
          )}

          {result.secondary && (
            <section className="stage wide">
              <h3>
                MATCHES — {result.secondary.market}{' '}
                <span className="status-chip">
                  {result.secondary.n_matches} of {result.secondary.n_total} days (
                  {fmtNum(result.secondary.match_pct, 1)} %)
                </span>
              </h3>
              {result.secondary.days.length === 0 ? (
                <div className="placeholder">
                  No day meets the second market's conditions.
                </div>
              ) : (
                <div className="atlas-grid">
                  {result.secondary.days.map((d, i) => {
                    const chg =
                      d.day_open && d.day_close
                        ? ((d.day_close - d.day_open) / d.day_open) * 100
                        : null
                    const sec = result.secondary!
                    return (
                      <button
                        key={d.date}
                        className="atlas-card clickable"
                        onClick={() =>
                          setSlide2({ market: sec.market, days: sec.days, idx: i })
                        }
                        title="Click opens the detail above"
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
                        </div>
                      </button>
                    )
                  })}
                </div>
              )}
              {result.secondary.projection && (
                <>
                  <h3 style={{ marginTop: 16 }}>
                    OUTCOME — {result.secondary.market}
                    <span className="status-chip">next days of these matches</span>
                  </h3>
                  <ProjectionPanel p={result.secondary.projection} />
                </>
              )}
            </section>
          )}

          {result.both && (
            <section className="stage wide">
              <h3>
                MATCHING DAYS — both setups held{' '}
                <span className="status-chip">{result.both.n_both} days</span>
                {result.both.pairs.length < result.both.n_both && (
                  <span className="status-chip">
                    showing the latest {result.both.pairs.length}
                  </span>
                )}
              </h3>
              {result.both.n_both === 0 ? (
                <div className="placeholder">
                  No day satisfied both setups at once.
                </div>
              ) : (
                <div
                  className="atlas-grid"
                  style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(380px, 1fr))' }}
                >
                  {result.both.pairs.map((pr, i) => {
                    const chgOf = (d: MatchingDay) =>
                      d.day_open && d.day_close
                        ? ((d.day_close - d.day_open) / d.day_open) * 100
                        : null
                    const both = result.both!
                    const half = (
                      side: 'primary' | 'secondary',
                      market: string,
                      d: MatchingDay,
                    ) => (
                      <button
                        className="clickable"
                        style={{
                          flex: 1,
                          minWidth: 0,
                          background: 'none',
                          border: 'none',
                          padding: 0,
                          cursor: 'pointer',
                          textAlign: 'left',
                        }}
                        onClick={() =>
                          setSlide2({
                            market,
                            days: both.pairs.map((x) => x[side]),
                            idx: i,
                          })
                        }
                        title={`Open ${market} detail`}
                      >
                        <div className="atlas-head">
                          <span className="date">{market}</span>
                          <span className={`chg ${pctClass(chgOf(d))}`}>
                            {fmtPct(chgOf(d))}
                          </span>
                        </div>
                        <CandleChart candles={d.candles} height={100} compact />
                      </button>
                    )
                    return (
                      <div key={pr.date} className="atlas-card">
                        <div className="atlas-head">
                          <span className="date">{fmtDate(pr.date)}</span>
                        </div>
                        <div style={{ display: 'flex', gap: 8 }}>
                          {half('primary', result.market, pr.primary)}
                          {half('secondary', result.secondary?.market ?? '?', pr.secondary)}
                        </div>
                      </div>
                    )
                  })}
                </div>
              )}
              {result.both.projection_primary && (
                <>
                  <h3 style={{ marginTop: 16 }}>
                    OUTCOME — {result.market} on matching days
                    <span className="status-chip">n = {result.both.n_both}</span>
                  </h3>
                  <ProjectionPanel p={result.both.projection_primary} />
                </>
              )}
              {result.both.projection_secondary && (
                <>
                  <h3 style={{ marginTop: 16 }}>
                    OUTCOME — {result.secondary?.market} on matching days
                    <span className="status-chip">n = {result.both.n_both}</span>
                  </h3>
                  <ProjectionPanel p={result.both.projection_secondary} />
                </>
              )}
            </section>
          )}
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
      <dt>Day</dt>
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
      <dd>{day.events_today !== 'None' ? day.events_today : 'none'}</dd>
    </dl>
  )
}

function ProjectionPanel({
  p,
  cond,
}: {
  p: SetupSearchProjection
  /** Conditional tables (gap/event) — only the primary search computes them. */
  cond?: Pick<SetupSearchResponse, 'by_gap' | 'by_event'>
}) {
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
              of {p.count} {b.label === 'Range' ? 'stayed Range' : `ended ${b.label}`}{' '}
            </span>
          )
        })}
        · Ø {fmtPct(p.avg_change_pct)} · median {fmtPct(p.median_change_pct)} · range{' '}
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

      {cond && (cond.by_gap.length > 0 || cond.by_event.length > 0) && (
        <div className="cond-grid">
          {cond.by_gap.length > 0 && (
            <CondTable title="Bullish rate by gap" rows={cond.by_gap} />
          )}
          {cond.by_event.length > 0 && (
            <CondTable title="Bullish rate by event" rows={cond.by_event} />
          )}
        </div>
      )}

      <div className="hint-line">
        Projection over the next days of all {p.count} matches. Rows with
        n&nbsp;&lt;&nbsp;10 are not reliable.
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
                {row.n < 10 && <span className="warn-n" title="n < 10 — not reliable"> ⚠</span>}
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
