/**
 * Gemeinsame Ergebnis-Grammatik: Formatierer + Archetyp-Badges + Modal.
 * Ein Ort für alles, was in allen Zugängen gleich aussehen muss.
 */

import type { ReactNode } from 'react'

export const WEEKDAYS = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So']

export const ARCHETYPES = [
  'TREND_UP',
  'TREND_DOWN',
  'V_REV_UP',
  'V_REV_DOWN',
  'WHIPSAW',
  'CHOP',
  'NORMAL',
] as const

export const ARCH_LABELS: Record<string, string> = {
  TREND_UP: 'Trend ↑',
  TREND_DOWN: 'Trend ↓',
  V_REV_UP: 'V-Rev ↑',
  V_REV_DOWN: 'V-Rev ↓',
  WHIPSAW: 'Whipsaw',
  CHOP: 'Chop',
  NORMAL: 'Normal',
}

export function fmtDate(iso: string | undefined | null): string {
  if (!iso) return '–'
  const d = new Date(iso)
  if (isNaN(d.getTime())) return iso
  return `${WEEKDAYS[(d.getDay() + 6) % 7]} ${d.toLocaleDateString('de-DE', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  })}`
}

export function fmtNum(v: number | null | undefined, digits = 2): string {
  if (v == null || isNaN(v)) return '–'
  return v.toLocaleString('de-DE', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
}

export function fmtPct(v: number | null | undefined, digits = 2): string {
  if (v == null || isNaN(v)) return '–'
  const s = v > 0 ? '+' : ''
  return `${s}${fmtNum(v, digits)} %`
}

export function pctClass(v: number | null | undefined): string {
  if (v == null || isNaN(v) || Math.abs(v) < 0.005) return ''
  return v > 0 ? 'pos' : 'neg'
}

/** Einfaches Overlay-Modal (Chart-Vergrößerung überall). */
export function Modal({
  onClose,
  children,
}: {
  onClose: () => void
  children: ReactNode
}) {
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-box" onClick={(e) => e.stopPropagation()}>
        <button className="modal-close" onClick={onClose} title="schließen">
          ×
        </button>
        {children}
      </div>
    </div>
  )
}

/** Archetyp-Badge — dezente Outline, Richtung über Glyphe, kein Farbregen. */
export function ArchBadge({
  archetype,
  onClick,
  title,
}: {
  archetype: string | null | undefined
  onClick?: () => void
  title?: string
}) {
  if (!archetype) return null
  const label = ARCH_LABELS[archetype] ?? archetype
  const cls =
    archetype === 'TREND_UP' || archetype === 'V_REV_UP'
      ? 'up'
      : archetype === 'TREND_DOWN' || archetype === 'V_REV_DOWN'
        ? 'down'
        : ''
  if (onClick) {
    return (
      <button className={`arch-badge clickable ${cls}`} onClick={onClick} title={title}>
        {label}
      </button>
    )
  }
  return (
    <span className={`arch-badge ${cls}`} title={title}>
      {label}
    </span>
  )
}
