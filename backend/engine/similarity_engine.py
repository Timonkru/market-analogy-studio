"""
Similarity engine - DTW + multi-dimensional scoring
Finds historically similar trading days based on several dimensions.
"""

import numpy as np
import pandas as pd
from typing import Optional
from dtaidistance import dtw
from scipy.spatial.distance import euclidean
import logging

logger = logging.getLogger(__name__)

DEFAULT_WEIGHTS = {
    "pattern": 0.50,
    "context": 0.20,
    "market": 0.15,
    "events": 0.15,
}


def dtw_distance(series_a: np.ndarray, series_b: np.ndarray, window: int = 5) -> float:
    """
    Compute DTW distance between two normalized price series.
    Lower = more similar.
    """
    if len(series_a) == 0 or len(series_b) == 0:
        return float("inf")

    dist = dtw.distance(
        series_a.astype(np.float64),
        series_b.astype(np.float64),
        window=window,
        use_pruning=True,
    )

    # Normalize by series length
    max_len = max(len(series_a), len(series_b))
    return dist / max_len if max_len > 0 else 0


def context_distance(current: dict, candidate: dict) -> float:
    """
    Compute context similarity based on previous day and gap.
    Dimensions: gap_pct, prev_range_pct, prev_direction, range_pct
    """
    features = []

    # Gap comparison
    gap_diff = abs((current.get("gap_pct", 0) or 0) - (candidate.get("gap_pct", 0) or 0))
    features.append(min(gap_diff / 1.0, 3.0))  # Normalize, cap at 3%

    # Previous day range comparison
    curr_prev = current.get("prev_range_pct")
    cand_prev = candidate.get("prev_range_pct")
    if curr_prev is not None and cand_prev is not None:
        range_diff = abs(curr_prev - cand_prev)
        features.append(min(range_diff / 2.0, 3.0))

    # Previous day direction match
    curr_dir = current.get("prev_direction")
    cand_dir = candidate.get("prev_direction")
    if curr_dir is not None and cand_dir is not None:
        features.append(0.0 if curr_dir == cand_dir else 1.0)

    # Current day range comparison
    range_diff = abs(current.get("range_pct", 0) - candidate.get("range_pct", 0))
    features.append(min(range_diff / 1.5, 3.0))

    # Close position similarity
    pos_diff = abs(current.get("close_position", 0.5) - candidate.get("close_position", 0.5))
    features.append(pos_diff)

    if not features:
        return 1.0

    return np.mean(features)


def market_context_distance(current: dict, candidate: dict) -> float:
    """
    Compare market regime: weekday, volatility, first hour behavior.
    """
    features = []

    # Weekday distance (0 = same day, normalized)
    weekday_diff = abs(current.get("weekday", 0) - candidate.get("weekday", 0))
    weekday_diff = min(weekday_diff, 5 - weekday_diff)  # Handle wrap-around
    features.append(weekday_diff / 2.0)

    # Volatility comparison
    curr_vol = current.get("volatility", 0)
    cand_vol = candidate.get("volatility", 0)
    if curr_vol > 0 and cand_vol > 0:
        vol_ratio = max(curr_vol, cand_vol) / min(curr_vol, cand_vol)
        features.append(min((vol_ratio - 1.0), 3.0))

    # First hour direction match
    curr_fh = current.get("first_hour_direction", 0)
    cand_fh = candidate.get("first_hour_direction", 0)
    features.append(0.0 if curr_fh == cand_fh else 0.5)

    # First hour magnitude comparison
    curr_fhc = abs(current.get("first_hour_change_pct", 0))
    cand_fhc = abs(candidate.get("first_hour_change_pct", 0))
    if curr_fhc > 0:
        fh_diff = abs(curr_fhc - cand_fhc) / curr_fhc
        features.append(min(fh_diff, 3.0))

    if not features:
        return 1.0

    return np.mean(features)


def volume_profile_distance(current: dict, candidate: dict) -> float:
    """Compare volume distribution across price levels."""
    vp_curr = current.get("volume_profile")
    vp_cand = candidate.get("volume_profile")

    if vp_curr is None or vp_cand is None:
        return 0.5  # Neutral if no volume data

    # Euclidean distance between normalized volume profiles
    return euclidean(vp_curr, vp_cand)


