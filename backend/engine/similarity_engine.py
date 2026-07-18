"""
Similarity Engine - DTW + Multi-Dimensional Scoring
Findet historisch ähnliche Handelstage basierend auf mehreren Dimensionen.
"""

import numpy as np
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


def today_start_distance(
    today_features: dict,
    folgetag_features: dict,
    max_candles: int | None = None,
) -> tuple[float, int]:
    """
    Compare opening candles of today with opening candles of a Folgetag.
    Uses RMSE on min-max normalized closes (equal length, no DTW needed).
    Returns (distance, n_candles_compared).
    """
    today_closes = today_features["closes"]
    ft_closes = folgetag_features["closes"]

    n = min(len(today_closes), len(ft_closes))
    if max_candles is not None:
        n = min(n, max_candles)

    if n < 2:
        return (float("inf"), 0)

    today_slice = today_closes[:n].astype(np.float64)
    ft_slice = ft_closes[:n].astype(np.float64)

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
    Re-rank results by comparing today's opening candles with each Folgetag's opening.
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

    WICHTIG: Die Logik vergleicht den REFERENZTAG (z.B. gestern) mit historischen
    Tagen und liefert den FOLGETAG jedes Matches als Prognose.

    Ablauf:
    1. Pre-filter candidates (nur Tage die einen Folgetag haben)
    2. Compute full similarity scores
    3. Return top N ranked results mit Folgetag-Daten

    Jedes Result enthält:
    - "candidate": der ähnliche historische Tag (Match)
    - "next_day": der Folgetag des Matches (= die Prognose)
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
    w_pattern: float = 0.70,
    w_prev: float = 0.25,
    w_events: float = 0.05,
) -> list[dict]:
    """
    Timons Heute-Logik (Korrektur 19.07.2026): HEUTE ist die Referenz.

    Gesucht wird der historische Tag mit der groessten UEBERSCHNEIDUNG zu den
    heute bereits gedruckten Kerzen (RMSE auf minmax-normierten Closes der
    ersten n Kerzen). Der VORTAG dient nur als Kontext-Referenz: der Vortag
    des Kandidaten wird mit unserem Vortag verglichen. Es wird KEIN Folgetag
    gesucht — der Kandidaten-Tag selbst zeigt, wie solche Tage weiterliefen.

    Events sind bewusst nur Tie-Breaker (5%): mit 15% dominierte der binaere
    OPEX-Match die Rangliste und es kamen NUR OPEX-Freitage (Timons Befund
    19.07.2026). Der Wochentag selbst geht NICHT in die Gewichtung ein.

    Rueckgabe je Treffer: candidate, cand_prev, pattern_dist, prev_dist,
    event_dist, total_score, overlap_pct, n_candles_compared.
    """
    n_today = len(today.get("closes", []))
    if n_today < 2:
        return []

    def _prev_context_dist(a: Optional[dict], b: Optional[dict]) -> float:
        """Feature-Abstand zweier Vortage in [0, 1]; 0.5 wenn unbekannt."""
        if a is None or b is None:
            return 0.5
        d_chg = min(abs(a.get("change_pct", 0) - b.get("change_pct", 0)) / 2.0, 1.0)
        d_rng = min(abs(a.get("range_pct", 0) - b.get("range_pct", 0)) / 2.0, 1.0)
        d_clv = abs(a.get("close_position", 0.5) - b.get("close_position", 0.5))
        d_dir = 0.0 if a.get("direction", 0) == b.get("direction", 0) else 1.0
        return 0.35 * d_chg + 0.2 * d_rng + 0.25 * d_clv + 0.2 * d_dir

    def _event_dist(a: dict, b: dict) -> float:
        """Event-Abstand: gleiche Event-Menge = 0, disjunkt = 1, beide leer = 0."""
        ea, eb = set(a.get("events", [])), set(b.get("events", []))
        if not ea and not eb:
            return 0.0
        union = ea | eb
        return 1.0 - len(ea & eb) / len(union)

    results = []
    for i, day in enumerate(all_days):
        if day["date"] == today["date"]:
            continue
        # Kandidat braucht mindestens so viele Kerzen wie heute gedruckt sind,
        # sonst ist "Ueberschneidung" nicht definiert (und kein Rest ablesbar).
        if len(day.get("closes", [])) < n_today:
            continue

        d_pat, n_cmp = today_start_distance(today, day, max_candles=n_today)
        if not np.isfinite(d_pat):
            continue

        cand_prev = all_days[i - 1] if i > 0 else None
        d_prev = _prev_context_dist(prev_day, cand_prev)
        d_ev = _event_dist(today, day)

        total = w_pattern * d_pat + w_prev * d_prev + w_events * d_ev
        results.append({
            "candidate": day,
            "cand_prev": cand_prev,
            "pattern_dist": float(d_pat),
            "prev_dist": float(d_prev),
            "event_dist": float(d_ev),
            "total_score": float(total),
            "overlap_pct": round(max(0.0, 1.0 - d_pat) * 100, 1),
            "n_candles_compared": int(n_cmp),
        })

    results.sort(key=lambda x: x["total_score"])
    return results[:top_n]


def compute_outcome_stats(similar_days: list[dict], ref_open: float = 0.0) -> dict:
    """
    Compute outcome statistics from the FOLLOW-UP DAYS (next_day) of similar days.

    WICHTIG: Die Statistiken beziehen sich auf den FOLGETAG nach dem ähnlichen Tag,
    nicht auf den ähnlichen Tag selbst. Das ist die eigentliche Prognose:
    "Wenn gestern so aussah, was passierte am nächsten Tag?"

    Wenn ref_open > 0 wird übergeben, werden Punkt-Targets berechnet.
    """
    if not similar_days:
        return {"count": 0}

    changes = []
    directions = []
    ranges = []
    gaps = []

    # Für Punkt-Target-Berechnung: Sammle OHLC-Daten pro Richtung
    bull_changes = []
    bear_changes = []
    range_changes = []
    bull_ranges = []
    bear_ranges = []
    range_ranges = []
    # High/Low relative to open für Target-Berechnung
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

    # --- Punkt-Targets pro Richtung ---
    # Prozentuale Targets (unabhängig von ref_open)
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

    # Wenn ref_open bekannt: Punkt-Targets berechnen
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
