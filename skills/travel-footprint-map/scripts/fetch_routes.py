#!/usr/bin/env python3
"""
Worldwide real-route fetcher & geocoder for travel-footprint-map (Python stdlib only).

Routing tiers:
  - flight: Spherical great-circle arc + gentle realistic perpendicular airway bow
  - rail / rail_hsr / rail_ic / rail_local:
      1) Europe (Signal EU OSM railway OSRM router)
      2) Worldwide (Overpass OSM railway graph + pure-Python heapq Dijkstra)
      3) Graceful fallback to OSRM driving or curved spline (never crashes)
  - bus / car: Global OSRM driving router (router.project-osrm.org)
  - bike / walk: Global OSRM cycling / foot router
  - ferry: Gentle sea-curved geodesic arc through any explicit waypoints
"""

import argparse
import heapq
import json
import math
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request


COMMON_EN_ALIASES = {
    "zurich": "zürich", "milan": "milano", "munich": "münchen", "vienna": "wien",
    "cologne": "köln", "nuremberg": "nürnberg", "florence": "firenze", "venice": "venezia",
    "rome": "roma", "naples": "napoli", "turin": "torino", "genoa": "genova",
    "lucerne": "luzern", "geneva": "genève", "brussels": "bruxelles", "antwerp": "antwerpen",
    "prague": "praha", "warsaw": "warszawa", "krakow": "kraków", "copenhagen": "københavn",
    "gothenburg": "göteborg", "athens": "athina", "lisbon": "lisboa", "seville": "sevilla",
    "the hague": "den haag", "istanbul": "i̇stanbul", "mexico city": "ciudad de méxico",
    "ho chi minh city": "tp. hồ chí minh", "hanoi": "hà nội", "basle": "basel",
}


def norm_key(text):
    s = unicodedata.normalize("NFKD", (text or "").strip().lower())
    return "".join(ch for ch in s if not unicodedata.combining(ch))


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(os.path.dirname(SCRIPT_DIR), "assets")
GEO_CONTEXT_PATH = os.path.join(ASSETS_DIR, "geo_context.json")
USER_AGENT = "TravelFootprintMap/1.0 (https://github.com/hw717/travel-footprint-map; open-source cartography)"


def http_get_json(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def http_post_json(url, form_data, timeout=65):
    body = urllib.parse.urlencode(form_data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def haversine_km(lon1, lat1, lon2, lat2):
    R = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * R * math.asin(min(1.0, math.sqrt(a)))


def polyline_length_km(coords):
    return sum(haversine_km(coords[i][0], coords[i][1], coords[i + 1][0], coords[i + 1][1]) for i in range(len(coords) - 1))


def simplify_coords(coords, max_pts=700):
    """Downsample very dense polylines gently while preserving endpoints and shape."""
    n = len(coords)
    if n <= max_pts:
        return [[round(c[0], 5), round(c[1], 5)] for c in coords]
    step = (n - 1) / float(max_pts - 1)
    out = []
    for i in range(max_pts - 1):
        c = coords[int(round(i * step))]
        out.append([round(c[0], 5), round(c[1], 5)])
    out.append([round(coords[-1][0], 5), round(coords[-1][1], 5)])
    return out


def in_europe_bbox(waypoints):
    """Signal EU railway router covers roughly lat 34..72, lon -12..42."""
    return all(34.0 <= lat <= 72.0 and -12.0 <= lon <= 42.0 for lat, lon in waypoints)


def route_signal_rail(waypoints):
    coord_str = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in waypoints)
    url = f"https://signal.eu.org/osm/eu/route/v1/train/{coord_str}?overview=full&geometries=geojson"
    data = http_get_json(url, timeout=25)
    if data.get("code") == "Ok" and data.get("routes"):
        coords = data["routes"][0]["geometry"]["coordinates"]
        dist_km = data["routes"][0]["distance"] / 1000.0
        return coords, dist_km
    raise RuntimeError(f"Signal router returned code={data.get('code')}")


def route_osrm(waypoints, profile="driving"):
    coord_str = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in waypoints)
    url = f"https://router.project-osrm.org/route/v1/{profile}/{coord_str}?overview=full&geometries=geojson"
    data = http_get_json(url, timeout=25)
    if data.get("code") == "Ok" and data.get("routes"):
        coords = data["routes"][0]["geometry"]["coordinates"]
        dist_km = data["routes"][0]["distance"] / 1000.0
        return coords, dist_km
    raise RuntimeError(f"OSRM {profile} returned code={data.get('code')}")


