"""
Archetype classifier — 1:1 port of KasseRL/tages_atlas_build.py (v2).

QUESTION: Which day archetype does a session correspond to?
(TREND_UP/_DOWN, V_REV_UP/_DOWN, WHIPSAW, CHOP, NORMAL)

Method (identical to the Tages-Atlas (day atlas), so that badges and gallery
show the same truth):
  - Metrics on session M5 bars; efficiency on M15 closes (c5[2::3]),
    exactly like v1/v2 of the day atlas -> same thresholds.
  - ATR reference = mean of the last 20 session ranges (min. 10 required).
  - Double break = 1h opening range (12xM5) later broken on both sides.
  - Incl. grind trend shape rule (Timon's finding 2026-07-11, DOW 2020-03-04).

Caveats: thresholds are heuristic, calibrated on index cash sessions
(DAX/FTSE/NQ/DOW). Application to FX/metals/Asia = open review point
with Timon (archetype thresholds). At least 48 M5 bars per session, else None.
"""

import numpy as np

CATS = ["TREND_UP", "TREND_DOWN", "V_REV_UP", "V_REV_DOWN", "WHIPSAW", "CHOP", "NORMAL"]

# Short labels for UI badges
CAT_LABELS = {
    "TREND_UP": "Trend ↑",
    "TREND_DOWN": "Trend ↓",
    "V_REV_UP": "V-Rev ↑",
    "V_REV_DOWN": "V-Rev ↓",
    "WHIPSAW": "Whipsaw",
    "CHOP": "Chop",
    "NORMAL": "Normal",
}

MIN_BARS_5M = 48  # like the day atlas: no classification for sessions under 4h


def day_metrics(o5, h5, l5, c5, atr):
    """Metrics of a session from M5 arrays. None if not computable.

    atr = mean of the last 20 session ranges BEFORE this day (>=10 values),
    otherwise pass NaN -> None.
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

    # Efficiency on M15 closes (threshold compatibility with day atlas v1)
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
    """Archetype from metrics — thresholds unchanged from tages_atlas_build."""
    if (m["eff"] >= 0.40 and m["rng_atr"] >= 1.05 and
            m["clv"] >= 0.78 and m["openpos"] <= 0.35):
        return "TREND_UP"
    if (m["eff"] >= 0.40 and m["rng_atr"] >= 1.05 and
            m["clv"] <= 0.22 and m["openpos"] >= 0.65):
        return "TREND_DOWN"
    # Grind trend (Timon's finding 2026-07-11, DOW 2020-03-04): a basing morning
    # pushes path efficiency below the threshold, even though low early + high late +
    # close at the extreme = clear trend day. Shape rule instead of efficiency.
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
    """How clearly a day shows its archetype (sort order of the gallery)."""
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
