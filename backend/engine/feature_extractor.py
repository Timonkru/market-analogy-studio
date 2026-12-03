"""
Daily feature extraction for the setup-search engine.

Per market, extracts one row per trading day with all anchor-candle properties
the strategy uses (EU/US opening candles 5/15min, Gold session candles 01:45/14:15,
FX 08:15, ONR levels, prev-day H/L, etc.) so filter queries become a pandas mask.

Output: data/features/{market}_daily.parquet
"""
import argparse
import os
import sys
from pathlib import Path
import pandas as pd
import numpy as np

# Import calendar service for event tagging
sys.path.insert(0, str(Path(__file__).parent))
try:
    from archetype import day_metrics, classify_day, typicality
except ImportError:
    day_metrics = None

# Import via the package when available: the router reads progress from
# engine.build_progress, and a plain `import build_progress` here would create
# a SECOND module object with its own empty state (double-import trap).
try:
    from engine import build_progress
except ImportError:
    import build_progress

try:
    from calendar_service import load_event_calendar, get_events_for_date, get_nearby_events, create_sample_calendar
except ImportError:
    # Fallback if import fails
    load_event_calendar = lambda: pd.DataFrame()
    get_events_for_date = lambda *args: []
    get_nearby_events = lambda *args: {}
    create_sample_calendar = lambda: pd.DataFrame()

ROOT = Path(__file__).parent.parent
# DATA_DIR env = shared data folder (studio convention, like data_loader
# and setup_search); fallback: backend/data
_DATA_BASE = Path(os.getenv('DATA_DIR', str(ROOT / 'data')))
DATA_DIR = _DATA_BASE / 'processed'
OUT_DIR = _DATA_BASE / 'features'
OUT_DIR.mkdir(exist_ok=True, parents=True)

# Per-market config:
#   tz             — primary tz (used for trading-day grouping + ONR window)
#   anchors        — which anchor sets to extract: 'eu', 'us', 'gold', 'fx'
#   session_close  — local time of session close (for day_close + ONR window end)
#   onr_prev       — local time of prev-day session-close (ONR window start)
#   onr_today      — local time of today's session-open  (ONR window end)
#   eu_open        — only needed if 'eu' in anchors
MARKET_CFG = {
    'DAX':    dict(tz='Europe/Berlin',     anchors=['eu', 'us'],       eu_open=(9, 0),
                   session_close=(17, 30), onr_prev=(17, 30), onr_today=(9, 0)),
    'FTSE':   dict(tz='Europe/London',     anchors=['eu', 'us'],       eu_open=(8, 0),
                   session_close=(16, 30), onr_prev=(16, 30), onr_today=(8, 0)),
    'NQ':     dict(tz='America/New_York',  anchors=['eu', 'us'],       eu_open=(9, 0),
                   session_close=(16, 0),  onr_prev=(16, 0),  onr_today=(9, 30)),
    'DOW':    dict(tz='America/New_York',  anchors=['eu', 'us'],       eu_open=(9, 0),
                   session_close=(16, 0),  onr_prev=(16, 0),  onr_today=(9, 30)),
    'GOLD':   dict(tz='America/New_York',  anchors=['eu', 'us', 'gold'], eu_open=(9, 0),
                   session_close=(16, 0),  onr_prev=(16, 0),  onr_today=(9, 30)),
    # HK50 — all times in Berlin tz per user spec.
    # ONR: 08:00 → 20:45 Berlin of PREV day (covers EU+US session that drives HK pre-open).
    # 1st 15m bar: 03:15 Berlin, 2nd ("breakout"): 03:30 Berlin.
    'HK50':   dict(tz='Europe/Berlin',      anchors=['hk'],
                   session_close=(10, 30),  # HK day session ~ends Berlin 10:30
                   onr_prev=(8, 0), onr_today=(20, 45), onr_end_offset=-1,
                   trading_day_open=(3, 15)),  # 1st 15m bar at Berlin 03:15
    # Nikkei trades 09:00–15:00 Tokyo (= 01:00–07:00 Berlin winter).
    # Pine ONR session "0730-0059" Berlin.  Anchor: Tokyo 09:00 (15m) and 08:50 (10m).
    'JPN225': dict(tz='Asia/Tokyo',         anchors=['jpn'],
                   session_close=(15, 0),  onr_prev=(15, 0),  onr_today=(9, 0)),
    # Silver / Copper / Oil — share US-style ONR (NY-driven activity)
    'SILVER': dict(tz='America/New_York',   anchors=['eu', 'us'],      eu_open=(9, 0),
                   session_close=(16, 0),  onr_prev=(16, 0),  onr_today=(9, 30)),
    'COPPER': dict(tz='America/New_York',   anchors=['eu', 'us'],      eu_open=(9, 0),
                   session_close=(16, 0),  onr_prev=(16, 0),  onr_today=(9, 30)),
    'OIL':    dict(tz='America/New_York',   anchors=['eu', 'us'],      eu_open=(9, 0),
                   session_close=(16, 0),  onr_prev=(16, 0),  onr_today=(9, 30)),
    'EURUSD': dict(tz='Europe/Berlin',     anchors=['eu', 'us', 'fx'], eu_open=(9, 0),
                   session_close=(17, 30), onr_prev=(17, 30), onr_today=(9, 0)),
    'GBPUSD': dict(tz='Europe/London',     anchors=['eu', 'us', 'fx'], eu_open=(8, 0),
                   session_close=(16, 30), onr_prev=(16, 30), onr_today=(8, 0)),
    'USDJPY': dict(tz='Europe/Berlin',     anchors=['eu', 'us', 'fx'], eu_open=(9, 0),
                   session_close=(17, 30), onr_prev=(17, 30), onr_today=(9, 0)),
    'AUDUSD': dict(tz='Europe/Berlin',     anchors=['eu', 'us', 'fx'], eu_open=(9, 0),
                   session_close=(17, 30), onr_prev=(17, 30), onr_today=(9, 0)),
    'USDCAD': dict(tz='Europe/Berlin',     anchors=['eu', 'us', 'fx'], eu_open=(9, 0),
                   session_close=(17, 30), onr_prev=(17, 30), onr_today=(9, 0)),
    'USDCHF': dict(tz='Europe/Berlin',     anchors=['eu', 'us', 'fx'], eu_open=(9, 0),
                   session_close=(17, 30), onr_prev=(17, 30), onr_today=(9, 0)),
}