def fetch_overpass_rail_graph(south, west, north, east, include_all_rail=False):
    if include_all_rail:
        way_filter = f'way["railway"~"^(rail|narrow_gauge|light_rail)$"]["service"!~"."]({south:.4f},{west:.4f},{north:.4f},{east:.4f});'
    else:
        way_filter = f'way["railway"="rail"]["usage"~"^(main|branch)$"]["service"!~"."]({south:.4f},{west:.4f},{north:.4f},{east:.4f});'
    query = f"[out:json][timeout:55];({way_filter});(._;>;);out body;"
    last_err = None
    for ep in (
        "https://overpass-api.de/api/interpreter",
        "https://overpass.kumi.systems/api/interpreter",
    ):
        try:
            return http_post_json(ep, {"data": query}, timeout=65)
        except Exception as e:
            last_err = e
    raise RuntimeError(f"Overpass endpoints failed: {last_err}")


def dijkstra_shortest_path(adj, start_idx, target_set):
    """Pure-Python heapq Dijkstra from start_idx to nearest node in target_set."""
    dist = {start_idx: 0.0}
    prev = {}
    pq = [(0.0, start_idx)]
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist.get(u, float("inf")):
            continue
        if u in target_set:
            path = []
            cur = u
            while cur != start_idx:
                path.append(cur)
                cur = prev[cur]
            path.append(start_idx)
            path.reverse()
            return d, path
        for v, w in adj.get(u, ()):
            nd = d + w
            if nd < dist.get(v, float("inf")):
                dist[v] = nd
                prev[v] = u
                heapq.heappush(pq, (nd, v))
    return float("inf"), None


def route_overpass_rail(waypoints):
    """Worldwide real OSM railway routing using Overpass + pure-Python Dijkstra."""
    # Guard against huge continental bounding boxes timing out Overpass
    lats = [p[0] for p in waypoints]
    lons = [p[1] for p in waypoints]
    span = max(max(lats) - min(lats), max(lons) - min(lons))
    if span > 14.0:
        raise RuntimeError(f"Span {span:.1f} deg too large for single Overpass rail query; add intermediate 'via' stops.")

    pad = min(0.45, max(0.18, span * 0.14))
    s, n = min(lats) - pad, max(lats) + pad
    w, e = min(lons) - pad, max(lons) + pad

    data = fetch_overpass_rail_graph(s, w, n, e, include_all_rail=(span < 2.2))
    nodes = {}
    for el in data.get("elements", []):
        if el.get("type") == "node":
            nodes[el["id"]] = (el["lon"], el["lat"])
    if not nodes:
        data = fetch_overpass_rail_graph(s, w, n, e, include_all_rail=True)
        for el in data.get("elements", []):
            if el.get("type") == "node":
                nodes[el["id"]] = (el["lon"], el["lat"])
    if not nodes:
        raise RuntimeError("No OSM railway nodes found in bounding box.")

    id_list = list(nodes.keys())
    id_to_idx = {nid: i for i, nid in enumerate(id_list)}
    adj = {}

    for el in data.get("elements", []):
        if el.get("type") == "way" and "nodes" in el:
            nds = el["nodes"]
            tags = el.get("tags", {})
            factor = 0.90 if tags.get("highspeed") == "yes" else (1.0 if tags.get("usage") == "main" else 1.18)
            for a, b in zip(nds[:-1], nds[1:]):
                ia = id_to_idx.get(a)
                ib = id_to_idx.get(b)
                if ia is not None and ib is not None:
                    lon1, lat1 = nodes[a]
                    lon2, lat2 = nodes[b]
                    d = haversine_km(lon1, lat1, lon2, lat2) * factor
                    adj.setdefault(ia, []).append((ib, d))
                    adj.setdefault(ib, []).append((ia, d))

    node_coords = [nodes[nid] for nid in id_list]
    full_coords = []
    for i in range(len(waypoints) - 1):
        lat1, lon1 = waypoints[i]
        lat2, lon2 = waypoints[i + 1]
        cand1 = sorted(range(len(node_coords)), key=lambda k: (node_coords[k][0] - lon1) ** 2 + (node_coords[k][1] - lat1) ** 2)[:14]
        cand2 = set(sorted(range(len(node_coords)), key=lambda k: (node_coords[k][0] - lon2) ** 2 + (node_coords[k][1] - lat2) ** 2)[:14])
        best_path = None
        best_d = float("inf")
        for s_idx in cand1:
            d, path = dijkstra_shortest_path(adj, s_idx, cand2)
            if path and d < best_d:
                best_d = d
                best_path = path
                break
        if not best_path:
            raise RuntimeError(f"Overpass rail graph disconnected between waypoint {i} and {i+1}")
        seg = [list(node_coords[k]) for k in best_path]
        if full_coords:
            full_coords.extend(seg[1:])
        else:
            full_coords.extend(seg)
    return full_coords, polyline_length_km(full_coords)