def event_distance(current: dict, candidate: dict) -> float:
    """
    Compare economic events/news context.
    Uses event tags if available (e.g., FOMC, NFP, CPI).
    """
    curr_events = set(current.get("events", []))
    cand_events = set(candidate.get("events", []))

    if not curr_events and not cand_events:
        return 0.0  # Both have no events = match

    if not curr_events or not cand_events:
        return 0.5  # One has events, other doesn't

    # Jaccard similarity
    intersection = len(curr_events & cand_events)
    union = len(curr_events | cand_events)

    if union == 0:
        return 0.0

    return 1.0 - (intersection / union)


def _normalize_minmax_local(arr: np.ndarray) -> np.ndarray:
    """Min-max normalize to [0,1]."""
    mn, mx = arr.min(), arr.max()
    if mx == mn:
        return np.zeros_like(arr)
    return (arr - mn) / (mx - mn)


def session_start_index(day: dict, session: Optional[dict]) -> int:
    """Index of the first candle at/after the market's session open.

    Days are split by UTC calendar day, but their first candle is NOT at a
    fixed time: DAX days usually start 02:00 Berlin (overnight included), some
    start 08:00, and a day whose overnight block is missing starts 09:00.
    Comparing "the first n candles" positionally therefore compared today's
    cash session against another day's overnight hours (measured 2026-07-22:
    only 5 of 3495 DAX days shared today's 09:00 start, 75% started 01:00/02:00).
    Anchoring both sides on the session open removes that skew (Timon 22.07.).

    Returns len(timestamps) when the session open is not present in the day.
    """
    ts = day.get("timestamps")
    if session is None or ts is None or len(ts) == 0:
        return 0
    h, m = session["start"]
    try:
        start_dt = pd.Timestamp(f"{day['date']} {h:02d}:{m:02d}", tz=session["tz"])
    except Exception:
        return 0
    for i, t in enumerate(ts):
        tt = t if getattr(t, "tzinfo", None) else pd.Timestamp(t).tz_localize("UTC")
        if tt >= start_dt:
            return i
    return len(ts)


def session_end_index(day: dict, session: Optional[dict]) -> int:
    """Index AFTER the last candle at/before the session end (exclusive bound)."""
    ts = day.get("timestamps")
    if session is None or ts is None or len(ts) == 0:
        return len(ts) if ts is not None else 0
    h, m = session["end"]
    try:
        end_dt = pd.Timestamp(f"{day['date']} {h:02d}:{m:02d}", tz=session["tz"])
    except Exception:
        return len(ts)
    for i in range(len(ts) - 1, -1, -1):
        t = ts[i]
        tt = t if getattr(t, "tzinfo", None) else pd.Timestamp(t).tz_localize("UTC")
        if tt <= end_dt:
            return i + 1
    return 0


def session_context(
    day: dict, prev_day: Optional[dict], session: Optional[dict]
) -> tuple[Optional[float], Optional[float]]:
    """(gap_pct, onr_pct) measured at the SESSION boundary.

    Timon 2026-07-22: gap behaviour and the overnight range must enter the
    Today comparison. Both are deliberately NOT read from `gap_pct` of the day
    features: that one is open-of-day-array vs close-of-previous-day-array, and
    those array bounds move around (02:00 / 08:00 / 09:00). Measured at the
    session boundary the numbers mean the same thing on every day.

    Returns None for a component whose input is missing — a day without an
    overnight block has no overnight range, and inventing one would be worse
    than admitting it. Callers treat None as "unknown", not as zero.
    """
    if session is None:
        return (None, None)
    opens, highs, lows = day.get("opens"), day.get("highs"), day.get("lows")
    if opens is None or len(opens) == 0:
        return (None, None)

    off = session_start_index(day, session)
    if off >= len(opens):
        return (None, None)
    sess_open = float(opens[off])
    if sess_open == 0:
        return (None, None)

    # Gap: session open against the previous day's session close.
    gap = None
    if prev_day is not None:
        p_closes = prev_day.get("closes")
        if p_closes is not None and len(p_closes) > 0:
            p_end = session_end_index(prev_day, session)
            if p_end > 0:
                prev_close = float(p_closes[p_end - 1])
                if prev_close != 0:
                    gap = (sess_open - prev_close) / prev_close * 100

    # Overnight range: everything printed before the session open.
    onr = None
    if off > 0 and highs is not None and lows is not None:
        hi = float(np.max(highs[:off]))
        lo = float(np.min(lows[:off]))
        onr = (hi - lo) / sess_open * 100

    return (gap, onr)