GOLD_TZ = 'Europe/Berlin'  # gold-specific anchors are defined in Berlin time
FX_TZ = 'Europe/Berlin'    # FX 08:15 anchor in Berlin time


# ─────────────────────────────────────────────────────────────────────────────
# helpers
# ─────────────────────────────────────────────────────────────────────────────
def candle_feats(bar, prefix):
    """Extract shape features from a single OHLCV row (or None if missing)."""
    if bar is None:
        return {f'{prefix}_missing': True}
    o, h, l, c, v = bar['open'], bar['high'], bar['low'], bar['close'], bar['volume']
    rng = h - l
    body = abs(c - o)
    vol_avg = bar.get('vol_avg') if hasattr(bar, 'get') else None
    return {
        f'{prefix}_missing': False,
        f'{prefix}_o': float(o), f'{prefix}_h': float(h), f'{prefix}_l': float(l), f'{prefix}_c': float(c),
        f'{prefix}_range': float(rng),
        f'{prefix}_body_ratio': float(body / rng) if rng > 0 else 0.0,
        f'{prefix}_bullish': bool(c > o),
        f'{prefix}_bearish': bool(c < o),
        f'{prefix}_close_pos': float((c - l) / rng) if rng > 0 else 0.5,
        f'{prefix}_top_wick': float((h - max(o, c)) / rng) if rng > 0 else 0.0,
        f'{prefix}_bot_wick': float((min(o, c) - l) / rng) if rng > 0 else 0.0,
        f'{prefix}_vol': float(v),
        f'{prefix}_vol_ratio': float(v / vol_avg) if (vol_avg is not None and vol_avg > 0) else np.nan,
    }


def _window(df, t0, t1):
    """Slice [t0, t1) via searchsorted on the sorted index.

    The old boolean masks scanned the FULL 13-year frame for every single day
    (3 masks x ~3500 days x 350-880k rows ~ billions of comparisons) — that
    was the 26-minute DOW build Timon hit on 2026-07-23. searchsorted is
    O(log n) per boundary; the build drops to the actual per-day work.
    """
    i0 = df.index.searchsorted(t0, side='left')
    i1 = df.index.searchsorted(t1, side='left')
    return df.iloc[i0:i1]


