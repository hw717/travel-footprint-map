# Travel Footprint Map · Editorial Travel Cartography AI Agent Skill (v2.0)

<p align="center">
  <img src="./assets/logo.svg" alt="Travel Footprint Map Logo" width="96" />
</p>

<p align="center">
  <strong>Zero-dialogue, zero-API-key, zero-dependency AI Agent Skill that turns any itinerary into a publication-grade travel footprint poster</strong><br/>
  Works with <b>Claude Code · OpenAI Codex · Google Antigravity · WorkBuddy · DeepSeek (Agent Mode) · Standalone CLI</b>
</p>

<p align="center">
  <a href="./README.md">中文文档</a> · English Documentation
</p>

---

## What's New in v2.0

- **Detailed Routing Without Service Numbers**: Even if you only provide Origin, Destination, and Mode (leaving flight, train, or bus numbers blank), v2.0 automatically selects the most common commercial airport pair, direct rail trunk corridor, or intercity highway — **without inventing fake flight/train numbers** (showing subtle corridor notes like `Typical HSR line` or `Typical airway`).
- **Precision Commercial Flight Airways (No Paid API Required)**: Built-in **135+ global & China commercial airport WGS-84 coordinates** + realistic airway corridor waypoints (domestic trunk airways, Tibetan Plateau avoidance, Europe–East Asia carrier corridors, plus custom `airway_waypoints`/`via`) rendered as smooth spherical splines with zero fake synthetic distortion on single legs.
- **Smart Self-Driving Planning (No API Key Required)**:
  - **Natural-language trajectories**: Describe highways or scenic stops (e.g., *"drive G318 via Ya'an, Kangding, Litang, Nyingchi"* or *"along Pacific Coast Highway"*) and the agent turns it into ordered road waypoints routed on real OSM roads.
  - **Automatic main-artery routing**: When no intermediate stops are described, OSRM (with automatic free FOSSGIS mirror failover) picks the fastest main-artery highway route (minimal detour) in native WGS-84.
- **Strict China HSR vs. Conventional Rail Track Separation**:
  - Built-in **70+ China railway hub HSR vs. Conventional dual-station coordinates & separate trunk graphs** + automatic chunked Overpass routing for long-distance legs.
  - High-speed rail (`rail_hsr`) snaps to HSR stations (`Beijing South`, `Shanghai Hongqiao`, `Nanjing South`, `Wuhan`, `Guangzhou South`) and tracks (`highspeed=yes` / `maxspeed>=200`), while conventional rail (`rail_conventional`) snaps to conventional stations (`Beijing West`, `Shanghai`, `Nanjing`, `Wuchang`, `Guangzhou`) and **strictly excludes HSR tracks** so the two networks never mix.
  - **Tip for China rail tables**: If you omit the train number (`G/D/C` vs `Z/T/K`), simply note **`HSR` / `高铁`** or **`Conventional Rail` / `普速列车`** in the last column (`Via / Notes`) or in natural language!

---

## Showcase

> Both showcase maps below use anonymized demo itineraries and were routed & rendered end-to-end by this repo (`2×` high-DPI PNG + self-contained HTML + real OSM GeoJSON).

| Landscape Layout (Multi-Mode Rail/Bus/Flight + Auto Inset + Timetable Footer) | Portrait Layout (Qinghai–Gansu Road Trip + Mountain Pass + Vertical Sidebar) |
| :---: | :---: |
| ![Alps Rail Loop Demo](./examples/alps_rail_loop/阿尔卑斯铁道环线.png) | ![Qinghai-Gansu Grand Loop Demo](./examples/qinghai_gansu_loop/青甘大环线.png) |

---

## Highlights

- **Zero-Dialogue One-Shot Workflow**: Drop an Excel/CSV/Markdown table, bullet notes, casual natural language, or ticket screenshots — with or without service codes — and receive a visually verified 2× PNG poster + standalone HTML + GeoJSON.
- **Real Worldwide Routing (Zero API Keys)**:
  - **Rail**: `signal.eu.org` OSM rail across Europe; strict HSR vs. Conventional station & track separation across China; chunked Overpass OSM railway Dijkstra worldwide.
  - **Road / Bus / Car / Cycling / Hiking**: Global OSRM routing with FOSSGIS mirror failover, supporting both natural-language scenic trajectories and automatic main-artery fastest planning.
  - **Flights / Ferries**: Exact airport coordinates + smooth spherical airway corridor splines with directional arrowheads and automatic gateway clipping (`from … / to …`).
