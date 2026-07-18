"""
Preprocessor - Normalisierung, Feature-Extraktion, Tages-Segmentierung
Bereitet Daten für die Similarity Engine vor.
"""

import pandas as pd
import numpy as np
from typing import Optional


def split_into_days(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Split continuous OHLCV data into individual trading days.

    Wochenend-Stummel (Futures/FX-Reopen Sonntagabend, ~8 Kerzen) werden
    verworfen: Sie sind keine Handelstage, wurden aber vorher als solche
    gezaehlt — dadurch war der "Folgetag" jedes Freitags-Zwillings eine
    Sonntags-Mini-Session und die Ausgang-Statistik fuer Freitage wertlos
    (Befund 2026-07-18: DAX 265 Sonntage, Median 8 Kerzen).
    """
    df = df.copy()
    df["date"] = df.index.date
    days = {}
    for date, group in df.groupby("date"):
        if date.weekday() >= 5:  # Sa/So: Reopen-Stummel, kein Handelstag
            continue
        if len(group) >= 4:  # Mindestens 4 Candles pro Tag
            days[str(date)] = group.drop(columns=["date"])
    return days


def normalize_zscore(prices: np.ndarray) -> np.ndarray:
    """Z-Score Normalisierung - entfernt Magnitude, erhält Shape."""
    std = np.std(prices)
    if std == 0:
        return np.zeros_like(prices)
    return (prices - np.mean(prices)) / std


def normalize_minmax(prices: np.ndarray) -> np.ndarray:
    """Min-Max Normalisierung auf [0, 1] - gut für Overlay-Visualisierung."""
    pmin, pmax = np.min(prices), np.max(prices)
    if pmax == pmin:
        return np.zeros_like(prices)
    return (prices - pmin) / (pmax - pmin)


def extract_day_features(day_df: pd.DataFrame, prev_day_df: Optional[pd.DataFrame] = None) -> dict:
    """
    Extrahiere Features eines Handelstages für Similarity-Vergleich.

    Returns dict mit:
    - closes: Array der Close-Preise (für DTW)
    - closes_normalized: Z-Score normalisiert
    - open, close, high, low: Tageswerte
    - range_pct: Tagesrange in Prozent
    - gap_pct: Gap zum Vortag in Prozent
    - close_position: Wo schloss der Tag relativ zur Range (0=Low, 1=High)
    - direction: 1=bullish, -1=bearish
    - volatility: Standardabweichung der Returns
    - weekday: 0=Mo, 4=Fr
    - first_hour_direction: Richtung der ersten Stunde
    - volume_profile: Volumen pro Preis-Level
    """
    closes = day_df["close"].values
    opens = day_df["open"].values
    highs = day_df["high"].values
    lows = day_df["low"].values
    volumes = day_df["volume"].values if "volume" in day_df.columns else np.zeros(len(closes))

    day_open = opens[0]
    day_close = closes[-1]
    day_high = highs.max()
    day_low = lows.min()
    day_range = day_high - day_low

    features = {
        "date": str(day_df.index[0].date()),
        "opens": opens,
        "highs": highs,
        "lows": lows,
        "closes": closes,
        "volumes": volumes,
        "closes_normalized": normalize_zscore(closes),
        "closes_minmax": normalize_minmax(closes),
        "open": day_open,
        "close": day_close,
        "high": day_high,
        "low": day_low,
        "range_pct": (day_range / day_open * 100) if day_open > 0 else 0,
        "close_position": (day_close - day_low) / day_range if day_range > 0 else 0.5,
        "direction": 1 if day_close > day_open else -1,
        "change_pct": (day_close - day_open) / day_open * 100 if day_open > 0 else 0,
        "weekday": day_df.index[0].weekday(),
        "num_candles": len(closes),
        "timestamps": day_df.index.tolist(),
    }

    # Volatility: Std of log returns
    if len(closes) > 1:
        log_returns = np.diff(np.log(closes))
        features["volatility"] = np.std(log_returns)
    else:
        features["volatility"] = 0

    # Gap zum Vortag
    if prev_day_df is not None and len(prev_day_df) > 0:
        prev_close = prev_day_df["close"].values[-1]
        features["gap_pct"] = (day_open - prev_close) / prev_close * 100 if prev_close > 0 else 0
        features["prev_close"] = prev_close
        features["prev_range_pct"] = (prev_day_df["high"].max() - prev_day_df["low"].min()) / prev_day_df["open"].values[0] * 100
        features["prev_direction"] = 1 if prev_day_df["close"].values[-1] > prev_day_df["open"].values[0] else -1
    else:
        features["gap_pct"] = 0
        features["prev_close"] = None
        features["prev_range_pct"] = None
        features["prev_direction"] = None

    # First hour behavior (erste ~4 Candles bei 15min)
    first_hour_candles = min(4, len(closes))
    if first_hour_candles > 1:
        features["first_hour_direction"] = 1 if closes[first_hour_candles - 1] > opens[0] else -1
        features["first_hour_change_pct"] = (closes[first_hour_candles - 1] - opens[0]) / opens[0] * 100
    else:
        features["first_hour_direction"] = 0
        features["first_hour_change_pct"] = 0

    # Simple volume profile: volume at price levels
    if volumes.sum() > 0:
        n_levels = 10
        price_levels = np.linspace(day_low, day_high, n_levels + 1)
        vol_profile = np.zeros(n_levels)
        for i in range(len(closes)):
            for lvl in range(n_levels):
                if price_levels[lvl] <= closes[i] <= price_levels[lvl + 1]:
                    vol_profile[lvl] += volumes[i]
                    break
        total_vol = vol_profile.sum()
        features["volume_profile"] = vol_profile / total_vol if total_vol > 0 else vol_profile
    else:
        features["volume_profile"] = np.ones(10) / 10

    return features


def extract_all_day_features(df: pd.DataFrame) -> list[dict]:
    """Extract features for all trading days in the dataset."""
    days = split_into_days(df)
    sorted_dates = sorted(days.keys())

    all_features = []
    for i, date in enumerate(sorted_dates):
        prev_day = days[sorted_dates[i - 1]] if i > 0 else None
        features = extract_day_features(days[date], prev_day)
        all_features.append(features)

    return all_features


def detect_today_features(
    all_features: list[dict],
    reference_date: str,
) -> dict | None:
    """
    Detect today's (partial) day data from the feature list.
    "Today" = the day immediately after the reference_date in the dataset.
    Returns None if no such day exists or if it has <2 candles.
    """
    for i, f in enumerate(all_features):
        if f["date"] == reference_date:
            if i + 1 < len(all_features):
                today = all_features[i + 1]
                if today["num_candles"] >= 2:
                    return today
            return None
    return None


def compute_moving_averages(df: pd.DataFrame, windows: list[int] = [20, 50, 200]) -> dict[str, pd.Series]:
    """Compute daily moving averages from intraday data."""
    # Resample to daily
    daily = df["close"].resample("D").last().dropna()

    mas = {}
    for w in windows:
        if len(daily) >= w:
            mas[f"sma_{w}"] = daily.rolling(w).mean()

    return mas


def get_ma_context(day_features: dict, mas: dict[str, pd.Series]) -> dict:
    """Determine market context relative to moving averages."""
    date = day_features["date"]
    close = day_features["close"]

    context = {}
    for ma_name, ma_series in mas.items():
        if date in ma_series.index:
            ma_val = ma_series[date]
            if pd.notna(ma_val):
                context[f"above_{ma_name}"] = close > ma_val
                context[f"distance_{ma_name}_pct"] = (close - ma_val) / ma_val * 100

    return context
