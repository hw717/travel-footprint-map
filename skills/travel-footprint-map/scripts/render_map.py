#!/usr/bin/env python3
"""
Generalized Editorial Travel Footprint Map Renderer (Python stdlib only).

Consumes canonical TripSpec JSON + GeoJSON routes and produces:
  1. A self-contained HTML poster (MapLibre GL JS + crisp collision-avoiding SVG overlay)
  2. A 2x High-DPI PNG screenshot captured via local Chrome / Edge / Chromium (zero-dep CDP)

Supports:
  - Automatic Landscape (bottom editorial footer) & Portrait (right sidebar + vertical serif title)
  - Automatic distant-gateway flight clipping ("自.../至..." or "from .../to ...")
  - Automatic dense-cluster inset map detection & framing
  - Automatic reference cities, crisp vector country flags, and sea/river labels from geo_context.json
  - Automatic collision-avoiding placement for labels, route tags, flags, and reference cities
  - Parallel route offsetting & round-trip indicators
"""

import argparse
import base64
import html as html_lib
import http.server
import json
import math
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

from check_env import find_browser


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(os.path.dirname(SCRIPT_DIR), "assets")
STYLE_PATH = os.path.join(ASSETS_DIR, "editorial_style.json")
THEMES_PATH = os.path.join(ASSETS_DIR, "themes.json")
GEO_CONTEXT_PATH = os.path.join(ASSETS_DIR, "geo_context.json")


def haversine_km(lon1, lat1, lon2, lat2):
    R = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * R * math.asin(min(1.0, math.sqrt(a)))


def mercator_x(lon):
    return (lon + 180.0) / 360.0


def mercator_y(lat):
    lat = max(-85.0, min(85.0, lat))
    s = math.sin(math.radians(lat))
    return 0.5 - math.log((1.0 + s) / (1.0 - s)) / (4.0 * math.pi)


def inv_mercator_lat(my):
    n = math.pi * (1.0 - 2.0 * my)
    return math.degrees(math.atan(math.sinh(n)))


def has_cjk(text):
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def detect_language(spec):
    lang = spec.get("language", "auto")
    if lang in ("zh", "en"):
        return lang
    blob = (spec.get("title") or "") + " " + " ".join(
        (s.get("name_zh") or "") + (s.get("name_local") or "") for s in spec.get("stops", [])
    )
    return "zh" if has_cjk(blob) else "en"


def detect_off_map_outliers(spec):
    """Automatically mark distant gateway flight-only airports as off_map so the main region shines."""
    vp = spec.get("viewport") or {}
    if not vp.get("auto_clip_outliers", True):
        return
    stops = spec.get("stops", [])
    legs = spec.get("legs", [])
    if len(stops) < 4:
        return

    # Find which modes touch each stop
    modes_by_stop = {s["id"]: set() for s in stops}
    for leg in legs:
        modes_by_stop.setdefault(leg["from"], set()).add(leg.get("mode", "rail"))
        modes_by_stop.setdefault(leg["to"], set()).add(leg.get("mode", "rail"))

    in_frame = [s for s in stops if not s.get("off_map")]
    for cand in list(in_frame):
        if modes_by_stop.get(cand["id"]) != {"flight"}:
            continue
        others = [s for s in in_frame if s["id"] != cand["id"]]
        if len(others) < 3:
            continue
        # Span of remaining stops
        max_other_dist = 0.0
        for i in range(len(others)):
            for j in range(i + 1, len(others)):
                d = haversine_km(others[i]["lon"], others[i]["lat"], others[j]["lon"], others[j]["lat"])
                if d > max_other_dist:
                    max_other_dist = d
        min_dist_to_others = min(
            haversine_km(cand["lon"], cand["lat"], o["lon"], o["lat"]) for o in others
        )
        if min_dist_to_others > max(480.0, 1.25 * max(max_other_dist, 120.0)):
            cand["off_map"] = True
            in_frame = [s for s in in_frame if s["id"] != cand["id"]]


def compute_layout_and_viewport(spec, routes_geojson):
    stops = spec.get("stops", [])
    in_frame_stops = [s for s in stops if not s.get("off_map") and s.get("lat") is not None and s.get("lon") is not None]
    if not in_frame_stops:
        in_frame_stops = [s for s in stops if s.get("lat") is not None and s.get("lon") is not None]

    in_frame_ids = {s["id"] for s in in_frame_stops}
    pts = [(s["lon"], s["lat"]) for s in in_frame_stops]
    for s in in_frame_stops:
        if s.get("airport_lon") is not None and s.get("airport_lat") is not None:
            pts.append((s["airport_lon"], s["airport_lat"]))

    # Include route coordinates for legs whose BOTH endpoints are in-frame
    for feat in routes_geojson.get("features", []):
        props = feat.get("properties", {})
        if props.get("from") in in_frame_ids and props.get("to") in in_frame_ids:
            for c in feat.get("geometry", {}).get("coordinates", []):
                pts.append((c[0], c[1]))

    lons = [p[0] for p in pts]
    lats = [p[1] for p in pts]
    min_lon, max_lon = min(lons), max(lons)
    min_lat, max_lat = min(lats), max(lats)

    mid_lat = (min_lat + max_lat) / 2.0
    span_x_km = max(10.0, haversine_km(min_lon, mid_lat, max_lon, mid_lat))
    span_y_km = max(10.0, haversine_km((min_lon + max_lon) / 2.0, min_lat, (min_lon + max_lon) / 2.0, max_lat))

    req_layout = spec.get("layout", "auto")
    if req_layout in ("landscape", "portrait"):
        layout = req_layout
    else:
        layout = "portrait" if (span_y_km / span_x_km) > 1.32 else "landscape"

    canvas = spec.get("canvas") or {}
    n_legs = len(spec.get("legs", []))
    n_stays = len(spec.get("stays", []))

    if layout == "portrait":
        w = int(canvas.get("width") or 1280)
        h = int(canvas.get("height") or 1760)
        sidebar_w = 340
        map_w, map_h = w - sidebar_w, h
        footer_h = 0
    else:
        w = int(canvas.get("width") or 1760)
        # Adapt footer height slightly for larger itineraries
        rows_est = math.ceil(max(1, n_legs + n_stays) / 3.0)
        footer_h = min(310, max(238, 128 + rows_est * 52))
        h = int(canvas.get("height") or (1030 + footer_h))
        map_w, map_h = w, h - footer_h
        sidebar_w = 0

    vp = spec.get("viewport") or {}
    pad = float(vp.get("padding_ratio", 0.15))
    mx1, mx2 = mercator_x(min_lon), mercator_x(max_lon)
    my1, my2 = mercator_y(max_lat), mercator_y(min_lat)
    dmx = max(mx2 - mx1, 0.0012)
    dmy = max(my2 - my1, 0.0012)

    avail_w = map_w * (1.0 - 2.0 * pad)
    avail_h = map_h * (1.0 - 2.0 * pad)
    z_x = math.log2(avail_w / (512.0 * dmx))
    z_y = math.log2(avail_h / (512.0 * dmy))
    auto_zoom = max(2.2, min(11.8, min(z_x, z_y)))
    auto_center = [
        round((min_lon + max_lon) / 2.0, 5),
        round(inv_mercator_lat((my1 + my2) / 2.0), 5),
    ]

    center = vp.get("center") or auto_center
    zoom = float(vp["zoom"]) if vp.get("zoom") is not None else round(auto_zoom, 3)

    return {
        "layout": layout,
        "w": w,
        "h": h,
        "map_w": map_w,
        "map_h": map_h,
        "footer_h": footer_h,
        "sidebar_w": sidebar_w,
        "center": center,
        "zoom": zoom,
        "bbox": [min_lon, min_lat, max_lon, max_lat],
        "span_km": max(span_x_km, span_y_km),
    }


def detect_inset(spec, layout_info, lang):
    """Detect whether a dense cluster of stops deserves a framed inset map."""
    inset_cfg = spec.get("inset") or {}
    enabled = inset_cfg.get("enabled", "auto")
    if enabled is False:
        return None

    stops = [s for s in spec.get("stops", []) if not s.get("off_map") and s.get("lat") is not None]
    stops_by_id = {s["id"]: s for s in stops}
    legs = spec.get("legs", [])

    # Explicit inset bounds or stop_ids
    if enabled is True and (inset_cfg.get("bounds") or inset_cfg.get("stop_ids")):
        if inset_cfg.get("bounds"):
            west, south, east, north = inset_cfg["bounds"]
            cluster_ids = [
                s["id"] for s in stops
                if west <= s["lon"] <= east and south <= s["lat"] <= north
            ]
        else:
            cluster_ids = [sid for sid in inset_cfg["stop_ids"] if sid in stops_by_id]
            clons = [stops_by_id[sid]["lon"] for sid in cluster_ids]
            clats = [stops_by_id[sid]["lat"] for sid in cluster_ids]
            pad_lon = max(0.18, (max(clons) - min(clons)) * 0.25)
            pad_lat = max(0.12, (max(clats) - min(clats)) * 0.28)
            west, east = min(clons) - pad_lon, max(clons) + pad_lon
            south, north = min(clats) - pad_lat, max(clats) + pad_lat
    else:
        # Auto detection: need >=5 total in-frame stops & >=3 stops packed within 22% of main span
        if enabled != "auto" or len(stops) < 5 or layout_info["layout"] == "portrait":
            return None
        b = layout_info["bbox"]
        main_span_deg = max(b[2] - b[0], b[3] - b[1], 0.5)
        thresh_deg = main_span_deg * 0.22

        best_cluster = []
        for s in stops:
            near = [
                o for o in stops
                if math.hypot(o["lon"] - s["lon"], o["lat"] - s["lat"]) <= thresh_deg
            ]
            if len(near) >= 3:
                near_ids = {o["id"] for o in near}
                internal_legs = sum(
                    1 for lg in legs
                    if lg["from"] in near_ids and lg["to"] in near_ids and lg.get("mode") != "flight"
                )
                if internal_legs >= 2 and len(near) > len(best_cluster):
                    best_cluster = near

        if not best_cluster or len(best_cluster) >= len(stops) - 1:
            return None

        cluster_ids = [s["id"] for s in best_cluster]
        clons = [s["lon"] for s in best_cluster]
        clats = [s["lat"] for s in best_cluster]
        dx = max(0.25, (max(clons) - min(clons)) * 0.30)
        dy = max(0.16, (max(clats) - min(clats)) * 0.34)
        west, east = min(clons) - dx, max(clons) + dx
        south, north = min(clats) - dy, max(clats) + dy

    iw = int(inset_cfg.get("width") or min(620, int(layout_info["map_w"] * 0.36)))
    ih = int(inset_cfg.get("height") or 318)
    imap_h = ih - 38

    # Compute inset center & zoom
    mx1, mx2 = mercator_x(west), mercator_x(east)
    my1, my2 = mercator_y(north), mercator_y(south)
    iz = min(
        math.log2((iw * 0.88) / (512.0 * max(mx2 - mx1, 0.0005))),
        math.log2((imap_h * 0.84) / (512.0 * max(my2 - my1, 0.0005))),
    )
    iz = max(layout_info["zoom"] + 1.0, min(12.2, iz))
    icenter = [round((west + east) / 2.0, 5), round(inv_mercator_lat((my1 + my2) / 2.0), 5)]

    # Pick least crowded corner
    pos = inset_cfg.get("position", "auto")
    if pos == "auto":
        cx, cy = layout_info["center"]
        corners = {
            "bottom-right": (1, -1),
            "bottom-left": (-1, -1),
            "top-left": (-1, 1),
            "top-right": (1, 1),
        }
        scores = {}
        for cname, (sx, sy) in corners.items():
            # Penalize top-right (scale bar) slightly and count stops in that quadrant
            penalty = 1.5 if cname == "top-right" else 0.0
            for s in stops:
                if (s["lon"] - cx) * sx > 0 and (s["lat"] - cy) * sy > 0:
                    penalty += 2.0
            scores[cname] = penalty
        pos = min(scores, key=scores.get)

    default_title = "区域详图" if lang == "zh" else "Regional Detail"
    default_sub = "密集路段与换乘放大图" if lang == "zh" else "Zoomed transfer & route detail"
    return {
        "title": inset_cfg.get("title") or default_title,
        "subtitle": inset_cfg.get("subtitle") or default_sub,
        "position": pos,
        "width": iw,
        "height": ih,
        "map_h": imap_h,
        "center": icenter,
        "zoom": round(iz, 3),
        "stop_ids": cluster_ids,
    }