def get_bar(df, ts):
    if ts is None or pd.isna(ts):
        return None
    try:
        if ts in df.index:
            return df.loc[ts]
    except (KeyError, TypeError):
        pass
    return None


def localize(date, hour, minute, tz):
    if date is None:
        return pd.NaT
    naive = pd.Timestamp(f'{date} {hour:02d}:{minute:02d}:00')
    try:
        return naive.tz_localize(tz, ambiguous='NaT', nonexistent='NaT')
    except Exception:
        return pd.NaT


# ─────────────────────────────────────────────────────────────────────────────
# anchor-set extractors
# ─────────────────────────────────────────────────────────────────────────────
EU_ANCHORS_5M = [('eu1_5m', 0), ('eu2_5m', 5), ('eu4_5m', 15)]   # offsets in min from eu_open
EU_ANCHORS_15M = [('eu1_15m', 0), ('eu2_15m', 15), ('eu7_15m', 90)]

US_ANCHORS_5M = [('us1_5m', 9, 30), ('us2_5m', 9, 35), ('us4_5m', 9, 45)]
US_ANCHORS_15M = [('us1_15m', 9, 30), ('us2_15m', 9, 45), ('us7_15m', 11, 0)]

GOLD_ANCHORS_15M = [('gold01_15m', 1, 45), ('gold14_15m', 14, 15)]   # Berlin time
FX_ANCHOR_15M = [('fx_15m', 8, 15)]                                  # Berlin time

# HK50 anchors — defined in BERLIN time per user spec.
# 1st 15min: 03:15, 2nd ("breakout"): 03:30, 7th: 04:45.
HK_ANCHORS_5M  = [('hk1_5m',  3, 15), ('hk2_5m',  3, 20), ('hk4_5m',  3, 30)]
HK_ANCHORS_15M = [('hk1_15m', 3, 15), ('hk2_15m', 3, 30), ('hk7_15m', 4, 45)]

# JPN225 anchors at Tokyo open (09:00 Tokyo) + the 08:50 pre-open candle from Pine
JPN_ANCHORS_5M  = [('jpn1_5m',  9, 0), ('jpn2_5m',  9, 5), ('jpn4_5m',  9, 15)]
JPN_ANCHORS_15M = [('jpn1_15m', 9, 0), ('jpn2_15m', 9, 15), ('jpn7_15m', 10, 30)]
JPN_PRE_15M     = [('jpn0850_15m', 8, 50)]  # Pine "JPN225 00:50" Berlin = Tokyo 08:50


def extract_eu(date, df5_tz, df15_tz, eu_open):
    feats = {}
    eu_h, eu_m = eu_open
    tz = df15_tz.index.tz
    for label, offset in EU_ANCHORS_5M:
        ts = localize(date, eu_h, eu_m + offset, tz)
        feats.update(candle_feats(get_bar(df5_tz, ts), label))
    for label, offset in EU_ANCHORS_15M:
        h_off, m_off = divmod(offset, 60)
        ts = localize(date, eu_h + h_off, eu_m + m_off, tz)
        feats.update(candle_feats(get_bar(df15_tz, ts), label))
    return feats


def extract_us(date, df5_us_tz, df15_us_tz):
    feats = {}
    tz = df15_us_tz.index.tz
    for label, h, m in US_ANCHORS_5M:
        feats.update(candle_feats(get_bar(df5_us_tz, localize(date, h, m, tz)), label))
    for label, h, m in US_ANCHORS_15M:
        feats.update(candle_feats(get_bar(df15_us_tz, localize(date, h, m, tz)), label))
    return feats


def extract_gold(date, df15_berlin_tz):
    feats = {}
    tz = df15_berlin_tz.index.tz
    for label, h, m in GOLD_ANCHORS_15M:
        feats.update(candle_feats(get_bar(df15_berlin_tz, localize(date, h, m, tz)), label))
    return feats


def extract_fx(date, df15_berlin_tz):
    feats = {}
    tz = df15_berlin_tz.index.tz
    for label, h, m in FX_ANCHOR_15M:
        feats.update(candle_feats(get_bar(df15_berlin_tz, localize(date, h, m, tz)), label))
    return feats


