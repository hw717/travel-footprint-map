---
name: travel-footprint-map
description: >-
  Generate publication-grade editorial travel footprint maps (high-DPI PNG + interactive HTML + GeoJSON)
  from travel tables (.xlsx/.csv/.tsv/.md), structured or natural-language itineraries, or booking/ticket
  screenshots. v2.0 works even when flight/train/bus numbers are omitted (auto-selecting typical commercial
  airports, precise airway corridors, rail trunk lines, and main-artery road routes), strictly separates
  China high-speed rail (高铁) vs conventional rail (普速列车) tracks and stations, and converts natural-language
  driving descriptions into exact OSM highway routes. Zero Python dependencies and zero API keys required.
---

# Travel Footprint Map Skill (v2.0)

Turn any travel itinerary into a crisp, magazine-grade cartographic footprint poster — **in one shot, with zero unnecessary dialogue and zero API keys**.

## Core Principles

1. **Zero-Dialogue Execution**: Do **not** ask clarifying questions unless the input contains zero identifiable places. **Never** block, stall, or ask for flight/train/bus numbers when the user only gives origin, destination, and transport mode. Infer the most common real-world route automatically, render the map, inspect it visually, fix any overlaps, and deliver immediately.
2. **Real Routing Everywhere (Zero API Keys)**:
   - **Flights (v2.0 Precision Airways)**: Connect exact commercial airport coordinates (not city centers) via spherical great-circle splines through real commercial airway corridor waypoints (`via` / `airway_waypoints` or built-in corridors) with zero fake synthetic bow on single legs.
   - **Rail (Europe / China Strict Separation / Global)**: Europe uses `signal.eu.org` OSM rail; China strictly separates **High-Speed Rail (`rail_hsr`, 高铁/动车)** vs **Conventional Rail (`rail_conventional`, 普速列车)** across both stations and OSM tracks (never mixing lines); global routes use Overpass OSM railway Dijkstra with automatic long-corridor chunking.
   - **Self-Driving (`car`) & Intercity Coach (`bus`)**: Global OSRM road network (with free FOSSGIS mirror failover). Honors natural-language driving trajectories/highways (`via` / `trajectory_hint`) or automatically plans the fastest main-artery highway route when no waypoints are given.
3. **Zero Fabricated Service Numbers**: When a user omits flight/train/bus codes, auto-select the most common commercial corridor (`inferred_route: true`) and optionally display a light corridor note (e.g. `参考高铁干线` / `常用航路` / `自动规划主干道`), **never invent fake flight or train numbers** on the poster.
4. **Zero Python Dependencies**: Every script under `./scripts/` uses **Python 3 standard library only** (`python3` / `py -3`) plus a local Chromium-based browser (Chrome / Edge / Chromium) for 2× High-DPI PNG capture.
5. **Canonical Contract**: All input types normalize into a single `TripSpec` JSON (see [trip_spec.schema.json](./templates/trip_spec.schema.json)), decoupling input parsing from routing and rendering.

---

## Step 1: Identify Input Format & Build `TripSpec`

Inspect what the user provided and normalize it directly:

| Input Type | Action |
| :--- | :--- |
| **Default Table** (`.xlsx`, `.csv`, `.tsv`, `.md`, or pasted table matching `行程名称 \| 时间 \| 天数 \| 出发地 \| 到达地 \| 交通方式 \| 车次/航班号 \| 途经点 / 备注`) | Run [parse_itinerary.py](./scripts/parse_itinerary.py) to extract the base `TripSpec` JSON (service code column is optional; last column remarks are parsed for `高铁`/`普速列车`, via stops, and driving hints), then **enrich** `stops` with accurate bilingual names (`name_zh`, `name_local`), coordinates, airport IATA/coords, and corridor `via` hubs as needed. |
| **Structured / Semi-Structured Text** (bullet lists, Day 1 / Day 2 outlines, Notion/Obsidian logs, YAML/JSON) | Extract directly into `trip_spec.json`, populating `stops` and chronological `legs`. |
| **Pure Natural Language** ("北京坐高铁到南京，换普速火车到西安，再自驾走京昆高速经汉中去成都，最后飞广州") | Parse every origin, destination, transport mode, China HSR vs conventional rail class, natural-language driving trajectory waypoints, approximate date/day order, and round-trip flag into `TripSpec` JSON immediately. |
| **Images / Screenshots** (12306, 航旅纵横, DB Navigator, Trip.com, Flighty, confirmations, Excel screenshots) | Read carefully and transcribe dates, cities, stations/airports (IATA), flight/train/bus numbers, times (`HH:MM–HH:MM`), and remarks into `TripSpec` JSON while ignoring personal PNR/seat/ID numbers. |

### v2.0 Smart Routing Rules (Apply Before Running `build_map.py`)

1. **Missing Flight / Train / Bus Codes (`auto_infer_corridor: true`)**:
   - **Flight without flight number or airport**: Pick the city's primary commercial airport (`iata`, `airport_lat`, `airport_lon`; `fetch_routes.py` also resolves 135+ global/China airports automatically). For long-haul or constrained airspace corridors (e.g., Europe ↔ East Asia southern corridor via Turkey/Caucasus/Central Asia vs northern corridor, or domestic trunk airways), supply realistic `airway_waypoints` (or let `fetch_routes.py` apply its built-in corridors). Leave `code: ""` and set `inferred_route: true`.
   - **Train without train number**: Pick the most common direct trunk railway corridor between the two cities. Set `inferred_route: true` and leave `code: ""`.
   - **Bus without coach number**: Route via OSRM highway network along the main intercity expressway corridor (`inferred_route: true`, `code: ""`).
