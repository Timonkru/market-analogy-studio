/**
 * SVG-Kerzenchart — ohne Chart-Bibliothek, damit das Produkt schlank
 * und offline-fähig bleibt. Immer mit Zeit- und Preis-Skala (Timon 19.07.);
 * optional ONR-Linien, Anker-Fenster und Überschneidungs-Markierung.
 */

import type { OHLCCandle, AnchorWindow } from './api'

interface Props {
  candles: OHLCCandle[]
  height?: number
  onrHigh?: number | null
  onrLow?: number | null
  windows?: AnchorWindow[]
  title?: string
  /** Index bis zu dem die Überschneidung mit heute reicht (Markierungslinie). */
  splitIndex?: number
  /** [von, bis) — Kerzen außerhalb (Vortag/Folgetag) werden abgeblendet. */
  focusRange?: [number, number]
  /** compact = kleinere Beschriftung für Galerie-Karten */
  compact?: boolean
}

const POS = 'var(--pos)'
const NEG = 'var(--neg)'

function fmtPrice(v: number, span: number): string {
  const digits = span < 0.5 ? 4 : span < 5 ? 2 : span < 50 ? 1 : 0
  return v.toLocaleString('de-DE', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
}

function fmtTime(ts: string): string {
  const d = new Date(ts)
  if (isNaN(d.getTime())) return ''
  return d.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })
}

export default function CandleChart({
  candles,
  height = 180,
  onrHigh,
  onrLow,
  windows = [],
  title,
  splitIndex,
  focusRange,
  compact = false,
}: Props) {
  if (!candles.length) {
    return <div className="chart-empty">keine Kerzen</div>
  }

  const n = candles.length
  const step = 8
  const bodyW = 5
  const padL = 4
  const padR = compact ? 34 : 44 // Platz für Preis-Skala rechts
  const padT = 10
  const padB = compact ? 12 : 16 // Platz für Zeit-Skala unten
  const fs = compact ? 6.5 : 8 // Skalen-Schriftgröße
  const width = padL + padR + n * step

  let lo = Math.min(...candles.map((c) => c.low))
  let hi = Math.max(...candles.map((c) => c.high))
  if (onrHigh != null) hi = Math.max(hi, onrHigh)
  if (onrLow != null) lo = Math.min(lo, onrLow)
  const span = hi - lo || 1
  const y = (v: number) => padT + ((hi - v) / span) * (height - padT - padB)
  const x = (i: number) => padL + i * step + step / 2
  const plotRight = padL + n * step

  // Preis-Skala: 4 runde Ticks
  const nTicks = 4
  const ticks: number[] = []
  for (let i = 0; i <= nTicks; i++) ticks.push(lo + (span * i) / nTicks)

  // Zeit-Skala: ~5 Labels gleichmäßig
  const nTimeLabels = compact ? 3 : 5
  const timeIdx: number[] = []
  for (let i = 0; i < nTimeLabels; i++) {
    timeIdx.push(Math.round((i * (n - 1)) / Math.max(nTimeLabels - 1, 1)))
  }

  // Anker-Fenster → Kerzen-Indexbereiche (über Zeitstempel-Vergleich)
  const times = candles.map((c) => new Date(c.timestamp).getTime())
  const winRects = windows
    .map((w) => {
      const start = new Date(w.start_iso).getTime()
      const end = start + w.duration_min * 60_000
      let i0 = -1
      let i1 = -1
      for (let i = 0; i < n; i++) {
        if (times[i] >= start && times[i] < end) {
          if (i0 < 0) i0 = i
          i1 = i
        }
      }
      return i0 < 0 ? null : { label: w.label, i0, i1 }
    })
    .filter(Boolean) as { label: string; i0: number; i1: number }[]

  return (
    <div className="chart-wrap">
      {title && <div className="chart-title">{title}</div>}
      <svg
        viewBox={`0 0 ${width} ${height}`}
        style={{ width: '100%', height: 'auto', display: 'block' }}
        role="img"
      >
        {/* Preis-Gitter + Skala rechts */}
        {ticks.map((t, k) => (
          <g key={`t${k}`}>
            <line
              x1={padL}
              x2={plotRight}
              y1={y(t)}
              y2={y(t)}
              stroke="var(--border)"
              strokeWidth={0.5}
            />
            <text
              x={plotRight + 3}
              y={y(t) + fs / 2.8}
              fontSize={fs}
              fill="var(--faint)"
              fontFamily="var(--mono)"
            >
              {fmtPrice(t, span)}
            </text>
          </g>
        ))}

        {/* Zeit-Skala unten */}
        {timeIdx.map((i, k) => (
          <text
            key={`x${k}`}
            x={x(i)}
            y={height - 3}
            fontSize={fs}
            fill="var(--faint)"
            fontFamily="var(--mono)"
            textAnchor="middle"
          >
            {fmtTime(candles[i].timestamp)}
          </text>
        ))}

        {winRects.map((w, k) => (
          <g key={`w${k}`}>
            <rect
              x={x(w.i0) - bodyW / 2 - 1}
              y={padT - 4}
              width={x(w.i1) - x(w.i0) + bodyW + 2}
              height={height - padT - padB + 8}
              fill="var(--accent)"
              opacity={0.07}
            />
            {!compact && (
              <text
                x={x(w.i0) - bodyW / 2}
                y={padT + 3}
                fontSize={6.5}
                fill="var(--faint)"
                fontFamily="var(--mono)"
              >
                {w.label}
              </text>
            )}
          </g>
        ))}

        {onrHigh != null && (
          <g>
            <line x1={padL} x2={plotRight} y1={y(onrHigh)} y2={y(onrHigh)} stroke="var(--faint)" strokeWidth={0.7} strokeDasharray="3 3" />
            <text x={plotRight - 2} y={y(onrHigh) - 2} fontSize={6.5} fill="var(--faint)" textAnchor="end" fontFamily="var(--mono)">ONR-H</text>
          </g>
        )}
        {onrLow != null && (
          <g>
            <line x1={padL} x2={plotRight} y1={y(onrLow)} y2={y(onrLow)} stroke="var(--faint)" strokeWidth={0.7} strokeDasharray="3 3" />
            <text x={plotRight - 2} y={y(onrLow) + 7} fontSize={6.5} fill="var(--faint)" textAnchor="end" fontFamily="var(--mono)">ONR-L</text>
          </g>
        )}

        {/* Session-Grenzen des fokussierten Tages (Vorher/Nachher-Kontext) */}
        {focusRange && focusRange[0] > 0 && (
          <line
            x1={x(focusRange[0]) - step / 2}
            x2={x(focusRange[0]) - step / 2}
            y1={padT - 4}
            y2={height - padB + 4}
            stroke="var(--faint)"
            strokeWidth={0.8}
          />
        )}
        {focusRange && focusRange[1] < n && (
          <line
            x1={x(focusRange[1]) - step / 2}
            x2={x(focusRange[1]) - step / 2}
            y1={padT - 4}
            y2={height - padB + 4}
            stroke="var(--faint)"
            strokeWidth={0.8}
          />
        )}

        {/* Überschneidungs-Markierung: bis hier reicht der Vergleich mit heute */}
        {splitIndex != null && splitIndex > 0 && splitIndex < n && (
          <g>
            <line
              x1={x(splitIndex - 1) + step / 2}
              x2={x(splitIndex - 1) + step / 2}
              y1={padT - 4}
              y2={height - padB + 4}
              stroke="var(--accent)"
              strokeWidth={1}
              strokeDasharray="4 3"
            />
            <text
              x={x(splitIndex - 1) + step / 2 + 3}
              y={padT + 4}
              fontSize={fs}
              fill="var(--accent)"
              fontFamily="var(--mono)"
            >
              jetzt
            </text>
          </g>
        )}

        {candles.map((c, i) => {
          const up = c.close >= c.open
          const col = up ? POS : NEG
          let opacity = 1
          if (focusRange && (i < focusRange[0] || i >= focusRange[1])) opacity = 0.35
          else if (splitIndex != null && i >= splitIndex) opacity = 0.45
          const top = y(Math.max(c.open, c.close))
          const bot = y(Math.min(c.open, c.close))
          return (
            <g key={i} opacity={opacity}>
              <line x1={x(i)} x2={x(i)} y1={y(c.high)} y2={y(c.low)} stroke={col} strokeWidth={1} />
              <rect
                x={x(i) - bodyW / 2}
                y={top}
                width={bodyW}
                height={Math.max(1, bot - top)}
                fill={col}
              />
            </g>
          )
        })}
      </svg>
    </div>
  )
}