def _scalar_dist(a: Optional[float], b: Optional[float], scale: float) -> float:
    """Distance in [0,1] for one scalar feature. 0.5 = unknown on either side,
    the same neutral convention `_prev_context_dist` uses."""
    if a is None or b is None:
        return 0.5
    return min(abs(a - b) / scale, 1.0)


# Below this body/range ratio a candle has no meaningful direction — the sign
# then flips between data feeds and must not become a hard criterion.
DOJI_BODY_RATIO = 0.10


def anchor_distance(a: Optional[dict], b: Optional[dict]) -> Optional[float]:
    """Distance of two 15min anchor candles in [0,1] — EU against EU, US against US.

    Timon 2026-07-22, premise #1: "the two 15min candles for US/US and EU/EU
    must match, that comes first". Compared along the same properties his
    Setup-Search predicates use: direction, body ratio, close position, range.
    Returns None when either side has no such candle.
    """
    if not a or not b:
        return None
    d_dir = 0.0 if a.get("bullish") == b.get("bullish") else 1.0
    d_body = min(abs((a.get("body_ratio") or 0) - (b.get("body_ratio") or 0)), 1.0)
    d_clv = min(abs((a.get("close_pos") or 0.5) - (b.get("close_pos") or 0.5)), 1.0)
    # Range as % of price, so big and small index levels stay comparable.
    d_rng = min(abs((a.get("range_pct") or 0) - (b.get("range_pct") or 0)) / 0.5, 1.0)
    return 0.35 * d_dir + 0.25 * d_body + 0.25 * d_clv + 0.15 * d_rng


def onr_relation_distance(a: Optional[dict], b: Optional[dict]) -> Optional[float]:
    """Distance of the RELATION to the overnight range — not its width.

    Timon 2026-07-22: what matters is the relationship to the ONR (close above
    / below / inside it), which is exactly the above/below/inside predicate
    trio of Setup Search. The position inside the range refines it.
    Returns None when either day has no overnight range.
    """
    if not a or not b:
        return None
    ra, rb = a.get("onr_rel"), b.get("onr_rel")
    if ra is None or rb is None:
        return None
    d_cat = 0.0 if ra == rb else 1.0
    pa, pb = a.get("onr_pos"), b.get("onr_pos")
    if pa is None or pb is None:
        return d_cat
    # Same side counts more than the exact position within/outside the range.
    return 0.7 * d_cat + 0.3 * min(abs(pa - pb), 1.0)


def today_start_distance(
    today_features: dict,
    next_day_features: dict,
    max_candles: int | None = None,
    off_today: int = 0,
    off_other: int = 0,
) -> tuple[float, int]:
    """
    Compare opening candles of today with opening candles of a next day.
    Uses RMSE on min-max normalized closes (equal length, no DTW needed).
    Returns (distance, n_candles_compared).

    off_today / off_other shift both series to a common anchor (the session
    open) so equal indices mean equal wall-clock time.
    """
    today_closes = today_features["closes"]
    ft_closes = next_day_features["closes"]

    n = min(len(today_closes) - off_today, len(ft_closes) - off_other)
    if max_candles is not None:
        n = min(n, max_candles)

    if n < 2:
        return (float("inf"), 0)

    today_slice = today_closes[off_today:off_today + n].astype(np.float64)
    ft_slice = ft_closes[off_other:off_other + n].astype(np.float64)

    today_norm = _normalize_minmax_local(today_slice)
    ft_norm = _normalize_minmax_local(ft_slice)

    dist = np.sqrt(np.mean((today_norm - ft_norm) ** 2))
    return (dist, n)