- **Editorial Cartographic Aesthetics**:
  - Warm low-saturation paper atlas built on OpenFreeMap vector tiles + Natural Earth relief, dual-stroke cased routes, distinct HSR (amethyst purple) vs. Conventional Rail (steel cobalt) palettes, crisp vector country flags, italic water labels, non-overlapping reference cities, and dynamic scale bars.
  - Auto-switches between **Landscape** (bottom timetable) and **Portrait** (right sidebar), plus automatic **Detail Inset Maps** for dense clusters.
- **Zero Python Dependencies**: 100% Python 3.8+ standard library + local Chrome / Edge / Chromium (RFC 6455 CDP 2× capture).

---

## Supported Input Formats

1. **Default Table Format (Recommended)**: `.xlsx`, `.csv`, `.tsv`, or Markdown table (`Trip Name | Date | Day | Origin | Destination | Mode | Code (Optional) | Via / Notes`). Templates in [`skills/travel-footprint-map/templates/`](./skills/travel-footprint-map/templates/). For China rail legs without train codes, note `HSR` (`高铁`) or `Conventional Rail` (`普速列车`) in the last column (`Via / Notes`).
2. **Structured / Semi-Structured Text**: Day-by-day notes, Markdown lists, Notion/Obsidian trip logs, JSON/YAML.
3. **Pure Natural Language**: Describe your trip casually in Chinese or English — including scenic driving corridors or China HSR vs. conventional trains.
4. **Images / Screenshots**: Upload flight confirmations, train booking apps (12306, DB Navigator, Trainline, Trip.com, Flighty), or table screenshots; sensitive fields (PNR, seat numbers) are ignored automatically.

---

## Installation

### Google Antigravity
```bash
git clone https://github.com/hw717/travel-footprint-map.git ~/.gemini/config/plugins/travel-footprint-map
# Upgrade existing install to v2.0:
git -C ~/.gemini/config/plugins/travel-footprint-map pull
```

### Claude Code
```bash
claude --plugin-dir ./travel-footprint-map
# Or install as a personal skill:
cp -r travel-footprint-map/skills/travel-footprint-map ~/.claude/skills/travel-footprint-map
```

### OpenAI Codex CLI
```bash
npx skills add hw717/travel-footprint-map
```

### WorkBuddy & DeepSeek
- Import `skills/travel-footprint-map/` in WorkBuddy, Cursor, Cline, Roo Code, OpenClaw, or CherryStudio.
- For pure web chat without local shell, ask the model to emit a `TripSpec` JSON matching `templates/trip_spec.schema.json` and run the CLI below locally.

### Standalone CLI (No AI Needed)
```bash
python3 skills/travel-footprint-map/scripts/build_map.py itinerary.xlsx -o ./output
python3 skills/travel-footprint-map/scripts/build_map.py itinerary.csv --trip "China Rail & Road Trip" --lang en -o ./output
python3 skills/travel-footprint-map/scripts/check_env.py --network
```

---

## Roadmap

- [x] **v1.0**: Open-source cross-platform AI Agent Skill (zero dependencies, multi-modal inputs, worldwide real routing, adaptive landscape/portrait + insets)
- [x] **v2.0**: Code-free auto-corridor routing, precision airport & airway corridors, natural-language / auto-arterial driving routes, strict China HSR vs. Conventional rail separation
- [ ] **Phase 3**: Hosted **Web App** & **Mini-Program** powered by the same `TripSpec` JSON schema and MapLibre+SVG renderer

## License & Data Attribution

- Map & routing data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors; vector tiles via [OpenFreeMap](https://openfreemap.org/) / OpenMapTiles / Natural Earth; routing via Signal EU OSM, Overpass API, OSRM, and FOSSGIS Routing.
- Code released under the [MIT License](./LICENSE).
