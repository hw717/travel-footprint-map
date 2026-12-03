#!/usr/bin/env python3
"""
Single-command end-to-end CLI for travel-footprint-map.

Examples:
  python build_map.py itinerary.xlsx -o ./output
  python build_map.py itinerary.csv --trip "阿尔卑斯铁道环线" --theme editorial-nordic -o ./output
  python build_map.py trip_spec.json -o ./output
  python build_map.py trip_spec.json --skip-fetch --routes ./output/routes.geojson -o ./output
"""

import argparse
import json
import os
import re
import sys

from parse_itinerary import parse_file
from fetch_routes import resolve_and_fetch
from render_map import render_trip


def safe_filename(name):
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", (name or "travel_map").strip())
    return cleaned.strip(" ._") or "travel_map"


def main():
    parser = argparse.ArgumentParser(description="Build editorial travel footprint maps from tables or TripSpec JSON.")
    parser.add_argument("input", help="Input itinerary file (.xlsx / .csv / .tsv / .md / .json).")
    parser.add_argument("-o", "--out-dir", default="./output", help="Output directory (default: ./output).")
    parser.add_argument("--trip", help="Select a specific trip name from a multi-trip spreadsheet.")
    parser.add_argument("--sheet", help="Worksheet name for .xlsx input.")
    parser.add_argument("--theme", choices=["editorial-warm", "editorial-nordic", "classic-atlas"], help="Override color theme.")
    parser.add_argument("--layout", choices=["auto", "landscape", "portrait"], help="Override map orientation.")
    parser.add_argument("--lang", choices=["auto", "zh", "en"], help="Override map language.")
    parser.add_argument("--skip-fetch", action="store_true", help="Reuse existing --routes GeoJSON instead of re-querying OSM.")
    parser.add_argument("--routes", help="Existing routes.geojson path (used with --skip-fetch).")
    parser.add_argument("--html-only", action="store_true", help="Write standalone HTML without capturing PNG.")
    parser.add_argument("--browser", help="Explicit path to Chrome / Edge / Chromium binary.")
    parser.add_argument("--cache", help="Geocode cache JSON path (defaults to <out-dir>/.geocode_cache.json).")
    args = parser.parse_args()

    specs = parse_file(args.input, trip_filter=args.trip, sheet_name=args.sheet)
    os.makedirs(args.out_dir, exist_ok=True)
    cache_path = args.cache or os.path.join(args.out_dir, ".geocode_cache.json")

    results = []
    for spec in specs:
        if args.theme:
            spec["theme"] = args.theme
        if args.layout:
            spec["layout"] = args.layout
        if args.lang:
            spec["language"] = args.lang

        base = safe_filename(spec.get("title") or "travel_map")
        trip_dir = os.path.join(args.out_dir, base) if len(specs) > 1 else args.out_dir
        os.makedirs(trip_dir, exist_ok=True)

        spec_out = os.path.join(trip_dir, f"{base}_spec.json")
        routes_out = args.routes if (args.skip_fetch and args.routes) else os.path.join(trip_dir, f"{base}_routes.geojson")
        html_out = os.path.join(trip_dir, f"{base}.html")
        png_out = None if args.html_only else os.path.join(trip_dir, f"{base}.png")

        if args.skip_fetch and os.path.isfile(routes_out):
            resolved_spec = spec
            with open(routes_out, "r", encoding="utf-8") as f:
                geojson = json.load(f)
        else:
            resolved_spec, geojson = resolve_and_fetch(spec, cache_path=cache_path)
            with open(routes_out, "w", encoding="utf-8") as f:
                json.dump(geojson, f, ensure_ascii=False)
            with open(spec_out, "w", encoding="utf-8") as f:
                json.dump(resolved_spec, f, ensure_ascii=False, indent=2)

        render_res = render_trip(
            resolved_spec,
            geojson,
            out_png=png_out,
            out_html=html_out,
            browser_exe=args.browser,
        )
        render_res["title"] = resolved_spec.get("title")
        render_res["spec"] = spec_out
        render_res["routes"] = routes_out
        results.append(render_res)

    print(json.dumps(results[0] if len(results) == 1 else results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
