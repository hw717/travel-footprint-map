#!/usr/bin/env python3
"""
旅图 (LvTu) · Single-command end-to-end CLI for Travel Footprint Map & Live Trip Planning (v3.0).

Examples:
  # Footprint replay mode (default)
  python build_map.py itinerary.xlsx -o ./output
  python build_map.py itinerary.csv --trip "华夏铁道与自驾漫游" --theme editorial-warm -o ./output

  # Live trip planning mode (queries SBB OpenData + OSRM durations + optional Amadeus, exports CSV/XLSX/MD)
  python build_map.py trip_plan.json --plan --start-date 2026-12-20 -o ./output
  python build_map.py draft_plan.csv --plan --estimate-missing -o ./output

  # Instant re-render after tweaking labels (no network re-fetch)
  python build_map.py ./output/trip_spec.json --skip-fetch --routes ./output/trip_routes.geojson -o ./output
"""

import argparse
import json
import os
import re
import sys

from parse_itinerary import parse_file
from plan_schedules import (
    export_spec_csv,
    export_spec_markdown,
    export_spec_xlsx,
    plan_trip_schedules,
    validate_connections,
)
from fetch_routes import resolve_and_fetch
from render_map import render_trip


def safe_filename(name):
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", (name or "lvtu_map").strip())
    return cleaned.strip(" ._") or "lvtu_map"


def main():
    parser = argparse.ArgumentParser(description="旅图 (LvTu): Build editorial travel footprint & trip planning maps.")
    parser.add_argument("input", help="Input itinerary file (.xlsx / .csv / .tsv / .md / .json).")
    parser.add_argument("-o", "--out-dir", default="./output", help="Output directory (default: ./output).")
    parser.add_argument("--trip", help="Select a specific trip name from a multi-trip spreadsheet.")
    parser.add_argument("--sheet", help="Worksheet name for .xlsx input.")
    parser.add_argument("--theme", choices=["editorial-warm", "editorial-nordic", "classic-atlas"], help="Override color theme.")
    parser.add_argument("--layout", choices=["auto", "landscape", "portrait"], help="Override map orientation.")
    parser.add_argument("--lang", choices=["auto", "zh", "en"], help="Override map language.")
    parser.add_argument("--plan", action="store_true", help="Enable v3.0 Trip Planning mode (live SBB/OSRM schedules, transfer checks, table exports).")
    parser.add_argument("--start-date", help="Planned trip start date YYYY-MM-DD (used with --plan).")
    parser.add_argument("--estimate-missing", action="store_true", help="Estimate duration-only times for legs without live APIs in CLI plan mode.")
    parser.add_argument("--export-tables", action="store_true", help="Export 8-column CSV/XLSX/Markdown itinerary tables (auto-enabled in plan mode).")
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

        plan_report = None
        is_plan = args.plan or (spec.get("trip_type") == "plan")
        if args.plan:
            spec, plan_report = plan_trip_schedules(
                spec,
                start_date=args.start_date,
                estimate_missing=args.estimate_missing,
                cache_path=cache_path,
            )
        elif is_plan:
            warnings = validate_connections(spec)
            plan_report = {"trip_type": "plan", "transfer_warnings": warnings}

        base = safe_filename(spec.get("title") or "lvtu_map")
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
        render_res["trip_type"] = resolved_spec.get("trip_type", "footprint")
        render_res["spec"] = spec_out
        render_res["routes"] = routes_out

        if is_plan or args.export_tables:
            csv_out = os.path.join(trip_dir, f"{base}_plan.csv")
            xlsx_out = os.path.join(trip_dir, f"{base}_plan.xlsx")
            md_out = os.path.join(trip_dir, f"{base}_plan.md")
            export_spec_csv(resolved_spec, csv_out)
            export_spec_xlsx(resolved_spec, xlsx_out)
            export_spec_markdown(resolved_spec, md_out)
            render_res["plan_csv"] = csv_out
            render_res["plan_xlsx"] = xlsx_out
            render_res["plan_md"] = md_out

        if plan_report is not None:
            render_res["plan_report"] = plan_report

        results.append(render_res)

    print(json.dumps(results[0] if len(results) == 1 else results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
