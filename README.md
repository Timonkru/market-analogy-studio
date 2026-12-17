# Market Analogy Studio

**Today's trading day against thirteen years of real market data.**
Not a signal generator — a tool that shows how days like this one played out
historically.

A local desktop application: FastAPI backend plus a React interface. Data and
analysis stay on your own machine.

![Today](docs/screenshots/01-today.png)

---

## One corpus, four ways in, one result language

The same trading days can be interrogated four ways. Whichever route you take,
you get the same day cards, the same detail view with previous and next day,
the same outcome statistics.

| Access point | Question |
|---|---|
| **Today** | "Which day in history overlaps most with today?" |
| **Setup Search** | "All days matching condition X and Y?" |
| **Atlas** | "Show me every whipsaw day." |
| **Training** | "How good is my eye, really?" |

### Setup Search — rule-based cohorts

Pick an anchor (EU 1st 15min, US 2nd, …), tick properties, add gap, weekday,
archetype and events. The result is a testable cohort with a next-day
projection and conditional tables.

![Setup Search](docs/screenshots/02-setup-search.png)

### Atlas — archetype gallery

Trend, V-reversal, whipsaw, chop — classified via path efficiency, close
location, range-to-ATR, timing of the extremes and double break. Sorted by
typicality, clearest cases first, with base rates.

![Atlas](docs/screenshots/03-atlas.png)

### Training — measure your eye

A random historical day, hidden from the 2nd or 7th candle on. Long, short or
chop? Resolution runs against a mechanical definition of the day's outcome —
and is scored against the **base rate**, not against 50 %.

![Training](docs/screenshots/05-training-reveal.png)

---

## Installation

Requirements: **Python 3.10+** and **Node 18+**.

```bash
git clone https://github.com/Timonkru/market-analogy-studio.git
cd market-analogy-studio

pip install -r backend/requirements.txt
npm --prefix frontend install
```

### Bring your own data

This repository contains **no price data** — you supply it. Expected are
parquet files under `DATA_DIR`:

```
data/processed/{MARKET}_5min.parquet
data/processed/{MARKET}_15min.parquet
```

Each file needs a tz-aware `DatetimeIndex` (UTC) and the columns
`open, high, low, close, volume`. The source is up to you; the original uses
Dukascopy. Point the backend at your directory in `backend/.env`:

```
DATA_DIR=C:/path/to/your/data
```

Daily features (`data/features/{MARKET}_daily.parquet`) are built by the
backend on first access to a market — that takes 20–40 seconds per market
once, then it serves from cache.

### Run

```bash
./dev.bat          # Windows: starts backend (:8020) and UI (:5173)
```

Or manually:

```bash
cd backend && python -m uvicorn main:app --port 8020
npm --prefix frontend run dev
```

---

## Supported markets

Indices DAX · FTSE · NQ · DOW · HK50 · JPN225 —
Forex EURUSD · GBPUSD · USDJPY · AUDUSD · USDCHF · USDCAD —
Commodities GOLD · SILVER · COPPER · OIL

Sessions, overnight ranges and anchor candles are defined per market in
**local trading time** (`backend/engine/feature_extractor.py`), not blanket
UTC. To add your own market, extend that file plus
`backend/engine/setup_search.py`.

---

## Principles

- **Every number is computed, none is decorative.** Small samples are flagged
  as unreliable; statistics carry their n.
- **Benchmarks sit next to the numbers.** A hit rate without a base rate is
  worthless.
- **No forecast language.** "X of Y days ended this way" — never "the market
  will".

## Honest caveats

- **Archetype thresholds are heuristic** and calibrated on index cash sessions
  (DAX/FTSE/NQ/DOW). They run unchanged on FX, metals and Asian indices —
  untested whether they separate meaningfully there.
- **One day definition for the numbers, a wider window for the charts.** Open,
  Close, Day % and Gap in Today, Setup Search and the Atlas refer to the cash
  session of the daily features (e.g. DAX 09:00–17:30 local time). The charts
  show the whole tradable day (`MARKET_SESSION`, DAX until 22:00) and mark
  that close. Not unified yet: the day-shape comparison in Today runs on
  UTC-calendar-day candle arrays, "rest of the day" is measured to the end of
  the chart window, and the older next-day analysis endpoint still reports the
  array-based day %. Base rates can therefore still differ between views.
- **The training ground truth** is ONE mechanical definition of "how the day
  ended" — not a setup R-multiple, not a backtest result.
- **Similarity is descriptive.** That historical days looked alike says
  nothing about future prices.

This is a context tool, not a signal generator, and not investment advice.

---

## License

[AGPL-3.0](LICENSE) — free to use, modify and redistribute; anyone
distributing a modified version or offering it as a service must publish
their source as well. For different (commercial) licensing:
[kruegeralgorithms.com](https://trading-website-five-lime.vercel.app).
