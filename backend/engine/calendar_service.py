"""
Calendar service - economic calendar & event matching.
Loads economic events (FOMC, NFP, CPI etc.) and tags trading days with them.
"""

import json
import os
import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional
import logging

logger = logging.getLogger(__name__)

# DATA_DIR env = shared data folder (studio convention)
CALENDAR_DIR = Path(os.getenv("DATA_DIR", str(Path(__file__).parent.parent / "data"))) / "calendar"

# Major recurring economic events and their typical schedule
KNOWN_EVENTS = {
    # Central Banks & Monetary Policy
    "FOMC": "Federal Reserve Interest Rate Decision",
    "ECB": "European Central Bank Rate Decision",
    "BOE": "Bank of England Rate Decision",
    "BOJ": "Bank of Japan Rate Decision",
    "PBOC": "People's Bank of China Rate Decision",

    # Employment & Jobs (US)
    "NFP": "Non-Farm Payrolls (US Jobs Report)",
    "JOBLESS": "Initial Jobless Claims",
    "CONTINUING": "Continuing Jobless Claims",
    "UNEMPLOYMENT": "Unemployment Rate",

    # Inflation & Prices
    "CPI": "Consumer Price Index",
    "CORE_CPI": "Core Consumer Price Index",
    "PPI": "Producer Price Index",
    "CORE_PPI": "Core Producer Price Index",

    # Manufacturing & Activity
    "ISM_MFG": "ISM Manufacturing PMI",
    "ISM_SERVICES": "ISM Services PMI",
    "PMI": "Purchasing Managers Index",
    "DURABLES": "Durable Goods Orders",
    "CAP_UTIL": "Capacity Utilization",
    "INDUSTRIAL": "Industrial Production",

    # Consumer & Retail
    "RETAIL": "Retail Sales",
    "CORE_RETAIL": "Retail Sales ex-Auto",
    "CONSUMER_SENTIMENT": "Consumer Sentiment (UMich)",
    "CONF_INDEX": "Conference Board Consumer Confidence",

    # Housing & Real Estate
    "HOUSING": "Housing Starts/Existing Home Sales",
    "BUILDING_PERMITS": "Building Permits",
    "MORTGAGE": "Mortgage Applications",
    "HOME_PRICES": "Home Price Index",

    # GDP & Economic Growth
    "GDP": "Gross Domestic Product",
    "ADVANCE_GDP": "GDP (Advance Estimate)",
    "TRADE": "Trade Balance",
    "FACTORY_ORDERS": "Factory Orders",

    # Fed Speakers & Policy
    "FED_SPEAKER": "Federal Reserve Official Speech",
    "FOMC_MINUTES": "FOMC Minutes Release",
    "INFLATION_EXPECTATIONS": "Long-term Inflation Expectations",

    # Market Structure
    "OPEX": "Options Expiration (OPEX)",
    "QUAD_WITCHING": "Quadruple Witching",
    "MONTHLY_OPEX": "Monthly OPEX",
    "QUARTERLY_OPEX": "Quarterly OPEX (Quad Witching)",
    "EARNINGS": "Major Earnings Season",
    "INDEX_REBALANCE": "Index Rebalancing",

    # Global Events
    "BANK_HOLIDAY": "Bank Holiday / No Trading",
    "BREXIT": "Brexit-Related Events",
    "TARIFF": "Tariff Announcements",
    "GEOPOLITICAL": "Geopolitical Event",
}


def load_event_calendar(file_path: Optional[str | Path] = None) -> pd.DataFrame:
    """
    Load economic calendar from CSV.
    Expected format: Date, Event, Impact (High/Medium/Low), Country
    """
    if file_path and Path(file_path).exists():
        df = pd.read_csv(file_path)
        df.columns = [c.strip().lower() for c in df.columns]

        if "date" in df.columns:
            df["date"] = pd.to_datetime(df["date"]).dt.date.astype(str)

        return df

    # Try loading cached calendar
    cache_path = CALENDAR_DIR / "events.json"
    if cache_path.exists():
        with open(cache_path, "r") as f:
            data = json.load(f)
        return pd.DataFrame(data)

    return pd.DataFrame(columns=["date", "event", "impact", "country"])


def save_event_calendar(df: pd.DataFrame):
    """Save event calendar to cache."""
    CALENDAR_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = CALENDAR_DIR / "events.json"
    df.to_json(cache_path, orient="records", indent=2)


def get_events_for_date(calendar_df: pd.DataFrame, date: str) -> list[str]:
    """Get list of event tags for a specific date."""
    if calendar_df.empty:
        return []

    date_str = str(date)
    day_events = calendar_df[calendar_df["date"] == date_str]

    if day_events.empty:
        return []

    events = []
    for _, row in day_events.iterrows():
        event_name = str(row.get("event", "")).upper()

        # Map to known event tags
        for tag, description in KNOWN_EVENTS.items():
            if tag in event_name or any(word in event_name for word in description.upper().split()[:2]):
                events.append(tag)
                break
        else:
            # Use first word as tag if no match
            if event_name:
                events.append(event_name.split()[0][:10])

    return list(set(events))


