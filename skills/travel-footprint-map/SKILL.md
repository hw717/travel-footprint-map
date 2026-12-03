---
name: travel-footprint-map
description: >-
  Generate publication-grade editorial travel footprint maps (high-DPI PNG + interactive HTML + GeoJSON)
  from travel tables (.xlsx/.csv/.tsv/.md), structured or natural-language itineraries, or booking/ticket
  screenshots. Uses real OpenStreetMap railway/road routing, geodesic flight arcs, warm editorial OpenFreeMap
  basemaps, bilingual labels, reference cities, country flags, adaptive landscape/portrait layouts, and
  automatic dense-cluster inset maps. Activate whenever a user provides travel records, trip itineraries,
  flight/train tickets, or asks to draw a travel footprint map or route poster.
---

# Travel Footprint Map Skill

Turn any travel itinerary into a crisp, magazine-grade cartographic footprint poster — **in one shot, with zero unnecessary dialogue**.

## Core Principles

1. **Zero-Dialogue Execution**: Do **not** ask clarifying questions unless the input contains zero identifiable places. Infer sensible defaults for missing dates, codes, times, modes, or intermediate stops, generate the map immediately, visually inspect it, fix any overlaps, and return the finished image.
2. **Real Routing Everywhere**: Ground legs use real OpenStreetMap railway/road networks (`signal.eu.org` EU rail -> worldwide Overpass OSM rail Dijkstra -> OSRM driving/cycling/foot). Flights use curved spherical great-circle arcs.
3. **Zero Python Dependencies**: Every script under `./scripts/` uses **Python 3 standard library only** (`python3` / `py -3`) plus a local Chromium-based browser (Chrome / Edge / Chromium) for 2× High-DPI PNG capture. Never install third-party pip packages.
4. **Canonical Contract**: All input types normalize into a single `TripSpec` JSON (see [trip_spec.schema.json](./templates/trip_spec.schema.json)), decoupling input parsing from routing and rendering.

---

## Step 1: Identify Input Format & Build `TripSpec`

Inspect what the user provided and normalize it directly:

| Input Type | Action |
| :--- | :--- |
| **Default Table** (`.xlsx`, `.csv`, `.tsv`, `.md`, or pasted table matching `行程名称 \| 时间 \| 天数 \| 出发地 \| 到达地 \| 交通方式 \| 车次/航班号 \| 途经点 / 备注`) | Run [parse_itinerary.py](./scripts/parse_itinerary.py) to extract the base `TripSpec` JSON, then **enrich** `stops` with accurate bilingual names (`name_zh`, `name_local`), coordinates (`lat`, `lon`), IATA codes + airport coordinates, and known `via` hubs for rail corridors before routing. |
| **Structured / Semi-Structured Text** (bullet lists, Day 1 / Day 2 outlines, Notion/Obsidian logs, YAML/JSON) | Extract directly into a `TripSpec` JSON file (`trip_spec.json`), populating `stops` (with accurate `lat`/`lon`, `name_zh`, `name_local`, `iata`) and chronological `legs`. |
| **Pure Natural Language** ("去年夏天从巴黎坐TGV去苏黎世，玩了卢塞恩和因特拉肯，坐火车到米兰，大巴去尼斯飞回巴黎") | Parse every origin, destination, inferred transport mode, approximate date/day order, round-trip flag, and notes into `TripSpec` JSON without interrupting the user. |
| **Images / Screenshots** (12306, 航旅纵横, DB Navigator, Trip.com, Flighty, airline/train confirmations, Excel screenshots, handwritten notes) | Read the image carefully and transcribe all dates, cities, stations/airports (IATA), flight/train/bus numbers, departure–arrival times (`HH:MM–HH:MM`), and remarks into `TripSpec` JSON. If your runtime cannot view images, tell the user briefly and ask them to paste text or a table. |

### Language & Style Defaults

