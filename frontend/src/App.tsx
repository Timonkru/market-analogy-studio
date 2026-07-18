/**
 * Market Analogy Studio — Board-Shell (Ausbaustufe 2)
 *
 * Ein Korpus, drei Zugänge, eine Ergebnis-Grammatik (UI_SPEC.md):
 * [Heute] [Setup-Suche] [Atlas] [Training] auf EINEM Board.
 * Stufe 2 = Heute-Fluss mit echter Engine: Tageszustand, DTW-Zwillinge,
 * Ausgang-Statistik. Noch nicht gebaute Flächen bleiben ehrlich markiert.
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
  { id: 'heute', label: 'Heute' },
  { id: 'suche', label: 'Setup-Suche' },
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
  // Querverbindungen zwischen den Zugängen (UI_SPEC)
  const [atlasArchetype, setAtlasArchetype] = useState<string>('TREND_UP')
  const [suchePreset, setSuchePreset] = useState<string[] | null>(null)

  const openAtlas = (archetype: string) => {
    setAtlasArchetype(archetype)
    setView('atlas')
  }
  const openSucheMitArchetyp = (archetype: string) => {
    setSuchePreset([archetype])
    setView('suche')
  }

  useEffect(() => {
    getMarkets()
      .then((d) => setMarkets(d.markets))
      .catch((e) => setError(String(e.message ?? e)))
  }, [])

  // Datenstand = jüngstes 15min-Range-Ende über alle Märkte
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
            ? 'Backend nicht erreichbar'
            : markets
              ? `${markets.length} Märkte · Daten bis ${fmtDate(dataUntil ?? undefined)}`
              : 'verbinde …'}
        </div>
      </header>

      <nav className="nav">
        {NAV.map((n) => (
          <button
            key={n.id}
            className={view === n.id ? 'active' : ''}
            onClick={() => setView(n.id)}
          >
            {n.label}
          </button>
        ))}
        <div className="nav-footer">
          Ein Korpus.
          <br />
          Drei Zugänge.
          <br />
          Eine Ergebnis-Grammatik.
        </div>
      </nav>

      <main className="main">
        {error ? (
          <div className="notice">
            <strong>Backend nicht erreichbar.</strong>
            <br />
            Bitte über <code>dev.bat</code> starten — das startet API und
            Oberfläche zusammen. Läuft die API, hilft Neuladen (F5).
            <br />
            <span style={{ color: 'var(--faint)' }}>Details: {error}</span>
          </div>
        ) : !markets ? (
          <div className="notice loading">Lade Marktdaten …</div>
        ) : view === 'heute' ? (
          <HeuteView
            markets={markets}
            selected={selected}
            onSelect={setSelected}
            onOpenAtlas={openAtlas}
            onOpenTraining={() => setView('training')}
          />
        ) : view === 'suche' ? (
          <SucheView
            markets={markets.map((m) => m.id)}
            selected={selected}
            onSelect={setSelected}
            presetArchetypes={suchePreset}
            clearPreset={() => setSuchePreset(null)}
          />
        ) : view === 'atlas' ? (
          <AtlasView
            markets={markets.map((m) => m.id)}
            selected={selected}
            onSelect={setSelected}
            archetype={atlasArchetype}
            onArchetype={setAtlasArchetype}
            onRefine={openSucheMitArchetyp}
          />
        ) : (
          <TrainingView
            markets={markets.map((m) => m.id)}
            selected={selected}
            onSelect={setSelected}
          />
        )}
      </main>

      <footer className="footer">
        <span>
          Kontext-Werkzeug, kein Signal-Generator. Jede angezeigte Zahl ist
          berechnet — keine Prognosen.
        </span>
        <span>Ausbaustufe 4 · lokal</span>
      </footer>
    </div>
  )
}

