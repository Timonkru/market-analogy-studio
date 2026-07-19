# Market Analogy Studio

**Der heutige Handelstag gegen dreizehn Jahre echter Marktdaten.**
Kein Signalgenerator — ein Werkzeug, das zeigt, wie Tage wie dieser
historisch weiterliefen.

Lokale Desktop-Anwendung: FastAPI-Backend + React-Oberfläche, Daten und
Auswertung bleiben auf dem eigenen Rechner.

![Heute](docs/screenshots/01-heute.png)

---

## Ein Korpus, vier Zugänge, eine Ergebnis-Sprache

Dieselben Handelstage lassen sich auf vier Arten befragen. Egal welcher Weg:
Es erscheinen dieselben Tageskarten, dieselbe Detailansicht mit Vortag und
Folgetag, dieselbe Ausgangsstatistik.

| Zugang | Frage |
|---|---|
| **Heute** | „Welcher Tag der Historie überschneidet sich am stärksten mit heute?" |
| **Setup-Suche** | „Alle Tage mit Bedingung X und Y?" |
| **Atlas** | „Zeig mir alle Whipsaw-Tage." |
| **Training** | „Wie gut ist mein Auge wirklich?" |

### Setup-Suche — Regel-Kohorten

Anker wählen (EU 1st 15min, US 2nd, …), Eigenschaften ankreuzen, dazu Gap,
Wochentag, Archetyp und Events. Ergebnis ist eine testbare Kohorte mit
Folgetag-Projektion und Konditional-Tabellen.

![Setup-Suche](docs/screenshots/02-setup-suche.png)

### Atlas — Archetypen-Galerie

Trend, V-Reversal, Whipsaw, Chop — klassifiziert über Pfad-Effizienz,
Schlusskurs-Lage, Range zur ATR, Timing der Extreme und Doppel-Break.
Sortiert nach Typikalität, die klarsten Fälle zuerst, mit Basisraten.

![Atlas](docs/screenshots/03-atlas.png)

### Training — das Auge messen

Zufälliger historischer Tag, verdeckt ab der 2. oder 7. Kerze. Long, Short
oder Chop? Aufgelöst wird gegen eine mechanische Definition des
Tagesausgangs — und ausgewertet gegen die **Basisrate**, nicht gegen 50 %.

![Training](docs/screenshots/05-training-aufloesung.png)

---

## Installation

Voraussetzungen: **Python 3.10+** und **Node 18+**.

```bash
git clone https://github.com/Timonkru/market-analogy-studio.git
cd market-analogy-studio

pip install -r backend/requirements.txt
npm --prefix frontend install
```

### Daten besorgen

Das Repo enthält **keine Kursdaten** — die musst du selbst beziehen. Erwartet
werden Parquet-Dateien unter `DATA_DIR`:

```
data/processed/{MARKT}_5min.parquet
data/processed/{MARKT}_15min.parquet
```

Jede Datei: DatetimeIndex (tz-aware, UTC) und die Spalten
`open, high, low, close, volume`. Quelle ist beliebig — im Original stammen
die Daten von Dukascopy. Den Pfad setzt du in `backend/.env`:

```
DATA_DIR=C:/pfad/zu/deinen/daten
```

Die Tages-Features (`data/features/{MARKT}_daily.parquet`) baut das Backend
beim ersten Zugriff auf einen Markt selbst — das dauert einmalig
20–40 Sekunden pro Markt, danach läuft es aus dem Cache.

### Starten

```bash
./dev.bat          # Windows: startet Backend (:8020) und UI (:5173)
```

Oder von Hand:

```bash
cd backend && python -m uvicorn main:app --port 8020
npm --prefix frontend run dev
```

---

## Unterstützte Märkte

Indizes DAX · FTSE · NQ · DOW · HK50 · JPN225 —
Forex EURUSD · GBPUSD · USDJPY · AUDUSD · USDCHF · USDCAD —
Rohstoffe GOLD · SILVER · COPPER · OIL

Sessions, Overnight-Ranges und Anker-Kerzen sind je Markt in **lokaler
Handelszeit** definiert (`backend/engine/feature_extractor.py`), nicht
pauschal in UTC. Eigene Märkte ergänzt man dort plus in
`backend/engine/setup_search.py`.

---

## Haltung

- **Jede Zahl ist gerechnet, keine ist dekorativ.** Kleine Stichproben werden
  als nicht belastbar markiert, Statistiken tragen ihr n.
- **Benchmarks stehen daneben.** Eine Trefferquote ohne Basisrate ist wertlos.
- **Keine Prognose-Sprache.** „X von Y Tagen endeten so" — nie „der Markt wird".

## Ehrliche Vorbehalte

- **Archetyp-Schwellen sind heuristisch** und auf Index-Cash-Sessions
  kalibriert (DAX/FTSE/NQ/DOW). Auf FX, Metallen und Asien laufen sie
  unverändert mit — ungeprüft, ob sie dort sinnvoll trennen.
- **Drei Tages-Definitionen nebeneinander:** Session (Feature-Extraktor),
  Kalendertag (Ähnlichkeits-Preprocessor) und `MARKET_SESSION`
  (Suche/Training). Dadurch weichen „Tages-%" und Basisraten je nach Ansicht
  ab. Vereinheitlichung steht aus.
- **Die Test-Wahrheit im Training** ist EINE mechanische Definition von „wie
  endete der Tag" — kein Setup-R, kein Backtest-Ergebnis.
- **Ähnlichkeit ist deskriptiv.** Dass historische Tage ähnlich aussahen,
  sagt nichts über künftige Kurse.

Dies ist ein Kontext-Werkzeug, kein Signal-Generator und keine
Anlageberatung.

---

## Lizenz

[AGPL-3.0](LICENSE) — frei nutzbar, veränderbar und weitergebbar; wer eine
veränderte Fassung verbreitet oder als Dienst anbietet, muss den Quelltext
ebenfalls offenlegen. Für abweichende (kommerzielle) Lizenzierung:
[kruegeralgorithms.com](https://trading-website-five-lime.vercel.app).
