"""
Atlas-Router — Archetyp-Galerie (Zugang 3 der UI_SPEC).

GET /atlas/gallery?market=DAX&archetype=TREND_UP&limit=24&offset=0
Liefert die Tage einer Archetyp-Kategorie, sortiert nach Typikalität
(klarste Fälle zuerst, wie im KasseRL-Tages-Atlas), inkl. Session-Kerzen
für Mini-Charts und Basisraten über den gesamten Korpus.
"""

import logging

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query

from auth.supabase_jwt import require_pro_access, AuthUser
from engine import setup_search as ss
from engine.archetype import CATS
from schemas.responses import AtlasDay, AtlasResponse, OHLCCandle

logger = logging.getLogger(__name__)

router = APIRouter(tags=["atlas"], prefix="/atlas")


@router.get("/gallery", response_model=AtlasResponse)
async def gallery(
    market: str = Query(..., description="Markt-ID, z. B. DAX"),
    archetype: str = Query(..., description="TREND_UP | TREND_DOWN | V_REV_UP | V_REV_DOWN | WHIPSAW | CHOP | NORMAL"),
    limit: int = Query(24, ge=1, le=100),
    offset: int = Query(0, ge=0),
    timeframe: str = Query("15min", description="'15min' oder '5min'"),
    user: AuthUser = Depends(require_pro_access),
):
    if archetype not in CATS:
        raise HTTPException(status_code=422, detail=f"Unbekannter Archetyp: {archetype}")
    try:
        df = ss.load_daily_features(market)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"Keine Daily-Features für {market}")
    if "archetype" not in df.columns:
        raise HTTPException(
            status_code=409,
            detail=f"Features für {market} ohne Archetyp-Spalte — bitte neu bauen",
        )

    classified = df[df["archetype"].notna()]
    counts = {k: int(v) for k, v in classified["archetype"].value_counts().items()}

    cat = classified[classified["archetype"] == archetype]
    cat = cat.sort_values("arch_typicality", ascending=False)
    page = cat.iloc[offset : offset + limit]

    days: list[AtlasDay] = []
    for date, row in page.iterrows():
        date_iso = date.strftime("%Y-%m-%d")
        candles = ss.load_session_candles(market, date_iso, timeframe=timeframe)

        def _f(key: str) -> float | None:
            v = row.get(key)
            if v is None or pd.isna(v):
                return None
            return float(v)

        chg = None
        rng = None
        d_open, d_close = _f("day_open"), _f("day_close")
        d_high, d_low = _f("day_high"), _f("day_low")
        if d_open and d_close:
            chg = (d_close - d_open) / d_open * 100
        if d_open and d_high is not None and d_low is not None:
            rng = (d_high - d_low) / d_open * 100

        gap_dir = row.get("gap_direction")
        events = row.get("events_today")
        days.append(AtlasDay(
            date=date_iso,
            weekday=int(row.get("weekday", 0)),
            archetype=archetype,
            typicality=float(row.get("arch_typicality", 0.0)),
            day_change_pct=chg,
            day_range_pct=rng,
            gap_direction=str(gap_dir) if gap_dir is not None and not pd.isna(gap_dir) else "No Data",
            events_today=str(events) if events is not None and not (isinstance(events, float) and pd.isna(events)) else "None",
            candles=[OHLCCandle(**c) for c in candles],
        ))

    return AtlasResponse(
        market=market,
        archetype=archetype,
        counts=counts,
        n_total=len(classified),
        n_category=len(cat),
        days=days,
        offset=offset,
        limit=limit,
    )
