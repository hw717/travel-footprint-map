# 旅图 (LvTu) · Travel Footprint Map (v3.0)

<p align="center">
  <img src="./assets/logo.svg" alt="LvTu Travel Footprint Map Logo" width="96" />
</p>

<p align="center">
  <strong>Zero-dialogue, zero-API-key, zero-dependency AI Agent Skill for Live-Schedule Trip Planning & Publication-Grade Travel Footprint Cartography</strong><br/>
  Works with <b>Claude Code · OpenAI Codex · Google Antigravity · WorkBuddy · DeepSeek (Agent Mode) · Standalone CLI</b>
</p>

<p align="center">
  <a href="./README.md">中文文档</a> · English Documentation
</p>

---

## What's New in v3.0 — Officially Named **旅图 (LvTu)**

- **Official Brand Name — 旅图 (LvTu · Travel Footprint Map)**: Technical repository and skill slug remain `travel-footprint-map` for seamless backward-compatible `git pull` upgrades.
- **New Live-Schedule Trip Planning Mode (`trip_type: "plan"`)**:
  - **Describe your trip goals or drop a draft table**: Specify dates, cities, days, transport preferences, or scenic driving hints.
  - **Live Schedule Integration (Zero API Keys Required)**:
    - **Global Driving / Bus / Cycling / Walking**: Direct live **OSRM** road duration & distance queries with realistic rest buffers to schedule exact `HH:MM–HH:MM` windows.
    - **Switzerland & Alpine Cross-Border European Rail**: Direct official **SBB OpenData API** (`transport.opendata.ch`) for real-time train numbers, stations, and departure–arrival times.
    - **China 12306 Rail (HSR / Conventional), Domestic & Global Flights**: AI Agent performs real-time **Web Search** guided by `plan_schedules.py`'s `pending_live_lookup` queries to pull actual operating train/flight numbers and times — **never fabricating fake codes** (plus optional Amadeus Self-Service API env vars for pure-CLI live flight lookups).
  - **Automatic Transfer Validation**: Checks same-day rail-to-rail (`>= 45 min`) and ground-to-flight (`>= 150 min`) buffers and flags tight or overlapping connections.
  - **Map + Actionable Timetable Together**: Renders a 2× editorial planning poster (with `LVTU PLAN · LIVE SCHEDULE` badge) and automatically exports ready-to-book 8-column **`.xlsx` / `.csv` / `.md` itinerary tables**!
- **All v2.0 Precision Routing Capabilities Included**:
  - **Code-Free Auto-Routing**: Detailed airport/rail/highway routes even when flight/train/bus numbers are omitted.
  - **Precision Flight Airways**: 135+ built-in commercial airport coordinates + real airway corridor spherical splines.
  - **Smart Self-Driving**: Natural-language highway/scenic descriptions or automatic fastest main-artery routing via OSRM + FOSSGIS failover.
  - **Strict China HSR vs. Conventional Rail Separation**: 70+ dual-station hubs, strict track isolation, per-segment geometric detour/hairpin protection, and sub-second BRouter/Signal OSM rail failover. (Tip: for China rail tables without train codes, note `HSR` / `高铁` or `Conventional Rail` / `普速列车` in the last column `Via / Notes`.)

---

## Showcase

| Landscape Layout (Multi-Mode Rail/Bus/Flight + Auto Inset + Timetable Footer) | Portrait Layout (Qinghai–Gansu Road Trip + Mountain Pass + Vertical Sidebar) |
| :---: | :---: |
| ![Alps Rail Loop Demo](./examples/alps_rail_loop/阿尔卑斯铁道环线.png) | ![Qinghai-Gansu Grand Loop Demo](./examples/qinghai_gansu_loop/青甘大环线.png) |

---

## Installation & CLI Usage

### Google Antigravity
```bash
git clone https://github.com/hw717/travel-footprint-map.git ~/.gemini/config/plugins/travel-footprint-map
# Upgrade to LvTu v3.0:
git -C ~/.gemini/config/plugins/travel-footprint-map pull
```

### Claude Code / OpenAI Codex / WorkBuddy / DeepSeek
```bash
claude --plugin-dir ./travel-footprint-map
# or
npx skills add hw717/travel-footprint-map
```
Or import `skills/travel-footprint-map/` into WorkBuddy, Cursor, Cline, Roo Code, OpenClaw, or CherryStudio.

### Standalone CLI (Python 3.8+ stdlib + Chrome / Edge / Chromium)
```bash
# Footprint Replay Mode
python3 skills/travel-footprint-map/scripts/build_map.py itinerary.xlsx -o ./output

# Live Trip Planning Mode (live SBB + OSRM durations + transfer checks + exports .xlsx/.csv/.md)
python3 skills/travel-footprint-map/scripts/build_map.py draft_plan.csv --plan --start-date 2026-12-20 -o ./output

# Standalone schedule planner & exporter
python3 skills/travel-footprint-map/scripts/plan_schedules.py draft_plan.json -o planned_spec.json --export-xlsx ./output/plan.xlsx

# Environment & network check
python3 skills/travel-footprint-map/scripts/check_env.py --network
```

---

## Roadmap

- [x] **v1.0**: Cross-platform zero-dependency AI Agent Skill for editorial travel footprint maps
- [x] **v2.0**: Code-free auto-routing, precision airways, smart self-driving, strict China HSR vs. Conventional rail separation & hairpin protection
- [x] **v3.0 (旅图 / LvTu)**: Rebranded as LvTu with live-schedule trip planning, transfer validation, and exportable 8-column itinerary tables
- [ ] **Phase 4**: Hosted **LvTu Web App** & **Mini-Program** powered by the same `TripSpec` schema and MapLibre+SVG renderer

## License & Data Attribution

- Map & routing data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors; vector tiles via [OpenFreeMap](https://openfreemap.org/) / OpenMapTiles / Natural Earth; routing & live schedule data via Signal EU OSM, BRouter, Overpass API, OSRM, FOSSGIS Routing, and Swiss OpenData Transport (SBB).
- Code released under the [MIT License](./LICENSE).