def format_day_header(day_label, date_str, lang):
    day_clean = (day_label or "").strip()
    date_clean = (date_str or "").strip()

    # Format "Day 1" -> "第 1 天" in zh mode
    if lang == "zh" and day_clean:
        m = re.fullmatch(r"day\s*([0-9\-–—]+)", day_clean, flags=re.I)
        if m:
            day_clean = f"第 {m.group(1)} 天"

    # Format "2025-12-19" -> "12月19日" in zh mode or "Dec 19" in en mode
    if date_clean:
        m = re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$", date_clean)
        if m:
            mo, dy = int(m.group(2)), int(m.group(3))
            if lang == "zh":
                date_clean = f"{mo}月{dy}日"
            else:
                months = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
                date_clean = f"{months[mo]} {dy}"

    if day_clean and date_clean:
        return f"{day_clean} · {date_clean}"
    return day_clean or date_clean


def build_legend_items(spec, theme, lang):
    """Build dynamic legend items containing only modes & symbols used in this trip."""
    modes_cfg = theme["modes"]
    seen_modes = []
    mode_custom_labels = {}
    has_airport = False
    has_station = False
    has_pass = False

    for leg in spec.get("legs", []):
        m = leg.get("mode", "rail")
        if m not in seen_modes:
            seen_modes.append(m)
        if leg.get("mode_label") and m not in mode_custom_labels:
            mode_custom_labels[m] = leg["mode_label"]
        if m == "flight":
            has_airport = True
        else:
            has_station = True

    for st in spec.get("stops", []):
        if st.get("iata"):
            has_airport = True
        if st.get("role") == "pass":
            has_pass = True

    mode_order = ["flight", "rail_hsr", "rail_conventional", "rail_ic", "rail_local", "rail", "bus", "car", "bike", "ferry", "walk"]
    seen_modes.sort(key=lambda x: mode_order.index(x) if x in mode_order else 99)

    items = []
    for m in seen_modes:
        mc = modes_cfg.get(m, modes_cfg["rail"])
        label = mode_custom_labels.get(m) or (mc["default_zh"] if lang == "zh" else mc["default_en"])
        if m == "flight" or mc.get("dashed"):
            col = mc.get("color", mc.get("fill", "#BD4B45"))
            svg = (
                f'<svg width="44" height="14">'
                f'<line x1="2" y1="7" x2="42" y2="7" stroke="{col}" stroke-width="2.5" stroke-dasharray="6,4"/>'
                f'<polygon points="26,7 18,2.8 20,7 18,11.2" fill="{col}"/>'
                f'</svg>'
            )
        else:
            svg = (
                f'<svg width="40" height="12">'
                f'<line x1="3" y1="6" x2="37" y2="6" stroke="{mc["casing"]}" stroke-width="6.4" stroke-linecap="round"/>'
                f'<line x1="3" y1="6" x2="37" y2="6" stroke="{mc["fill"]}" stroke-width="3.5" stroke-linecap="round"/>'
                f'</svg>'
            )
        items.append((svg, label))

    # Point symbols
    stop_label = ("停靠城市" if has_airport else "停靠点") if lang == "zh" else "Stop / City"
    if all(lg.get("mode", "").startswith("rail") or lg.get("mode") == "flight" for lg in spec.get("legs", [])) and has_station:
        stop_label = "火车站 / 城市" if lang == "zh" else "Station / City"
    items.append((
        '<svg width="16" height="16"><circle cx="8" cy="8" r="5" fill="#FFFFFF" stroke="#282623" stroke-width="2.2"/></svg>',
        stop_label,
    ))
    if has_airport:
        fcol = modes_cfg["flight"]["color"]
        items.append((
            f'<svg width="16" height="16"><polygon points="8,1.8 14.2,8 8,14.2 1.8,8" fill="#FFFFFF" stroke="{fcol}" stroke-width="2.1"/></svg>',
            "机场" if lang == "zh" else "Airport",
        ))
    if has_pass:
        items.append((
            '<svg width="14" height="14"><path d="M3,3 L11,11 M11,3 L3,11" stroke="#5C554C" stroke-width="2" stroke-linecap="round"/></svg>',
            "垭口" if lang == "zh" else "Mountain Pass",
        ))
    opts = spec.get("options") or {}
    if opts.get("show_reference_cities", True):
        items.append((
            '<svg width="14" height="14"><circle cx="7" cy="7" r="3.6" fill="#B5AFA4"/></svg>',
            "主要城市" if lang == "zh" else "Major City",
        ))
    if opts.get("border_legend_label"):
        items.append((
            '<svg width="30" height="10"><line x1="1" y1="5" x2="29" y2="5" stroke="#66625B" stroke-width="1.6" stroke-dasharray="6,3,1.5,3"/></svg>',
            opts["border_legend_label"],
        ))
    return items


def build_itinerary_items_html(spec, routes_geojson, theme, lang, layout):
    stops_by_id = {s["id"]: s for s in spec.get("stops", [])}
    dist_by_leg = {
        f["properties"]["id"]: f["properties"].get("distance_km")
        for f in routes_geojson.get("features", [])
    }
    opts = spec.get("options") or {}
    show_dist = bool(opts.get("show_distance", False))
    show_times = bool(opts.get("show_times", True))
    modes_cfg = theme["modes"]

    def stop_label(sid, include_iata=False):
        s = stops_by_id.get(sid, {})
        name = (s.get("name_zh") or s.get("name_local") or sid) if lang == "zh" else (s.get("name_local") or s.get("name_zh") or sid)
        if include_iata and s.get("iata"):
            return f"{name} ({s['iata']})"
        return name

    def sort_key(date_s, day_s, seq):
        m_date = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", date_s or "")
        date_val = (int(m_date.group(1)), int(m_date.group(2)), int(m_date.group(3))) if m_date else (9999, 99, 99)
        m_day = re.search(r"(\d+)", day_s or "")
        day_val = int(m_day.group(1)) if m_day else 9999
        return (date_val, day_val, seq)

    short_mode_zh = {
        "flight": "航班", "rail_hsr": "高铁", "rail_conventional": "普速", "rail_ic": "城际",
        "rail_local": "区铁", "rail": "铁路", "bus": "大巴", "car": "自驾",
        "bike": "骑行", "ferry": "轮渡", "walk": "徒步",
    }
    short_mode_en = {
        "flight": "Flight", "rail_hsr": "HSR", "rail_conventional": "Conv. Rail", "rail_ic": "IC",
        "rail_local": "Regional", "rail": "Rail", "bus": "Bus", "car": "Drive",
        "bike": "Bike", "ferry": "Ferry", "walk": "Walk",
    }
    used_modes_count = len({lg.get("mode", "rail") for lg in spec.get("legs", [])})

    raw_items = []
    for idx, leg in enumerate(spec.get("legs", [])):
        hdr = format_day_header(leg.get("day_label", ""), leg.get("date", ""), lang)
        mode = leg.get("mode", "rail")
        is_flight = mode == "flight"
        arrow = " ↔ " if leg.get("round_trip") else " → "
        route_str = f"{stop_label(leg['from'], is_flight)}{arrow}{stop_label(leg['to'], is_flight)}"
        if leg.get("round_trip"):
            route_str += "（往返）" if lang == "zh" else " (RT)"
        code = (leg.get("code") or "").strip()
        if not code and (used_modes_count > 1 or leg.get("inferred_route")):
            code = (short_mode_zh if lang == "zh" else short_mode_en).get(mode, "")
        time_str = (leg.get("time") or "").strip() if show_times else ""
        dist = dist_by_leg.get(leg["id"])
        right_meta = time_str or (f"{dist:.0f} km" if (show_dist and dist) else "")
        col = leg.get("color") or modes_cfg.get(mode, modes_cfg["rail"]).get("label_color", "#545049")
        note = (leg.get("notes") or "").strip()
        corridor_lbl = (leg.get("corridor_label") or "").strip()
        dep_stn = (leg.get("departure_station") or "").strip()
        arr_stn = (leg.get("arrival_station") or "").strip()
        if not note and dep_stn and arr_stn:
            note = f"{dep_stn} → {arr_stn}"
        elif not note and corridor_lbl:
            note = corridor_lbl
        if leg.get("transfer_warning"):
            warn_txt = f"⚠ {leg['transfer_warning']}"
            note = f"{note} · {warn_txt}" if note else warn_txt
        raw_items.append((sort_key(leg.get("date", ""), leg.get("day_label", ""), idx), hdr, (route_str, code, right_meta, col, note)))

    for s_idx, st in enumerate(spec.get("stays", [])):
        note = (st.get("note") or "").strip()
        if not note:
            continue
        hdr = format_day_header(st.get("day_label", ""), st.get("date_range", ""), lang)
        raw_items.append((sort_key(st.get("date_range", ""), st.get("day_label", ""), 1000 + s_idx), hdr, (note, "", "", "#7D7870", "")))

    raw_items.sort(key=lambda x: x[0])

    # Group consecutive lines sharing the same day header in portrait mode
    entries = []
    for _, hdr, line_tuple in raw_items:
        if entries and hdr and entries[-1]["hdr"] == hdr and layout == "portrait":
            entries[-1]["lines"].append(line_tuple)
        else:
            entries.append({"hdr": hdr, "lines": [line_tuple]})

    if layout == "portrait":
        parts = []
        for ent in entries:
            parts.append('<div class="sb-block">')
            if ent["hdr"]:
                parts.append(f'<div class="sb-day">{html_lib.escape(ent["hdr"])}</div>')
            for route_str, code, right_meta, col, note in ent["lines"]:
                meta_html = f'<span class="sb-code" style="color:{col}">{html_lib.escape(code)}</span>' if code else ""
                time_html = f'<span class="sb-time">{html_lib.escape(right_meta)}</span>' if right_meta else ""
                parts.append(f'<div class="sb-line"><span class="sb-route">{html_lib.escape(route_str)}</span>{meta_html}{time_html}</div>')
                if note:
                    parts.append(f'<div class="sb-note">{html_lib.escape(note)}</div>')
            parts.append("</div>")
        return "\n".join(parts), 1

    # Landscape multi-column grid
    n = len(entries)
    req_cols = opts.get("footer_columns", "auto")
    if isinstance(req_cols, int) and 1 <= req_cols <= 5:
        ncols = req_cols
    else:
        if n <= 4:
            ncols = max(2, n)
        elif n <= 6:
            ncols = 3
        elif n <= 8:
            ncols = 4
        else:
            ncols = 4 if n <= 12 else 5

    parts = []
    for ent in entries:
        parts.append('<div class="tt-item">')
        if ent["hdr"]:
            parts.append(f'<div class="tt-day">{html_lib.escape(ent["hdr"])}</div>')
        for route_str, code, right_meta, col, note in ent["lines"]:
            code_html = f'<span class="tt-code" style="color:{col}">{html_lib.escape(code)}</span>' if code else ""
            time_html = f'<span class="tt-time">{html_lib.escape(right_meta)}</span>' if right_meta else ""
            parts.append(
                f'<div class="tt-row"><span class="tt-route">{html_lib.escape(route_str)}</span>'
                f'{code_html}{time_html}</div>'
            )
            if note:
                parts.append(f'<div class="tt-note">{html_lib.escape(note)}</div>')
        parts.append("</div>")
    return "\n".join(parts), ncols


