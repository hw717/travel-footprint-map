# Travel Footprint Map · Editorial Travel Cartography AI Agent Skill

<p align="center">
  <img src="./assets/logo.svg" alt="Travel Footprint Map Logo" width="96" />
</p>

<p align="center">
  <strong>Zero-dialogue, zero-dependency AI Agent Skill that turns any itinerary into a publication-grade travel footprint poster</strong><br/>
  Works with <b>Claude Code · OpenAI Codex · Google Antigravity · WorkBuddy · DeepSeek (Agent Mode) · Standalone CLI</b>
</p>

<p align="center">
  <a href="./README.md">中文文档</a> · English Documentation
</p>

---

## Showcase

> Both showcase maps below use anonymized demo itineraries and were routed & rendered end-to-end by this repo (`2×` high-DPI PNG + self-contained HTML + real OSM GeoJSON).

| Landscape Layout (Multi-Mode Rail/Bus/Flight + Auto Inset + Timetable Footer) | Portrait Layout (Qinghai–Gansu Road Trip + Mountain Pass + Vertical Sidebar) |
| :---: | :---: |
| ![Alps Rail Loop Demo](./examples/alps_rail_loop/阿尔卑斯铁道环线.png) | ![Qinghai-Gansu Grand Loop Demo](./examples/qinghai_gansu_loop/青甘大环线.png) |

---

## Highlights

- **Zero-Dialogue One-Shot Workflow**: Drop an Excel/CSV/Markdown table, bullet notes, casual natural language, or flight/train ticket screenshots — the agent parses everything, fetches real OSM routes, renders a 2× PNG poster, runs an automatic visual overlap inspection, and returns the finished map without pestering you with questions.
- **Real Worldwide Routing**:
  - **Rail**: Uses `signal.eu.org` OSM railway routing across Europe and automatically switches to Overpass OSM rail graph + pure-Python Dijkstra globally (China, Japan, US, SE Asia, etc.).
  - **Road / Bus / Car / Cycling / Hiking**: Global OSRM real road/trail routing.
  - **Flights / Ferries**: Spherical great-circle curves with subtle airway arcs, directional arrowheads, and automatic viewport clipping (`from … / to …`) for distant gateway airports.
- **Editorial Cartographic Aesthetics**:
  - Warm low-saturation paper atlas built on stripped OpenFreeMap vector tiles + Natural Earth relief, dual-stroke cased routes, crisp inline SVG country flags, italic water labels, non-overlapping basemap reference cities, and dynamic scale bars.
  - Auto-switches between **Landscape** (bottom chronological timetable) and **Portrait** (right editorial sidebar), plus automatic **Detail Inset Maps** for dense stop clusters.
  - Three curated palettes: `editorial-warm` (default), `editorial-nordic`, and `classic-atlas`.
- **Zero Python Dependencies**: 100% Python 3.8+ standard library (including pure-stdlib `.xlsx` parsing, `heapq` Dijkstra, and RFC 6455 Chrome DevTools Protocol capture via local Chrome / Edge / Chromium).
- **Web / Mini-Program Ready**: Decoupled around a canonical [`TripSpec` JSON Schema](./skills/travel-footprint-map/templates/trip_spec.schema.json) + GeoJSON + browser-native MapLibre/SVG renderer, making Phase 2 (Web App & Mini-Program) straightforward.

---

## Supported Input Formats

1. **Default Table Format (Recommended)**: `.xlsx`, `.csv`, `.tsv`, or Markdown table using 8 intuitive columns (`Trip Name | Date | Day | Origin | Destination | Mode | Code | Via / Notes`). Templates included in [`skills/travel-footprint-map/templates/`](./skills/travel-footprint-map/templates/).
2. **Structured / Semi-Structured Text**: Day-by-day notes, Markdown lists, Notion/Obsidian trip logs, JSON/YAML.
3. **Pure Natural Language**: Describe your trip casually in Chinese or English; the skill automatically extracts legs, modes, coordinates, and bilingual labels.
4. **Images / Screenshots**: Upload flight confirmations, train booking apps (12306, DB Navigator, Trainline, Trip.com, Flighty), or table screenshots; sensitive fields (PNR, seat numbers) are ignored automatically.

---

## Installation

### Google Antigravity
```bash
git clone https://github.com/hw717/travel-footprint-map.git ~/.gemini/config/plugins/travel-footprint-map
```
Or copy `skills/travel-footprint-map/` into a project's `.agents/skills/travel-footprint-map/`.

### Claude Code
```bash
claude --plugin-dir ./travel-footprint-map
# Or install as a personal skill:
cp -r travel-footprint-map/skills/travel-footprint-map ~/.claude/skills/travel-footprint-map
```

### OpenAI Codex CLI
```bash
npx skills add hw717/travel-footprint-map
# Or copy manually:
cp -r travel-footprint-map/skills/travel-footprint-map ~/.codex/skills/travel-footprint-map
```

### WorkBuddy
Import the `skills/travel-footprint-map/` directory (or zip it) directly via WorkBuddy's Skills Manager.

### DeepSeek (Agent Harnesses & Standalone CLI)
- Load `skills/travel-footprint-map/` in any Agent Skills–compatible client running DeepSeek (Cursor, OpenClaw, Cline, Roo Code, CherryStudio, etc.).
- For pure web/app DeepSeek chat (no local shell), ask DeepSeek to output a `TripSpec` JSON following `templates/trip_spec.schema.json`, then run the single CLI command below locally.

### Standalone CLI (No AI Needed)
```bash
python3 skills/travel-footprint-map/scripts/build_map.py itinerary.xlsx -o ./output
python3 skills/travel-footprint-map/scripts/build_map.py itinerary.csv --theme editorial-nordic --lang en -o ./output
python3 skills/travel-footprint-map/scripts/check_env.py --network
```

---

## Roadmap

- [x] **Phase 1**: Open-source cross-platform AI Agent Skill (zero dependencies, multi-modal inputs, worldwide real routing, adaptive landscape/portrait + insets)
- [ ] **Phase 2**: Hosted **Web App** & **Mini-Program** powered by the same `TripSpec` JSON schema and MapLibre+SVG renderer

## License & Data Attribution

- Map & routing data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors; vector tiles via [OpenFreeMap](https://openfreemap.org/) / OpenMapTiles / Natural Earth; routing via Signal EU OSM, Overpass API, and OSRM.
- Code released under the [MIT License](./LICENSE).
