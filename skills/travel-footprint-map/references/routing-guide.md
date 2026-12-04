# Worldwide Routing & Geocoding Reference (v2.0)

`scripts/fetch_routes.py` resolves coordinates and fetches real geographic tracks using **100% free, open endpoints, zero API keys, and Python 3 stdlib only**.

## Routing Hierarchy by Mode (v2.0)

| Mode | Primary Router | Fallback 1 | Fallback 2 |
| :--- | :--- | :--- | :--- |
| `flight` | **Built-in 135+ airport database** (`assets/transport_hubs.json`) + **real airway corridor waypoints** (explicit `airway_waypoints`/`via`, built-in domestic ATS corridors, Europe–East Asia carrier corridors, Tibetan Plateau avoidance) + smooth Chaikin spherical spline (zero fake bow on single legs) | Nominatim airport lookup + spherical great-circle | — |
| `rail_hsr` (高铁 / 动车) | **Europe**: `signal.eu.org` OSM rail · **China**: HSR dual-station snapping (`北京南`/`上海虹桥`/`南京南`/`武汉`/`郑州东`/`广州南`…) + `china_hsr_edges` trunk corridor chunking + Overpass OSM Dijkstra prioritizing `highspeed=yes` / `maxspeed>=200` with per-segment geometric detour/hairpin guard | Per-segment global OSM rail (`brouter.de` + `signal.eu.org`) across HSR stations | OSRM driving -> spline |
| `rail_conventional` (普速列车) | **China**: Conventional dual-station snapping (`北京西`/`上海`/`南京`/`武昌`/`郑州`/`广州`…) + `china_conv_edges` trunk corridor chunking + Overpass OSM Dijkstra **strictly excluding `highspeed=yes` / `maxspeed>=200` / HSR ways** with per-segment geometric detour/hairpin guard | Per-segment global OSM rail (`brouter.de` + `signal.eu.org`) across conventional stations | OSRM driving -> spline |
| `rail`, `rail_ic`, `rail_local` | **Europe**: `signal.eu.org` · **China**: auto-infers `rail_hsr` if connected HSR trunk exists between endpoints, otherwise `rail_conventional` · **Worldwide**: chunked Overpass OSM railway Dijkstra | OSRM driving | Smooth geodesic spline |
| `car`, `bus` | Global OSRM driving (`router.project-osrm.org` with automatic failover to free FOSSGIS `routing.openstreetmap.de/routed-car`). Uses `alternatives=true` to select main-artery fastest route (`fastest`) or minimal-distance route (`shortest`) when no waypoints are given; follows ordered `via` waypoints faithfully for natural-language driving trajectories (`scenic`) | Smooth geodesic spline | — |
| `bike` / `walk` | Global OSRM cycling / foot (with FOSSGIS mirror failover) | OSRM driving | Smooth geodesic spline |
| `ferry` | Gentle sea-curved geodesic arc through optional `via` maritime waypoints | — | — |

## Key v2.0 Improvements

1. **Zero Service Code Required (`routing.auto_infer_corridor: true`)**:
   - Omitting flight, train, or bus numbers never blocks detailed routing.
   - Airports are resolved automatically from city names (e.g., `北京 -> PEK`, `成都 -> TFU`, `广州 -> CAN`, `巴黎 -> CDG`).
   - Long-distance Chinese railways automatically decompose into trunk hub segments (`span <= 6.2°` per Overpass query), eliminating the v1.0 `span > 14°` timeout error.
   - No fake flight or train numbers are invented; `corridor_label` subtly notes inferred corridors (e.g., `参考高铁干线`, `常用航路`, `自动规划主干道`).
2. **China HSR vs Conventional Track Isolation (`routing.china_rail_strict_separation: true`)**:
   - In China, HSR and conventional railways rarely share tracks or main passenger stations.
   - `parse_itinerary.py` reads the mode column, train code (`G/D/C` vs `Z/T/K`), **and the last column (`途经点 / 备注`)** so writing `高铁` or `普速列车` in the remarks column classifies the leg accurately.
   - `fetch_routes.py` snaps endpoints to the matching station type (HSR station vs conventional station) and isolates track graphs so both corridors draw cleanly in separate colors (`#9E66C0` amethyst purple vs `#3E7FB8` steel cobalt blue).
3. **Self-Driving Without API Keys**:
   - Why OSRM instead of Amap/Baidu? OSRM is free, worldwide, requires zero developer API keys, and uses native **WGS-84** coordinates that align pixel-perfectly with OpenFreeMap vector tiles (avoiding China's GCJ-02 / BD-09 coordinate offset).
   - For scenic or specific highway drives (e.g., G318, Duku Highway, Pacific Coast Highway), supply key intermediate towns/passes in `via`; otherwise leave `via` empty for automatic main-artery fastest planning.
4. **Checking Routing Sources**:
   - Inspect `features[].properties.source` in `<title>_routes.geojson`:
     - `airway_corridor` / `geodesic_airport`: airport-accurate flight path
     - `signal_osm` / `overpass_osm_hsr` / `overpass_osm_conventional` / `overpass_osm`: real OSM railway track
     - `osrm_driving_trunk` / `osrm_driving_custom`: real OSRM highway/road geometry
     - `osrm_fallback` / `geodesic_fallback`: fallback used (adding 1–2 `via` cities usually restores real rail).

## Network & Browser Troubleshooting

- Run `python3 scripts/check_env.py --network` to verify Python, Chromium/Edge/Chrome discovery, and OpenFreeMap / OSRM / Signal reachability.
- If no browser is installed on a headless server, pass `--html-only` to generate the self-contained interactive `.html` map.