def rerank_by_today_start(
    similar_results: list[dict],
    today_features: dict,
    today_weight: float = 0.30,
) -> list[dict]:
    """
    Re-rank results by comparing today's opening candles with each next day's opening.
    Adds today_match_pct, n_candles_compared, original_rank, combined_score to each result.
    """
    for i, result in enumerate(similar_results):
        result["original_rank"] = i + 1

        next_day = result.get("next_day")
        if next_day is None:
            result["today_start_score"] = float("inf")
            result["today_match_pct"] = 0.0
            result["combined_score"] = result["total_score"]
            result["n_candles_compared"] = 0
            continue

        dist, n_compared = today_start_distance(today_features, next_day)
        result["today_start_score"] = dist
        result["n_candles_compared"] = n_compared
        result["today_match_pct"] = max(0.0, (1.0 - dist)) * 100
        result["combined_score"] = (
            (1 - today_weight) * result["total_score"]
            + today_weight * dist
        )

    similar_results.sort(key=lambda x: x["combined_score"])
    return similar_results


def prefilter_candidates(
    current: dict,
    all_days: list[dict],
    weekday_tolerance: int = 1,
    gap_tolerance_pct: float = 50,
    max_candidates: int = 200,
) -> list[dict]:
    """
    Fast pre-screening to reduce candidates before expensive DTW.
    """
    current_date = current["date"]
    candidates = []

    for day in all_days:
        # Skip the current day itself
        if day["date"] == current_date:
            continue

        # Weekday filter
        weekday_diff = abs(current["weekday"] - day["weekday"])
        weekday_diff = min(weekday_diff, 5 - weekday_diff)
        if weekday_diff > weekday_tolerance:
            continue

        # Gap direction match (if both have gaps)
        curr_gap = current.get("gap_pct", 0) or 0
        cand_gap = day.get("gap_pct", 0) or 0
        if abs(curr_gap) > 0.05 and abs(cand_gap) > 0.05:
            # Both have meaningful gaps - check direction
            if (curr_gap > 0) != (cand_gap > 0):
                # Opposite gap directions - skip unless gap is tiny
                if abs(curr_gap) > 0.2 and abs(cand_gap) > 0.2:
                    continue

        # Direction match (bullish/bearish)
        # Soft filter: same direction preferred but not required

        candidates.append(day)

    # If still too many, sort by rough similarity and take top N
    if len(candidates) > max_candidates:
        # Quick score: gap + range + volatility difference
        for c in candidates:
            c["_prefilter_score"] = (
                abs((current.get("gap_pct", 0) or 0) - (c.get("gap_pct", 0) or 0))
                + abs(current.get("range_pct", 0) - c.get("range_pct", 0))
                + abs(current.get("volatility", 0) - c.get("volatility", 0)) * 100
            )
        candidates.sort(key=lambda x: x.get("_prefilter_score", 999))
        candidates = candidates[:max_candidates]
        # Clean up temp field
        for c in candidates:
            c.pop("_prefilter_score", None)

    return candidates


def compute_similarity(
    current: dict,
    candidate: dict,
    weights: Optional[dict] = None,
    dtw_window: int = 5,
) -> dict:
    """
    Compute weighted composite similarity score.
    Returns dict with total score and individual dimension scores.
    Lower score = more similar.
    """
    w = weights or DEFAULT_WEIGHTS

    # 1. Pattern similarity (DTW)
    pattern_score = dtw_distance(
        current["closes_normalized"],
        candidate["closes_normalized"],
        window=dtw_window,
    )

    # 2. Context similarity (previous day, gap)
    ctx_score = context_distance(current, candidate)

    # 3. Market context (weekday, volatility, first hour)
    mkt_score = market_context_distance(current, candidate)

    # 4. Event similarity
    evt_score = event_distance(current, candidate)

    # Composite weighted score
    total = (
        w["pattern"] * pattern_score
        + w["context"] * ctx_score
        + w["market"] * mkt_score
        + w["events"] * evt_score
    )

    return {
        "date": candidate["date"],
        "total_score": total,
        "pattern_score": pattern_score,
        "context_score": ctx_score,
        "market_score": mkt_score,
        "event_score": evt_score,
        "candidate": candidate,
    }