def make_geodesic_arc(lon1, lat1, lon2, lat2, n_pts=120, perp_bend_deg=0.0):
    """Spherical great-circle interpolation + subtle perpendicular curvature."""
    p1_lat, p1_lon = math.radians(lat1), math.radians(lon1)
    p2_lat, p2_lon = math.radians(lat2), math.radians(lon2)
    v1 = (math.cos(p1_lat) * math.cos(p1_lon), math.cos(p1_lat) * math.sin(p1_lon), math.sin(p1_lat))
    v2 = (math.cos(p2_lat) * math.cos(p2_lon), math.cos(p2_lat) * math.sin(p2_lon), math.sin(p2_lat))
    dot = max(-1.0, min(1.0, v1[0] * v2[0] + v1[1] * v2[1] + v1[2] * v2[2]))
    omega = math.acos(dot)

    dlon = lon2 - lon1
    dlat = lat2 - lat1
    norm = math.hypot(dlon, dlat) or 1.0
    nx, ny = -dlat / norm, dlon / norm

    coords = []
    for i in range(n_pts + 1):
        t = i / float(n_pts)
        if omega < 1e-6:
            lat = lat1 + (lat2 - lat1) * t
            lon = lon1 + (lon2 - lon1) * t
        else:
            s_o = math.sin(omega)
            w1 = math.sin((1.0 - t) * omega) / s_o
            w2 = math.sin(t * omega) / s_o
            vx = w1 * v1[0] + w2 * v2[0]
            vy = w1 * v1[1] + w2 * v2[1]
            vz = w1 * v1[2] + w2 * v2[2]
            lat = math.degrees(math.asin(max(-1.0, min(1.0, vz))))
            lon = math.degrees(math.atan2(vy, vx))
        bend = perp_bend_deg * (math.sin(math.pi * t) ** 1.18)
        coords.append([round(lon + nx * bend, 5), round(lat + ny * bend, 5)])
    return coords, polyline_length_km(coords)


def make_multi_geodesic(waypoints, bend_ratio=0.05):
    """Smooth geodesic chain through [(lat, lon), ...]."""
    full = []
    for i in range(len(waypoints) - 1):
        lat1, lon1 = waypoints[i]
        lat2, lon2 = waypoints[i + 1]
        span = math.hypot(lon2 - lon1, lat2 - lat1)
        seg, _ = make_geodesic_arc(lon1, lat1, lon2, lat2, n_pts=48, perp_bend_deg=span * bend_ratio)
        if full:
            full.extend(seg[1:])
        else:
            full.extend(seg)
    return full, polyline_length_km(full)


