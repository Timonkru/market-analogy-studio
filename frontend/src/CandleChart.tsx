/**
 * SVG-Kerzenchart — ohne Chart-Bibliothek, damit das Produkt schlank
 * und offline-fähig bleibt. Immer mit Zeit- und Preis-Skala.
 * interactive: Scrollrad = Zoom (am Cursor verankert), Ziehen = Verschieben,
 * Doppelklick = Reset. Y-Skala folgt dem sichtbaren Ausschnitt.
 */

import { useEffect, useRef, useState } from 'react'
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
  /** Kerzen ab diesem Index NICHT zeichnen (Training: verdeckter Rest),
   *  Chart-Fläche und Zeitachse bleiben aber auf voller Tageslänge. */
  hideFrom?: number
  /** compact = kleinere Beschriftung für Galerie-Karten */
  compact?: boolean
  /** Zoom + Pan aktivieren (für Detail-/Hero-Charts) */
  interactive?: boolean
  /** Deckel für die gerenderte Höhe in px (Chart wird dann nicht breiter
   *  gezogen als das Seitenverhältnis erlaubt, sondern zentriert). */
  maxHeightPx?: number
}

const POS = 'var(--pos)'
const NEG = 'var(--neg)'
const MIN_SPAN = 8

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
  hideFrom,
  compact = false,
  interactive = false,
  maxHeightPx,
}: Props) {
  // Sichtbarer Ausschnitt [i0, i1) — null = alles
  const [view, setView] = useState<[number, number] | null>(null)
  const svgRef = useRef<SVGSVGElement>(null)
  const dragRef = useRef<{ x: number; view: [number, number] } | null>(null)

  const nAll = candles.length

  // Bei neuen Kerzen (Tag/Timeframe-Wechsel) Zoom zurücksetzen
  useEffect(() => {
    setView(null)
  }, [candles])

  // Scrollrad-Zoom braucht einen non-passive Listener (preventDefault)
  useEffect(() => {
    const svg = svgRef.current
    if (!svg || !interactive || nAll === 0) return
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      setView((cur) => {
        const [a, b] = cur ?? [0, nAll]
        const span = b - a
        const rect = svg.getBoundingClientRect()
        const fx = Math.min(Math.max((e.clientX - rect.left) / rect.width, 0), 1)
        const anchor = a + fx * span
        const factor = e.deltaY > 0 ? 1.25 : 1 / 1.25
        let newSpan = Math.round(span * factor)
        newSpan = Math.min(Math.max(newSpan, MIN_SPAN), nAll)
        let n0 = Math.round(anchor - fx * newSpan)
        n0 = Math.min(Math.max(n0, 0), nAll - newSpan)
        const next: [number, number] = [n0, n0 + newSpan]
        return next[0] === 0 && next[1] === nAll ? null : next
      })
    }
    svg.addEventListener('wheel', onWheel, { passive: false })
    return () => svg.removeEventListener('wheel', onWheel)
  }, [interactive, nAll])

  if (!nAll) {
    return <div className="chart-empty">keine Kerzen</div>
  }

  const [i0, i1] = view ?? [0, nAll]
  const vis = candles.slice(i0, i1)
  const n = vis.length

  const padL = 4
  const padR = compact ? 34 : 44
  const padT = 10
  const padB = compact ? 12 : 16
  const fs = compact ? 6.5 : 8
  // Chart-FENSTER bleibt beim Zoomen konstant (Breite haengt an der
  // GESAMT-Kerzenzahl); nur der Inhalt skaliert: Kerzenbreite dynamisch.
  const width = padL + padR + nAll * 8
  const step = (width - padL - padR) / n
  const bodyW = Math.max(1.5, Math.min(step * 0.62, step - 1))

  // Y-Skala nur aus den tatsächlich gezeichneten Kerzen
  const drawn = hideFrom != null ? vis.filter((_, li) => li + i0 < hideFrom) : vis
  const scaleBase = drawn.length ? drawn : vis
  let lo = Math.min(...scaleBase.map((c) => c.low))
  let hi = Math.max(...scaleBase.map((c) => c.high))
  // ONR nur in die Skala zwingen, wenn nicht gezoomt ist
  if (!view && onrHigh != null) hi = Math.max(hi, onrHigh)
  if (!view && onrLow != null) lo = Math.min(lo, onrLow)
  const span = hi - lo || 1
  const y = (v: number) => padT + ((hi - v) / span) * (height - padT - padB)
  const x = (li: number) => padL + li * step + step / 2 // li = lokaler Index
  const plotRight = padL + n * step

  const nTicks = 4
  const ticks: number[] = []
  for (let i = 0; i <= nTicks; i++) ticks.push(lo + (span * i) / nTicks)

  const nTimeLabels = compact ? 3 : 5
  const timeIdx: number[] = []
  for (let i = 0; i < nTimeLabels; i++) {
    timeIdx.push(Math.round((i * (n - 1)) / Math.max(nTimeLabels - 1, 1)))
  }

  // Anker-Fenster (globale Zeit → lokale Indizes)
  const times = vis.map((c) => new Date(c.timestamp).getTime())
  const winRects = windows
    .map((w) => {
      const start = new Date(w.start_iso).getTime()
      const end = start + w.duration_min * 60_000
      let a = -1
      let b = -1
      for (let i = 0; i < n; i++) {
        if (times[i] >= start && times[i] < end) {
          if (a < 0) a = i
          b = i
        }
      }
      return a < 0 ? null : { label: w.label, i0: a, i1: b }
    })
    .filter(Boolean) as { label: string; i0: number; i1: number }[]

  const splitLocal = splitIndex != null ? splitIndex - i0 : null
  const focusLocal: [number, number] | null = focusRange
    ? [focusRange[0] - i0, focusRange[1] - i0]
    : null

  const onPointerDown = interactive
    ? (e: React.PointerEvent<SVGSVGElement>) => {
        dragRef.current = { x: e.clientX, view: view ?? [0, nAll] }
        ;(e.target as Element).setPointerCapture?.(e.pointerId)
      }
    : undefined
  const onPointerMove = interactive
    ? (e: React.PointerEvent<SVGSVGElement>) => {
        const d = dragRef.current
        const svg = svgRef.current
        if (!d || !svg) return
        const rect = svg.getBoundingClientRect()
        const [a, b] = d.view
        const spanC = b - a
        const dCandles = Math.round(((d.x - e.clientX) / rect.width) * spanC)
        if (dCandles === 0) return
        let n0 = Math.min(Math.max(a + dCandles, 0), nAll - spanC)
        setView(n0 === 0 && n0 + spanC === nAll ? null : [n0, n0 + spanC])
      }
    : undefined
  const onPointerUp = interactive
    ? () => {
        dragRef.current = null
      }
    : undefined

  // Höhen-Deckel: Breite so begrenzen, dass die gerenderte Höhe (Breite ×
  // height/width) maxHeightPx nicht überschreitet — ohne Verzerrung.
  const wrapStyle =
    maxHeightPx != null
      ? { maxWidth: `${Math.round((width / height) * maxHeightPx)}px` }
      : undefined

  return (
    <div className="chart-wrap" style={wrapStyle}>
      {(title || (interactive && view)) && (
        <div className="chart-title">
          {title}
          {interactive && view && (
            <button
              className="chart-reset"
              onClick={() => setView(null)}
              title="Zoom zurücksetzen (auch Doppelklick)"
            >
              ⟲ {i1 - i0} Kerzen
            </button>
          )}
        </div>
      )}
      <svg
        ref={svgRef}
        viewBox={`0 0 ${width} ${height}`}
        style={{
          width: '100%',
          height: 'auto',
          display: 'block',
          cursor: interactive ? (view ? 'grab' : 'crosshair') : undefined,
          touchAction: interactive ? 'none' : undefined,
        }}
        role="img"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerLeave={onPointerUp}
        onDoubleClick={interactive ? () => setView(null) : undefined}
      >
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
            {vis[i] ? fmtTime(vis[i].timestamp) : ''}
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

        {onrHigh != null && onrHigh <= hi && onrHigh >= lo && (
          <g>
            <line x1={padL} x2={plotRight} y1={y(onrHigh)} y2={y(onrHigh)} stroke="var(--faint)" strokeWidth={0.7} strokeDasharray="3 3" />
            <text x={plotRight - 2} y={y(onrHigh) - 2} fontSize={6.5} fill="var(--faint)" textAnchor="end" fontFamily="var(--mono)">ONR-H</text>
          </g>
        )}
        {onrLow != null && onrLow <= hi && onrLow >= lo && (
          <g>
            <line x1={padL} x2={plotRight} y1={y(onrLow)} y2={y(onrLow)} stroke="var(--faint)" strokeWidth={0.7} strokeDasharray="3 3" />
            <text x={plotRight - 2} y={y(onrLow) + 7} fontSize={6.5} fill="var(--faint)" textAnchor="end" fontFamily="var(--mono)">ONR-L</text>
          </g>
        )}

        {focusLocal && focusLocal[0] > 0 && focusLocal[0] < n && (
          <line
            x1={x(focusLocal[0]) - step / 2}
            x2={x(focusLocal[0]) - step / 2}
            y1={padT - 4}
            y2={height - padB + 4}
            stroke="var(--faint)"
            strokeWidth={0.8}
          />
        )}
        {focusLocal && focusLocal[1] > 0 && focusLocal[1] < n && (
          <line
            x1={x(focusLocal[1]) - step / 2}
            x2={x(focusLocal[1]) - step / 2}
            y1={padT - 4}
            y2={height - padB + 4}
            stroke="var(--faint)"
            strokeWidth={0.8}
          />
        )}

        {splitLocal != null && splitLocal > 0 && splitLocal < n && (
          <g>
            <line
              x1={x(splitLocal - 1) + step / 2}
              x2={x(splitLocal - 1) + step / 2}
              y1={padT - 4}
              y2={height - padB + 4}
              stroke="var(--accent)"
              strokeWidth={1}
              strokeDasharray="4 3"
            />
            <text
              x={x(splitLocal - 1) + step / 2 + 3}
              y={padT + 4}
              fontSize={fs}
              fill="var(--accent)"
              fontFamily="var(--mono)"
            >
              jetzt
            </text>
          </g>
        )}

        {vis.map((c, i) => {
          if (hideFrom != null && i + i0 >= hideFrom) return null
          const up = c.close >= c.open
          const col = up ? POS : NEG
          let opacity = 1
          if (focusLocal && (i < focusLocal[0] || i >= focusLocal[1])) opacity = 0.35
          else if (splitLocal != null && i >= splitLocal) opacity = 0.45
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
      {interactive && (
        <div className="chart-hint">Scrollrad = Zoom · Ziehen = Verschieben · Doppelklick = Reset</div>
      )}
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
