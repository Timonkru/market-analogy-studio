# Market Analogy Studio

Der Greenfield-Neuaufbau (Beschluss Timon 19.07.2026): Ähnlichkeits-Engine
(DTW), Setup-Suche und Tages-Atlas als **ein** downloadbares Desktop-Produkt
auf **einem Board** — nach `market_analogy-engine/UI_SPEC.md`
(„Ein Korpus, drei Zugänge, eine Ergebnis-Grammatik").

## Starten (jederzeit testbar)

Doppelklick auf **`dev.bat`** — startet Backend (FastAPI, Port 8020) und
Oberfläche (Vite/React, Port 5173) und öffnet den Browser.

Voraussetzungen: Python mit den API-Abhängigkeiten (wie bisher für
`start_api.bat` der Engine), Node/npm (einmalig `npm install` im
`frontend/`-Ordner — ist bereits geschehen).

## Architektur

```
market-analogy-studio/
├── backend/     FastAPI-Kern (übernommen aus market_analogy-engine/api,
│                inkl. Fixes: Dev-Auth-Bypass, DATA_DIR, dotenv-Reihenfolge)
├── frontend/    React/Vite — das Board: [Heute] [Setup-Suche] [Atlas] [Training]
└── dev.bat      Entwicklungsstart per Doppelklick
```

**Daten:** EINE Quelle — `..\market_analogy-engine\data` (per `backend/.env`
`DATA_DIR`), täglich aktualisiert durch den Scheduled Task
`MarketAnalogyEngine-DataUpdate` (werktags 07:15). Die Datenpipeline zieht in
einer späteren Ausbaustufe mit ins Studio um.

## Der Workflow (Timons Konzept, bestätigt 19.07.)

1. **Heute** — schneller Überblick: Welcher Tag überschneidet sich am
   stärksten mit heute? Darunter die zehn ähnlichsten. Mehr nicht.
2. **Setup-Suche** — wenn der Überblick nicht reicht: den Tag genauer
   vergleichen, mit Vorher/Nachher-Kontext wie im normalen Chart.
3. **Atlas** — allgemeines Nachschlagen: Daten studieren, nicht konkrete
   Tage oder Setups.
4. **Training** — das Auge schulen und messen.

## Ausbaustufen

1. **Board-Shell + Datenanbindung** ✓
2. **Heute-Fluss** ✓ — Zustand, Analog-Tage, Ausgang-Statistik
3. **Setup-Suche + Atlas + Archetypen + Querverbindungen** ✓
4. **Training + Interaktion** ✓ — Auge-Trainer mit Basisraten und
   Markt-Statistik, Zoom/Pan, Slideshow-Detail, 15m/5m
5. **Packaging** — pywebview-Hülle + PyInstaller-Installer (ohne
   Python-Voraussetzung), Lizenzschlüssel, Demo-Stufe  ← **als Nächstes**
6. **Verkauf** — Produktseite steht (`/studio` auf der Website, aktuell
   ohne Kaufknopf); es fehlt der Merchant of Record + Lizenzausgabe.
   Dann `FEATURES.studioDownload = true` in der Website setzen.

## Bekannte offene Punkte (ehrlich)

- **Drei Tages-Fenster nebeneinander:** Session (Feature-Extraktor,
  z. B. DAX 09:00–17:30), Kalendertag (Ähnlichkeits-Preprocessor) und
  MARKET_SESSION (09:00–22:00, für Suche/Training). Dadurch weichen
  „Tages-%" und Basisraten je nach Ansicht ab. Vereinheitlichung steht aus.
- **Archetyp-Schwellen** sind auf Index-Cash-Sessions kalibriert
  (DAX/FTSE/NQ/DOW) und laufen unverändert auf FX, Metallen und Asien —
  ungeprüft, ob sie dort sinnvoll trennen.
- **Kaltstart** ~20–40 s pro Markt nach Backend-Start (Feature-Extraktion
  über 13 Jahre), danach ~4 s aus dem Cache. Für das Produkt sollte das
  vorberechnet werden.

## Regeln (nicht verhandelbar)

- Jede angezeigte Zahl ist berechnet, nie dekorativ; kleine n tragen Warnung.
- Keine Prognose-Sprache („X von Y Zwillingen endeten so", nie „der Markt wird").
- Ein Farbakzent, echte Charts, keine Stock-Optik.
- Kein Feature vortäuschen: Nicht-Gebautes ist sichtbar „im Aufbau",
  „Get AI Context" bleibt ausgegraut bis Credits existieren.
