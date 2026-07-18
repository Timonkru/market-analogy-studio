"""
Archetyp-Klassifikator — 1:1-Port aus KasseRL/tages_atlas_build.py (v2).

FRAGE: Welchem Tages-Archetyp entspricht eine Session?
(TREND_UP/_DOWN, V_REV_UP/_DOWN, WHIPSAW, CHOP, NORMAL)

Methode (identisch zum Tages-Atlas, damit Badges und Galerie dieselbe
Wahrheit zeigen):
  - Kennzahlen auf Session-M5-Bars; Effizienz auf M15-Closes (c5[2::3]),
    exakt wie v1/v2 des Atlas -> gleiche Schwellen.
  - ATR-Referenz = Mittel der letzten 20 Session-Ranges (min. 10 noetig).
  - Doppel-Break = 1h-Opening-Range (12xM5) spaeter beidseitig gebrochen.
  - Inkl. Grind-Trend-Formregel (Timons Fund 2026-07-11, DOW 2020-03-04).

Caveats: Schwellen heuristisch, kalibriert auf Index-Cash-Sessions
(DAX/FTSE/NQ/DOW). Anwendung auf FX/Metalle/Asien = offener Review-Punkt
mit Timon (Archetyp-Schwellen). Mind. 48 M5-Bars pro Session, sonst None.
"""

import numpy as np

CATS = ["TREND_UP", "TREND_DOWN", "V_REV_UP", "V_REV_DOWN", "WHIPSAW", "CHOP", "NORMAL"]

# Kurz-Labels fuer UI-Badges
CAT_LABELS = {
    "TREND_UP": "Trend ↑",
    "TREND_DOWN": "Trend ↓",
    "V_REV_UP": "V-Rev ↑",
    "V_REV_DOWN": "V-Rev ↓",
    "WHIPSAW": "Whipsaw",
    "CHOP": "Chop",
    "NORMAL": "Normal",
}

MIN_BARS_5M = 48  # wie Atlas: unter 4h Session keine Klassifikation


def day_metrics(o5, h5, l5, c5, atr):
    """Kennzahlen einer Session aus M5-Arrays. None wenn nicht berechenbar.

    atr = Mittel der letzten 20 Session-Ranges VOR diesem Tag (>=10 Werte),
    sonst NaN uebergeben -> None.
    """
    o5 = np.asarray(o5, dtype=float)
    h5 = np.asarray(h5, dtype=float)
    l5 = np.asarray(l5, dtype=float)
    c5 = np.asarray(c5, dtype=float)
    nb = len(c5)
    if nb < MIN_BARS_5M:
        return None

    H, L = float(h5.max()), float(l5.min())
    O, Cl = float(o5[0]), float(c5[-1])
    rng = H - L
    if not np.isfinite(atr) or atr <= 0 or rng <= 0:
        return None

    # Effizienz auf M15-Closes (Schwellen-Kompatibilitaet zu Atlas v1)
    c15 = c5[2::3]
    if len(c15) < 12:
        return None
    moves = float(np.abs(np.diff(c15)).sum())
    eff = abs(Cl - O) / moves if moves > 0 else 0.0

    clv = (Cl - L) / rng
    openpos = (O - L) / rng
    up = Cl >= O
    t_hi_frac = int(np.argmax(h5)) / nb
    t_lo_frac = int(np.argmin(l5)) / nb
    if up:
        adv_frac = (O - L) / rng
        t_ext_frac = t_lo_frac
    else:
        adv_frac = (H - O) / rng
        t_ext_frac = t_hi_frac
    orh, orl = float(h5[:12].max()), float(l5[:12].min())  # 1h = 12xM5
    dbl = bool(len(h5) > 12 and h5[12:].max() > orh and l5[12:].min() < orl)

    return dict(
        rng_atr=rng / atr, eff=eff, clv=clv, openpos=openpos,
        adv_frac=adv_frac, t_ext_frac=t_ext_frac,
        t_hi_frac=t_hi_frac, t_lo_frac=t_lo_frac, dbl_break=dbl, up=up,
    )


def classify_day(m):
    """Archetyp aus Kennzahlen — Schwellen unveraendert aus tages_atlas_build."""
    if (m["eff"] >= 0.40 and m["rng_atr"] >= 1.05 and
            m["clv"] >= 0.78 and m["openpos"] <= 0.35):
        return "TREND_UP"
    if (m["eff"] >= 0.40 and m["rng_atr"] >= 1.05 and
            m["clv"] <= 0.22 and m["openpos"] >= 0.65):
        return "TREND_DOWN"
    # Grind-Trend (Timons Fund 2026-07-11, DOW 2020-03-04): Basing-Morgen drueckt
    # die Pfad-Effizienz unter die Schwelle, obwohl Low frueh + High spaet +
    # Close am Extrem = klarer Trendtag. Form-Regel statt Effizienz.
    if (m["rng_atr"] >= 1.2 and m["clv"] >= 0.88 and m["openpos"] <= 0.45 and
            m["t_lo_frac"] <= 0.35 and m["t_hi_frac"] >= 0.75):
        return "TREND_UP"
    if (m["rng_atr"] >= 1.2 and m["clv"] <= 0.12 and m["openpos"] >= 0.55 and
            m["t_hi_frac"] <= 0.35 and m["t_lo_frac"] >= 0.75):
        return "TREND_DOWN"
    if (m["clv"] >= 0.75 and m["adv_frac"] >= 0.45 and
            m["t_ext_frac"] <= 0.55 and m["rng_atr"] >= 0.9 and m["up"]):
        return "V_REV_UP"
    if (m["clv"] <= 0.25 and m["adv_frac"] >= 0.45 and
            m["t_ext_frac"] <= 0.55 and m["rng_atr"] >= 0.9 and not m["up"]):
        return "V_REV_DOWN"
    if (m["dbl_break"] and m["eff"] <= 0.30 and
            0.20 <= m["clv"] <= 0.80 and m["rng_atr"] >= 0.80):
        return "WHIPSAW"
    if m["rng_atr"] <= 0.75 and m["eff"] <= 0.30:
        return "CHOP"
    return "NORMAL"


def typicality(cat, m):
    """Wie klar ein Tag seinen Archetyp zeigt (Sortierung der Galerie)."""
    if cat in ("TREND_UP", "TREND_DOWN"):
        edge = m["clv"] if cat == "TREND_UP" else 1 - m["clv"]
        return m["eff"] + edge + 0.25 * m["rng_atr"]
    if cat in ("V_REV_UP", "V_REV_DOWN"):
        edge = m["clv"] if cat == "V_REV_UP" else 1 - m["clv"]
        return m["adv_frac"] + edge + 0.15 * m["rng_atr"]
    if cat == "WHIPSAW":
        return m["rng_atr"] - 2.0 * m["eff"] + (0.3 if m["dbl_break"] else 0)
    if cat == "CHOP":
        return -m["rng_atr"] - m["eff"]
    return 0.0
