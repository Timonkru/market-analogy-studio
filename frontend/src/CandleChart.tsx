/**
 * SVG-Kerzenchart — ohne Chart-Bibliothek, damit das Produkt schlank
 * und offline-fähig bleibt. Optional: ONR-Linien + Anker-Fenster-Schattierung.
 */

import type { OHLCCandle, AnchorWindow } from './api'

interface Props {
  candles: OHLCCandle[]
  height?: number
  onrHigh?: number | null
  onrLow?: number | null
  windows?: AnchorWindow[]
  title?: string
}

const POS = 'var(--pos)'
const NEG = 'var(--neg)'

export default function CandleChart({
  candles,
  height = 180,
  onrHigh,
  onrLow,
  windows = [],
  title,
}: Props) {
  if (!candles.length) {
    return <div className="chart-empty">keine Kerzen</div>
  }

  const n = candles.length
  const step = 8
  const bodyW = 5
  const padX = 6
  const padY = 12
  const width = padX * 2 + n * step

  let lo = Math.min(...candles.map((c) => c.low))
  let hi = Math.max(...candles.map((c) => c.high))
  if (onrHigh != null) hi = Math.max(hi, onrHigh)
  if (onrLow != null) lo = Math.min(lo, onrLow)
  const span = hi - lo || 1
  const y = (v: number) => padY + ((hi - v) / span) * (height - 2 * padY)
  const x = (i: number) => padX + i * step + step / 2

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
        {winRects.map((w, k) => (
          <g key={k}>
            <rect
              x={x(w.i0) - bodyW / 2 - 1}
              y={0}
              width={x(w.i1) - x(w.i0) + bodyW + 2}
              height={height}
              fill="var(--accent)"
              opacity={0.07}
            />
            <text
              x={x(w.i0) - bodyW / 2}
              y={9}
              fontSize={7}
              fill="var(--faint)"
              fontFamily="var(--mono)"
            >
              {w.label}
            </text>
          </g>
        ))}

        {onrHigh != null && (
          <g>
            <line x1={0} x2={width} y1={y(onrHigh)} y2={y(onrHigh)} stroke="var(--faint)" strokeWidth={0.7} strokeDasharray="3 3" />
            <text x={width - 2} y={y(onrHigh) - 2} fontSize={7} fill="var(--faint)" textAnchor="end" fontFamily="var(--mono)">ONR-H</text>
          </g>
        )}
        {onrLow != null && (
          <g>
            <line x1={0} x2={width} y1={y(onrLow)} y2={y(onrLow)} stroke="var(--faint)" strokeWidth={0.7} strokeDasharray="3 3" />
            <text x={width - 2} y={y(onrLow) + 8} fontSize={7} fill="var(--faint)" textAnchor="end" fontFamily="var(--mono)">ONR-L</text>
          </g>
        )}

        {candles.map((c, i) => {
          const up = c.close >= c.open
          const col = up ? POS : NEG
          const top = y(Math.max(c.open, c.close))
          const bot = y(Math.min(c.open, c.close))
          return (
            <g key={i}>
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
  width = 120,
  height = 36,
}: {
  values: number[]
  reference?: number[]
  width?: number
  height?: number
}) {
  if (!values.length) return null
  const toPts = (vals: number[]) =>
    vals
      .map(
        (v, i) =>
          `${(i / (vals.length - 1 || 1)) * width},${height - 3 - v * (height - 6)}`,
      )
      .join(' ')
  return (
    <svg viewBox={`0 0 ${width} ${height}`} style={{ width, height, display: 'block' }}>
      {reference && reference.length > 1 && (
        <polyline points={toPts(reference)} fill="none" stroke="var(--faint)" strokeWidth={1} opacity={0.8} />
      )}
      <polyline points={toPts(values)} fill="none" stroke="var(--accent)" strokeWidth={1.4} />
    </svg>
  )
}
