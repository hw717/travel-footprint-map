# Worldwide Routing & Geocoding Reference

`scripts/fetch_routes.py` resolves coordinates and fetches real geographic tracks using free, open endpoints and Python 3 stdlib only.

## Routing Hierarchy by Mode

| Mode | Primary Router | Fallback 1 | Fallback 2 |
| :--- | :--- | :--- | :--- |
| `rail`, `rail_hsr`, `rail_ic`, `rail_local` | **Europe** (`lat 34..72, lon -12..42`): `signal.eu.org/osm/eu/route/v1/train` (full OSM rail graph) | **Worldwide**: Overpass OSM railway ways (`way["railway"="rail"]`) + pure-Python `heapq` Dijkstra | OSRM driving corridor -> smooth geodesic spline |
| `car`, `bus` | Global OSRM driving (`router.project-osrm.org/route/v1/driving`) | Smooth geodesic spline | — |
| `bike` | Global OSRM cycling (`router.project-osrm.org/route/v1/cycling`) | OSRM driving | Smooth geodesic spline |
| `walk` | Global OSRM foot (`router.project-osrm.org/route/v1/foot`) | OSRM driving | Smooth geodesic spline |
| `flight` | Spherical great-circle interpolation + subtle perpendicular airway curve | — | — |
| `ferry` | Gentle sea-curved geodesic arc through optional `via` maritime waypoints | — | — |

## Tips for Crisp Worldwide Rail Routing

1. **Long-distance rail outside Europe (China / Japan / US / SE Asia)**:
   - Overpass queries are bounded to spans `<= 14°` to prevent server timeouts.
   - For long legs like Beijing -> Shanghai or Tokyo -> Fukuoka, add 1–3 major intermediate stations along the real line in `via` (or split into explicit `waypoints_coords` using station coordinates).
2. **Station Coordinates Beat City-Center Coordinates**:
   - When supplying `lat`/`lon` in `TripSpec`, prefer main rail station coordinates (e.g., `Madrid Puerta de Atocha` `[40.4065, -3.6894]`, `Tokyo Station` `[35.6812, 139.7671]`) so rail routers snap immediately to the main trunk tracks rather than disconnected spurs.
3. **Separate Airport Coordinates**:
   - For cities visited by both flight and rail/road, keep `lat`/`lon` at the city/station center and set `airport_lat`/`airport_lon` + `iata` (e.g., `BER`, `AMS`, `BCN`, `NCE`). The flight arc will automatically originate/terminate at the airport diamond while rail/road routes connect to the station circle!
4. **Checking Routing Sources**:
   - Inspect `features[].properties.source` in `<title>_routes.geojson`. Values `signal_osm`, `overpass_osm`, `osrm_driving`, `osrm_cycling`, `geodesic_airway` confirm real routing succeeded. If a leg shows `osrm_fallback` or `geodesic_fallback`, adding 1–2 intermediate `via` stations usually resolves rail disconnection.

## Network & Browser Troubleshooting

- Run `python3 scripts/check_env.py --network` to check Python version, discovered Chromium/Edge/Chrome binary, and reachability to OpenFreeMap / OSRM / Signal.
- If running inside a sandbox without outbound network access, request network access or run `build_map.py` on a host with internet connectivity (MapLibre vector tiles load from `tiles.openfreemap.org`).
- If no Chromium browser is installed on a headless server, run with `--html-only`: the generated `.html` file is completely self-contained and opens directly in any desktop browser.