def build_html(spec, routes_geojson, editorial_style, theme, geo_context, layout_info, inset_info, lang):
    w = layout_info["w"]
    h = layout_info["h"]
    map_w = layout_info["map_w"]
    map_h = layout_info["map_h"]
    footer_h = layout_info["footer_h"]
    sidebar_w = layout_info["sidebar_w"]
    layout = layout_info["layout"]

    # Adjust natural earth relief opacity if specified
    opts = spec.get("options") or {}
    relief_op = float(opts.get("relief_opacity", 0.25))
    style_copy = json.loads(json.dumps(editorial_style))
    for lyr in style_copy.get("layers", []):
        if lyr.get("id") == "background":
            lyr["paint"]["background-color"] = theme["land"]
        elif lyr.get("id") == "water":
            lyr["paint"]["fill-color"] = theme["water"]
        elif lyr.get("id") == "natural_earth":
            lyr["paint"]["raster-opacity"] = [
                "interpolate", ["linear"], ["zoom"],
                3, round(min(0.55, relief_op * 1.15), 2),
                7, round(relief_op * 0.78, 2),
                10, 0.0,
            ]

    legend_items = build_legend_items(spec, theme, lang)
    legend_html = "\n".join(
        f'<div class="legend-item">{svg}<span>{html_lib.escape(lbl)}</span></div>'
        for svg, lbl in legend_items
    )
    itin_html, ncols = build_itinerary_items_html(spec, routes_geojson, theme, lang, layout)

    title = html_lib.escape(spec.get("title") or ("旅图足迹" if lang == "zh" else "LvTu Map"))
    subtitle = html_lib.escape(spec.get("subtitle") or "")
    is_plan = (spec.get("trip_type") == "plan")
    plan_cfg = spec.get("planning") or {}
    as_of = (plan_cfg.get("data_as_of") or "").strip()
    if is_plan:
        badge_txt = "旅图规划 · 实时参考时刻" if lang == "zh" else "LVTU PLAN · LIVE SCHEDULE"
        plan_badge_html = f'<span class="plan-badge">{html_lib.escape(badge_txt)}</span>'
        plan_disclaimer = (
            f" &nbsp;|&nbsp; 旅图行程规划（班次时刻以承运商当日公布为准{(' · ' + as_of) if as_of else ''}）"
            if lang == "zh"
            else f" &nbsp;|&nbsp; LvTu Trip Plan (verify live carrier schedules{(' · ' + as_of) if as_of else ''})"
        )
    else:
        plan_badge_html = ""
        plan_disclaimer = ""
    attrib_html = (
        f'<div class="map-attrib">© OpenStreetMap contributors · openstreetmap.org/copyright &nbsp;|&nbsp; OpenFreeMap · OpenMapTiles · Natural Earth{plan_disclaimer}</div>'
        if opts.get("show_attribution", True) else ""
    )

    inset_html = ""
    if inset_info:
        pos_css = {
            "bottom-right": "right: 24px; bottom: 24px;",
            "bottom-left": "left: 24px; bottom: 38px;",
            "top-left": "left: 24px; top: 24px;",
            "top-right": "right: 24px; top: 68px;",
        }[inset_info["position"]]
        inset_html = f"""
        <div class="inset-frame" style="{pos_css} width:{inset_info['width']}px; height:{inset_info['height']}px;">
          <div class="inset-header">
            <span class="inset-title">{html_lib.escape(inset_info['title'])}</span>
            <span class="inset-subtitle">{html_lib.escape(inset_info['subtitle'])}</span>
          </div>
          <div class="inset-map-wrap">
            <div id="inset-map"></div>
            <svg id="inset-overlay" viewBox="0 0 {inset_info['width'] - 2} {inset_info['map_h']}" xmlns="http://www.w3.org/2000/svg"></svg>
            <div class="inset-scale">
              <div class="scale-labels"><span>0</span><span id="inset-scale-label">20 km</span></div>
              <div class="scale-line" id="inset-scale-line" style="width: 90px;"></div>
            </div>
          </div>
        </div>"""

    if layout == "portrait":
        body_inner = f"""
<div class="poster poster-portrait">
  <div class="map-stage" style="width:{map_w}px; height:{map_h}px; border-right:1px solid {theme['border_subtle']};">
    <div id="main-map"></div>
    <svg id="main-overlay" viewBox="0 0 {map_w} {map_h}" xmlns="http://www.w3.org/2000/svg"></svg>
    <div class="scale-bar-wrap">
      <div class="scale-labels"><span>0</span><span id="main-scale-label">100 km</span></div>
      <div class="scale-line" id="main-scale-line" style="width:140px;"><div class="scale-tick-mid"></div></div>
    </div>
    {attrib_html}
  </div>
  <div class="sidebar" style="width:{sidebar_w}px; height:{h}px;">
    <div class="sb-top">
      {f'<div class="sb-badge-row">{plan_badge_html}</div>' if plan_badge_html else ''}
      <div class="sb-date">{subtitle}</div>
      <div class="sb-title-wrap"><div class="sb-title">{title}</div></div>
    </div>
    <div class="sb-mid">
      {itin_html}
    </div>
    <div class="sb-bottom">
      <div class="legend legend-vertical">{legend_html}</div>
    </div>
  </div>
</div>"""
    else:
        body_inner = f"""
<div class="poster poster-landscape">
  <div class="map-stage" style="width:{map_w}px; height:{map_h}px; border-bottom:1px solid {theme['border_subtle']};">
    <div id="main-map"></div>
    <svg id="main-overlay" viewBox="0 0 {map_w} {map_h}" xmlns="http://www.w3.org/2000/svg"></svg>
    <div class="scale-bar-wrap">
      <div class="scale-labels"><span>0</span><span id="main-scale-label">100 km</span></div>
      <div class="scale-line" id="main-scale-line" style="width:160px;"><div class="scale-tick-mid"></div></div>
    </div>
    {attrib_html}
    {inset_html}
  </div>
  <div class="footer" style="width:{w}px; height:{footer_h}px;">
    <div class="footer-top">
      <div class="title-block">
        <div class="main-title">{title}</div>
        <div class="main-date">{subtitle}</div>
        {plan_badge_html}
      </div>
      <div class="legend">{legend_html}</div>
    </div>
    <div class="timetable-grid" style="grid-template-columns: repeat({ncols}, 1fr);">
      {itin_html}
    </div>
  </div>
</div>"""

    payload_json = json.dumps({
        "spec": spec,
        "routes": routes_geojson,
        "theme": theme,
        "geoContext": geo_context,
        "layoutInfo": layout_info,
        "insetInfo": inset_info,
        "lang": lang,
    }, ensure_ascii=False)
    style_json = json.dumps(style_copy, ensure_ascii=False)

    return f"""<!DOCTYPE html>
<html lang="{'zh-CN' if lang == 'zh' else 'en'}">
<head>
<meta charset="utf-8" />
<title>{title}</title>
<link href="https://cdn.jsdelivr.net/npm/maplibre-gl@4.7.1/dist/maplibre-gl.css" rel="stylesheet" />
<script src="https://cdn.jsdelivr.net/npm/maplibre-gl@4.7.1/dist/maplibre-gl.js" onerror="var s=document.createElement('script');s.src='https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js';document.head.appendChild(s);"></script>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {w}px; height: {h}px; overflow: hidden;
    background: {theme['paper']};
    font-family: "Noto Sans SC", "PingFang SC", "Microsoft YaHei", -apple-system, BlinkMacSystemFont, sans-serif;
    color: {theme['ink']};
    -webkit-font-smoothing: antialiased;
  }}
  .poster {{ width: {w}px; height: {h}px; display: flex; background: {theme['paper']}; }}
  .poster-landscape {{ flex-direction: column; }}
  .poster-portrait {{ flex-direction: row; }}
  .map-stage {{ position: relative; overflow: hidden; background: {theme['land']}; }}
  #main-map, #inset-map {{ width: 100%; height: 100%; }}
  #main-overlay, #inset-overlay {{ position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; z-index: 10; }}

  .scale-bar-wrap {{
    position: absolute; top: 20px; right: 26px; z-index: 20; pointer-events: none;
    font-size: 13px; color: #5C5851; font-weight: 500;
  }}
  .scale-labels {{ display: flex; justify-content: space-between; margin-bottom: 3px; letter-spacing: 0.2px; }}
  .scale-line {{ height: 6px; border-left: 1.5px solid #5C5851; border-right: 1.5px solid #5C5851; border-bottom: 1.5px solid #5C5851; position: relative; }}
  .scale-tick-mid {{ position: absolute; left: 50%; bottom: 0; height: 4px; border-left: 1px solid #5C5851; }}

  .map-attrib {{
    position: absolute; left: 16px; bottom: 10px; z-index: 20;
    font-size: 11px; color: #7D7870; background: rgba(244,242,236,0.75);
    padding: 2px 7px; border-radius: 2px; pointer-events: none;
  }}

  .inset-frame {{
    position: absolute; background: {theme['paper']};
    border: 1.4px solid #8E897F; box-shadow: 0 4px 18px rgba(40,36,28,0.12);
    z-index: 25; display: flex; flex-direction: column; overflow: hidden;
  }}
  .inset-header {{
    height: 38px; padding: 0 14px; background: {theme['paper']};
    border-bottom: 1px solid #DDD8CE; display: flex; align-items: center; justify-content: space-between;
  }}
  .inset-title {{ font-size: 15px; font-weight: 700; color: {theme['ink']}; }}
  .inset-subtitle {{ font-size: 12px; color: {theme['ink_muted']}; font-weight: 500; }}
  .inset-map-wrap {{ position: relative; flex: 1; width: 100%; background: {theme['land']}; }}
  .inset-scale {{ position: absolute; left: 14px; bottom: 11px; z-index: 20; font-size: 11px; color: #5C5851; font-weight: 500; }}
  .inset-scale .scale-line {{ height: 5px; border-width: 1.3px; }}

  /* Landscape Editorial Footer */
  .footer {{
    background: {theme['paper']}; padding: 18px 34px 16px 34px;
    display: flex; flex-direction: column; justify-content: flex-start; gap: 12px;
  }}
  .footer-top {{
    display: flex; align-items: center; justify-content: space-between;
    padding-bottom: 11px; border-bottom: 1px solid {theme['border_subtle']}; gap: 24px;
  }}
  .title-block {{ display: flex; align-items: baseline; gap: 18px; flex-shrink: 0; }}
  .main-title {{
    font-family: "Noto Serif SC", "Source Han Serif SC", "Songti SC", "STSong", "SimSun", Georgia, serif;
    font-size: 38px; font-weight: 500; letter-spacing: 3.5px; color: #22201D; line-height: 1.1;
  }}
  .main-date {{ font-size: 16px; font-weight: 400; color: {theme['ink_muted']}; letter-spacing: 0.5px; }}
  .plan-badge {{
    display: inline-block; font-size: 11.5px; font-weight: 600; letter-spacing: 0.6px;
    color: #8C3B34; background: rgba(189, 75, 69, 0.10); border: 1px solid rgba(189, 75, 69, 0.34);
    padding: 3px 9px; border-radius: 3px; white-space: nowrap; align-self: center;
  }}
  .sb-badge-row {{ display: flex; justify-content: flex-start; margin-bottom: -10px; }}
  .legend {{ display: flex; align-items: center; flex-wrap: wrap; gap: 20px; font-size: 14px; color: #35322E; justify-content: flex-end; }}
  .legend-item {{ display: flex; align-items: center; gap: 7px; white-space: nowrap; }}

  .timetable-grid {{
    display: grid; column-gap: 38px; row-gap: 10px; padding-top: 2px;
  }}
  .tt-item {{ display: flex; flex-direction: column; gap: 2px; min-width: 0; }}
  .tt-day {{ font-size: 12.2px; font-weight: 600; color: #7D776E; letter-spacing: 0.3px; }}
  .tt-row {{ display: flex; align-items: baseline; gap: 10px; font-size: 13.8px; line-height: 1.42; }}
  .tt-route {{ font-weight: 500; color: #24221F; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .tt-code {{ font-size: 12.6px; font-weight: 700; white-space: nowrap; letter-spacing: 0.2px; }}
  .tt-time {{ font-size: 12.8px; font-variant-numeric: tabular-nums; color: #5E5952; white-space: nowrap; margin-left: auto; }}
  .tt-note {{ font-size: 12px; color: #7D7870; line-height: 1.35; }}

  /* Portrait Editorial Sidebar */
  .sidebar {{
    background: {theme['paper']}; padding: 34px 28px 28px 28px;
    display: flex; flex-direction: column; justify-content: space-between;
  }}
  .sb-top {{ display: flex; flex-direction: column; gap: 22px; }}
  .sb-date {{ font-size: 15px; color: {theme['ink_muted']}; letter-spacing: 0.6px; }}
  .sb-title-wrap {{ display: flex; justify-content: center; padding: 14px 0 22px 0; }}
  .sb-title {{
    font-family: "Noto Serif SC", "Source Han Serif SC", "Songti SC", "STSong", "SimSun", Georgia, serif;
    font-size: 42px; font-weight: 500; letter-spacing: 7px; color: #22201D; line-height: 1.25;
    writing-mode: {'vertical-rl' if lang == 'zh' else 'horizontal-tb'};
    max-height: 540px;
  }}
  .sb-mid {{
    flex: 1; display: flex; flex-direction: column; justify-content: center; gap: 13px;
    border-top: 1px solid {theme['border_subtle']}; border-bottom: 1px solid {theme['border_subtle']};
    padding: 20px 0; margin: 12px 0; overflow: hidden;
  }}
  .sb-block {{ display: flex; flex-direction: column; gap: 3px; }}
  .sb-day {{ font-size: 13px; font-weight: 600; color: #7D776E; }}
  .sb-line {{ display: flex; align-items: baseline; flex-wrap: wrap; gap: 8px; font-size: 14.5px; line-height: 1.45; }}
  .sb-route {{ font-weight: 500; color: #24221F; }}
  .sb-code {{ font-size: 12.8px; font-weight: 700; }}
  .sb-time {{ font-size: 12.8px; font-variant-numeric: tabular-nums; color: #6B655D; margin-left: auto; }}
  .sb-note {{ font-size: 12.2px; color: #7D7870; }}
  .sb-bottom {{ padding-top: 10px; }}
  .legend-vertical {{ flex-direction: column; align-items: flex-start; gap: 11px; justify-content: flex-start; }}

  .halo {{ paint-order: stroke fill; stroke: rgba(244,242,236,0.90); stroke-linejoin: round; }}
  .halo-strong {{ paint-order: stroke fill; stroke: rgba(244,242,236,0.97); stroke-linejoin: round; }}
</style>
</head>
<body>
{body_inner}
<script>
const APP = {payload_json};
const EDITORIAL_STYLE = {style_json};

function svgEl(tag, attrs = {{}}) {{
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  return el;
}}

function ptsToPath(pts) {{
  let d = "";
  for (let i = 0; i < pts.length; i++) {{
    d += (i === 0 ? "M" : "L") + pts[i].x.toFixed(1) + "," + pts[i].y.toFixed(1);
  }}
  return d;
}}

function offsetPolylinePx(pts, offsetPx) {{
  if (!offsetPx || pts.length < 2) return pts;
  const out = [];
  for (let i = 0; i < pts.length; i++) {{
    const prev = pts[Math.max(0, i - 1)];
    const next = pts[Math.min(pts.length - 1, i + 1)];
    const dx = next.x - prev.x, dy = next.y - prev.y;
    const len = Math.hypot(dx, dy) || 1;
    out.push({{ x: pts[i].x + (-dy / len) * offsetPx, y: pts[i].y + (dx / len) * offsetPx }});
  }}
  return out;
}}

function clipPointsToViewport(pts, w, h, pad = 22) {{
  const inside = p => p.x >= -pad && p.x <= w + pad && p.y >= -pad && p.y <= h + pad;
  const res = [];
  for (let i = 0; i < pts.length; i++) {{
    if (inside(pts[i]) || (i > 0 && inside(pts[i - 1])) || (i < pts.length - 1 && inside(pts[i + 1]))) {{
      res.push(pts[i]);
    }}
  }}
  return res;
}}

function pointAtFraction(pts, frac) {{
  if (pts.length < 2) return {{ x: pts[0]?.x || 0, y: pts[0]?.y || 0, angle: 0, nx: 0, ny: -1 }};
  const cum = [0];
  for (let i = 1; i < pts.length; i++) {{
    cum.push(cum[i - 1] + Math.hypot(pts[i].x - pts[i - 1].x, pts[i].y - pts[i - 1].y));
  }}
  const target = cum[cum.length - 1] * frac;
  let idx = 1;
  while (idx < cum.length - 1 && cum[idx] < target) idx++;
  const p1 = pts[idx - 1], p2 = pts[idx];
  const segLen = Math.hypot(p2.x - p1.x, p2.y - p1.y) || 1;
  const t = (target - cum[idx - 1]) / segLen;
  const x = p1.x + (p2.x - p1.x) * t;
  const y = p1.y + (p2.y - p1.y) * t;
  const dx = p2.x - p1.x, dy = p2.y - p1.y;
  const angle = Math.atan2(dy, dx) * 180 / Math.PI;
  return {{ x, y, angle, nx: -dy / segLen, ny: dx / segLen }};
}}

function drawArrowAtFraction(svg, pts, frac, color, size = 11) {{
  if (pts.length < 2) return;
  const pt = pointAtFraction(pts, frac);
  const g = svgEl("g", {{ transform: `translate(${{pt.x.toFixed(1)}},${{pt.y.toFixed(1)}}) rotate(${{pt.angle.toFixed(1)}})` }});
  g.appendChild(svgEl("polygon", {{
    points: `${{size * 0.68}},0 ${{-size * 0.55}},${{-size * 0.48}} ${{-size * 0.25}},0 ${{-size * 0.55}},${{size * 0.48}}`,
    fill: color, stroke: APP.theme.land, "stroke-width": "1.2", "stroke-linejoin": "round"
  }}));
  svg.appendChild(g);
}}

function drawDoubleHeadMiniArrow(svg, x, y, angleDeg, color) {{
  const g = svgEl("g", {{ transform: `translate(${{x.toFixed(1)}},${{y.toFixed(1)}}) rotate(${{angleDeg.toFixed(1)}})` }});
  g.appendChild(svgEl("line", {{ x1: -10, y1: 0, x2: 10, y2: 0, stroke: color, "stroke-width": "1.7" }}));
  g.appendChild(svgEl("polygon", {{ points: "13,0 7.5,-3.2 9,0 7.5,3.2", fill: color }}));
  g.appendChild(svgEl("polygon", {{ points: "-13,0 -7.5,-3.2 -9,0 -7.5,3.2", fill: color }}));
  svg.appendChild(g);
}}

function estimateTextWidth(str, fontSize) {{
  if (!str) return 0;
  let units = 0;
  for (const ch of str) {{
    units += /[\u4e00-\u9fff\u3000-\u30ff]/.test(ch) ? 1.02 : 0.58;
  }}
  return units * fontSize;
}}

function makeTextBox(x, y, w, h, anchor) {{
  let x1 = x;
  if (anchor === "middle") x1 = x - w / 2;
  else if (anchor === "end") x1 = x - w;
  return {{ x1: x1 - 4, y1: y - h * 0.85 - 3, x2: x1 + w + 4, y2: y + h * 0.25 + 3 }};
}}

function boxesOverlap(a, b) {{
  return !(a.x2 < b.x1 || a.x1 > b.x2 || a.y2 < b.y1 || a.y1 > b.y2);
}}

function scoreBox(box, placedBoxes, routeSamples, vw, vh) {{
  let score = 0;
  if (box.x1 < 14 || box.y1 < 14 || box.x2 > vw - 14 || box.y2 > vh - 14) score += 10000;
  for (const pb of placedBoxes) {{
    if (boxesOverlap(box, pb)) {{
      const ix = Math.min(box.x2, pb.x2) - Math.max(box.x1, pb.x1);
      const iy = Math.min(box.y2, pb.y2) - Math.max(box.y1, pb.y1);
      score += 800 + ix * iy * 0.5;
    }}
  }}
  for (let i = 0; i < routeSamples.length; i++) {{
    const p = routeSamples[i];
    if (p.x >= box.x1 - 5 && p.x <= box.x2 + 5 && p.y >= box.y1 - 5 && p.y <= box.y2 + 5) {{
      score += 45;
    }}
  }}
  return score;
}}

function drawFlagGraphic(g, spec) {{
  const W = 22, H = 15, Y0 = -12;
  const f = spec || {{ type: "h3", colors: ["#888", "#EEE", "#666"] }};
  const rect = (x, y, w, h, fill) => g.appendChild(svgEl("rect", {{ x, y, width: w, height: h, fill }}));

  if (f.type === "h3") {{
    for (let i = 0; i < 3; i++) rect(0, Y0 + i * 5, W, 5, f.colors[i]);
  }} else if (f.type === "v3") {{
    const sw = W / 3;
    for (let i = 0; i < 3; i++) rect(i * sw, Y0, sw + 0.2, H, f.colors[i]);
  }} else if (f.type === "h2") {{
    rect(0, Y0, W, H / 2, f.colors[0]);
    rect(0, Y0 + H / 2, W, H / 2, f.colors[1]);
  }} else if (f.type === "h3w" || f.type === "h5") {{
    const total = f.weights.reduce((a, b) => a + b, 0);
    let cy = Y0;
    for (let i = 0; i < f.colors.length; i++) {{
      const hh = H * (f.weights[i] / total);
      rect(0, cy, W, hh + 0.2, f.colors[i]);
      cy += hh;
    }}
  }} else if (f.type === "h3_dot") {{
    for (let i = 0; i < 3; i++) rect(0, Y0 + i * 5, W, 5, f.colors[i]);
    g.appendChild(svgEl("circle", {{ cx: W / 2, cy: Y0 + H / 2, r: 2.1, fill: f.dot }}));
  }} else if (f.type === "v3_dot") {{
    const sw = W / 3;
    for (let i = 0; i < 3; i++) rect(i * sw, Y0, sw + 0.2, H, f.colors[i]);
    g.appendChild(svgEl("circle", {{ cx: W / 2, cy: Y0 + H / 2, r: 2.2, fill: f.dot }}));
  }} else if (f.type === "circle") {{
    rect(0, Y0, W, H, f.bg);
    g.appendChild(svgEl("circle", {{ cx: W / 2, cy: Y0 + H / 2, r: 4.1, fill: f.fg }}));
  }} else if (f.type === "ch") {{
    rect(0, Y0, W, H, "#C9242B");
    rect(W / 2 - 1.7, Y0 + 3, 3.4, 9, "#FFFFFF");
    rect(W / 2 - 4.5, Y0 + 5.8, 9, 3.4, "#FFFFFF");
  }} else if (f.type === "pt") {{
    rect(0, Y0, 8.8, H, "#1F6D39");
    rect(8.8, Y0, 13.2, H, "#C1272D");
    g.appendChild(svgEl("circle", {{ cx: 8.8, cy: Y0 + H / 2, r: 2.7, fill: "#E5B822" }}));
  }} else if (f.type === "gb") {{
    rect(0, Y0, W, H, "#1D3B78");
    g.appendChild(svgEl("line", {{ x1: 0, y1: Y0, x2: W, y2: Y0 + H, stroke: "#FFFFFF", "stroke-width": 3 }}));
    g.appendChild(svgEl("line", {{ x1: W, y1: Y0, x2: 0, y2: Y0 + H, stroke: "#FFFFFF", "stroke-width": 3 }}));
    g.appendChild(svgEl("line", {{ x1: 0, y1: Y0, x2: W, y2: Y0 + H, stroke: "#C42A32", "stroke-width": 1.3 }}));
    g.appendChild(svgEl("line", {{ x1: W, y1: Y0, x2: 0, y2: Y0 + H, stroke: "#C42A32", "stroke-width": 1.3 }}));
    rect(W / 2 - 2.3, Y0, 4.6, H, "#FFFFFF");
    rect(0, Y0 + H / 2 - 2.3, W, 4.6, "#FFFFFF");
    rect(W / 2 - 1.3, Y0, 2.6, H, "#C42A32");
    rect(0, Y0 + H / 2 - 1.3, W, 2.6, "#C42A32");
  }} else if (f.type === "nordic") {{
    rect(0, Y0, W, H, f.bg);
    rect(6.5, Y0, 3.0, H, f.cross);
    rect(0, Y0 + 6.0, W, 3.0, f.cross);
  }} else if (f.type === "nordic2") {{
    rect(0, Y0, W, H, f.bg);
    rect(6.0, Y0, 4.0, H, f.outer);
    rect(0, Y0 + 5.5, W, 4.0, f.outer);
    rect(7.0, Y0, 2.0, H, f.inner);
    rect(0, Y0 + 6.5, W, 2.0, f.inner);
  }} else if (f.type === "cz") {{
    rect(0, Y0, W, H / 2, "#FFFFFF");
    rect(0, Y0 + H / 2, W, H / 2, "#C62832");
    g.appendChild(svgEl("polygon", {{ points: `0,${{Y0}} 10,${{Y0 + H / 2}} 0,${{Y0 + H}}`, fill: "#1F448B" }}));
  }} else if (f.type === "kr") {{
    rect(0, Y0, W, H, "#FFFFFF");
    g.appendChild(svgEl("circle", {{ cx: W / 2, cy: Y0 + H / 2, r: 3.7, fill: "#C42A32" }}));
    g.appendChild(svgEl("path", {{ d: `M ${{W/2-3.7}},${{Y0+H/2}} A 3.7,3.7 0 0,0 ${{W/2+3.7}},${{Y0+H/2}} Z`, fill: "#1F448B" }}));
  }} else if (f.type === "br") {{
    rect(0, Y0, W, H, "#238042");
    g.appendChild(svgEl("polygon", {{ points: `${{W/2}},${{Y0+2}} ${{W-2.5}},${{Y0+H/2}} ${{W/2}},${{Y0+H-2}} 2.5,${{Y0+H/2}}`, fill: "#E7C230" }}));
    g.appendChild(svgEl("circle", {{ cx: W / 2, cy: Y0 + H / 2, r: 2.7, fill: "#1F448B" }}));
  }} else if (f.type === "canton_stripes") {{
    for (let i = 0; i < 7; i++) rect(0, Y0 + i * (H / 7), W, H / 7 + 0.2, i % 2 === 0 ? f.c1 : f.c2);
    rect(0, Y0, W * 0.45, H * 0.55, f.canton);
  }} else if (f.type === "canton_solid") {{
    rect(0, Y0, W, H, f.bg);
    rect(0, Y0, W * 0.48, H * 0.52, f.canton);
    rect(W * 0.2, Y0, 2, H * 0.52, "#FFFFFF");
    rect(0, Y0 + H * 0.22, W * 0.48, 2, "#FFFFFF");
  }} else if (f.type === "h2_canton") {{
    rect(0, Y0, W, H / 2, f.top);
    rect(0, Y0 + H / 2, W, H / 2, f.bottom);
    rect(0, Y0, 8, H / 2, f.canton);
  }} else if (f.type === "solid_star" || f.type === "center_star") {{
    rect(0, Y0, W, H, f.bg);
    const cx = f.type === "center_star" ? W / 2 : 5.2;
    const cy = f.type === "center_star" ? Y0 + H / 2 : Y0 + 4.8;
    g.appendChild(svgEl("circle", {{ cx, cy, r: 2.4, fill: f.fg }}));
  }} else if (f.type === "crescent") {{
    rect(0, Y0, W, H, f.bg);
    g.appendChild(svgEl("circle", {{ cx: 9.5, cy: Y0 + H / 2, r: 3.8, fill: f.fg }}));
    g.appendChild(svgEl("circle", {{ cx: 10.9, cy: Y0 + H / 2, r: 3.0, fill: f.bg }}));
    g.appendChild(svgEl("circle", {{ cx: 14.3, cy: Y0 + H / 2, r: 1.3, fill: f.fg }}));
  }} else if (f.type === "ring") {{
    rect(0, Y0, W, H, f.bg);
    g.appendChild(svgEl("circle", {{ cx: W / 2, cy: Y0 + H / 2, r: 2.5, fill: "none", stroke: f.fg, "stroke-width": 1.2 }}));
  }} else if (f.type === "left_h3") {{
    for (let i = 0; i < 3; i++) rect(5.5, Y0 + i * 5, W - 5.5, 5, f.colors[i]);
    rect(0, Y0, 5.8, H, f.left);
  }}
  g.appendChild(svgEl("rect", {{ x: 0, y: Y0, width: W, height: H, fill: "none", stroke: "#8D8880", "stroke-width": "0.6" }}));
}}

function chooseNiceScaleKm(map, targetMinPx = 95, targetMaxPx = 215) {{
  const center = map.getCenter();
  const kmPerDegLon = 111.320 * Math.cos(center.lat * Math.PI / 180);
  const p1 = map.project([center.lng, center.lat]);
  const p2 = map.project([center.lng + 1.0 / kmPerDegLon, center.lat]);
  const pxPerKm = Math.abs(p2.x - p1.x);
  const steps = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000];
  let best = steps[0];
  for (const km of steps) {{
    const px = km * pxPerKm;
    if (px >= targetMinPx && px <= targetMaxPx) return {{ km, px }};
    if (px < targetMaxPx) best = km;
  }}
  return {{ km: best, px: Math.max(60, Math.min(240, best * pxPerKm)) }};
}}

function updateScaleBar(map, lineElId, labelElId, minPx, maxPx) {{
  const {{ km, px }} = chooseNiceScaleKm(map, minPx, maxPx);
  document.getElementById(lineElId).style.width = px.toFixed(1) + "px";
  document.getElementById(labelElId).textContent = km + " km";
}}

function computeRouteOffsets(features, map, scale = 1.0) {{
  // Detect legs that share endpoints (e.g. A->B and B->A, or round-trip overlapping another corridor)
  const pairGroups = {{}};
  for (const feat of features) {{
    const p = feat.properties;
    if (p.mode === "flight") continue;
    const key = [p.from, p.to].sort().join("::");
    (pairGroups[key] = pairGroups[key] || []).push(p.id);
  }}
  const offsets = {{}};
  for (const ids of Object.values(pairGroups)) {{
    if (ids.length === 1) {{
      offsets[ids[0]] = 0;
    }} else {{
      const step = 3.2 * scale;
      const start = -step * (ids.length - 1) / 2;
      ids.forEach((id, i) => {{ offsets[id] = start + i * step; }});
    }}
  }}
  return offsets;
}}

function renderLayer(map, svgId, vw, vh, opts = {{}}) {{
  const {{ isInset = false, insetBounds = null, insetStopSet = null }} = opts;
  const svg = document.getElementById(svgId);
  svg.innerHTML = "";

  const spec = APP.spec;
  const theme = APP.theme;
  const modesCfg = theme.modes;
  const lang = APP.lang;
  const sOpts = spec.options || {{}};
  const stopsById = Object.fromEntries((spec.stops || []).map(s => [s.id, s]));

  // Occupancy tracker for collision avoidance
  const placedBoxes = [];
  if (!isInset) {{
    // Reserve scale bar (top-right) & attribution (bottom-left)
    placedBoxes.push({{ x1: vw - 255, y1: 0, x2: vw, y2: 62 }});
    placedBoxes.push({{ x1: 0, y1: vh - 36, x2: 520, y2: vh }});
    if (APP.insetInfo) {{
      const inf = APP.insetInfo;
      if (inf.position === "bottom-right") placedBoxes.push({{ x1: vw - inf.width - 36, y1: vh - inf.height - 36, x2: vw, y2: vh }});
      else if (inf.position === "bottom-left") placedBoxes.push({{ x1: 0, y1: vh - inf.height - 50, x2: inf.width + 36, y2: vh }});
      else if (inf.position === "top-left") placedBoxes.push({{ x1: 0, y1: 0, x2: inf.width + 36, y2: inf.height + 36 }});
      else if (inf.position === "top-right") placedBoxes.push({{ x1: vw - inf.width - 36, y1: 56, x2: vw, y2: 76 + inf.height }});
    }}
  }} else {{
    placedBoxes.push({{ x1: 0, y1: vh - 46, x2: 145, y2: vh }});
  }}

  // 1. Inset dashed reference box on main map
  if (!isInset && insetBounds) {{
    const tl = map.project([insetBounds.getWest(), insetBounds.getNorth()]);
    const br = map.project([insetBounds.getEast(), insetBounds.getSouth()]);
    svg.appendChild(svgEl("rect", {{
      x: tl.x.toFixed(1), y: tl.y.toFixed(1),
      width: (br.x - tl.x).toFixed(1), height: (br.y - tl.y).toFixed(1),
      fill: "rgba(255,252,246,0.13)", stroke: "#8B857B", "stroke-width": "1.2", "stroke-dasharray": "5,4"
    }}));
    const lbl = svgEl("text", {{
      x: (br.x - 2).toFixed(1), y: (br.y + 15).toFixed(1),
      "text-anchor": "end", "font-size": "11.5", fill: "#7A746B", class: "halo", "stroke-width": "3"
    }});
    lbl.textContent = lang === "zh" ? "见放大图" : "Detail Inset";
    svg.appendChild(lbl);
  }}

  // Collect projected routes
  const features = APP.routes.features || [];
  const offsets = computeRouteOffsets(features, map, isInset ? 0.92 : 1.0);
  const groundFeats = features.filter(f => f.properties.mode !== "flight");
  const flightFeats = features.filter(f => f.properties.mode === "flight");
  const routeSamples = [];

  const projectedGround = [];
  for (const feat of groundFeats) {{
    const rawPts = feat.geometry.coordinates.map(c => map.project(c));
    const visPts = clipPointsToViewport(rawPts, vw, vh, 40);
    if (visPts.length < 2) continue;
    const shifted = offsetPolylinePx(visPts, offsets[feat.properties.id] || 0);
    projectedGround.push({{ feat, pts: shifted }});
    const stride = Math.max(1, Math.floor(shifted.length / 45));
    for (let i = 0; i < shifted.length; i += stride) routeSamples.push(shifted[i]);
  }}

  const projectedFlights = [];
  if (!isInset) {{
    for (const feat of flightFeats) {{
      const rawPts = feat.geometry.coordinates.map(c => map.project(c));
      const visPts = clipPointsToViewport(rawPts, vw, vh, 24);
      if (visPts.length < 2) continue;
      projectedFlights.push({{ feat, pts: visPts }});
      const stride = Math.max(1, Math.floor(visPts.length / 35));
      for (let i = 0; i < visPts.length; i += stride) routeSamples.push(visPts[i]);
    }}
  }}

  // Reserve SVG groups for crisp z-order:
  // gContext (water, countries, refCities) < gRoutes < gMarkers < gLabels
  const gContext = svgEl("g");
  const gRoutes = svgEl("g");
  const gMarkers = svgEl("g");
  const gLabels = svgEl("g");
  svg.appendChild(gContext);
  svg.appendChild(gRoutes);
  svg.appendChild(gMarkers);
  svg.appendChild(gLabels);

  // 2. Draw Ground Routes (Pass 1 casings, Pass 2 fills)
  const casingW = isInset ? 6.0 : 7.4;
  const fillW = isInset ? 3.3 : 4.1;
  for (const item of projectedGround) {{
    const m = item.feat.properties.mode;
    const mc = modesCfg[m] || modesCfg.rail;
    const isRT = item.feat.properties.round_trip;
    gRoutes.appendChild(svgEl("path", {{
      d: ptsToPath(item.pts), fill: "none",
      stroke: mc.casing || "#282623", "stroke-width": isRT ? casingW - 1.0 : casingW,
      "stroke-linecap": "round", "stroke-linejoin": "round"
    }}));
  }}
  for (const item of projectedGround) {{
    const m = item.feat.properties.mode;
    const mc = modesCfg[m] || modesCfg.rail;
    const isRT = item.feat.properties.round_trip;
    gRoutes.appendChild(svgEl("path", {{
      d: ptsToPath(item.pts), fill: "none",
      stroke: item.feat.properties.color || mc.fill || "#9E66C0",
      "stroke-width": isRT ? fillW - 0.6 : fillW,
      "stroke-linecap": "round", "stroke-linejoin": "round"
    }}));
  }}

  // 3. Draw Flights (halo + dashed line + directional arrowheads)
  const flightCol = modesCfg.flight.color;
  for (const item of projectedFlights) {{
    const pts = item.pts;
    gRoutes.appendChild(svgEl("path", {{
      d: ptsToPath(pts), fill: "none", stroke: theme.land,
      "stroke-width": 5.2, "stroke-linecap": "round", opacity: 0.74
    }}));
    gRoutes.appendChild(svgEl("path", {{
      d: ptsToPath(pts), fill: "none", stroke: flightCol,
      "stroke-width": 2.9, "stroke-dasharray": "10,6.5", "stroke-linecap": "round"
    }}));
    // Place 1 to 3 arrowheads proportional to projected pixel length
    let pxLen = 0;
    for (let i = 1; i < pts.length; i++) pxLen += Math.hypot(pts[i].x - pts[i - 1].x, pts[i].y - pts[i - 1].y);
    const fracs = pxLen > 620 ? [0.24, 0.54, 0.82] : (pxLen > 280 ? [0.32, 0.70] : [0.50]);
    for (const f of fracs) drawArrowAtFraction(gRoutes, pts, f, flightCol, 11.2);
  }}

  // 4. Draw Visited Stops & Airports + Collision-Avoiding Labels
  const activeStops = (spec.stops || []).filter(s => {{
    if (s.off_map || s.lat == null || s.lon == null) return false;
    const p = map.project([s.lon, s.lat]);
    return p.x >= 8 && p.x <= vw - 8 && p.y >= 8 && p.y <= vh - 8;
  }});

  // Reserve all stop & airport markers before placing labels
  for (const st of activeStops) {{
    const p = map.project([st.lon, st.lat]);
    placedBoxes.push({{ x1: p.x - 10, y1: p.y - 10, x2: p.x + 10, y2: p.y + 10 }});
    if (!isInset && st.iata && st.airport_lon != null && st.airport_lat != null) {{
      const ap = map.project([st.airport_lon, st.airport_lat]);
      placedBoxes.push({{ x1: ap.x - 10, y1: ap.y - 10, x2: ap.x + 10, y2: ap.y + 10 }});
    }}
  }}

  for (const st of activeStops) {{
    const p = map.project([st.lon, st.lat]);
    const role = st.role || "visited";
    const inInsetBox = !isInset && insetStopSet && insetStopSet.has(st.id);

    if (role === "pass") {{
      gMarkers.appendChild(svgEl("path", {{
        d: `M${{(p.x-5).toFixed(1)}},${{(p.y-5).toFixed(1)}} L${{(p.x+5).toFixed(1)}},${{(p.y+5).toFixed(1)}} M${{(p.x+5).toFixed(1)}},${{(p.y-5).toFixed(1)}} L${{(p.x-5).toFixed(1)}},${{(p.y+5).toFixed(1)}}`,
        stroke: "#5C554C", "stroke-width": 2.2, "stroke-linecap": "round"
      }}));
    }} else if (role === "hub") {{
      gMarkers.appendChild(svgEl("circle", {{
        cx: p.x.toFixed(1), cy: p.y.toFixed(1), r: isInset ? 3.8 : 4.2,
        fill: theme.paper, stroke: "#5A5650", "stroke-width": 1.8
      }}));
    }} else {{
      const r = isInset ? 5.6 : (inInsetBox ? 4.6 : 6.8);
      gMarkers.appendChild(svgEl("circle", {{
        cx: p.x.toFixed(1), cy: p.y.toFixed(1), r: r,
        fill: "#FFFFFF", stroke: "#282623", "stroke-width": isInset ? 2.2 : (inInsetBox ? 2.0 : 2.5)
      }}));
    }}

    // Label placement (suppress minor crowded labels inside main-map inset region)
    const lcfg = st.label || {{}};
    if (lcfg.hidden) continue;
    if (inInsetBox && insetStopSet.size > 3 && role !== "visited") continue;

    const mainText = lang === "zh" ? (st.name_zh || st.name_local || st.id) : (st.name_local || st.name_zh || st.id);
    const subText = (lang === "zh" && st.name_zh && st.name_local && st.name_zh !== st.name_local) ? st.name_local : "";
    const elevText = (sOpts.show_elevation && st.elevation_m) ? `${{st.elevation_m}} m` : "";

    const zhSize = (role === "hub" || role === "pass") ? 13.5 : (isInset ? 14.8 : 19.5);
    const enSize = (role === "hub" || role === "pass") ? 11.0 : (isInset ? 11.2 : 13.0);
    const lineGap = (role === "pass") ? 14.5 : (isInset ? 14.5 : 16.8);
    const totalW = Math.max(estimateTextWidth(mainText, zhSize), estimateTextWidth(subText, enSize), estimateTextWidth(elevText, 11.5));
    const totalH = zhSize + (subText ? lineGap : 0) + (elevText ? 14 : 0);

    let best = null;
    if (lcfg.dx != null && lcfg.dy != null) {{
      best = {{ dx: lcfg.dx, dy: lcfg.dy, anchor: lcfg.anchor || "start" }};
    }} else {{
      const rPad = isInset ? 11 : 14;
      const candidates = [
        {{ dx: rPad,  dy: 3,               anchor: "start" }},
        {{ dx: -rPad, dy: 3,               anchor: "end" }},
        {{ dx: 0,     dy: -rPad - (subText ? lineGap : 4), anchor: "middle" }},
        {{ dx: 0,     dy: rPad + zhSize * 0.75, anchor: "middle" }},
        {{ dx: rPad,  dy: -rPad - 6,       anchor: "start" }},
        {{ dx: -rPad, dy: -rPad - 6,       anchor: "end" }},
        {{ dx: rPad,  dy: rPad + 12,       anchor: "start" }},
        {{ dx: -rPad, dy: rPad + 12,       anchor: "end" }},
      ];
      let bestScore = Infinity;
      for (const c of candidates) {{
        const box = makeTextBox(p.x + c.dx, p.y + c.dy + (subText ? lineGap * 0.4 : 0), totalW, totalH, c.anchor);
        const sc = scoreBox(box, placedBoxes, routeSamples, vw, vh);
        if (sc < bestScore) {{
          bestScore = sc;
          best = {{ ...c, box }};
        }}
      }}
      // If inside inset box on main map and still heavily colliding, skip label on main map (it's clear in inset!)
      if (inInsetBox && bestScore >= 900) continue;
    }}

    const lx = p.x + best.dx, ly = p.y + best.dy;
    const t1 = svgEl("text", {{
      x: lx.toFixed(1), y: ly.toFixed(1), "text-anchor": best.anchor,
      "font-size": zhSize, "font-weight": (role === "hub" || role === "pass") ? 500 : 700,
      fill: (role === "hub" || role === "pass") ? "#555049" : "#24221F",
      class: "halo-strong", "stroke-width": isInset ? 3.8 : 4.5
    }});
    t1.textContent = mainText;
    gLabels.appendChild(t1);
    let nextY = ly + lineGap;
    if (subText) {{
      const t2 = svgEl("text", {{
        x: lx.toFixed(1), y: nextY.toFixed(1), "text-anchor": best.anchor,
        "font-size": enSize, "font-weight": 500, fill: "#55514B",
        class: "halo", "stroke-width": 3.4
      }});
      t2.textContent = subText;
      gLabels.appendChild(t2);
      nextY += 14.5;
    }}
    if (elevText) {{
      const t3 = svgEl("text", {{
        x: lx.toFixed(1), y: nextY.toFixed(1), "text-anchor": best.anchor,
        "font-size": 11.5, "font-weight": 500, fill: "#6A655D",
        class: "halo", "stroke-width": 3.0
      }});
      t3.textContent = elevText;
      gLabels.appendChild(t3);
    }}
    placedBoxes.push(best.box || makeTextBox(lx, ly + (subText ? lineGap * 0.4 : 0), totalW, totalH, best.anchor));
  }}

  // 5. Airport Diamond Markers + IATA labels
  if (!isInset) {{
    for (const st of activeStops) {{
      if (!st.iata) continue;
      const alon = st.airport_lon != null ? st.airport_lon : st.lon;
      const alat = st.airport_lat != null ? st.airport_lat : st.lat;
      const p = map.project([alon, alat]);
      const sz = 7.4;
      gMarkers.appendChild(svgEl("polygon", {{
        points: `${{p.x}},${{p.y - sz}} ${{p.x + sz}},${{p.y}} ${{p.x}},${{p.y + sz}} ${{p.x - sz}},${{p.y}}`,
        fill: "#FFFFFF", stroke: flightCol, "stroke-width": "2.2"
      }}));
      const lcfg = st.label || {{}};
      const iw = estimateTextWidth(st.iata, 13.5);
      let chosen = null;
      if (lcfg.airport_dx != null && lcfg.airport_dy != null) {{
        chosen = {{ dx: lcfg.airport_dx, dy: lcfg.airport_dy, anchor: lcfg.airport_anchor || "start" }};
      }} else {{
        const cands = [
          {{ dx: 12, dy: 5, anchor: "start" }},
          {{ dx: -12, dy: 5, anchor: "end" }},
          {{ dx: 0, dy: -12, anchor: "middle" }},
          {{ dx: 0, dy: 20, anchor: "middle" }},
        ];
        let bestSc = Infinity;
        for (const c of cands) {{
          const box = makeTextBox(p.x + c.dx, p.y + c.dy, iw, 14, c.anchor);
          const sc = scoreBox(box, placedBoxes, routeSamples, vw, vh);
          if (sc < bestSc) {{ bestSc = sc; chosen = {{ ...c, box }}; }}
        }}
      }}
      const t = svgEl("text", {{
        x: (p.x + chosen.dx).toFixed(1), y: (p.y + chosen.dy).toFixed(1),
        "text-anchor": chosen.anchor, "font-size": 13.2, "font-weight": 700,
        fill: modesCfg.flight.label_color, class: "halo-strong", "stroke-width": 3.8
      }});
      t.textContent = st.iata;
      gLabels.appendChild(t);
      placedBoxes.push(chosen.box || makeTextBox(p.x + chosen.dx, p.y + chosen.dy, iw, 14, chosen.anchor));
    }}
  }}

  // 6. Route Code & Schedule Tags (with automatic collision avoidance!)
  if (sOpts.show_route_codes !== false) {{
    const allDrawable = [
      ...projectedFlights.map(x => ({{ ...x, isFlight: true }})),
      ...projectedGround.map(x => ({{ ...x, isFlight: false }})),
    ];
    for (const item of allDrawable) {{
      const p = item.feat.properties;
      const legSpec = (spec.legs || []).find(l => l.id === p.id) || {{}};
      const lcfg = legSpec.label || {{}};
      if (lcfg.hidden) continue;

      // On main map, skip route tags for legs wholly inside the inset (shown cleanly inside inset)
      if (!isInset && insetStopSet && insetStopSet.has(p.from) && insetStopSet.has(p.to)) continue;
      // On inset map, skip route tags for external transit legs that barely clip the inset edge
      if (isInset && APP.insetInfo && APP.insetInfo.stop_ids) {{
        const inSet = new Set(APP.insetInfo.stop_ids);
        if (!inSet.has(p.from) || !inSet.has(p.to)) continue;
      }}

      let pxLen = 0;
      for (let i = 1; i < item.pts.length; i++) pxLen += Math.hypot(item.pts[i].x - item.pts[i - 1].x, item.pts[i].y - item.pts[i - 1].y);
      if (pxLen < (isInset ? 36 : 68)) continue;

      const stFrom = stopsById[p.from] || {{}};
      const stTo = stopsById[p.to] || {{}};
      let tagText = lcfg.text || (p.code || "").trim();
      if (item.isFlight) {{
        const fromName = lang === "zh" ? (stFrom.name_zh || stFrom.name_local || "") : (stFrom.name_local || stFrom.name_zh || "");
        const toName = lang === "zh" ? (stTo.name_zh || stTo.name_local || "") : (stTo.name_local || stTo.name_zh || "");
        if (stFrom.off_map && fromName) {{
          tagText = (tagText ? tagText + " " : "") + (lang === "zh" ? `自${{fromName}}` : `from ${{fromName}}`);
        }} else if (stTo.off_map && toName) {{
          tagText = (tagText ? tagText + " " : "") + (lang === "zh" ? `至${{toName}}` : `to ${{toName}}`);
        }}
      }}
      if (!tagText && p.round_trip) {{
        tagText = lang === "zh" ? "往返" : "RT";
      }}
      if (!tagText) continue;

      const timeText = (!isInset && sOpts.show_times !== false && p.time) ? p.time : "";
      const mc = modesCfg[p.mode] || modesCfg.rail;
      const col = legSpec.color || mc.label_color || "#545049";
      const fs = isInset ? 11.8 : 14.0;
      const tw = Math.max(estimateTextWidth(tagText, fs), estimateTextWidth(timeText, 11.5));
      const th = fs + (timeText ? 15 : 0);

      let chosen = null;
      if (lcfg.frac != null) {{
        const pt = pointAtFraction(item.pts, lcfg.frac);
        chosen = {{ x: pt.x + (lcfg.dx || 0), y: pt.y + (lcfg.dy || -14), anchor: lcfg.anchor || "middle", pt }};
      }} else {{
        const fracs = stFrom.off_map ? [0.22, 0.35, 0.50] : (stTo.off_map ? [0.78, 0.65, 0.50] : [0.50, 0.38, 0.62, 0.28, 0.72]);
        const perpOffsets = timeText ? [26, -26, 38, -38] : [18, -18, 28, -28];
        let bestSc = Infinity;
        for (const f of fracs) {{
          const pt = pointAtFraction(item.pts, f);
          for (const po of perpOffsets) {{
            const cx = pt.x + pt.nx * po;
            const cy = pt.y + pt.ny * po;
            const box = makeTextBox(cx, cy + (timeText ? 6 : 0), tw, th, "middle");
            // Penalize text center sitting too close to the line itself
            const sc = scoreBox(box, placedBoxes, routeSamples, vw, vh) + Math.abs(f - 0.5) * 35 + Math.abs(po) * 1.1;
            if (sc < bestSc) {{
              bestSc = sc;
              chosen = {{ x: cx, y: cy, anchor: "middle", box, pt }};
            }}
          }}
        }}
      }}
      if (!chosen) continue;

      const t1 = svgEl("text", {{
        x: chosen.x.toFixed(1), y: chosen.y.toFixed(1), "text-anchor": chosen.anchor,
        "font-size": fs, "font-weight": 700, fill: col,
        class: "halo-strong", "stroke-width": isInset ? 3.5 : 4.2, "letter-spacing": "0.2px"
      }});
      t1.textContent = tagText;
      gLabels.appendChild(t1);
      if (timeText) {{
        const t2 = svgEl("text", {{
          x: chosen.x.toFixed(1), y: (chosen.y + 15).toFixed(1), "text-anchor": chosen.anchor,
          "font-size": 11.4, "font-weight": 600, fill: col, opacity: 0.88,
          class: "halo-strong", "stroke-width": 3.5
        }});
        t2.textContent = timeText;
        gLabels.appendChild(t2);
      }}
      if (p.round_trip && isInset && chosen.pt) {{
        drawDoubleHeadMiniArrow(gLabels, chosen.x, chosen.y + 11, chosen.pt.angle, col);
      }}
      placedBoxes.push(chosen.box || makeTextBox(chosen.x, chosen.y + (timeText ? 6 : 0), tw, th, chosen.anchor));
    }}
  }}

  // 7. Country Flags & Names (main map only)
  if (!isInset && sOpts.show_country_flags !== false) {{
    const customCountries = (spec.context && spec.context.countries) || [];
    const builtInCountries = (APP.geoContext && APP.geoContext.countries) || [];
    const byCode = Object.fromEntries(builtInCountries.map(c => [c.code, c]));
    const list = customCountries.length ? customCountries.map(c => ({{ ...(byCode[c.code] || {{}}), ...c }})) : builtInCountries;

    for (const c of list) {{
      const p = map.project([c.lon, c.lat]);
      if (p.x < 45 || p.x > vw - 140 || p.y < 40 || p.y > vh - 40) continue;
      const lbl = c.label || c.local || c.zh;
      const tw = 32 + estimateTextWidth(lbl, 18.5);
      // Try base point and small offsets to avoid routes/labels
      const tries = [[0,0],[0,-28],[0,28],[-45,0],[45,0],[-35,-28],[35,28]];
      let placed = null;
      for (const [dx, dy] of tries) {{
        const bx = makeTextBox(p.x + dx, p.y + dy, tw, 20, "start");
        if (scoreBox(bx, placedBoxes, routeSamples, vw, vh) < 90) {{
          placed = {{ x: p.x + dx, y: p.y + dy, box: bx }};
          break;
        }}
      }}
      if (!placed) continue;
      const g = svgEl("g", {{ transform: `translate(${{placed.x.toFixed(1)}},${{placed.y.toFixed(1)}})` }});
      drawFlagGraphic(g, c.flag || (byCode[c.code] && byCode[c.code].flag));
      const t = svgEl("text", {{
        x: 29, y: 1, "font-family": '"Noto Serif SC", "Georgia", serif',
        "font-style": "italic", "font-size": "18.5", "font-weight": "500",
        fill: "#6F6B62", class: "halo", "stroke-width": "3.5"
      }});
      t.textContent = lbl;
      g.appendChild(t);
      gContext.appendChild(g);
      placedBoxes.push(placed.box);
    }}
  }}

  // 8. Water Labels (main map only)
  if (!isInset && sOpts.show_water_labels !== false) {{
    const customWaters = (spec.context && spec.context.water_labels) || [];
    const waters = customWaters.length ? customWaters : ((APP.geoContext && APP.geoContext.waters) || []);
    for (const w of waters) {{
      const p = map.project([w.lon, w.lat]);
      if (p.x < 55 || p.x > vw - 55 || p.y < 35 || p.y > vh - 35) continue;
      const text = w.text || (lang === "zh" ? (w.zh || w.local) : (w.local || w.zh));
      const sz = w.size || 15;
      const box = makeTextBox(p.x, p.y, estimateTextWidth(text, sz), sz + 2, "middle");
      if (scoreBox(box, placedBoxes, routeSamples, vw, vh) > 120) continue;
      const rot = w.rotate != null ? w.rotate : (w.rot || 0);
      const t = svgEl("text", {{
        x: p.x.toFixed(1), y: p.y.toFixed(1), "text-anchor": "middle",
        "font-family": '"Georgia", "Noto Serif SC", serif', "font-style": "italic",
        "font-size": sz, fill: theme.water_label || "#5B8290",
        transform: rot ? `rotate(${{rot}},${{p.x.toFixed(1)}},${{p.y.toFixed(1)}})` : ""
      }});
      t.textContent = text;
      gContext.appendChild(t);
      placedBoxes.push(box);
    }}
  }}

  // 9. Reference Major Non-Visited Cities on Basemap (main map only)
  if (!isInset && sOpts.show_reference_cities !== false) {{
    const maxRef = sOpts.max_reference_cities != null ? sOpts.max_reference_cities : 16;
    const customRefs = (spec.context && spec.context.reference_cities) || [];
    const builtInRefs = ((APP.geoContext && APP.geoContext.cities) || []).slice().sort((a, b) => (a.tier || 2) - (b.tier || 2));
    const pool = [...customRefs, ...builtInRefs];

    const visitedPx = activeStops.map(s => map.project([s.lon, s.lat]));
    let placedCount = 0;
    for (const rc of pool) {{
      if (placedCount >= maxRef) break;
      const p = map.project([rc.lon, rc.lat]);
      if (p.x < 35 || p.x > vw - 35 || p.y < 32 || p.y > vh - 32) continue;
      // Skip if close to any visited stop
      if (visitedPx.some(vp => Math.hypot(vp.x - p.x, vp.y - p.y) < 48)) continue;

      const mainT = lang === "zh" ? (rc.zh || rc.local) : (rc.local || rc.zh);
      const subT = (lang === "zh" && rc.zh && rc.local && rc.zh !== rc.local) ? rc.local : "";
      const tw = Math.max(estimateTextWidth(mainT, 13.2), estimateTextWidth(subT, 10.6));
      const th = 14 + (subT ? 13 : 0);

      const dotBox = {{ x1: p.x - 6, y1: p.y - 6, x2: p.x + 6, y2: p.y + 6 }};
      if (scoreBox(dotBox, placedBoxes, routeSamples, vw, vh) > 40) continue;

      const cands = rc.dx != null
        ? [{{ dx: rc.dx, dy: rc.dy || 4, anchor: rc.anchor || "start" }}]
        : [
            {{ dx: 9, dy: 4, anchor: "start" }},
            {{ dx: -9, dy: 4, anchor: "end" }},
            {{ dx: 0, dy: -10 - (subT ? 12 : 0), anchor: "middle" }},
            {{ dx: 0, dy: 18, anchor: "middle" }},
          ];
      let best = null, bestSc = Infinity;
      for (const c of cands) {{
        const box = makeTextBox(p.x + c.dx, p.y + c.dy + (subT ? 5 : 0), tw, th, c.anchor);
        const sc = scoreBox(box, placedBoxes, routeSamples, vw, vh);
        if (sc < bestSc) {{ bestSc = sc; best = {{ ...c, box }}; }}
      }}
      if (!best || bestSc >= 90) continue;

      gContext.appendChild(svgEl("circle", {{
        cx: p.x.toFixed(1), cy: p.y.toFixed(1), r: 3.4,
        fill: "#B5AFA4", stroke: theme.land, "stroke-width": 1.0
      }}));
      const t1 = svgEl("text", {{
        x: (p.x + best.dx).toFixed(1), y: (p.y + best.dy).toFixed(1),
        "text-anchor": best.anchor, "font-size": 13.0, "font-weight": 500,
        fill: "#6F6A62", class: "halo", "stroke-width": 3.2
      }});
      t1.textContent = mainT;
      gContext.appendChild(t1);
      if (subT) {{
        const t2 = svgEl("text", {{
          x: (p.x + best.dx).toFixed(1), y: (p.y + best.dy + 13).toFixed(1),
          "text-anchor": best.anchor, "font-size": 10.5, "font-weight": 400,
          fill: "#8A847A", class: "halo", "stroke-width": 2.6
        }});
        t2.textContent = subT;
        gContext.appendChild(t2);
      }}
      placedBoxes.push(dotBox);
      placedBoxes.push(best.box);
      placedCount++;
    }}
  }}
}}

async function waitForMapLibre() {{
  for (let i = 0; i < 60; i++) {{
    if (window.maplibregl) return;
    await new Promise(r => setTimeout(r, 150));
  }}
  throw new Error("MapLibre GL JS failed to load");
}}

async function init() {{
  await waitForMapLibre();
  const li = APP.layoutInfo;
  const mainMap = new maplibregl.Map({{
    container: "main-map",
    style: EDITORIAL_STYLE,
    center: li.center,
    zoom: li.zoom,
    interactive: false,
    attributionControl: false,
    fadeDuration: 0,
    preserveDrawingBuffer: true
  }});

  let insetMap = null;
  if (APP.insetInfo) {{
    insetMap = new maplibregl.Map({{
      container: "inset-map",
      style: EDITORIAL_STYLE,
      center: APP.insetInfo.center,
      zoom: APP.insetInfo.zoom,
      interactive: false,
      attributionControl: false,
      fadeDuration: 0,
      preserveDrawingBuffer: true
    }});
  }}

  let mainDone = false, insetDone = !insetMap;
  async function finish() {{
    if (!mainDone || !insetDone) return;
    if (document.fonts && document.fonts.ready) {{
      try {{ await document.fonts.ready; }} catch (_) {{}}
    }}
    const insetStopSet = APP.insetInfo ? new Set(APP.insetInfo.stop_ids || []) : null;
    renderLayer(mainMap, "main-overlay", li.map_w, li.map_h, {{
      isInset: false,
      insetBounds: insetMap ? insetMap.getBounds() : null,
      insetStopSet
    }});
    updateScaleBar(mainMap, "main-scale-line", "main-scale-label", 95, 210);
    if (insetMap) {{
      renderLayer(insetMap, "inset-overlay", APP.insetInfo.width - 2, APP.insetInfo.map_h, {{
        isInset: true
      }});
      updateScaleBar(insetMap, "inset-scale-line", "inset-scale-label", 60, 130);
    }}
    setTimeout(() => {{ window.__MAP_READY__ = true; }}, 450);
  }}

  mainMap.once("idle", () => {{ mainDone = true; finish(); }});
  if (insetMap) insetMap.once("idle", () => {{ insetDone = true; finish(); }});
}}

init().catch(err => {{
  console.error(err);
  window.__MAP_ERROR__ = String(err);
  window.__MAP_READY__ = true;
}});
</script>
</body>
</html>
"""