2. **China Railway — STRICT HSR vs Conventional Separation (`china_rail_strict_separation: true`)**:
   - **NEVER mix high-speed rail (高铁/动车) and conventional rail (普速列车) tracks in China.**
   - Check the user's mode column, train code (`G/D/C` vs `Z/T/K/Y/4-digit`), **last column remarks (`途经点 / 备注`)**, and natural-language description:
     - **高铁 / 动车 / 复兴号 / G·D·C**: Set `mode: "rail_hsr"`, `rail_class: "hsr"`. Use HSR trunk corridors & HSR stations (`北京南`, `上海虹桥`, `南京南`, `武汉`, `郑州东`, `西安北`, `成都东`, `广州南`, etc.).
     - **普速列车 / 普铁 / 绿皮车 / 硬卧 / Z·T·K**: Set `mode: "rail_conventional"`, `rail_class: "conventional"`. Use conventional trunk corridors & conventional stations (`北京西`/`北京`, `上海`, `南京`, `武昌`, `郑州`, `西安`, `成都西`, `广州`, etc.).
     - **Unspecified Chinese train**: If both cities sit on China's connected HSR network, default to `rail_hsr` (`corridor_label: "参考高铁干线"`); if either endpoint is served only by conventional rail (e.g., 拉萨, 格尔木, 喀什, 敦煌, 武威), use `rail_conventional` (`corridor_label: "参考普速干线"`).
3. **Self-Driving (`car`) — Natural-Language Trajectory OR Auto Main-Artery**:
   - **When user describes a route/highway/scenic path** (e.g., "走318国道经雅安、康定、理塘、林芝", "沿独库公路翻天山到库车", "走太平洋一号公路沿海开"): Translate the description into an ordered sequence of real highway towns/passes in `via`, set `route_preference: "scenic"`, and preserve the short summary in `trajectory_hint` / `notes`.
   - **When user only gives Origin → Destination**: Leave `via: []` and set `route_preference: "fastest"` (default). `fetch_routes.py` automatically selects the fastest main-artery highway route (minimal detour) via OSRM.

### Language & Style Defaults

- **Language (`language`)**: `"zh"` whenever the user writes in Chinese; `"en"` when purely English.
- **Theme (`theme`)**: Default `"editorial-warm"` (terracotta crimson flights `#BD4B45`, amethyst purple HSR `#9E66C0`, steel cobalt conventional rail `#3E7FB8`, pine regional `#47966B`, golden ochre bus `#DFAB42`, warm amber driving `#E88B38`). Use `"editorial-nordic"` if cool/teal flights are requested.
- **Layout (`layout`)**: Keep `"auto"` (Landscape with bottom timetable footer for wide/balanced trips; Portrait with right sidebar + vertical serif title for north-south elongated trips).
- **Reference Context**: Keep `show_reference_cities: true`, `show_country_flags: true`, `show_water_labels: true`.

See [references/input-examples.md](./references/input-examples.md) and [references/routing-guide.md](./references/routing-guide.md) for concrete v2.0 examples.

---

## Step 2: Run the End-to-End Build Script

Resolve `<skill_dir>` to the folder containing this `SKILL.md`. On Windows, invoke `py -3` (or `python3` / `python` on macOS/Linux):

```bash
# Direct from TripSpec JSON (recommended after agent enrichment)
python3 "<skill_dir>/scripts/build_map.py" trip_spec.json -o ./output

# Or directly from a user's spreadsheet / CSV / TSV / Markdown table
python3 "<skill_dir>/scripts/build_map.py" itinerary.xlsx -o ./output
python3 "<skill_dir>/scripts/build_map.py" itinerary.xlsx --trip "华夏铁道与自驾漫游" -o ./output
```

Optional flags: `--theme editorial-warm|editorial-nordic|classic-atlas`, `--layout auto|landscape|portrait`, `--lang auto|zh|en`, `--html-only`, `--browser <path>`.

Outputs:
- `<title>.png` — 2× High-DPI editorial poster
- `<title>.html` — self-contained interactive map
- `<title>_routes.geojson` — real routed OSM/airway geometries with `distance_km`, `rail_class`, and `source`
- `<title>_spec.json` — resolved `TripSpec` JSON (for instant tweaks)

---

## Step 3: Mandatory 1-Pass Visual Quality Check

If your environment can inspect images, **read the generated `<title>.png`** before replying and verify:

1. **No Text Collisions or Clipping**: City labels, IATA airport badges, route tags, country flags, and reference cities do not collide or clip at canvas edges.
2. **Framing & Inset Balance**: Main routes occupy ~65–80% of the map stage; distant gateway flights clip cleanly (`自… / 至…`); dense clusters trigger a clean inset map.
3. **Real Route & Track Fidelity**:
   - Chinese HSR (`rail_hsr`) and conventional rail (`rail_conventional`) use separate real tracks & colors (never mixed).
   - Flights connect exact airport diamonds along smooth realistic airways (no wild synthetic curves).
   - Driving routes follow real highways or the user's described scenic corridor.
4. **Footer / Sidebar Polish**: Title, date range, legend (only used modes), and timetable align cleanly with zero fabricated codes.

To adjust any visual detail without re-fetching OSM routes (~3 seconds):

```bash
python3 "<skill_dir>/scripts/build_map.py" ./output/<title>_spec.json --skip-fetch --routes ./output/<title>_routes.geojson -o ./output
```

---

## Step 4: Deliver Cleanly

Present the finished map directly with:
- Clickable links / paths to the rendered PNG, standalone HTML, and GeoJSON route data.
- A concise 2–3 line summary of the itinerary (stops, modes, total distance, and transparently mentioning any auto-inferred corridors or airports when service codes were omitted).
- Only if asked for a template, point to `./templates/itinerary_template.xlsx` (or `.csv`).