def find_similar_days(
    current: dict,
    all_days: list[dict],
    weights: Optional[dict] = None,
    dtw_window: int = 5,
    top_n: int = 10,
    weekday_tolerance: int = 1,
    max_candidates: int = 200,
) -> list[dict]:
    """
    Main entry point: find the most similar historical days.

    IMPORTANT: the logic compares the REFERENCE DAY (e.g. yesterday) with historical
    days and returns the NEXT DAY of each match as the outcome.

    Sequence:
    1. Pre-filter candidates (only days that have a next day)
    2. Compute full similarity scores
    3. Return top N ranked results with next-day data

    Each result contains:
    - "candidate": the similar historical day (match)
    - "next_day": the next day of the match (= the outcome)
    """
    w = weights or DEFAULT_WEIGHTS

    # Build date->index lookup for finding next days
    date_to_idx = {day["date"]: i for i, day in enumerate(all_days)}

    # Only consider candidates that have a next day in the dataset
    eligible_days = []
    for i, day in enumerate(all_days):
        if i + 1 < len(all_days):
            eligible_days.append(day)

    # Pre-filter
    candidates = prefilter_candidates(
        current, eligible_days,
        weekday_tolerance=weekday_tolerance,
        max_candidates=max_candidates,
    )

    logger.info(f"Pre-filtered to {len(candidates)} candidates from {len(all_days)} total days")

    # Score each candidate and attach next day
    results = []
    for candidate in candidates:
        idx = date_to_idx.get(candidate["date"])
        if idx is None or idx + 1 >= len(all_days):
            continue

        next_day = all_days[idx + 1]

        score = compute_similarity(current, candidate, weights=w, dtw_window=dtw_window)
        score["next_day"] = next_day  # The follow-up day = prediction
        results.append(score)

    # Sort by total score (lower = more similar)
    results.sort(key=lambda x: x["total_score"])

    return results[:top_n]