class SimpleCDP:
    """Minimal zero-dependency RFC 6455 WebSocket client for Chrome DevTools Protocol."""

    def __init__(self, ws_url):
        assert ws_url.startswith("ws://")
        rest = ws_url[5:]
        host_port, path = rest.split("/", 1)
        host, port = host_port.split(":")
        self.sock = socket.create_connection((host, int(port)), timeout=60)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (
            f"GET /{path} HTTP/1.1\r\n"
            f"Host: {host_port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            resp += self.sock.recv(4096)
        assert b"101" in resp.split(b"\r\n", 1)[0], f"WS upgrade failed: {resp[:200]}"
        self.msg_id = 0

    def _send_text(self, text):
        data = text.encode("utf-8")
        mask = os.urandom(4)
        header = bytearray([0x81])
        n = len(data)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", n))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", n))
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.sock.sendall(bytes(header) + masked)

    def _recv_exact(self, n):
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise EOFError("WebSocket closed")
            buf.extend(chunk)
        return bytes(buf)

    def _recv_frame(self):
        while True:
            b1, b2 = self._recv_exact(2)
            opcode = b1 & 0x0F
            masked = b2 & 0x80
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._recv_exact(8))[0]
            mask = self._recv_exact(4) if masked else None
            payload = self._recv_exact(length)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 1:
                return payload.decode("utf-8")
            elif opcode == 8:
                raise EOFError("WS close frame")

    def call(self, method, params=None):
        self.msg_id += 1
        cid = self.msg_id
        self._send_text(json.dumps({"id": cid, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self._recv_frame())
            if msg.get("id") == cid:
                if "error" in msg:
                    raise RuntimeError(f"CDP error: {msg['error']}")
                return msg.get("result", {})

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


def get_free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def capture_png(html_bytes, out_png, width, height, scale=2, browser_exe=None):
    exe = browser_exe or find_browser()
    if not exe:
        raise RuntimeError(
            "No Chromium-based browser (Chrome / Edge / Chromium) found. "
            "Install Chrome or set TRAVEL_MAP_BROWSER, or open the generated .html file directly."
        )

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html_bytes)

        def log_message(self, fmt, *args):
            pass

    http_port = get_free_port()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", http_port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    cdp_port = get_free_port()
    user_data_dir = tempfile.mkdtemp(prefix="travel_map_chrome_")
    cmd = [
        exe,
        "--headless=new",
        f"--remote-debugging-port={cdp_port}",
        f"--user-data-dir={user_data_dir}",
        f"--window-size={width},{height}",
        "--no-first-run",
        "--no-default-browser-check",
        "--use-gl=angle",
        "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader",
        "--disable-gpu-sandbox",
        "about:blank",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        ws_url = None
        for _ in range(60):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json", timeout=2) as resp:
                    for tab in json.loads(resp.read().decode("utf-8")):
                        if tab.get("type") == "page" and "webSocketDebuggerUrl" in tab:
                            ws_url = tab["webSocketDebuggerUrl"]
                            break
                if ws_url:
                    break
            except Exception:
                time.sleep(0.2)
        if not ws_url:
            raise RuntimeError("Headless browser CDP endpoint did not become ready in time.")

        cdp = SimpleCDP(ws_url)
        cdp.call("Page.enable")
        cdp.call("Runtime.enable")
        cdp.call("Emulation.setDeviceMetricsOverride", {
            "width": width,
            "height": height,
            "deviceScaleFactor": scale,
            "mobile": False,
        })
        cdp.call("Page.navigate", {"url": f"http://127.0.0.1:{http_port}/map.html"})

        ready = False
        for i in range(100):
            res = cdp.call("Runtime.evaluate", {"expression": "Boolean(window.__MAP_READY__)"})
            if res.get("result", {}).get("value") is True:
                ready = True
                print(f"Map rendered & ready after {i * 0.5:.1f}s.", file=sys.stderr)
                break
            time.sleep(0.5)
        if not ready:
            print("Warning: map readiness timed out; capturing current frame.", file=sys.stderr)

        err_res = cdp.call("Runtime.evaluate", {"expression": "window.__MAP_ERROR__ || ''"})
        err_msg = err_res.get("result", {}).get("value")
        if err_msg:
            print(f"Warning from page: {err_msg}", file=sys.stderr)

        shot = cdp.call("Page.captureScreenshot", {"format": "png", "fromSurface": True})
        png_bytes = base64.b64decode(shot["data"])
        os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
        with open(out_png, "wb") as f:
            f.write(png_bytes)
        cdp.close()
        return len(png_bytes)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        server.shutdown()
        shutil.rmtree(user_data_dir, ignore_errors=True)


def render_trip(spec, routes_geojson, out_png=None, out_html=None, browser_exe=None):
    with open(STYLE_PATH, "r", encoding="utf-8") as f:
        editorial_style = json.load(f)
    with open(THEMES_PATH, "r", encoding="utf-8") as f:
        themes = json.load(f)
    with open(GEO_CONTEXT_PATH, "r", encoding="utf-8") as f:
        geo_context = json.load(f)

    spec = json.loads(json.dumps(spec))
    lang = detect_language(spec)
    theme_name = spec.get("theme") or "editorial-warm"
    theme = themes.get(theme_name, themes["editorial-warm"])

    detect_off_map_outliers(spec)
    layout_info = compute_layout_and_viewport(spec, routes_geojson)
    inset_info = detect_inset(spec, layout_info, lang)
    html_str = build_html(spec, routes_geojson, editorial_style, theme, geo_context, layout_info, inset_info, lang)
    html_bytes = html_str.encode("utf-8")

    if out_html:
        os.makedirs(os.path.dirname(os.path.abspath(out_html)), exist_ok=True)
        with open(out_html, "w", encoding="utf-8") as f:
            f.write(html_str)

    png_size = None
    if out_png:
        scale = float((spec.get("canvas") or {}).get("scale") or 2)
        png_size = capture_png(html_bytes, out_png, layout_info["w"], layout_info["h"], scale=scale, browser_exe=browser_exe)

    return {
        "layout": layout_info["layout"],
        "width": layout_info["w"],
        "height": layout_info["h"],
        "center": layout_info["center"],
        "zoom": layout_info["zoom"],
        "has_inset": inset_info is not None,
        "html": out_html,
        "png": out_png,
        "png_bytes": png_size,
    }


def main():
    parser = argparse.ArgumentParser(description="Render editorial travel footprint map to HTML and 2x PNG.")
    parser.add_argument("spec", help="Path to resolved TripSpec JSON.")
    parser.add_argument("routes", help="Path to routed GeoJSON.")
    parser.add_argument("--png", help="Output PNG path.")
    parser.add_argument("--html", help="Output standalone HTML path.")
    parser.add_argument("--browser", help="Optional path to Chrome/Edge/Chromium binary.")
    args = parser.parse_args()

    with open(args.spec, "r", encoding="utf-8-sig") as f:
        spec = json.load(f)
    with open(args.routes, "r", encoding="utf-8-sig") as f:
        routes = json.load(f)

    res = render_trip(spec, routes, out_png=args.png, out_html=args.html, browser_exe=args.browser)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