class Geocoder:
    def __init__(self, cache_path=None):
        self.cache_path = cache_path
        self.cache = {}
        if cache_path and os.path.isfile(cache_path):
            try:
                with open(cache_path, "r", encoding="utf-8") as f:
                    self.cache = json.load(f)
            except Exception:
                self.cache = {}
        self.local_cities = {}
        if os.path.isfile(GEO_CONTEXT_PATH):
            with open(GEO_CONTEXT_PATH, "r", encoding="utf-8") as f:
                ctx = json.load(f)
            for c in ctx.get("cities", []):
                for key in (c.get("zh", ""), c.get("local", "")):
                    if key:
                        self.local_cities[key.strip().lower()] = c
                        self.local_cities[norm_key(key)] = c
            for en_alias, target in COMMON_EN_ALIASES.items():
                if target in self.local_cities:
                    self.local_cities[en_alias] = self.local_cities[target]
                elif norm_key(target) in self.local_cities:
                    self.local_cities[en_alias] = self.local_cities[norm_key(target)]
        self._last_req = 0.0

    def _save_cache(self):
        if self.cache_path:
            os.makedirs(os.path.dirname(os.path.abspath(self.cache_path)), exist_ok=True)
            with open(self.cache_path, "w", encoding="utf-8") as f:
                json.dump(self.cache, f, ensure_ascii=False, indent=2)

    def lookup(self, query, is_airport=False, iata=None, bias_lat=None, bias_lon=None, bounded_box=None):
        q = (query or "").strip()
        key = f"{'air:' if is_airport else ''}{(iata or q).lower()}"
        if key in self.cache and not bounded_box:
            return self.cache[key]

        if not is_airport:
            c = self.local_cities.get(q.lower()) or self.local_cities.get(norm_key(q))
            if c:
                res = {"lat": c["lat"], "lon": c["lon"], "name_zh": c["zh"], "name_local": c["local"], "country": c.get("cc")}
                self.cache[key] = res
                return res

        # Respect Nominatim 1 req/sec policy
        wait = 1.05 - (time.time() - self._last_req)
        if wait > 0:
            time.sleep(wait)

        search_q = f"{iata} airport" if (is_airport and iata) else q
        params = {"q": search_q, "format": "json", "limit": "6", "addressdetails": "1", "namedetails": "1"}
        if bounded_box:
            w, s, e, n = bounded_box
            params["viewbox"] = f"{w:.4f},{n:.4f},{e:.4f},{s:.4f}"
            params["bounded"] = "1"
        elif bias_lat is not None and bias_lon is not None:
            params["viewbox"] = f"{bias_lon - 8},{bias_lat + 8},{bias_lon + 8},{bias_lat - 8}"
        url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(params)
        self._last_req = time.time()
        try:
            items = http_get_json(url, timeout=20)
            if not items and is_airport and q:
                time.sleep(1.05)
                params["q"] = f"{q} airport"
                items = http_get_json("https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(params), timeout=20)
            if items:
                # Prefer actual settlements/stations over wide administrative regions when picking
                def rank_item(it):
                    cls = it.get("class", "")
                    typ = it.get("type", "")
                    is_settlement = 0 if (cls == "place" and typ in ("city", "town", "village", "municipality")) or (cls == "railway") else 1
                    dist = haversine_km(bias_lon, bias_lat, float(it["lon"]), float(it["lat"])) if (bias_lat is not None and bias_lon is not None) else 0.0
                    return (is_settlement, dist)
                best = min(items, key=rank_item) if not is_airport else items[0]
                nd = best.get("namedetails", {})
                addr = best.get("address", {})
                res = {
                    "lat": round(float(best["lat"]), 5),
                    "lon": round(float(best["lon"]), 5),
                    "name_zh": nd.get("name:zh-Hans") or nd.get("name:zh") or "",
                    "name_local": nd.get("name:en") or nd.get("name") or "",
                    "country": (addr.get("country_code") or "").upper() or None,
                }
                if not bounded_box:
                    self.cache[key] = res
                    self._save_cache()
                return res
        except Exception as e:
            print(f"  [warn] Nominatim lookup failed for '{search_q}': {e}", file=sys.stderr)
        return None


def resolve_and_fetch(spec, cache_path=None):
    spec = json.loads(json.dumps(spec))
    geocoder = Geocoder(cache_path=cache_path)

    # Index existing stops
    stops_by_id = {}
    for st in spec.get("stops", []):
        stops_by_id[st["id"]] = st

    # Ensure every leg endpoint exists in stops
    def get_or_create_stop(ref):
        if ref in stops_by_id:
            return stops_by_id[ref]
        # Match by zh or local name
        for st in stops_by_id.values():
            if ref.lower() in ((st.get("name_zh") or "").lower(), (st.get("name_local") or "").lower()):
                return st
        sid = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "_", ref.strip().lower()).strip("_") or "stop"
        has_zh = bool(re.search(r"[\u4e00-\u9fff]", ref))
        st = {
            "id": sid,
            "name_zh": ref if has_zh else "",
            "name_local": "" if has_zh else ref,
            "lat": None,
            "lon": None,
            "role": "visited",
            "off_map": False,
        }
        stops_by_id[sid] = st
        spec.setdefault("stops", []).append(st)
        return st

    for leg in spec.get("legs", []):
        st_from = get_or_create_stop(leg["from"])
        st_to = get_or_create_stop(leg["to"])
        leg["from"] = st_from["id"]
        leg["to"] = st_to["id"]

    # First pass: geocode stops that lack lat/lon (use already-known centroid as bias)
    known = [(s["lat"], s["lon"]) for s in spec.get("stops", []) if s.get("lat") is not None and s.get("lon") is not None]
    for st in spec.get("stops", []):
        if st.get("lat") is None or st.get("lon") is None:
            bias_lat = sum(p[0] for p in known) / len(known) if known else None
            bias_lon = sum(p[1] for p in known) / len(known) if known else None
            q = st.get("name_local") or st.get("name_zh") or st["id"]
            info = geocoder.lookup(q, is_airport=False, bias_lat=bias_lat, bias_lon=bias_lon)
            if not info:
                raise RuntimeError(f"Could not geocode stop '{q}'. Please add lat/lon in TripSpec.")
            st["lat"] = info["lat"]
            st["lon"] = info["lon"]
            if not st.get("name_zh") and info.get("name_zh"):
                st["name_zh"] = info["name_zh"]
            if not st.get("name_local") and info.get("name_local"):
                st["name_local"] = info["name_local"]
            if not st.get("country") and info.get("country"):
                st["country"] = info["country"]
            known.append((st["lat"], st["lon"]))

        # If stop has IATA and no separate airport coords, try geocoding airport
        if st.get("iata") and (st.get("airport_lat") is None or st.get("airport_lon") is None):
            ainfo = geocoder.lookup(
                st.get("name_local") or st.get("name_zh") or st["id"],
                is_airport=True,
                iata=st["iata"],
                bias_lat=st["lat"],
                bias_lon=st["lon"],
            )
            if ainfo and haversine_km(st["lon"], st["lat"], ainfo["lon"], ainfo["lat"]) < 90:
                st["airport_lat"] = ainfo["lat"]
                st["airport_lon"] = ainfo["lon"]

    # Fetch real routes for each leg
    features = []
    flight_pair_counts = {}
    bias_lat = sum(s["lat"] for s in spec["stops"]) / max(1, len(spec["stops"]))
    bias_lon = sum(s["lon"] for s in spec["stops"]) / max(1, len(spec["stops"]))

    for idx, leg in enumerate(spec.get("legs", [])):
        leg_id = leg.get("id") or f"leg_{idx + 1}"
        leg["id"] = leg_id
        mode = leg.get("mode", "rail")
        st_a = stops_by_id[leg["from"]]
        st_b = stops_by_id[leg["to"]]

        # Resolve waypoints [(lat, lon), ...]
        if leg.get("waypoints_coords"):
            wps = [(float(p[0]), float(p[1])) for p in leg["waypoints_coords"]]
        else:
            start_pt = (
                (st_a["airport_lat"], st_a["airport_lon"])
                if mode == "flight" and st_a.get("airport_lat") is not None
                else (st_a["lat"], st_a["lon"])
            )
            end_pt = (
                (st_b["airport_lat"], st_b["airport_lon"])
                if mode == "flight" and st_b.get("airport_lat") is not None
                else (st_b["lat"], st_b["lon"])
            )
            wps = [start_pt]
            for v in leg.get("via") or []:
                if isinstance(v, (list, tuple)) and len(v) == 2:
                    wps.append((float(v[0]), float(v[1])))
                elif isinstance(v, str) and v.strip():
                    if v in stops_by_id:
                        sv = stops_by_id[v]
                        wps.append((sv["lat"], sv["lon"]))
                    else:
                        direct_km = haversine_km(start_pt[1], start_pt[0], end_pt[1], end_pt[0])
                        pad_deg = max(1.5, min(6.0, direct_km / 180.0))
                        corridor_box = (
                            min(start_pt[1], end_pt[1]) - pad_deg,
                            min(start_pt[0], end_pt[0]) - pad_deg,
                            max(start_pt[1], end_pt[1]) + pad_deg,
                            max(start_pt[0], end_pt[0]) + pad_deg,
                        )
                        vinfo = geocoder.lookup(
                            v,
                            bias_lat=(start_pt[0] + end_pt[0]) / 2,
                            bias_lon=(start_pt[1] + end_pt[1]) / 2,
                            bounded_box=corridor_box,
                        )
                        if vinfo:
                            detour_km = (
                                haversine_km(start_pt[1], start_pt[0], vinfo["lon"], vinfo["lat"])
                                + haversine_km(vinfo["lon"], vinfo["lat"], end_pt[1], end_pt[0])
                            )
                            if detour_km <= max(160.0, direct_km * 2.1):
                                wps.append((vinfo["lat"], vinfo["lon"]))
                            else:
                                print(f"  [warn] Skipping outlier via '{v}' (detour {detour_km:.0f} km vs {direct_km:.0f} km direct)", file=sys.stderr)
            wps.append(end_pt)

        print(f"[{idx+1}/{len(spec['legs'])}] Routing {leg_id} ({mode}: {leg['from']} -> {leg['to']})...", file=sys.stderr)
        source = "geodesic"
        coords = []
        dist_km = 0.0

        if mode == "flight":
            lat1, lon1 = wps[0]
            lat2, lon2 = wps[-1]
            span = math.hypot(lon2 - lon1, lat2 - lat1)
            pair_key = tuple(sorted([leg["from"], leg["to"]]))
            seen_n = flight_pair_counts.get(pair_key, 0)
            flight_pair_counts[pair_key] = seen_n + 1
            if leg.get("flight_bend") is not None:
                bend = float(leg["flight_bend"])
            else:
                sign = 1.0 if seen_n % 2 == 0 else -1.0
                bend = sign * min(0.75, max(0.18, span * 0.075))
            coords, dist_km = make_geodesic_arc(lon1, lat1, lon2, lat2, n_pts=130, perp_bend_deg=bend)
            source = "geodesic_airway"

        elif mode in ("rail", "rail_hsr", "rail_ic", "rail_local"):
            fetched = False
            if in_europe_bbox(wps):
                try:
                    coords, dist_km = route_signal_rail(wps)
                    source = "signal_osm"
                    fetched = True
                except Exception as e:
                    print(f"  Signal EU failed ({e}); trying Overpass OSM rail...", file=sys.stderr)
            if not fetched:
                try:
                    coords, dist_km = route_overpass_rail(wps)
                    source = "overpass_osm"
                    fetched = True
                except Exception as e:
                    print(f"  Overpass OSM rail failed ({e}); falling back to OSRM driving...", file=sys.stderr)
            if not fetched:
                try:
                    coords, dist_km = route_osrm(wps, profile="driving")
                    source = "osrm_fallback"
                    fetched = True
                except Exception as e:
                    print(f"  OSRM fallback failed ({e}); using smooth spline...", file=sys.stderr)
                    coords, dist_km = make_multi_geodesic(wps, bend_ratio=0.04)
                    source = "geodesic_fallback"
            time.sleep(0.3)

        elif mode in ("bus", "car"):
            try:
                coords, dist_km = route_osrm(wps, profile="driving")
                source = "osrm_driving"
            except Exception as e:
                print(f"  OSRM driving failed ({e}); using smooth spline...", file=sys.stderr)
                coords, dist_km = make_multi_geodesic(wps, bend_ratio=0.04)
                source = "geodesic_fallback"
            time.sleep(0.25)

        elif mode in ("bike", "walk"):
            prof = "cycling" if mode == "bike" else "foot"
            try:
                coords, dist_km = route_osrm(wps, profile=prof)
                source = f"osrm_{prof}"
            except Exception:
                try:
                    coords, dist_km = route_osrm(wps, profile="driving")
                    source = "osrm_driving_fallback"
                except Exception:
                    coords, dist_km = make_multi_geodesic(wps, bend_ratio=0.03)
                    source = "geodesic_fallback"
            time.sleep(0.25)

        elif mode == "ferry":
            coords, dist_km = make_multi_geodesic(wps, bend_ratio=0.07)
            source = "sea_arc"

        else:
            coords, dist_km = make_multi_geodesic(wps, bend_ratio=0.04)
            source = "geodesic_fallback"

        coords = simplify_coords(coords, max_pts=750)
        print(f"  -> {source}: {len(coords)} pts, {dist_km:.1f} km", file=sys.stderr)

        features.append({
            "type": "Feature",
            "properties": {
                "id": leg_id,
                "from": leg["from"],
                "to": leg["to"],
                "mode": mode,
                "mode_label": leg.get("mode_label"),
                "date": leg.get("date", ""),
                "day_label": leg.get("day_label", ""),
                "code": leg.get("code", ""),
                "time": leg.get("time", ""),
                "round_trip": bool(leg.get("round_trip", False)),
                "notes": leg.get("notes", ""),
                "source": source,
                "distance_km": round(dist_km, 1),
            },
            "geometry": {
                "type": "LineString",
                "coordinates": coords,
            },
        })

    geojson = {"type": "FeatureCollection", "features": features}
    return spec, geojson