def _high_impact_sorted(calendar_df: pd.DataFrame) -> pd.DataFrame:
    """High-impact events with a parsed `_dt` column, sorted ascending."""
    high_events = calendar_df[calendar_df["impact"] == "High"].copy()
    high_events["_dt"] = pd.to_datetime(high_events["date"])
    return high_events.sort_values("_dt", ascending=True, kind="stable").reset_index(drop=True)


def get_nearby_events(
    calendar_df: pd.DataFrame,
    date: str,
    window_days: int = 5,
    _high: Optional[pd.DataFrame] = None,
) -> dict:
    """
    Find the last and next High-impact events relative to a date.
    Returns dict with 'prev_event', 'prev_days', 'next_event', 'next_days'.

    `_high` is the prepared frame from _high_impact_sorted. Callers that tag
    many days pass it in: building it per call (filter + copy + date parsing)
    cost 38 s for the 3,600 DAX days on a cold start (measured 2026-12-17).
    """
    if calendar_df.empty:
        return {}

    high_events = _high if _high is not None else _high_impact_sorted(calendar_df)
    if high_events.empty:
        return {}

    ref = pd.to_datetime(date)
    # Sorted ascending: everything before `pos` is <= ref, everything from
    # `pos` on is > ref.
    pos = int(high_events["_dt"].values.searchsorted(ref.to_datetime64(), side="right"))

    result = {}
    if pos > 0:
        row = high_events.iloc[pos - 1]   # last event before or on date
        days_ago = (ref - row["_dt"]).days
        if days_ago <= window_days:
            tag = get_events_for_date(calendar_df, row["date"])
            result["prev_event"] = tag[0] if tag else str(row["event"]).split()[0]
            result["prev_days"] = days_ago
            result["prev_date"] = row["date"]

    if pos < len(high_events):
        row = high_events.iloc[pos]       # next event after date
        days_until = (row["_dt"] - ref).days
        if days_until <= window_days:
            tag = get_events_for_date(calendar_df, row["date"])
            result["next_event"] = tag[0] if tag else str(row["event"]).split()[0]
            result["next_days"] = days_until
            result["next_date"] = row["date"]

    return result


def tag_days_with_events(day_features: list[dict], calendar_df: pd.DataFrame) -> list[dict]:
    """Add event tags and nearby-event context to each day's features."""
    high = _high_impact_sorted(calendar_df) if not calendar_df.empty else None
    # Most days carry no event: skip the frame scan for those.
    event_dates = set(calendar_df["date"].astype(str)) if not calendar_df.empty else set()
    for day in day_features:
        day["events"] = (
            get_events_for_date(calendar_df, day["date"]) if str(day["date"]) in event_dates else []
        )
        day["nearby_events"] = get_nearby_events(calendar_df, day["date"], _high=high)
    return day_features


def detect_opex_days(dates: list[str]) -> list[str]:
    """
    Detect options expiration days (3rd Friday of each month).
    Returns list of dates that are OPEX days.
    """
    opex_dates = []
    for date_str in dates:
        d = pd.to_datetime(date_str)
        # 3rd Friday: weekday 4 (Friday), day between 15-21
        if d.weekday() == 4 and 15 <= d.day <= 21:
            opex_dates.append(date_str)
    return opex_dates