/** Kleine Verlaufs-Sparkline aus normalisierten Closes (0..1). */
export function Sparkline({
  values,
  reference,
  splitIndex,
  width = 120,
  height = 36,
}: {
  values: number[]
  reference?: number[]
  splitIndex?: number
  width?: number
  height?: number
}) {
  if (!values.length) return null
  const px = (i: number, len: number) => (i / (len - 1 || 1)) * width
  const py = (v: number) => height - 3 - v * (height - 6)
  const toPts = (vals: number[], offset = 0, total = vals.length + offset) =>
    vals.map((v, i) => `${px(i + offset, total)},${py(v)}`).join(' ')

  const split = splitIndex != null && splitIndex > 0 && splitIndex < values.length ? splitIndex : null

  return (
    <svg viewBox={`0 0 ${width} ${height}`} style={{ width, height, display: 'block' }}>
      {reference && reference.length > 1 && (
        <polyline points={toPts(reference)} fill="none" stroke="var(--faint)" strokeWidth={1} opacity={0.8} />
      )}
      {split ? (
        <>
          <polyline
            points={toPts(values.slice(0, split + 1), 0, values.length)}
            fill="none"
            stroke="var(--accent)"
            strokeWidth={1.4}
          />
          <polyline
            points={toPts(values.slice(split), split, values.length)}
            fill="none"
            stroke="var(--accent)"
            strokeWidth={1}
            opacity={0.4}
          />
        </>
      ) : (
        <polyline points={toPts(values)} fill="none" stroke="var(--accent)" strokeWidth={1.4} />
      )}
    </svg>
  )
}
