/**
 * Market Analogy Studio — Board-Shell (Ausbaustufe 1)
 *
 * Ein Korpus, drei Zugänge, eine Ergebnis-Grammatik (UI_SPEC.md):
 * [Heute] [Setup-Suche] [Atlas] [Training] auf EINEM Board.
 * Stufe 1 = Gerüst + echte Datenanbindung (/api/markets).
 * Noch nicht gebaute Flächen sind ehrlich als "im Aufbau" markiert —
 * keine toten Features vortäuschen (Anti-Slop-Regel).
 */

import { useEffect, useMemo, useState } from 'react'

// ---- API-Typen (Spiegel von backend/schemas/responses.py) ----
interface MarketInfo {
  id: string
  name: string
  timezone: string
  trading_hours: string[]
  timeframes: string[]
  date_range: Record<string, [string, string] | null>
}

type View = 'heute' | 'suche' | 'atlas' | 'training'

const CORE_MARKETS = ['DAX', 'NQ', 'DOW', 'GOLD']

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

  useEffect(() => {
    fetch('/api/markets')
      .then((r) => {
        if (!r.ok) throw new Error(`API antwortet mit ${r.status}`)
        return r.json()
      })
      .then((d) => setMarkets(d.markets))
      .catch((e) => setError(String(e.message ?? e)))
  }, [])

  const market = useMemo(
    () => markets?.find((m) => m.id === selected) ?? null,
    [markets, selected],
  )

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
            {n.id !== 'heute' && <span className="hint">bald</span>}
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
            market={market}
            selected={selected}
            onSelect={setSelected}
          />
        ) : (
          <ComingView view={view} />
        )}
      </main>

      <footer className="footer">
        <span>
          Kontext-Werkzeug, kein Signal-Generator. Jede angezeigte Zahl ist
          berechnet — keine Prognosen.
        </span>
        <span>Ausbaustufe 1 · lokal</span>
      </footer>
    </div>
  )
}

function HeuteView({
  markets,
  market,
  selected,
  onSelect,
}: {
  markets: MarketInfo[]
  market: MarketInfo | null
  selected: string
  onSelect: (id: string) => void
}) {
  const others = markets
    .map((m) => m.id)
    .filter((id) => !CORE_MARKETS.includes(id))
    .sort()

  const dr15 = market?.date_range['15min']

  return (
    <>
      <div className="view-title">Was für ein Tag ist heute?</div>
      <div className="view-sub">
        … und wie sind solche Tage historisch ausgegangen. Markt wählen —
        Zwillinge folgen in Ausbaustufe 2.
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

      <div className="stages">
        <section className="stage">
          <h3>
            <span className="step">1</span>HEUTE
          </h3>
          {market ? (
            <dl className="kv">
              <dt>Markt</dt>
              <dd>{market.name}</dd>
              <dt>Zeitzone</dt>
              <dd>{market.timezone}</dd>
              <dt>Daten von</dt>
              <dd>{fmtDate(dr15?.[0])}</dd>
              <dt>Daten bis</dt>
              <dd>{fmtDate(dr15?.[1])}</dd>
              <dt>Timeframes</dt>
              <dd>{market.timeframes.join(' · ')}</dd>
            </dl>
          ) : (
            <div className="placeholder">Kein Markt gewählt.</div>
          )}
          <div className="placeholder" style={{ marginTop: 12 }}>
            Hier erscheint der heutige Zustand: Anker-Kerzen, Gap, Lage vs.
            Vortag, Events — mit Auto-Suggest als Startfilter.
            <span className="badge-soon">Stufe 2</span>
          </div>
        </section>

        <section className="stage">
          <h3>
            <span className="step">2</span>ZWILLINGE
          </h3>
          <div className="placeholder">
            Die ähnlichsten historischen Tage als Karten — jede mit
            Archetyp-Badge (Trend / V-Reversal / Whipsaw / Chop) und
            News-Badge. Klick öffnet Intraday-Chart + Details.
            <span className="badge-soon">Stufe 2</span>
          </div>
          <div className="actions">
            <button className="btn" disabled title="Kommt in Ausbaustufe 2">
              Zwillinge finden
            </button>
            <button
              className="btn ghost"
              disabled
              title="Kommt mit Credits — bewusst noch inaktiv"
            >
              Get AI Context
            </button>
          </div>
        </section>

        <section className="stage">
          <h3>
            <span className="step">3</span>AUSGANG
          </h3>
          <div className="placeholder">
            Outcome-Statistik der Zwillinge, gruppiert nach Archetyp, mit
            Bull/Bear/Range-Quote und High/Low-Targets. Kleine Stichproben
            werden als „nicht belastbar" markiert.
            <span className="badge-soon">Stufe 3</span>
          </div>
        </section>
      </div>
    </>
  )
}

function ComingView({ view }: { view: View }) {
  const texts: Record<View, { title: string; body: string }> = {
    heute: { title: '', body: '' },
    suche: {
      title: 'Setup-Suche',
      body: 'Der Regel-Zugang: alle Tage mit Bedingung X+Y als präzise, testbare Kohorte. Übernimmt die komplette Filterlogik der bisherigen Setup-Search-App (Gap, Open vs. Vortag, Wochentag, X-Bar-Polarität, Insidebar, Events).',
    },
    atlas: {
      title: 'Atlas',
      body: 'Die vollständige Archetyp-Galerie (Trend / V-Reversal / Whipsaw / Chop mit News-Badges) — zum Blättern und Lernen. Bleibt als eigener Zugang voll erhalten.',
    },
    training: {
      title: 'Training',
      body: 'Auge-Trainer-Prinzip: historischen Tag verdeckt anspielen, entscheiden, Auflösung mit Archetyp und tatsächlichem Ausgang.',
    },
  }
  const t = texts[view]
  return (
    <>
      <div className="view-title">{t.title}</div>
      <div className="view-sub">Zugang ist fest eingeplant — Reihenfolge: Heute-Fluss zuerst.</div>
      <div className="placeholder" style={{ maxWidth: 620 }}>
        {t.body}
        <span className="badge-soon">im Aufbau</span>
      </div>
    </>
  )
}