def extract_hk(date, df5_hk_tz, df15_hk_tz):
    feats = {}
    tz = df15_hk_tz.index.tz
    for label, h, m in HK_ANCHORS_5M:
        feats.update(candle_feats(get_bar(df5_hk_tz, localize(date, h, m, tz)), label))
    for label, h, m in HK_ANCHORS_15M:
        feats.update(candle_feats(get_bar(df15_hk_tz, localize(date, h, m, tz)), label))
    return feats


def extract_jpn(date, df5_tokyo_tz, df15_tokyo_tz):
    feats = {}
    tz = df15_tokyo_tz.index.tz
    for label, h, m in JPN_ANCHORS_5M:
        feats.update(candle_feats(get_bar(df5_tokyo_tz, localize(date, h, m, tz)), label))
    for label, h, m in JPN_ANCHORS_15M:
        feats.update(candle_feats(get_bar(df15_tokyo_tz, localize(date, h, m, tz)), label))
    for label, h, m in JPN_PRE_15M:
        feats.update(candle_feats(get_bar(df15_tokyo_tz, localize(date, h, m, tz)), label))
    return feats


def extract_session_levels(date, prev_date, df15_main, cfg):
    """ONR (prev session-close → today session-open) and day-session OHLC.
    Includes Gap Up/Down detection and prev_day info.

    onr_end_offset: 0 (default) means onr_today is on `date`; -1 means it's on `prev_date`
    (i.e. ONR window contained entirely in the previous calendar day in market tz).
    """
    feats = {}
    tz = df15_main.index.tz

    # ONR window
    onr_start = localize(prev_date, *cfg['onr_prev'], tz)
    end_offset = cfg.get('onr_end_offset', 0)
    onr_end_date = prev_date if end_offset == -1 else date
    onr_end = localize(onr_end_date, *cfg['onr_today'], tz)
    if not pd.isna(onr_start) and not pd.isna(onr_end):
        onr = _window(df15_main, onr_start, onr_end)
        if len(onr) > 0:
            feats['onr_high'] = float(onr['high'].max())
            feats['onr_low'] = float(onr['low'].min())
            feats['onr_range'] = feats['onr_high'] - feats['onr_low']
            feats['onr_close'] = float(onr.iloc[-1]['close'])

    # Day session: today open → today session_close
    sess_start = localize(date, *cfg['onr_today'], tz)
    sess_end = localize(date, *cfg['session_close'], tz)
    if not pd.isna(sess_start) and not pd.isna(sess_end):
        sess = _window(df15_main, sess_start, sess_end)
        if len(sess) > 0:
            feats['day_open'] = float(sess.iloc[0]['open'])
            feats['day_high'] = float(sess['high'].max())
            feats['day_low'] = float(sess['low'].min())
            feats['day_close'] = float(sess.iloc[-1]['close'])
            feats['day_range'] = feats['day_high'] - feats['day_low']
            feats['day_bullish'] = feats['day_close'] > feats['day_open']

    return feats


# Gap thresholds — ONE source, shown verbatim in the Setup-Search UI (Timon
# 2026-07-23: the definition of "Gap Down" / "Big Gap Down" must be visible).
#   FX pairs barely gap (24/5 trading) → 0.05 %; indices/commodities → 0.10 %.
#   "Big" is a fixed 0.50 % on every market (setup_search.apply_global_filters).
FX_MARKETS = {'EURUSD', 'GBPUSD', 'USDJPY', 'AUDUSD', 'USDCAD', 'USDCHF'}
BIG_GAP_THRESHOLD_PCT = 0.5


def gap_threshold(market: str) -> float:
    return 0.05 if market in FX_MARKETS else 0.10


def compute_gap_features(feats, prev_day_close, market='UNKNOWN'):
    """
    Compute Gap Up/Down based on PREVIOUS DAY-SESSION CLOSE vs TODAY DAY-OPEN.
    Threshold is market-specific because FX has tiny moves vs indices.
    """
    day_open = feats.get('day_open')
    if day_open is None or prev_day_close is None or prev_day_close == 0:
        feats['gap_pct'] = np.nan
        feats['gap_direction'] = 'No Data'
        feats['gap_up'] = False
        feats['gap_down'] = False
        return feats

    gap_pct = (day_open - prev_day_close) / prev_day_close * 100
    feats['gap_pct'] = float(gap_pct)

    threshold = gap_threshold(market)

    if gap_pct > threshold:
        feats['gap_direction'] = 'Gap Up'
        feats['gap_up'] = True
        feats['gap_down'] = False
    elif gap_pct < -threshold:
        feats['gap_direction'] = 'Gap Down'
        feats['gap_up'] = False
        feats['gap_down'] = True
    else:
        feats['gap_direction'] = 'No Gap'
        feats['gap_up'] = False
        feats['gap_down'] = False
    return feats


