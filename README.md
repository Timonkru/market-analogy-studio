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

## Ausbaustufen

1. **Board-Shell + Datenanbindung** ✓ — Navigation, Heute-Ansicht mit echten
   Markt-/Datenstands-Infos, ehrliche „im Aufbau"-Flächen
2. **Heute-Fluss komplett** — heutiger Zustand (Anker-Kerzen, Gap, Events),
   Auto-Suggest, Zwillings-Karten mit Archetyp-Badges, Detail-Ansicht (Chart)
3. **Ausgang-Statistik + Setup-Suche + Atlas + Training** — einheitliche
   Ergebnis-Grammatik über alle Zugänge, Querverbindungen
4. **Packaging** — pywebview-Hülle + PyInstaller-Installer (ohne
   Python-Voraussetzung), Lizenzschlüssel, Demo-Stufe
5. **Produktseite** auf der Website (Einmalkauf via Merchant of Record)

## Regeln (nicht verhandelbar)

- Jede angezeigte Zahl ist berechnet, nie dekorativ; kleine n tragen Warnung.
- Keine Prognose-Sprache („X von Y Zwillingen endeten so", nie „der Markt wird").
- Ein Farbakzent, echte Charts, keine Stock-Optik.
- Kein Feature vortäuschen: Nicht-Gebautes ist sichtbar „im Aufbau",
  „Get AI Context" bleibt ausgegraut bis Credits existieren.