- **Language (`language`)**: Use `"zh"` (Chinese editorial UI + bilingual `中文` + local/English city labels) whenever the user writes in Chinese; use `"en"` when the user writes purely in English.
- **Theme (`theme`)**: Default `"editorial-warm"` (terracotta crimson flights `#BD4B45`, amethyst purple HSR `#9E66C0`, cobalt IC `#4594D6`, pine regional `#47966B`, golden ochre bus `#DFAB42`, warm amber driving `#E88B38`). Use `"editorial-nordic"` (teal flights `#2D6B73`) if the user asks for cool/teal flight lines or Germany-style palette.
- **Layout (`layout`)**: Keep `"auto"` (automatically chooses **Landscape** with bottom editorial timetable footer for east-west/balanced trips, and **Portrait** with right sidebar + vertical serif title for north-south elongated trips). Override only if the user explicitly asks for portrait or landscape.
- **Reference Context**: Keep `show_reference_cities: true`, `show_country_flags: true`, `show_water_labels: true` so the basemap feels rich and grounded. Add trip-specific mountain passes (`role: "pass"`), key en-route hubs (`role: "hub"`), or regional rivers/cities under `context` when helpful.
- **Supply Coordinates When Known**: Populating `lat`/`lon` (and `airport_lat`/`airport_lon` for flight stops) in `TripSpec` skips slow Nominatim lookups and prevents geocoding ambiguity. For long rail legs (> 400 km) outside Europe, include 1–3 major intermediate stations in `via` so Overpass OSM railway routing stays fast and exact.

See [references/input-examples.md](./references/input-examples.md) for concrete conversion examples.

---

## Step 2: Run the End-to-End Build Script

Resolve `<skill_dir>` to the folder containing this `SKILL.md`. On Windows, invoke `py -3` (or `python3` / `python` on macOS/Linux):

```bash
# Direct from TripSpec JSON (recommended after agent enrichment)
python3 "<skill_dir>/scripts/build_map.py" trip_spec.json -o ./output

# Or directly from a user's spreadsheet / CSV / TSV / Markdown table
python3 "<skill_dir>/scripts/build_map.py" itinerary.xlsx -o ./output
python3 "<skill_dir>/scripts/build_map.py" itinerary.xlsx --trip "阿尔卑斯铁道环线" -o ./output
```

Optional flags: `--theme editorial-warm|editorial-nordic|classic-atlas`, `--layout auto|landscape|portrait`, `--lang auto|zh|en`, `--html-only`, `--browser <path>`.

The script prints a JSON summary containing exact paths to:
- `<title>.png` — 2× High-DPI editorial poster
- `<title>.html` — self-contained interactive map (works offline via browser once tiles load)
- `<title>_routes.geojson` — real routed OSM/geodesic geometries with `distance_km` and `source`
- `<title>_spec.json` — resolved `TripSpec` JSON (for instant tweaks)

If routing or environment errors occur, consult [references/routing-guide.md](./references/routing-guide.md) or run `python3 "<skill_dir>/scripts/check_env.py" --network`.

---

## Step 3: Mandatory 1-Pass Visual Quality Check

If your agent environment can inspect images, **read the generated `<title>.png`** before replying to the user and verify:

1. **No Text Collisions or Clipping**: City labels, airport IATA codes, route badges, country flags, and reference cities do not overlap each other or get cut off at canvas borders.
2. **Framing & Inset Balance**: Main routes occupy ~65–80% of the map stage cleanly; distant origin/return flights clip gracefully at the edge (`自… / 至…`); dense clusters trigger a readable inset map without hiding main cities.
3. **Real Route Plausibility**: Rail and road tracks follow realistic corridors (no wild straight-line jumps across oceans or wrong cities).
4. **Footer / Sidebar Polish**: Title, date range, legend (matching only used transport modes), and chronological timetable align cleanly with zero text truncation.

If you spot any issue, edit ONLY the affected fields in `<title>_spec.json` (e.g., `stops[].label.dx/dy/anchor`, `legs[].label.frac/dx/dy`, `viewport.center/zoom`, `inset.position/enabled`, `legs[].flight_bend`) — see [references/cartography-guide.md](./references/cartography-guide.md) — and re-render in ~3 seconds **without re-fetching OSM routes**:

```bash
python3 "<skill_dir>/scripts/build_map.py" ./output/<title>_spec.json --skip-fetch --routes ./output/<title>_routes.geojson -o ./output
```

---

## Step 4: Deliver Cleanly

Present the finished map directly to the user with:
- Clickable links / paths to the rendered PNG, standalone HTML, and GeoJSON route data.
- A brief 2–3 line summary of the detected itinerary (stops, modes, total routed distance if useful, and any inferred defaults or fallback legs).
- Only if the user asks for an editable template, point them to `./templates/itinerary_template.xlsx` (or `.csv`).
