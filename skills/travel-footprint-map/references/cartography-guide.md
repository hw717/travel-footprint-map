# Editorial Cartography & Visual QA Guide

This guide documents the visual rules and JSON override knobs for `render_map.py`.

## Visual Grammar

- **Basemap**: Warm, low-saturation paper atlas (`#F4F2EC` land, `#C8DEE4` water, `#E7EFE1` parks, `#66625B` country borders, subtle Natural Earth relief). All default OpenMapTiles labels, POIs, buildings, and minor streets are stripped so the travel narrative stands out cleanly.
- **Line Hierarchy**:
  - Ground/rail/bus/driving/cycling legs render with **two passes**: dark casing (`7.4px`) beneath a low-saturation colored core (`4.1px`), ensuring crisp legibility against rivers, borders, and topography.
  - Flights render as a dashed curve (`10, 6.5`) over a soft land-colored halo (`5.2px`) with directional arrowheads placed proportional to projected pixel length.
  - Overlapping legs between the same stop pair automatically split via perpendicular pixel offset (`±3.2px`).
- **Layout Modes**:
  - **Landscape (`1760×1280+`)**: Best for east-west or balanced regional trips (`span_y / span_x <= 1.32`). Map on top; warm paper footer (`#FAF8F5`) below with serif title + date, dynamic mode legend, and 2–5 column chronological timetable.
  - **Portrait (`1280×1760`)**: Best for north-south elongated trips (`span_y / span_x > 1.32`). Map on left; 340px right sidebar with date at top, vertical Chinese serif title (`writing-mode: vertical-rl`), chronological itinerary, and vertical legend at bottom.
- **Distant Gateway Clipping (`auto_clip_outliers`)**:
  - When a flight-only origin/return hub lies far outside the destination region (e.g., flying from Brussels into a 5-city Spain trip), it is automatically marked `off_map: true`. The destination fills the frame and the flight arcs clip cleanly at the viewport edge with `自<出发地>` / `至<目的地>` (or `from ... / to ...`).

## Common Visual QA Tweaks (Edit `TripSpec` JSON, Re-render with `--skip-fetch`)

| Visual Issue | Exact JSON Fix in `<title>_spec.json` |
| :--- | :--- |
| A city label sits slightly too close to a line or another city | Set `stops[i].label = {"dx": -14, "dy": -8, "anchor": "end"}` |
| An airport IATA badge collides with its city name | Set `stops[i].label.airport_dx`, `airport_dy`, `airport_anchor` |
| A route code (`ICE 545`, `VY 8981`) sits in a tight spot | Set `legs[i].label = {"frac": 0.42, "dx": 16, "dy": -12, "anchor": "start"}` |
| A flight arc bows toward a crowded side | Set `legs[i].flight_bend` (e.g., `0.45` or `-0.45`; positive = left of track) |
| Map is zoomed slightly too tight or too loose | Set `viewport.center: [lon, lat]` and `viewport.zoom: 6.2` (or adjust `padding_ratio: 0.18`) |
| Auto inset appeared when not needed (or missed a tight cluster) | Set `inset.enabled: false` OR `inset: {"enabled": true, "bounds": [w, s, e, n], "position": "bottom-right", "title": "...", "subtitle": "..."}` |
| Too many or too few reference cities | Adjust `options.max_reference_cities` (default `16`, try `10`–`22`) or add custom cities in `context.reference_cities` |
| Want mountain relief more pronounced (e.g., Alps, Yunnan, Andes) | Raise `options.relief_opacity` to `0.34`–`0.42` |
| Want cool teal flight lines instead of terracotta red | Set `"theme": "editorial-nordic"` |
| Want per-leg distance shown instead of times | Set `options.show_distance: true`, `options.show_times: false` |
| Want elevations under city/pass labels | Populate `stops[i].elevation_m` and set `options.show_elevation: true` |

## Theme Summary

- **`editorial-warm`** (Default): Terracotta crimson flight (`#BD4B45`), amethyst purple HSR (`#9E66C0`), cobalt IC (`#4594D6`), forest regional (`#47966B`), warm golden ochre bus (`#DFAB42`), warm amber driving (`#E88B38`), sage teal cycling (`#4FA895`).
- **`editorial-nordic`**: Deep teal flight (`#2D6B73`), cobalt IC (`#4594D6`), forest RE/S (`#47966B`), amethyst ICE (`#A36BC4`).
- **`classic-atlas`**: Soft vintage parchment (`#EFECE2`) with muted ink tones.