def find_today_analogs(
    today: dict,
    prev_day: Optional[dict],
    all_days: list[dict],
    top_n: int = 10,
    # Weights follow Timon's priority (2026-07-22): the two 15min anchor
    # candles are premise #1, then gap, then the relation to the overnight
    # range. The whole-day shape stays as context, it is not on his list.
    # Components whose input today is missing are dropped and the remaining
    # weights renormalised — a component that scores 0.5 for every candidate
    # only flattens the scale without ordering anything.
    w_anchor_eu: float = 0.22,
    w_anchor_us: float = 0.22,
    w_gap: float = 0.16,
    w_onr: float = 0.12,
    w_pattern: float = 0.22,
    w_prev: float = 0.03,
    w_events: float = 0.03,
    session: Optional[dict] = None,
    ctx_by_date: Optional[dict] = None,
) -> list[dict]:
    """
    Timon's Today logic (correction 2026-07-19): TODAY is the reference.

    We look for the historical day with the largest OVERLAP with the candles
    already printed today (RMSE on minmax-normalized closes of the first n
    candles). The PREVIOUS DAY only serves as a context reference: the previous
    day of the candidate is compared with our previous day. NO next day is
    searched for — the candidate day itself shows how such days went on.

    Events are deliberately only a tie-breaker (5%): at 15% the binary OPEX
    match dominated the ranking and ONLY OPEX Fridays came up (Timon's finding
    2026-07-19). The weekday itself does NOT enter the weighting.

    Returned per match: candidate, cand_prev, pattern_dist, prev_dist,
    event_dist, total_score, overlap_pct, n_candles_compared.
    """
    # Both sides are measured from the session open, so index k means the same
    # wall-clock time on today and on the candidate (see session_start_index).
    off_today = session_start_index(today, session)
    n_today = len(today.get("closes", [])) - off_today
    if n_today < 2:
        return []

    # Gap of today, measured at the session boundary (Timon 22.07.: "gap
    # behaviour MUST flow in, and the overnight range too").
    gap_today, onr_today = session_context(today, prev_day, session)

    ctx_by_date = ctx_by_date or {}
    ctx_today = ctx_by_date.get(today["date"], {})

    # Which gap: the CASH gap from the daily features (cash open vs previous
    # cash close, DAX 17:30 -> 09:00) whenever today has one. It is the gap
    # definition of the whole corpus — Setup Search filters on it, stage 1 of
    # the Today view prints it, and the overnight range ranked right next to
    # it covers exactly that window. session_context() measures against the
    # end of the DISPLAY session instead (DAX 22:00), which on 2026-12-17 put
    # "+1.17 %" and "+0.19 %" for the same gap on one screen.
    # All-or-nothing per request: either every day is measured the cash way or
    # (today has no feature row yet) every day the display-session way —
    # never one definition for today and another for the candidates.
    use_cash_gap = ctx_today.get("gap_pct") is not None
    if use_cash_gap:
        gap_today = float(ctx_today["gap_pct"])
    eu_today = ctx_today.get("eu")
    us_today = ctx_today.get("us")

    # HARD FILTER on the anchor-candle pattern (Timon 2026-07-22): a candidate
    # must reproduce today's direction on every anchor candle — EU 1st/2nd/7th
    # and US 1st/2nd/7th. This is a precondition, not a weight: a day whose
    # opening candles ran the other way is not an analog, however well the rest
    # of its curve fits.
    #
    # Exception for near-dojis: a body of a few points on a wide candle is not
    # a direction, it is feed noise (today's EU 1st: 2.2 pts body on a 41.5 pt
    # range = 0.05). Enforcing that would filter on a coin flip, so anchors
    # below DOJI_BODY_RATIO are not part of the precondition. Which ones are
    # enforced is reported to the caller.
    required: dict[str, bool] = {}
    skipped_doji: list[str] = []
    for key, a in (ctx_today.get("anchors") or {}).items():
        if not a or a.get("bullish") is None:
            continue
        if (a.get("body_ratio") or 0) < DOJI_BODY_RATIO:
            skipped_doji.append(key)
            continue
        required[key] = bool(a["bullish"])

    # Only components today can actually supply take part; their weights are
    # renormalised so the score stays on a 0..1 scale.
    active = {
        "anchor_eu": w_anchor_eu if eu_today else 0.0,
        "anchor_us": w_anchor_us if us_today else 0.0,
        "gap": w_gap if gap_today is not None else 0.0,
        "onr": w_onr if ctx_today.get("onr_rel") is not None else 0.0,
        "pattern": w_pattern,
        "prev": w_prev,
        "events": w_events,
    }
    w_sum = sum(active.values()) or 1.0
    active = {k: v / w_sum for k, v in active.items()}

    def _prev_context_dist(a: Optional[dict], b: Optional[dict]) -> float:
        """Feature distance of two previous days in [0, 1]; 0.5 if unknown."""
        if a is None or b is None:
            return 0.5
        d_chg = min(abs(a.get("change_pct", 0) - b.get("change_pct", 0)) / 2.0, 1.0)
        d_rng = min(abs(a.get("range_pct", 0) - b.get("range_pct", 0)) / 2.0, 1.0)
        d_clv = abs(a.get("close_position", 0.5) - b.get("close_position", 0.5))
        d_dir = 0.0 if a.get("direction", 0) == b.get("direction", 0) else 1.0
        return 0.35 * d_chg + 0.2 * d_rng + 0.25 * d_clv + 0.2 * d_dir

    def _event_dist(a: dict, b: dict) -> float:
        """Event distance: same event set = 0, disjoint = 1, both empty = 0."""
        ea, eb = set(a.get("events", [])), set(b.get("events", []))
        if not ea and not eb:
            return 0.0
        union = ea | eb
        return 1.0 - len(ea & eb) / len(union)

    results = []
    for i, day in enumerate(all_days):
        if day["date"] == today["date"]:
            continue
        if required:
            cand_anchors = (ctx_by_date.get(day["date"]) or {}).get("anchors") or {}
            ok = True
            for key, want in required.items():
                a = cand_anchors.get(key)
                if not a or a.get("bullish") is None or bool(a["bullish"]) != want:
                    ok = False
                    break
            if not ok:
                continue

        off_cand = session_start_index(day, session)
        # The candidate needs at least as many session candles as have been
        # printed today, otherwise "overlap" is not defined (and no remainder
        # can be read off).
        if len(day.get("closes", [])) - off_cand < n_today:
            continue

        d_pat, n_cmp = today_start_distance(
            today, day, max_candles=n_today, off_today=off_today, off_other=off_cand
        )
        if not np.isfinite(d_pat):
            continue

        cand_prev = all_days[i - 1] if i > 0 else None
        d_prev = _prev_context_dist(prev_day, cand_prev)
        d_ev = _event_dist(today, day)

        ctx_c = ctx_by_date.get(day["date"], {})
        gap_c, onr_c = session_context(day, cand_prev, session)
        if use_cash_gap:
            # None (day missing from the features) scores neutral below.
            gap_c = ctx_c.get("gap_pct")
        # Scale: 1.0 pp gap difference = maximum distance.
        d_gap = _scalar_dist(gap_today, gap_c, 1.0)

        # None (candidate lacks the candle) -> 0.5, the neutral convention.
        d_eu = anchor_distance(eu_today, ctx_c.get("eu"))
        d_us = anchor_distance(us_today, ctx_c.get("us"))
        d_onr = onr_relation_distance(ctx_today, ctx_c)

        total = (
            active["anchor_eu"] * (0.5 if d_eu is None else d_eu)
            + active["anchor_us"] * (0.5 if d_us is None else d_us)
            + active["gap"] * d_gap
            + active["onr"] * (0.5 if d_onr is None else d_onr)
            + active["pattern"] * d_pat
            + active["prev"] * d_prev
            + active["events"] * d_ev
        )
        results.append({
            "candidate": day,
            "cand_prev": cand_prev,
            "pattern_dist": float(d_pat),
            "prev_dist": float(d_prev),
            "gap_dist": float(d_gap),
            "onr_dist": None if d_onr is None else float(d_onr),
            "anchor_eu_dist": None if d_eu is None else float(d_eu),
            "anchor_us_dist": None if d_us is None else float(d_us),
            "gap_pct": gap_c,
            "onr_pct": onr_c,
            "onr_rel": ctx_c.get("onr_rel"),
            "event_dist": float(d_ev),
            "total_score": float(total),
            "active_weights": active,
            "anchor_required": required,
            "anchor_skipped_doji": skipped_doji,
            "overlap_pct": round(max(0.0, 1.0 - d_pat) * 100, 1),
            "n_candles_compared": int(n_cmp),
            # Absolute index into the candidate's OWN candle array where the
            # overlap ends — the marker position. Not the same as n_cmp once
            # the candidate carries overnight candles before its session open.
            "split_index": int(off_cand + n_cmp),
            "session_offset": int(off_cand),
        })

    results.sort(key=lambda x: x["total_score"])
    # How many days survived the anchor precondition — the cohort the analogs
    # were picked from. Belongs next to the result, like any other n.
    for r in results:
        r["cohort_days"] = len(results)
    return results[:top_n]