def main():
    parser = argparse.ArgumentParser(description="Resolve coordinates and fetch real routes for a TripSpec.")
    parser.add_argument("spec", help="Path to input TripSpec JSON.")
    parser.add_argument("--routes-out", required=True, help="Output GeoJSON path.")
    parser.add_argument("--spec-out", help="Output resolved TripSpec JSON path (with geocoded lat/lon).")
    parser.add_argument("--cache", help="Optional JSON geocode cache path.")
    args = parser.parse_args()

    with open(args.spec, "r", encoding="utf-8-sig") as f:
        spec = json.load(f)

    resolved_spec, geojson = resolve_and_fetch(spec, cache_path=args.cache)

    os.makedirs(os.path.dirname(os.path.abspath(args.routes_out)), exist_ok=True)
    with open(args.routes_out, "w", encoding="utf-8") as f:
        json.dump(geojson, f, ensure_ascii=False)
    if args.spec_out:
        os.makedirs(os.path.dirname(os.path.abspath(args.spec_out)), exist_ok=True)
        with open(args.spec_out, "w", encoding="utf-8") as f:
            json.dump(resolved_spec, f, ensure_ascii=False, indent=2)
    print(f"Saved {len(geojson['features'])} routed legs -> {args.routes_out}")


if __name__ == "__main__":
    main()