def add_derived(feats, anchor_prefixes):
    """Cross-anchor derived features: vs ONR, inside-bar."""
    onr_h = feats.get('onr_high')
    onr_l = feats.get('onr_low')
    if onr_h is not None and onr_l is not None:
        for prefix in anchor_prefixes:
            c = feats.get(f'{prefix}_c')
            if c is None:
                continue
            feats[f'{prefix}_close_above_onr'] = c > onr_h
            feats[f'{prefix}_close_below_onr'] = c < onr_l
            feats[f'{prefix}_close_inside_onr'] = onr_l <= c <= onr_h

        if feats.get('day_close') is not None:
            feats['day_close_above_onr'] = feats['day_close'] > onr_h
            feats['day_close_below_onr'] = feats['day_close'] < onr_l
            feats['day_close_inside_onr'] = onr_l <= feats['day_close'] <= onr_h

    # Inside Bar: 2nd inside 1st (15m, EU)
    for outer, inner in [('eu1_15m', 'eu2_15m'), ('eu2_15m', 'eu7_15m'),
                          ('us1_15m', 'us2_15m'), ('us2_15m', 'us7_15m')]:
        oh, ol = feats.get(f'{outer}_h'), feats.get(f'{outer}_l')
        ih, il = feats.get(f'{inner}_h'), feats.get(f'{inner}_l')
        if all(x is not None for x in [oh, ol, ih, il]):
            feats[f'{inner}_inside'] = (ih < oh) and (il > ol)
    return feats


def add_event_features(feats, date, calendar_df):
    """Add economic calendar event tags and nearby event context."""
    date_str = str(date)

    # Today's events
    events = get_events_for_date(calendar_df, date_str) if not calendar_df.empty else []
    feats['events_today'] = '|'.join(events) if events else 'None'

    # Individual event flags (FOMC, NFP, CPI, etc.)
    event_flags = {'FOMC', 'NFP', 'CPI', 'PPI', 'ECB', 'BOE', 'BOJ',
                   'ISM_MFG', 'ISM_SERVICES', 'OPEX', 'EARNINGS', 'JOBLESS'}
    for evt in event_flags:
        feats[f'event_{evt.lower()}'] = evt in events

    # Nearby events (within 5 days)
    nearby = get_nearby_events(calendar_df, date_str, window_days=5) if not calendar_df.empty else {}
    feats['prev_event'] = nearby.get('prev_event', 'None')
    feats['prev_event_days'] = nearby.get('prev_days', 999)
    feats['next_event'] = nearby.get('next_event', 'None')
    feats['next_event_days'] = nearby.get('next_days', 999)

    return feats