def create_sample_calendar() -> pd.DataFrame:
    """
    Economic calendar with REAL verified dates for major events.
    Sources: Federal Reserve, BLS, ECB official schedules.
    """
    events = []

    def _add(date: str, event: str, impact: str = "High", country: str = "US"):
        events.append({"date": date, "event": event, "impact": impact, "country": country})

    # ===== FOMC Rate Decisions (2nd day = announcement day) =====
    # 2024 — verified from federalreserve.gov
    for d in ["2024-01-31", "2024-03-20", "2024-05-01", "2024-06-12",
              "2024-07-31", "2024-09-18", "2024-11-07", "2024-12-18"]:
        _add(d, "FOMC Rate Decision")
    # 2025 — verified from federalreserve.gov
    for d in ["2025-01-29", "2025-03-19", "2025-05-07", "2025-06-18",
              "2025-07-30", "2025-09-17", "2025-10-29", "2025-12-10"]:
        _add(d, "FOMC Rate Decision")
    # 2026 — verified from federalreserve.gov
    for d in ["2026-01-28", "2026-03-18", "2026-04-29", "2026-06-17",
              "2026-07-29", "2026-09-16", "2026-10-28", "2026-12-09"]:
        _add(d, "FOMC Rate Decision")

    # ===== NFP Non-Farm Payrolls (Employment Situation) =====
    # 2024 — verified from BLS
    for d in ["2024-01-05", "2024-02-02", "2024-03-08", "2024-04-05",
              "2024-05-03", "2024-06-07", "2024-07-05", "2024-08-02",
              "2024-09-06", "2024-10-04", "2024-11-01", "2024-12-06"]:
        _add(d, "NFP Non-Farm Payrolls")
    # 2025 — verified from BLS
    for d in ["2025-01-10", "2025-02-07", "2025-03-07", "2025-04-04",
              "2025-05-02", "2025-06-06", "2025-07-03", "2025-08-01",
              "2025-09-05", "2025-11-20", "2025-12-16"]:
        _add(d, "NFP Non-Farm Payrolls")
    # 2026 — verified from BLS
    for d in ["2026-01-09", "2026-02-06", "2026-03-06", "2026-04-03",
              "2026-05-08", "2026-06-05", "2026-07-02", "2026-08-07",
              "2026-09-04", "2026-10-02", "2026-11-06", "2026-12-04"]:
        _add(d, "NFP Non-Farm Payrolls")

    # ===== CPI Consumer Price Index =====
    # 2024 — verified from BLS
    for d in ["2024-01-11", "2024-02-13", "2024-03-12", "2024-04-10",
              "2024-05-15", "2024-06-12", "2024-07-11", "2024-08-14",
              "2024-09-11", "2024-10-10", "2024-11-13", "2024-12-11"]:
        _add(d, "CPI Consumer Price Index")
    # 2025 — verified from BLS
    for d in ["2025-01-15", "2025-02-12", "2025-03-12", "2025-04-10",
              "2025-05-13", "2025-06-11", "2025-07-11", "2025-08-12",
              "2025-09-10", "2025-10-14", "2025-12-18"]:
        _add(d, "CPI Consumer Price Index")
    # 2026 — verified from BLS
    for d in ["2026-01-13", "2026-02-13", "2026-03-11", "2026-04-14",
              "2026-05-12", "2026-06-10", "2026-07-14", "2026-08-12",
              "2026-09-16", "2026-10-13", "2026-11-12", "2026-12-10"]:
        _add(d, "CPI Consumer Price Index")

    # ===== ECB Rate Decisions =====
    # 2024 — verified from ecb.europa.eu
    for d in ["2024-01-25", "2024-03-07", "2024-04-11", "2024-06-06",
              "2024-07-18", "2024-09-12", "2024-10-17", "2024-12-12"]:
        _add(d, "ECB Rate Decision", "High", "EU")
    # 2025 — verified from ecb.europa.eu
    for d in ["2025-01-30", "2025-03-06", "2025-04-17", "2025-06-05",
              "2025-07-24", "2025-09-11", "2025-10-30", "2025-12-18"]:
        _add(d, "ECB Rate Decision", "High", "EU")
    # 2026 — verified from ecb.europa.eu
    for d in ["2026-02-05", "2026-03-19", "2026-04-30", "2026-06-11",
              "2026-07-23", "2026-09-10", "2026-10-29", "2026-12-17"]:
        _add(d, "ECB Rate Decision", "High", "EU")

    # ===== Initial Jobless Claims (Weekly, Thursdays) =====
    # 2024 — Weekly Thursdays
    for week_start in ["2024-01-01", "2024-01-08", "2024-01-15"]:
        d = pd.to_datetime(week_start)
        while d.weekday() != 3:  # Thursday
            d += timedelta(days=1)
        while d.year == 2024:
            _add(d.strftime("%Y-%m-%d"), "Initial Jobless Claims", "Medium")
            d += timedelta(weeks=1)
    # 2025
    for week_start in ["2025-01-01", "2025-01-08"]:
        d = pd.to_datetime(week_start)
        while d.weekday() != 3:
            d += timedelta(days=1)
        while d.year == 2025:
            _add(d.strftime("%Y-%m-%d"), "Initial Jobless Claims", "Medium")
            d += timedelta(weeks=1)
    # 2026
    for week_start in ["2026-01-01", "2026-01-08"]:
        d = pd.to_datetime(week_start)
        while d.weekday() != 3:
            d += timedelta(days=1)
        while d.year == 2026:
            _add(d.strftime("%Y-%m-%d"), "Initial Jobless Claims", "Medium")
            d += timedelta(weeks=1)

    # ===== ISM Manufacturing PMI (1st Business Day of Month) =====
    for year in [2024, 2025, 2026]:
        for month in range(1, 13):
            d = datetime(year, month, 1)
            while d.weekday() >= 5:  # Skip weekends
                d += timedelta(days=1)
            _add(d.strftime("%Y-%m-%d"), "ISM Manufacturing PMI", "High", "US")

    # ===== Retail Sales (usually 10-15th of month) =====
    for year in [2024, 2025, 2026]:
        for month in range(1, 13):
            d = datetime(year, month, 12)
            while d.weekday() >= 5:
                d += timedelta(days=1)
            _add(d.strftime("%Y-%m-%d"), "Retail Sales", "High", "US")

    # ===== OPEX - Options Expiration (3rd Friday of month) =====
    for year in [2024, 2025, 2026]:
        for month in range(1, 13):
            d = datetime(year, month, 15)
            while d.weekday() != 4:  # Friday
                d += timedelta(days=1)
            # Quarterly = big OPEX (March, June, Sept, Dec)
            label = "OPEX Quadruple Witching" if month in [3, 6, 9, 12] else "OPEX Monthly"
            impact = "High" if month in [3, 6, 9, 12] else "Medium"
            _add(d.strftime("%Y-%m-%d"), label, impact)

    return pd.DataFrame(events)