def compute_outcome_stats(similar_days: list[dict], ref_open: float = 0.0) -> dict:
    """
    Compute outcome statistics from the FOLLOW-UP DAYS (next_day) of similar days.

    IMPORTANT: the statistics refer to the NEXT DAY after the similar day,
    not to the similar day itself. That is the actual outcome:
    "When yesterday looked like this, what happened on the next day?"

    If ref_open > 0 is passed, point targets are computed.
    """
    if not similar_days:
        return {"count": 0}

    changes = []
    directions = []
    ranges = []
    gaps = []

    # For point-target computation: collect OHLC data per direction
    bull_changes = []
    bear_changes = []
    range_changes = []
    bull_ranges = []
    bear_ranges = []
    range_ranges = []
    # High/low relative to open for target computation
    bull_high_pcts = []
    bull_low_pcts = []
    bear_high_pcts = []
    bear_low_pcts = []
    range_high_pcts = []
    range_low_pcts = []

    range_threshold = 0.15

    for day_result in similar_days:
        # Use NEXT DAY data for outcome stats (not the matched day itself)
        next_day = day_result.get("next_day")
        if next_day is None:
            continue

        ch = next_day.get("change_pct", 0)
        rg = next_day.get("range_pct", 0)
        changes.append(ch)
        directions.append(next_day.get("direction", 0))
        ranges.append(rg)
        gaps.append(next_day.get("gap_pct", 0) or 0)

        # High/Low relative to open in %
        nd_open = next_day.get("open", 0)
        if nd_open > 0:
            high_pct = (next_day.get("high", nd_open) - nd_open) / nd_open * 100
            low_pct = (next_day.get("low", nd_open) - nd_open) / nd_open * 100
        else:
            high_pct, low_pct = 0, 0

        if ch > range_threshold:
            bull_changes.append(ch)
            bull_ranges.append(rg)
            bull_high_pcts.append(high_pct)
            bull_low_pcts.append(low_pct)
        elif ch < -range_threshold:
            bear_changes.append(ch)
            bear_ranges.append(rg)
            bear_high_pcts.append(high_pct)
            bear_low_pcts.append(low_pct)
        else:
            range_changes.append(ch)
            range_ranges.append(rg)
            range_high_pcts.append(high_pct)
            range_low_pcts.append(low_pct)

    if not changes:
        return {"count": 0}

    bullish_count = len(bull_changes)
    bearish_count = len(bear_changes)
    range_count = len(range_changes)
    total = len(changes)

    result = {
        "count": total,
        "bullish_pct": bullish_count / total * 100 if total > 0 else 0,
        "bearish_pct": bearish_count / total * 100 if total > 0 else 0,
        "range_pct": range_count / total * 100 if total > 0 else 0,
        "avg_change_pct": np.mean(changes),
        "median_change_pct": np.median(changes),
        "avg_range_pct": np.mean(ranges),
        "avg_gap_pct": np.mean(gaps),
        "best_change_pct": max(changes),
        "worst_change_pct": min(changes),
        "std_change_pct": np.std(changes),
    }

    # --- Point targets per direction ---
    # Percentage targets (independent of ref_open)
    targets = {}

    if bull_changes:
        targets["bull"] = {
            "count": bullish_count,
            "avg_change_pct": np.mean(bull_changes),
            "avg_range_pct": np.mean(bull_ranges),
            "avg_high_pct": np.mean(bull_high_pcts),
            "avg_low_pct": np.mean(bull_low_pcts),
            "median_change_pct": np.median(bull_changes),
        }

    if bear_changes:
        targets["bear"] = {
            "count": bearish_count,
            "avg_change_pct": np.mean(bear_changes),
            "avg_range_pct": np.mean(bear_ranges),
            "avg_high_pct": np.mean(bear_high_pcts),
            "avg_low_pct": np.mean(bear_low_pcts),
            "median_change_pct": np.median(bear_changes),
        }

    if range_changes:
        targets["range"] = {
            "count": range_count,
            "avg_change_pct": np.mean(range_changes),
            "avg_range_pct": np.mean(range_ranges),
            "avg_high_pct": np.mean(range_high_pcts),
            "avg_low_pct": np.mean(range_low_pcts),
            "median_change_pct": np.median(range_changes),
        }

    # If ref_open is known: compute point targets
    if ref_open > 0:
        for key in ["bull", "bear", "range"]:
            if key in targets:
                t = targets[key]
                t["target_close"] = round(ref_open * (1 + t["avg_change_pct"] / 100), 2)
                t["target_high"] = round(ref_open * (1 + t["avg_high_pct"] / 100), 2)
                t["target_low"] = round(ref_open * (1 + t["avg_low_pct"] / 100), 2)
                t["target_close_pts"] = round(ref_open * t["avg_change_pct"] / 100, 1)
                t["target_high_pts"] = round(ref_open * t["avg_high_pct"] / 100, 1)
                t["target_low_pts"] = round(ref_open * t["avg_low_pct"] / 100, 1)
                t["range_pts"] = round(ref_open * t["avg_range_pct"] / 100, 1)

    result["targets"] = targets
    return result