def build_features(market):
    cfg = MARKET_CFG.get(market)
    if cfg is None:
        raise ValueError(f'Unknown market {market}')

    p5 = DATA_DIR / f'{market}_5min.parquet'
    p15 = DATA_DIR / f'{market}_15min.parquet'
    if not p5.exists() or not p15.exists():
        raise FileNotFoundError(f'Missing parquet for {market}')

    df5 = pd.read_parquet(p5).sort_index()
    df15 = pd.read_parquet(p15).sort_index()

    # Load economic calendar (sample calendar if no custom one exists)
    calendar_df = load_event_calendar()
    if calendar_df.empty:
        print(f'[{market}] Loading default economic calendar...')
        calendar_df = create_sample_calendar()

    # Pre-compute tz-converted views per anchor set
    df5_main = df5.tz_convert(cfg['tz']).copy()
    df15_main = df15.tz_convert(cfg['tz']).copy()
    df5_main['vol_avg'] = df5_main['volume'].rolling(20, min_periods=1).mean()
    df15_main['vol_avg'] = df15_main['volume'].rolling(20, min_periods=1).mean()

    df5_us = df5.tz_convert('America/New_York').copy() if 'us' in cfg['anchors'] else None
    df15_us = df15.tz_convert('America/New_York').copy() if 'us' in cfg['anchors'] else None
    if df5_us is not None:
        df5_us['vol_avg'] = df5_us['volume'].rolling(20, min_periods=1).mean()
        df15_us['vol_avg'] = df15_us['volume'].rolling(20, min_periods=1).mean()

    df15_berlin = df15.tz_convert(GOLD_TZ).copy() if ('gold' in cfg['anchors'] or 'fx' in cfg['anchors']) else None
    if df15_berlin is not None:
        df15_berlin['vol_avg'] = df15_berlin['volume'].rolling(20, min_periods=1).mean()

    # EU anchors are ALWAYS in EU wall-clock time (Berlin, or London for the
    # London markets) — independent of the market's primary tz. Without this,
    # cross-zone markets like NQ/DOW/GOLD (primary tz America/New_York) would
    # read "09:00" as 09:00 New York (= 15:00 Berlin) instead of the EU open.
    if 'eu' in cfg['anchors']:
        eu_tz = 'Europe/London' if market in ('FTSE', 'GBPUSD') else 'Europe/Berlin'
        df5_eu = df5.tz_convert(eu_tz).copy()
        df15_eu = df15.tz_convert(eu_tz).copy()
        df5_eu['vol_avg'] = df5_eu['volume'].rolling(20, min_periods=1).mean()
        df15_eu['vol_avg'] = df15_eu['volume'].rolling(20, min_periods=1).mean()
    else:
        df5_eu = df15_eu = None

    # HK anchors are now in Berlin tz (per user spec) — reuse df5_main / df15_main
    # which are already in cfg['tz'] (= Europe/Berlin for HK50)
    df5_hk = df5_main if 'hk' in cfg['anchors'] else None
    df15_hk = df15_main if 'hk' in cfg['anchors'] else None

    df5_tokyo = df5.tz_convert('Asia/Tokyo').copy() if 'jpn' in cfg['anchors'] else None
    df15_tokyo = df15.tz_convert('Asia/Tokyo').copy() if 'jpn' in cfg['anchors'] else None
    if df5_tokyo is not None:
        df5_tokyo['vol_avg'] = df5_tokyo['volume'].rolling(20, min_periods=1).mean()
        df15_tokyo['vol_avg'] = df15_tokyo['volume'].rolling(20, min_periods=1).mean()

    # Trading days = unique dates of session-open bars in main tz.
    # If onr_end_offset is -1 (ONR ends prev day), use trading_day_open instead.
    open_h, open_m = cfg.get('trading_day_open', cfg['onr_today'])
    opens = df15_main[(df15_main.index.hour == open_h) & (df15_main.index.minute == open_m)]
    trading_dates = sorted(set(d.date() for d in opens.index))
    print(f'[{market}] {len(trading_dates)} trading days from {trading_dates[0]} to {trading_dates[-1]}', flush=True)

    # Report progress so the UI can show a real bar + ETA during the cold
    # build instead of a blank pane (Timon 2026-07-23).
    build_progress.start(market, len(trading_dates))

    rows = []
    prev_d = None
    session_ranges = []  # rolling session-range store for the archetype ATR
    anchor_prefixes = []
    if 'eu' in cfg['anchors']:  anchor_prefixes += [a for a, *_ in EU_ANCHORS_5M] + [a for a, *_ in EU_ANCHORS_15M]
    if 'us' in cfg['anchors']:  anchor_prefixes += [a for a, *_ in US_ANCHORS_5M] + [a for a, *_ in US_ANCHORS_15M]
    if 'gold' in cfg['anchors']: anchor_prefixes += [a for a, *_ in GOLD_ANCHORS_15M]
    if 'fx' in cfg['anchors']:  anchor_prefixes += [a for a, *_ in FX_ANCHOR_15M]
    if 'hk' in cfg['anchors']:  anchor_prefixes += [a for a, *_ in HK_ANCHORS_5M] + [a for a, *_ in HK_ANCHORS_15M]
    if 'jpn' in cfg['anchors']: anchor_prefixes += ([a for a, *_ in JPN_ANCHORS_5M]
                                                    + [a for a, *_ in JPN_ANCHORS_15M]
                                                    + [a for a, *_ in JPN_PRE_15M])

    for day_i, d in enumerate(trading_dates):
        if day_i % 20 == 0:
            build_progress.report(market, day_i)
        ds = d.isoformat()
        prev_ds = prev_d.isoformat() if prev_d else None

        feats = {'date': pd.Timestamp(d), 'market': market, 'weekday': d.weekday()}

        if 'eu' in cfg['anchors']:
            feats.update(extract_eu(ds, df5_eu, df15_eu, cfg['eu_open']))
        if 'us' in cfg['anchors']:
            feats.update(extract_us(ds, df5_us, df15_us))
        if 'gold' in cfg['anchors']:
            feats.update(extract_gold(ds, df15_berlin))
        if 'fx' in cfg['anchors']:
            feats.update(extract_fx(ds, df15_berlin))
        if 'hk' in cfg['anchors']:
            feats.update(extract_hk(ds, df5_hk, df15_hk))
        if 'jpn' in cfg['anchors']:
            feats.update(extract_jpn(ds, df5_tokyo, df15_tokyo))

        feats.update(extract_session_levels(ds, prev_ds, df15_main, cfg))

        # Archetype (Tages-Atlas (day atlas) classifier, 1:1 from KasseRL) on session M5.
        # session_ranges is only filled with full sessions (>=48 M5 bars)
        # — identical to the day atlas generator.
        if day_metrics is not None:
            a_open = cfg.get('trading_day_open', cfg['onr_today'])
            s0 = localize(ds, *a_open, df5_main.index.tz)
            s1 = localize(ds, *cfg['session_close'], df5_main.index.tz)
            if not pd.isna(s0) and not pd.isna(s1) and s1 > s0:
                sess5 = _window(df5_main, s0, s1)
                if len(sess5) >= 48:
                    rng = float(sess5['high'].max() - sess5['low'].min())
                    atr = float(np.mean(session_ranges[-20:])) if len(session_ranges) >= 10 else np.nan
                    m = day_metrics(sess5['open'].values, sess5['high'].values,
                                    sess5['low'].values, sess5['close'].values, atr)
                    if rng > 0:
                        session_ranges.append(rng)
                    if m is not None:
                        cat = classify_day(m)
                        feats['archetype'] = cat
                        feats['arch_typicality'] = float(typicality(cat, m))
                        feats['arch_clv'] = float(m['clv'])
                        feats['arch_eff'] = float(m['eff'])
                        feats['arch_rng_atr'] = float(m['rng_atr'])
                        feats['arch_dbl_break'] = bool(m['dbl_break'])

        if prev_d is not None and len(rows) > 0:
            prev = rows[-1]
            feats['prev_day_high'] = prev.get('day_high')
            feats['prev_day_low'] = prev.get('day_low')
            feats['prev_day_close'] = prev.get('day_close')

        # Compute Gap based on prev day-close vs today day-open (market-specific threshold)
        feats = compute_gap_features(feats, feats.get('prev_day_close'), market=market)

        # Add event features (FOMC, NFP, etc.)
        feats = add_event_features(feats, d, calendar_df)

        feats = add_derived(feats, anchor_prefixes)
        rows.append(feats)
        prev_d = d

    out_df = pd.DataFrame(rows).set_index('date')
    out_path = OUT_DIR / f'{market}_daily.parquet'
    # Atomic publish: a rebuild takes ~40s, and readers hit this file
    # concurrently (API handlers run in a threadpool). Writing straight to
    # out_path would expose a truncated parquet for the whole write; writing
    # a temp file and renaming makes the swap instantaneous for readers.
    tmp_path = out_path.with_suffix('.parquet.tmp')
    out_df.to_parquet(tmp_path)
    os.replace(tmp_path, out_path)
    # Success path; the failure path is cleared by the caller's finally
    # (_ensure_features_built) so the UI never shows a bar for a dead build.
    build_progress.finish(market)
    print(f'[{market}] wrote {len(out_df)} rows x {len(out_df.columns)} cols -> {out_path.name}', flush=True)
    return out_df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('markets', nargs='*', default=list(MARKET_CFG.keys()))
    args = ap.parse_args()
    for m in args.markets:
        try:
            build_features(m)
        except Exception as e:
            print(f'[{m}] FAILED: {e}', file=sys.stderr, flush=True)


if __name__ == '__main__':
    main()
