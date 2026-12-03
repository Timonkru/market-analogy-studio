/**
 * Market Analogy Studio — board shell
 *
 * One corpus, four ways in, one result language:
 * [Today] [Setup Search] [Atlas] [Training] on ONE board.
 * Whichever way you come in, you get the same day cards, the same detail
 * view with previous/next day, and the same outcome statistics.
 */

import { useEffect, useMemo, useState } from 'react'
import type { MarketInfo } from './api'
import { getMarkets } from './api'
import HeuteView from './HeuteView'
import SucheView from './SucheView'
import AtlasView from './AtlasView'
import TrainingView from './TrainingView'

type View = 'heute' | 'suche' | 'atlas' | 'training'

const NAV: { id: View; label: string }[] = [
  { id: 'heute', label: 'Today' },
  { id: 'suche', label: 'Setup Search' },
  { id: 'atlas', label: 'Atlas' },
  { id: 'training', label: 'Training' },
]

function fmtDate(iso: string | undefined): string {
  if (!iso) return '–'
  const d = new Date(iso)
  if (isNaN(d.getTime())) return iso
  return d.toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' })
}

export default function App() {
  const [view, setView] = useState<View>('heute')
  const [markets, setMarkets] = useState<MarketInfo[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<string>('DAX')
  // Cross-links between the ways in (UI_SPEC)
  const [atlasArchetype, setAtlasArchetype] = useState<string>('TREND_UP')
  const [searchPreset, setSearchPreset] = useState<string[] | null>(null)

  // Keep-alive (Timon 22.07.): switching views used to render the target view
  // and drop the others, so React unmounted them and every piece of local
  // state went with it — ticked predicates and search results in Setup Search
  // were gone after a detour via Atlas. A view is now mounted on first visit
  // and then STAYS mounted, merely hidden. Mounting lazily matters: mounting
  // all four upfront would fire all their initial fetches at startup.
  const [mounted, setMounted] = useState<View[]>(['heute'])
  const showView = (next: View) => {
    setMounted((prev) => (prev.includes(next) ? prev : [...prev, next]))
    setView(next)
  }

  const openAtlas = (archetype: string) => {
    setAtlasArchetype(archetype)
    showView('atlas')
  }
  const openSearchWithArchetype = (archetype: string) => {
    setSearchPreset([archetype])
    showView('suche')
  }

  useEffect(() => {
    getMarkets()
      .then((d) => setMarkets(d.markets))
      .catch((e) => setError(String(e.message ?? e)))
  }, [])

  // Data status = latest 15min range end across all markets
  const dataUntil = useMemo(() => {
    if (!markets) return null
    let latest: string | null = null
    for (const m of markets) {
      const end = m.date_range['15min']?.[1]
      if (end && (!latest || end > latest)) latest = end
    }
    return latest
  }, [markets])

  return (
    <div className="board">
      <header className="header">
        <div className="wordmark">
          MARKET ANALOGY <span className="thin">STUDIO</span>
        </div>
        <div className="spacer" />
        <div className="data-status">
          <span className={`dot ${error ? 'bad' : 'ok'}`} />
          {error
            ? 'Backend unreachable'
            : markets
              ? `${markets.length} markets · data through ${fmtDate(dataUntil ?? undefined)}`
              : 'connecting …'}
        </div>
      </header>

      <nav className="nav">
        {NAV.map((n) => (
          <button
            key={n.id}
            className={view === n.id ? 'active' : ''}
            onClick={() => showView(n.id)}
          >
            {n.label}
          </button>
        ))}
        <div className="nav-footer">
          One corpus.
          <br />
          Four ways in.
          <br />
          One result language.
        </div>
      </nav>

      <main className="main">
        {error ? (
          <div className="notice">
            <strong>Backend unreachable.</strong>
            <br />
            Start it via <code>dev.bat</code> — that brings up the API and the
            interface together. If the API is running, a reload (F5) usually helps.
            <br />
            <span style={{ color: 'var(--faint)' }}>Details: {error}</span>
          </div>
        ) : !markets ? (
          <div className="notice loading">Loading market data …</div>
        ) : (
          <>
            {/* display:contents keeps the views' own boxes out of the layout,
                so hiding one changes nothing about how the others render. */}
            {mounted.includes('heute') && (
              <div style={{ display: view === 'heute' ? 'contents' : 'none' }}>
                <HeuteView
                  markets={markets}
                  selected={selected}
                  onSelect={setSelected}
                  onOpenAtlas={openAtlas}
                  onOpenTraining={() => showView('training')}
                />
              </div>
            )}
            {mounted.includes('suche') && (
              <div style={{ display: view === 'suche' ? 'contents' : 'none' }}>
                <SucheView
                  markets={markets.map((m) => m.id)}
                  selected={selected}
                  onSelect={setSelected}
                  presetArchetypes={searchPreset}
                  clearPreset={() => setSearchPreset(null)}
                />
              </div>
            )}
            {mounted.includes('atlas') && (
              <div style={{ display: view === 'atlas' ? 'contents' : 'none' }}>
                <AtlasView
                  markets={markets.map((m) => m.id)}
                  selected={selected}
                  onSelect={setSelected}
                  archetype={atlasArchetype}
                  onArchetype={setAtlasArchetype}
                  onRefine={openSearchWithArchetype}
                />
              </div>
            )}
            {mounted.includes('training') && (
              <div style={{ display: view === 'training' ? 'contents' : 'none' }}>
                <TrainingView
                  markets={markets.map((m) => m.id)}
                  selected={selected}
                  onSelect={setSelected}
                />
              </div>
            )}
          </>
        )}
      </main>

      <footer className="footer">
        <span>
          Context tool, not a signal generator. Every number shown is computed —
          no forecasts.
        </span>
        <span>Build stage 4 · local</span>
      </footer>
    </div>
  )
}
