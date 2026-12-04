#!/usr/bin/env python3
"""
Worldwide real-route fetcher & geocoder for travel-footprint-map v2.0 (Python stdlib only).

Zero API keys required. Routing tiers:
  - flight:
      Exact commercial airport lookup (built-in global/China airport table + Nominatim)
      + real airway corridor waypoints (explicit `via`/`airway_waypoints` or built-in ATS
        corridors, Europe-East Asia carrier corridors, Tibetan Plateau avoidance)
      + smooth spherical great-circle spline (zero fake bow on single flights).
  - rail / rail_hsr / rail_conventional / rail_ic / rail_local:
      1) Europe (Signal EU OSM railway OSRM router)
      2) China strict separation (built-in HSR vs Conventional dual-station coordinates
         & trunk corridor graph + per-segment Overpass OSM railway Dijkstra that strictly
         isolates HSR tracks from conventional tracks so they never mix)
      3) Worldwide (Overpass OSM railway graph with rail_class weighting + chunked corridors)
      4) Graceful fallback to OSRM driving or curved spline (never crashes)
  - bus / car:
      Global OSRM driving router (primary + FOSSGIS mirror failover) with `alternatives`
      scoring preferring main arterial highways (fastest time / minimal detour) when no
      explicit waypoints are given, or following user-specified natural-language trajectory
      waypoints faithfully.
  - bike / walk: Global OSRM cycling / foot router (with failover)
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
    "xian": "xi'an", "peking": "beijing", "canton": "guangzhou",
}

AIRPORT_NAME_HINTS = {
    "北京首都": "PEK", "首都机场": "PEK", "北京大兴": "PKX", "大兴机场": "PKX",
    "上海浦东": "PVG", "浦东机场": "PVG", "上海虹桥": "SHA", "虹桥机场": "SHA",
    "成都天府": "TFU", "天府机场": "TFU", "成都双流": "CTU", "双流机场": "CTU",
    "广州白云": "CAN", "深圳宝安": "SZX", "重庆江北": "CKG", "杭州萧山": "HGH",
    "南京禄口": "NKG", "武汉天河": "WUH", "西安咸阳": "XIY", "昆明长水": "KMG",
    "东京羽田": "HND", "羽田机场": "HND", "东京成田": "NRT", "成田机场": "NRT",
    "大阪关西": "KIX", "关西机场": "KIX", "大阪伊丹": "ITM",
    "首尔仁川": "ICN", "首尔金浦": "GMP", "台北桃园": "TPE", "台北松山": "TSA",
    "巴黎戴高乐": "CDG", "巴黎奥利": "ORY", "伦敦希思罗": "LHR", "伦敦盖特威克": "LGW",
    "米兰马尔彭萨": "MXP", "米兰利纳特": "LIN", "纽约肯尼迪": "JFK", "纽约纽瓦克": "EWR",
}

HSR_NAME_RE = re.compile(
    r"(高速铁路|高铁|客运专线|客专|城际铁路|城际线|高铁路|high[- ]?speed|\bhsr\b|shinkansen|\blgv\b|schnellfahrstrecke)",
    re.I,
)
CONV_TRUNK_NAME_RE = re.compile(
    r"(京沪铁路|京广铁路|京哈铁路|京九铁路|陇海铁路|兰新铁路|沪昆铁路|浙赣铁路|湘黔铁路|贵昆铁路|宝成铁路|成昆铁路|青藏铁路|南疆铁路|焦柳铁路|襄渝铁路|包兰铁路|胶济铁路|鹰厦铁路)",
    re.I,
)


def norm_key(text):
    s = unicodedata.normalize("NFKD", (text or "").strip().lower())
    return "".join(ch for ch in s if not unicodedata.combining(ch))


def strip_cn_place_suffix(text):
    s = (text or "").strip()
    for suf in ("国际机场", "机场", "高铁站", "火车站", "东站", "西站", "南站", "北站", "站", "市"):
        if len(s) > len(suf) + 1 and s.endswith(suf):
            s = s[: -len(suf)]
            break
    return s


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(os.path.dirname(SCRIPT_DIR), "assets")
GEO_CONTEXT_PATH = os.path.join(ASSETS_DIR, "geo_context.json")
TRANSPORT_HUBS_PATH = os.path.join(ASSETS_DIR, "transport_hubs.json")
USER_AGENT = "TravelFootprintMap/2.0 (https://github.com/hw717/travel-footprint-map; open-source cartography)"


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
    return sum(
        haversine_km(coords[i][0], coords[i][1], coords[i + 1][0], coords[i + 1][1])
        for i in range(len(coords) - 1)
    )


def simplify_coords(coords, max_pts=750):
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


def in_china_bbox(waypoints):
    """Mainland China + HK/MO bounding box."""
    return all(17.5 <= lat <= 54.0 and 73.0 <= lon <= 135.5 for lat, lon in waypoints)


class HubRegistry:
    """Built-in commercial airports, China HSR/conventional dual-stations & trunk skeletons, and airway corridors."""

    def __init__(self, path=TRANSPORT_HUBS_PATH):
        self.airports = {}
        self.city_to_airport = {}
        self.china_hubs = {}
        self.china_hub_lookup = {}
        self.hsr_adj = {}
        self.conv_adj = {}
        self.airway_corridors = []
        self.eu_carriers = set()

        if not os.path.isfile(path):
            return
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        self.airports = data.get("airports", {})
        for iata, ap in self.airports.items():
            for raw_k in (ap.get("city_zh", ""), ap.get("city_en", "")):
                if not raw_k:
                    continue
                k = norm_key(raw_k)
                if k not in self.city_to_airport or ap.get("primary"):
                    self.city_to_airport[k] = iata
                if raw_k not in self.city_to_airport or ap.get("primary"):
                    self.city_to_airport[raw_k] = iata

        self.china_hubs = data.get("china_rail_hubs", {})
        for hid, h in self.china_hubs.items():
            for key in (hid, h.get("zh", ""), h.get("en", "")):
                if key:
                    self.china_hub_lookup[key.lower()] = hid
                    self.china_hub_lookup[norm_key(key)] = hid

        def build_adj(edge_list, kind):
            adj = {}
            for a, b in edge_list:
                ha, hb = self.china_hubs.get(a), self.china_hubs.get(b)
                if not ha or not hb:
                    continue
                sa, sb = ha.get(kind), hb.get(kind)
                if not sa or not sb:
                    continue
                d = haversine_km(sa["lon"], sa["lat"], sb["lon"], sb["lat"])
                adj.setdefault(a, []).append((b, d))
                adj.setdefault(b, []).append((a, d))
            return adj

        self.hsr_adj = build_adj(data.get("china_hsr_edges", []), "hsr")
        self.conv_adj = build_adj(data.get("china_conv_edges", []), "conv")
        self.airway_corridors = data.get("airway_corridors", [])
        self.eu_carriers = set(data.get("eu_carrier_prefixes", []))

    def lookup_airport(self, iata=None, name_zh="", name_local="", lat=None, lon=None):
        if iata and iata.upper() in self.airports:
            code = iata.upper()
            ap = self.airports[code]
            return {"iata": code, **ap}

        # Check explicit multi-airport city hints like "北京首都", "上海虹桥", "东京成田"
        for text in (name_zh, name_local):
            t = (text or "").strip()
            for hint, code in AIRPORT_NAME_HINTS.items():
                if hint in t and code in self.airports:
                    return {"iata": code, **self.airports[code]}

        # Match city name
        for text in (name_zh, name_local, strip_cn_place_suffix(name_zh)):
            if not text:
                continue
            code = self.city_to_airport.get(text) or self.city_to_airport.get(norm_key(text))
            if not code:
                alias = COMMON_EN_ALIASES.get(norm_key(text))
                if alias:
                    code = self.city_to_airport.get(norm_key(alias))
            if code and code in self.airports:
                return {"iata": code, **self.airports[code]}

        # Proximity fallback (< 55 km to primary commercial airport)
        if lat is not None and lon is not None:
            best_code, best_d = None, 55.0
            for code, ap in self.airports.items():
                if not ap.get("primary"):
                    continue
                d = haversine_km(lon, lat, ap["lon"], ap["lat"])
                if d < best_d:
                    best_d, best_code = d, code
            if best_code:
                return {"iata": best_code, **self.airports[best_code]}
        return None

    def match_china_hub(self, stop_dict):
        if not self.china_hubs:
            return None, None
        candidates = [
            stop_dict.get("id", ""),
            stop_dict.get("name_zh", ""),
            strip_cn_place_suffix(stop_dict.get("name_zh", "")),
            stop_dict.get("name_local", ""),
        ]
        for c in candidates:
            if not c:
                continue
            k = norm_key(c)
            hid = self.china_hub_lookup.get(c.lower()) or self.china_hub_lookup.get(k)
            if not hid and k in COMMON_EN_ALIASES:
                hid = self.china_hub_lookup.get(norm_key(COMMON_EN_ALIASES[k]))
            if hid:
                return hid, self.china_hubs[hid]

        lat, lon = stop_dict.get("lat"), stop_dict.get("lon")
        if lat is not None and lon is not None:
            best_hid, best_d = None, 42.0
            for hid, h in self.china_hubs.items():
                ref = h.get("hsr") or h.get("conv")
                if not ref:
                    continue
                d = haversine_km(lon, lat, ref["lon"], ref["lat"])
                if d < best_d:
                    best_d, best_hid = d, hid
            if best_hid:
                return best_hid, self.china_hubs[best_hid]
        return None, None

    def china_corridor_path(self, start_hid, end_hid, rail_class):
        """Return ordered list of hub ids along China HSR or Conventional trunk skeleton."""
        if not start_hid or not end_hid or start_hid == end_hid:
            return None
        adj = self.hsr_adj if rail_class == "hsr" else self.conv_adj
        if start_hid not in adj or end_hid not in adj:
            return None
        dist = {start_hid: 0.0}
        prev = {}
        pq = [(0.0, start_hid)]
        while pq:
            d, u = heapq.heappop(pq)
            if d > dist.get(u, float("inf")):
                continue
            if u == end_hid:
                path = []
                cur = u
                while cur != start_hid:
                    path.append(cur)
                    cur = prev[cur]
                path.append(start_hid)
                path.reverse()
                return path
            for v, w in adj.get(u, ()):
                nd = d + w
                if nd < dist.get(v, float("inf")):
                    dist[v] = nd
                    prev[v] = u
                    heapq.heappush(pq, (nd, v))
        return None

    def infer_airway_waypoints(self, iata_a, iata_b, start_pt, end_pt, code=""):
        """Return (waypoints_list_of_lat_lon, corridor_name) for realistic commercial airways."""
        ia = (iata_a or "").upper()
        ib = (iata_b or "").upper()
        if ia and ib:
            for cor in self.airway_corridors:
                g0, g1 = cor["pair"][0], cor["pair"][1]
                if ia in g0 and ib in g1:
                    return [(float(p[0]), float(p[1])) for p in cor["waypoints"]], cor.get("name", "")
                if ib in g0 and ia in g1:
                    return [(float(p[0]), float(p[1])) for p in reversed(cor["waypoints"])], cor.get("name", "")

        lat1, lon1 = start_pt
        lat2, lon2 = end_pt
        dist_km = haversine_km(lon1, lat1, lon2, lat2)

        # Europe <-> East Asia long-haul: European carriers fly southern Eurasian corridor (avoiding Russian airspace)
        def is_eu(lat, lon):
            return 35.0 <= lat <= 66.0 and -12.0 <= lon <= 32.0

        def is_ea(lat, lon):
            return 18.0 <= lat <= 48.0 and 95.0 <= lon <= 146.0

        prefix = re.match(r"^([A-Z]{2})", (code or "").strip().upper())
        carrier = prefix.group(1) if prefix else ""
        if dist_km > 5500 and ((is_eu(lat1, lon1) and is_ea(lat2, lon2)) or (is_ea(lat1, lon1) and is_eu(lat2, lon2))):
            if carrier in self.eu_carriers:
                south_pts = [(41.5, 34.0), (40.5, 49.8), (43.2, 76.9), (43.8, 87.6)]
                if is_ea(lat1, lon1):
                    south_pts.reverse()
                return south_pts, "欧亚南线航路 (高加索—中亚)"

        # Tibetan Plateau high-altitude airspace avoidance for non-Tibet transits
        def in_tibet(lat, lon):
            return 27.5 <= lat <= 33.8 and 83.5 <= lon <= 96.5

        if dist_km > 900 and not in_tibet(lat1, lon1) and not in_tibet(lat2, lon2):
            mid_lat = (lat1 + lat2) / 2.0
            mid_lon = (lon1 + lon2) / 2.0
            if 29.8 <= mid_lat <= 36.2 and 80.5 <= mid_lon <= 96.5:
                # Skirt along northern Hexi/Qaidam airway corridor
                pts = [(38.5, 98.5)]
                return pts, "高原绕飞走廊"

        return [], ""


def point_to_segment_km(lon, lat, lon1, lat1, lon2, lat2):
    """Approximate perpendicular distance (km) from (lon, lat) to segment (lon1,lat1)-(lon2,lat2)."""
    mid_lat = math.radians((lat1 + lat2) / 2.0)
    kx = 111.320 * math.cos(mid_lat)
    ky = 110.574
    ax, ay = lon1 * kx, lat1 * ky
    bx, by = lon2 * kx, lat2 * ky
    px, py = lon * kx, lat * ky
    dx, dy = bx - ax, by - ay
    seg_sq = dx * dx + dy * dy
    if seg_sq < 1e-6:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg_sq))
    cx, cy = ax + t * dx, ay + t * dy
    return math.hypot(px - cx, py - cy)


def is_sane_rail_segment(coords, pt_a, pt_b):
    """Reject abnormal detours, V-shaped hairpins, or massive sideways loops between adjacent hubs."""
    if not coords or len(coords) < 2:
        return False
    lat1, lon1 = pt_a
    lat2, lon2 = pt_b
    direct_km = max(12.0, haversine_km(lon1, lat1, lon2, lat2))
    seg_km = polyline_length_km(coords)
    max_len = max(direct_km * 1.55, direct_km + 40.0)
    if seg_km > max_len:
        return False
    max_perp = max(42.0, direct_km * 0.34)
    stride = max(1, len(coords) // 80)
    for c in coords[::stride]:
        if point_to_segment_km(c[0], c[1], lon1, lat1, lon2, lat2) > max_perp:
            return False
    return True


def route_signal_rail(waypoints):
    coord_str = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in waypoints)
    url = f"https://signal.eu.org/osm/eu/route/v1/train/{coord_str}?overview=full&geometries=geojson"
    data = http_get_json(url, timeout=18)
    if data.get("code") == "Ok" and data.get("routes"):
        coords = data["routes"][0]["geometry"]["coordinates"]
        dist_km = data["routes"][0]["distance"] / 1000.0
        return coords, dist_km
    raise RuntimeError(f"Signal router returned code={data.get('code')}")


def route_brouter_rail_segment(pt_a, pt_b):
    """Sub-second global OSM railway segment router via brouter.de (zero API key)."""
    lat1, lon1 = pt_a
    lat2, lon2 = pt_b
    url = f"https://brouter.de/brouter?lonlats={lon1:.5f},{lat1:.5f}|{lon2:.5f},{lat2:.5f}&profile=rail&alternativeidx=0&format=geojson"
    data = http_get_json(url, timeout=16)
    feats = data.get("features") or []
    if feats and feats[0].get("geometry", {}).get("coordinates"):
        raw = feats[0]["geometry"]["coordinates"]
        coords = [[float(c[0]), float(c[1])] for c in raw]
        dist_km = polyline_length_km(coords)
        return coords, dist_km
    raise RuntimeError("BRouter rail returned empty feature")


def route_fast_osm_rail_segment(pt_a, pt_b):
    """Query both BRouter and Signal OSM rail for a single hub-to-hub segment; return shortest sane track."""
    candidates = []
    for name, fn in (
        ("brouter_osm", lambda: route_brouter_rail_segment(pt_a, pt_b)),
        ("signal_osm", lambda: route_signal_rail([pt_a, pt_b])),
    ):
        try:
            coords, dist_km = fn()
            if is_sane_rail_segment(coords, pt_a, pt_b):
                candidates.append((dist_km, coords, name))
        except Exception:
            pass
    if candidates:
        candidates.sort(key=lambda x: x[0])
        dist_km, coords, name = candidates[0]
        return coords, dist_km, name
    return None, 0.0, None


def route_osrm(waypoints, profile="driving", preference="fastest"):
    """Global OSRM routing with FOSSGIS failover and main-artery fastest/shortest selection."""
    coord_str = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in waypoints)
    use_alt = (profile == "driving" and len(waypoints) <= 4 and preference in ("fastest", "shortest", "highway", None))
    alt_q = "&alternatives=true" if use_alt else ""

    endpoints = [
        f"https://router.project-osrm.org/route/v1/{profile}/{coord_str}?overview=full&geometries=geojson{alt_q}",
    ]
    if profile == "driving":
        endpoints.append(
            f"https://routing.openstreetmap.de/routed-car/route/v1/driving/{coord_str}?overview=full&geometries=geojson{alt_q}"
        )
    elif profile == "cycling":
        endpoints.append(
            f"https://routing.openstreetmap.de/routed-bike/route/v1/driving/{coord_str}?overview=full&geometries=geojson"
        )
    elif profile == "foot":
        endpoints.append(
            f"https://routing.openstreetmap.de/routed-foot/route/v1/driving/{coord_str}?overview=full&geometries=geojson"
        )

    last_err = None
    for url in endpoints:
        try:
            data = http_get_json(url, timeout=25)
            if data.get("code") == "Ok" and data.get("routes"):
                routes = data["routes"]
                if len(routes) > 1 and profile == "driving":
                    min_dur = min(r.get("duration", 1e12) for r in routes)
                    if preference == "shortest":
                        eligible = [r for r in routes if r.get("duration", 1e12) <= min_dur * 1.35]
                        best = min(eligible or routes, key=lambda r: r.get("distance", 1e12))
                    else:
                        # Prefer fastest time, breaking near-ties (<=5%) toward higher avg speed (motorways/trunk)
                        near_fast = [r for r in routes if r.get("duration", 1e12) <= min_dur * 1.05]
                        best = max(
                            near_fast or routes,
                            key=lambda r: (r.get("distance", 0.0) / max(1.0, r.get("duration", 1.0))),
                        )
                else:
                    best = routes[0]
                coords = best["geometry"]["coordinates"]
                dist_km = best["distance"] / 1000.0
                return coords, dist_km
            last_err = RuntimeError(f"OSRM {profile} returned code={data.get('code')}")
        except Exception as e:
            last_err = e
    raise RuntimeError(f"All OSRM {profile} endpoints failed: {last_err}")


def parse_maxspeed_kmh(tags):
    raw = str(tags.get("maxspeed") or "").strip()
    if not raw:
        return None
    m = re.search(r"(\d+)", raw)
    if not m:
        return None
    val = int(m.group(1))
    if "mph" in raw.lower():
        val = int(round(val * 1.60934))
    return val


def is_hsr_way(tags):
    if tags.get("highspeed") == "yes":
        return True
    spd = parse_maxspeed_kmh(tags)
    if spd is not None and spd >= 200:
        return True
    name_blob = " ".join(str(tags.get(k) or "") for k in ("name", "name:zh", "name:en", "ref", "official_name"))
    if name_blob and HSR_NAME_RE.search(name_blob):
        return True
    return False


def is_conventional_way(tags):
    if is_hsr_way(tags):
        return False
    if tags.get("highspeed") == "no":
        return True
    spd = parse_maxspeed_kmh(tags)
    if spd is not None and spd <= 160:
        return True
    name_blob = " ".join(str(tags.get(k) or "") for k in ("name", "name:zh"))
    if name_blob and CONV_TRUNK_NAME_RE.search(name_blob):
        return True
    return tags.get("usage") in ("main", "branch")


OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
_OVERPASS_CIRCUIT_OPEN = False


def fetch_overpass_rail_graph(south, west, north, east, include_all_rail=False, exclude_hsr=False, hsr_only=False):
    global _OVERPASS_CIRCUIT_OPEN
    if _OVERPASS_CIRCUIT_OPEN:
        raise RuntimeError("Overpass temporarily bypassed after repeated server errors")
    if hsr_only:
        way_filter = (
            f'way["railway"="rail"]["highspeed"="yes"]["service"!~"."]'
            f'({south:.4f},{west:.4f},{north:.4f},{east:.4f});'
        )
    else:
        hsr_clause = '["highspeed"!="yes"]' if exclude_hsr else ""
        if include_all_rail:
            way_filter = (
                f'way["railway"~"^(rail|narrow_gauge|light_rail)$"]'
                f'["service"!~"^(yard|siding|spur|industrial|military)$"]{hsr_clause}'
                f'({south:.4f},{west:.4f},{north:.4f},{east:.4f});'
            )
        else:
            way_filter = (
                f'way["railway"="rail"]["usage"~"^(main|branch)$"]["service"!~"."]{hsr_clause}'
                f'({south:.4f},{west:.4f},{north:.4f},{east:.4f});'
            )

    # Output full ways (tags + node refs), lightweight skel coords for nodes (~3x smaller & faster)
    query = f"[out:json][timeout:18];({way_filter});out body;>;out skel qt;"
    last_err = None
    for ep in OVERPASS_ENDPOINTS:
        try:
            data = http_post_json(ep, {"data": query}, timeout=20)
            if isinstance(data, dict) and "elements" in data:
                return data
        except Exception as e:
            last_err = e
            time.sleep(0.8)
    _OVERPASS_CIRCUIT_OPEN = True
    raise RuntimeError(f"Overpass endpoints failed: {last_err}")


def dijkstra_shortest_path(adj, start_indices, target_set):
    """Multi-source pure-Python heapq Dijkstra from any node in start_indices to nearest node in target_set."""
    if isinstance(start_indices, int):
        start_indices = [start_indices]
    dist = {}
    prev = {}
    pq = []
    for s_idx in start_indices:
        dist[s_idx] = 0.0
        heapq.heappush(pq, (0.0, s_idx))
    start_set = set(start_indices)
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist.get(u, float("inf")):
            continue
        if u in target_set:
            path = []
            cur = u
            while cur not in start_set:
                path.append(cur)
                cur = prev[cur]
            path.append(cur)
            path.reverse()
            return d, path
        for v, w in adj.get(u, ()):
            nd = d + w
            if nd < dist.get(v, float("inf")):
                dist[v] = nd
                prev[v] = u
                heapq.heappush(pq, (nd, v))
    return float("inf"), None


def _route_overpass_chunk(seg_waypoints, rail_class=None, strict_separation=True, allow_hsr_only=True):
    """Route a bounded railway chunk (span <= 8.5 deg) with rail_class track isolation."""
    lats = [p[0] for p in seg_waypoints]
    lons = [p[1] for p in seg_waypoints]
    span = max(max(lats) - min(lats), max(lons) - min(lons))
    if span > 10.5:
        raise RuntimeError(f"Chunk span {span:.1f} deg too large for Overpass rail query.")

    pad = min(0.55, max(0.22, span * 0.16))
    s, n = min(lats) - pad, max(lats) + pad
    w, e = min(lons) - pad, max(lons) + pad

    exclude_hsr = (rail_class == "conventional" and strict_separation)
    use_hsr_only = (allow_hsr_only and rail_class == "hsr" and strict_separation and span >= 2.2)
    include_all = (span < 1.8)
    data = fetch_overpass_rail_graph(
        s, w, n, e, include_all_rail=include_all, exclude_hsr=exclude_hsr, hsr_only=use_hsr_only
    )
    nodes = {}
    for el in data.get("elements", []):
        if el.get("type") == "node":
            nodes[el["id"]] = (el["lon"], el["lat"])
    if not nodes and use_hsr_only:
        data = fetch_overpass_rail_graph(s, w, n, e, include_all_rail=include_all, exclude_hsr=False, hsr_only=False)
        for el in data.get("elements", []):
            if el.get("type") == "node":
                nodes[el["id"]] = (el["lon"], el["lat"])
    if not nodes:
        data = fetch_overpass_rail_graph(s, w, n, e, include_all_rail=True, exclude_hsr=exclude_hsr)
        for el in data.get("elements", []):
            if el.get("type") == "node":
                nodes[el["id"]] = (el["lon"], el["lat"])
    if not nodes:
        raise RuntimeError("No OSM railway nodes found in bounding box.")

    id_list = list(nodes.keys())
    id_to_idx = {nid: i for i, nid in enumerate(id_list)}
    node_coords = [nodes[nid] for nid in id_list]

    def build_graph(strict_pass=True):
        adj = {}
        preferred_nodes = set()
        node_class = {}  # node idx -> "hsr" or "conv" (for same-class junction turnout bridging)
        for el in data.get("elements", []):
            if el.get("type") != "way" or "nodes" not in el:
                continue
            nds = el["nodes"]
            tags = el.get("tags", {})
            way_hsr = is_hsr_way(tags)
            way_conv = is_conventional_way(tags)

            if rail_class == "conventional":
                if way_hsr:
                    if strict_pass and strict_separation:
                        continue
                    factor = 22.0
                else:
                    factor = 0.85 if tags.get("usage") == "main" else (1.20 if tags.get("usage") == "branch" else 1.55)
            elif rail_class == "hsr":
                if way_hsr:
                    factor = 0.45
                elif strict_separation and (tags.get("highspeed") == "no" or (parse_maxspeed_kmh(tags) or 999) <= 160 or CONV_TRUNK_NAME_RE.search(str(tags.get("name") or ""))):
                    factor = 6.50
                else:
                    factor = 1.60 if tags.get("usage") == "main" else 2.60
            else:
                factor = 0.90 if way_hsr else (1.0 if tags.get("usage") == "main" else 1.18)

            is_pref = (rail_class == "hsr" and way_hsr) or (rail_class == "conventional" and not way_hsr and way_conv)
            w_cls = "hsr" if way_hsr else "conv"
            for a, b in zip(nds[:-1], nds[1:]):
                ia = id_to_idx.get(a)
                ib = id_to_idx.get(b)
                if ia is not None and ib is not None:
                    lon1, lat1 = nodes[a]
                    lon2, lat2 = nodes[b]
                    d = haversine_km(lon1, lat1, lon2, lat2) * factor
                    adj.setdefault(ia, []).append((ib, d))
                    adj.setdefault(ib, []).append((ia, d))
                    node_class.setdefault(ia, w_cls)
                    node_class.setdefault(ib, w_cls)
                    if is_pref:
                        preferred_nodes.add(ia)
                        preferred_nodes.add(ib)

        # Bridge tiny missing station/junction turnouts (< 0.22 km) ONLY between same-class tracks
        # (never bridges HSR <-> Conventional, preserving strict track separation)
        cell = 0.0025
        grid = {}
        for u in adj:
            lon, lat = node_coords[u]
            gx, gy = int(math.floor(lon / cell)), int(math.floor(lat / cell))
            grid.setdefault((gx, gy), []).append(u)
        for (gx, gy), bucket in grid.items():
            # Only connect endpoints/sparse junctions or first few nodes per cell to keep O(N) fast
            sample_a = bucket if len(bucket) <= 12 else bucket[:: max(1, len(bucket) // 12)]
            for dx in (0, 1):
                for dy in (-1, 0, 1):
                    if dx == 0 and dy < 0:
                        continue
                    other = grid.get((gx + dx, gy + dy))
                    if not other:
                        continue
                    sample_b = other if len(other) <= 12 else other[:: max(1, len(other) // 12)]
                    for u in sample_a:
                        cu = node_class.get(u)
                        lon1, lat1 = node_coords[u]
                        for v in sample_b:
                            if v <= u and dx == 0 and dy == 0:
                                continue
                            if node_class.get(v) != cu:
                                continue
                            lon2, lat2 = node_coords[v]
                            d_km = haversine_km(lon1, lat1, lon2, lat2)
                            if 0.002 < d_km <= 0.22:
                                w = d_km * 1.6
                                adj[u].append((v, w))
                                adj[v].append((u, w))
        return adj, preferred_nodes

    def pick_candidates(lat, lon, adj, preferred_nodes):
        active = [k for k in range(len(node_coords)) if k in adj]
        if not active:
            return []
        pref_near = []
        if preferred_nodes:
            for k in preferred_nodes:
                if k not in adj:
                    continue
                d_km = haversine_km(lon, lat, node_coords[k][0], node_coords[k][1])
                if d_km <= 18.0:
                    pref_near.append((d_km, k))
            pref_near.sort()
        if pref_near:
            chosen = [k for _, k in pref_near[:14]]
        else:
            chosen = sorted(
                active,
                key=lambda k: (node_coords[k][0] - lon) ** 2 + (node_coords[k][1] - lat) ** 2,
            )[:16]
        return chosen

    passes = [True, False] if (rail_class == "conventional" and strict_separation) else [True]
    last_err = None
    for strict_pass in passes:
        adj, preferred_nodes = build_graph(strict_pass=strict_pass)
        if not adj:
            continue
        full_coords = []
        ok = True
        for i in range(len(seg_waypoints) - 1):
            lat1, lon1 = seg_waypoints[i]
            lat2, lon2 = seg_waypoints[i + 1]
            cand1 = pick_candidates(lat1, lon1, adj, preferred_nodes)
            cand2 = set(pick_candidates(lat2, lon2, adj, preferred_nodes))
            _, best_path = dijkstra_shortest_path(adj, cand1, cand2)
            if not best_path:
                ok = False
                last_err = RuntimeError(f"Overpass rail graph disconnected between chunk waypoint {i} and {i+1}")
                break
            seg = [list(node_coords[k]) for k in best_path]
            if not is_sane_rail_segment(seg, (lat1, lon1), (lat2, lon2)):
                # Repair ONLY this abnormal/detour segment cleanly via fast OSM rail (BRouter / Signal)
                fast_seg, _, _ = route_fast_osm_rail_segment((lat1, lon1), (lat2, lon2))
                if fast_seg:
                    seg = fast_seg
                else:
                    ok = False
                    last_err = RuntimeError(f"Detour/hairpin rejected on chunk segment {i}->{i+1}")
                    break
            if full_coords:
                full_coords.extend(seg[1:])
            else:
                full_coords.extend(seg)
        if ok and full_coords:
            return full_coords
    # If lightweight hsr_only query had a bridge/tunnel gap, retry once with full main|branch graph while keeping strict weights
    if use_hsr_only:
        return _route_overpass_chunk(seg_waypoints, rail_class=rail_class, strict_separation=strict_separation, allow_hsr_only=False)
    raise last_err or RuntimeError("Overpass rail routing failed for chunk.")


def route_fast_osm_rail_chain(waypoints):
    """Per-segment global OSM rail routing via BRouter + Signal with strict geometric sanity checks."""
    full_coords = []
    sources_used = set()
    for i in range(len(waypoints) - 1):
        pt_a, pt_b = waypoints[i], waypoints[i + 1]
        seg, _, src = route_fast_osm_rail_segment(pt_a, pt_b)
        if not seg:
            try:
                seg, _ = route_osrm([pt_a, pt_b], profile="driving", preference="fastest")
                if not is_sane_rail_segment(seg, pt_a, pt_b):
                    seg, _ = make_multi_geodesic([pt_a, pt_b], bend_ratio=0.02)
                    src = "geodesic_seg"
                else:
                    src = "osrm_seg"
            except Exception:
                seg, _ = make_multi_geodesic([pt_a, pt_b], bend_ratio=0.02)
                src = "geodesic_seg"
        sources_used.add(src)
        if full_coords:
            full_coords.extend(seg[1:])
        else:
            full_coords.extend(seg)
    if not full_coords or not any(s in ("brouter_osm", "signal_osm") for s in sources_used):
        raise RuntimeError("Fast OSM rail routers could not route any segment cleanly")
    return full_coords, polyline_length_km(full_coords)


def route_overpass_rail(waypoints, rail_class=None, strict_separation=True):
    """Worldwide real OSM railway routing with automatic corridor chunking and rail_class isolation."""
    if len(waypoints) < 2:
        raise RuntimeError("At least 2 waypoints required.")

    # Group consecutive waypoints into chunks whose bounding span stays <= 6.5 deg (fast Overpass queries)
    chunks = []
    cur = [waypoints[0]]
    for pt in waypoints[1:]:
        trial = cur + [pt]
        lats = [p[0] for p in trial]
        lons = [p[1] for p in trial]
        span = max(max(lats) - min(lats), max(lons) - min(lons))
        if span <= 6.2 or len(cur) == 1:
            cur.append(pt)
        else:
            chunks.append(cur)
            cur = [cur[-1], pt]
    if len(cur) >= 2:
        chunks.append(cur)

    full_coords = []
    for c_idx, ch in enumerate(chunks):
        seg_coords = _route_overpass_chunk(ch, rail_class=rail_class, strict_separation=strict_separation)
        if full_coords:
            full_coords.extend(seg_coords[1:])
        else:
            full_coords.extend(seg_coords)
        if c_idx < len(chunks) - 1:
            time.sleep(1.2)
    return full_coords, polyline_length_km(full_coords)


def make_geodesic_arc(lon1, lat1, lon2, lat2, n_pts=120, perp_bend_deg=0.0):
    """Spherical great-circle interpolation + optional perpendicular offset."""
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
        bend = perp_bend_deg * (math.sin(math.pi * t) ** 1.18) if perp_bend_deg else 0.0
        coords.append([round(lon + nx * bend, 5), round(lat + ny * bend, 5)])
    return coords, polyline_length_km(coords)


def chaikin_smooth(pts_latlon, iterations=2):
    """Smooth intermediate airway waypoints while pinning exact start and end airport coordinates."""
    pts = list(pts_latlon)
    if len(pts) <= 2:
        return pts
    for _ in range(iterations):
        nxt = [pts[0]]
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            if i == 0:
                nxt.append((0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1]))
            elif i == len(pts) - 2:
                nxt.append((0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1]))
            else:
                nxt.append((0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1]))
                nxt.append((0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1]))
        nxt.append(pts[-1])
        pts = nxt
    return pts


def make_flight_airway(waypoints, perp_bend_deg=0.0):
    """Build a crisp spherical airway spline through airport -> corridor fixes -> airport."""
    if len(waypoints) <= 2:
        lat1, lon1 = waypoints[0]
        lat2, lon2 = waypoints[-1]
        return make_geodesic_arc(lon1, lat1, lon2, lat2, n_pts=130, perp_bend_deg=perp_bend_deg)

    smoothed = chaikin_smooth(waypoints, iterations=2)
    full = []
    n_seg = max(16, int(130 / max(1, len(smoothed) - 1)))
    for i in range(len(smoothed) - 1):
        lat1, lon1 = smoothed[i]
        lat2, lon2 = smoothed[i + 1]
        seg, _ = make_geodesic_arc(lon1, lat1, lon2, lat2, n_pts=n_seg, perp_bend_deg=0.0)
        if full:
            full.extend(seg[1:])
        else:
            full.extend(seg)

    if perp_bend_deg and len(full) >= 3:
        lon_a, lat_a = full[0]
        lon_b, lat_b = full[-1]
        dlon, dlat = lon_b - lon_a, lat_b - lat_a
        norm = math.hypot(dlon, dlat) or 1.0
        nx, ny = -dlat / norm, dlon / norm
        n = len(full) - 1
        full = [
            [
                round(c[0] + nx * perp_bend_deg * (math.sin(math.pi * idx / n) ** 1.15), 5),
                round(c[1] + ny * perp_bend_deg * (math.sin(math.pi * idx / n) ** 1.15), 5),
            ]
            for idx, c in enumerate(full)
        ]
    return full, polyline_length_km(full)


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
            c = (
                self.local_cities.get(q.lower())
                or self.local_cities.get(norm_key(q))
                or self.local_cities.get(norm_key(strip_cn_place_suffix(q)))
            )
            if c:
                res = {"lat": c["lat"], "lon": c["lon"], "name_zh": c["zh"], "name_local": c["local"], "country": c.get("cc")}
                self.cache[key] = res
                return res

        # Respect Nominatim 1 req/sec policy
        wait = 1.05 - (time.time() - self._last_req)
        if wait > 0:
            time.sleep(wait)

        search_q = f"{iata} airport" if (is_airport and iata) else (f"{q} airport" if is_airport else q)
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
                params["q"] = f"{q} international airport"
                items = http_get_json("https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(params), timeout=20)
            if items:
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
    hubs = HubRegistry()

    routing_cfg = spec.get("routing") or {}
    auto_infer = bool(routing_cfg.get("auto_infer_corridor", True))
    flight_precision = routing_cfg.get("flight_precision", "airway")
    default_car_pref = routing_cfg.get("car_preference", "fastest")
    strict_cn_rail = bool(routing_cfg.get("china_rail_strict_separation", True))

    # Index existing stops
    stops_by_id = {}
    for st in spec.get("stops", []):
        stops_by_id[st["id"]] = st

    def get_or_create_stop(ref):
        if ref in stops_by_id:
            return stops_by_id[ref]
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

    flight_stop_ids = set()
    for leg in spec.get("legs", []):
        st_from = get_or_create_stop(leg["from"])
        st_to = get_or_create_stop(leg["to"])
        leg["from"] = st_from["id"]
        leg["to"] = st_to["id"]
        if leg.get("mode") == "flight":
            flight_stop_ids.add(st_from["id"])
            flight_stop_ids.add(st_to["id"])

    # Pass 1: Geocode stops lacking lat/lon (also checking built-in hub tables)
    known = [(s["lat"], s["lon"]) for s in spec.get("stops", []) if s.get("lat") is not None and s.get("lon") is not None]
    for st in spec.get("stops", []):
        if st.get("lat") is None or st.get("lon") is None:
            # Fast built-in China rail hub fallback before Nominatim
            _, chub = hubs.match_china_hub(st)
            if chub:
                ref = chub.get("hsr") or chub.get("conv")
                st["lat"] = ref["lat"]
                st["lon"] = ref["lon"]
                if not st.get("name_zh"):
                    st["name_zh"] = chub["zh"]
                if not st.get("name_local"):
                    st["name_local"] = chub["en"]
                if not st.get("country"):
                    st["country"] = "CN"
                known.append((st["lat"], st["lon"]))
            else:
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

        # Pass 1b: Resolve exact commercial airport coords for flight stops (even when IATA omitted!)
        needs_airport = (st["id"] in flight_stop_ids and auto_infer) or bool(st.get("iata"))
        if needs_airport and (st.get("airport_lat") is None or st.get("airport_lon") is None or not st.get("iata")):
            ap = hubs.lookup_airport(
                iata=st.get("iata"),
                name_zh=st.get("name_zh", ""),
                name_local=st.get("name_local", ""),
                lat=st.get("lat"),
                lon=st.get("lon"),
            )
            if ap:
                if not st.get("iata"):
                    st["iata"] = ap["iata"]
                if st.get("airport_lat") is None:
                    st["airport_lat"] = ap["lat"]
                    st["airport_lon"] = ap["lon"]
                if not st.get("country") and ap.get("cc"):
                    st["country"] = ap["cc"]
            elif st.get("iata") or st["id"] in flight_stop_ids:
                ainfo = geocoder.lookup(
                    st.get("name_local") or st.get("name_zh") or st["id"],
                    is_airport=True,
                    iata=st.get("iata"),
                    bias_lat=st["lat"],
                    bias_lon=st["lon"],
                )
                if ainfo and haversine_km(st["lon"], st["lat"], ainfo["lon"], ainfo["lat"]) < 95:
                    st["airport_lat"] = ainfo["lat"]
                    st["airport_lon"] = ainfo["lon"]

    # Helper to geocode intermediate `via` items
    def resolve_via_list(raw_via, start_pt, end_pt):
        pts = []
        direct_km = haversine_km(start_pt[1], start_pt[0], end_pt[1], end_pt[0])
        for v in raw_via or []:
            if isinstance(v, (list, tuple)) and len(v) == 2:
                pts.append((float(v[0]), float(v[1])))
            elif isinstance(v, str) and v.strip():
                if v in stops_by_id:
                    sv = stops_by_id[v]
                    pts.append((sv["lat"], sv["lon"]))
                else:
                    # Check built-in China rail hubs first for speed
                    _, vhub = hubs.match_china_hub({"id": v, "name_zh": v, "name_local": v})
                    if vhub:
                        ref = vhub.get("hsr") or vhub.get("conv")
                        pts.append((ref["lat"], ref["lon"]))
                        continue
                    pad_deg = max(1.8, min(7.0, direct_km / 160.0))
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
                        if detour_km <= max(180.0, direct_km * 2.3):
                            pts.append((vinfo["lat"], vinfo["lon"]))
                        else:
                            print(f"  [warn] Skipping outlier via '{v}' (detour {detour_km:.0f} km vs {direct_km:.0f} km direct)", file=sys.stderr)
        return pts

    # Fetch real routes for each leg
    features = []
    flight_pair_counts = {}
    lang = spec.get("language", "zh")

    for idx, leg in enumerate(spec.get("legs", [])):
        leg_id = leg.get("id") or f"leg_{idx + 1}"
        leg["id"] = leg_id
        mode = leg.get("mode", "rail")
        st_a = stops_by_id[leg["from"]]
        st_b = stops_by_id[leg["to"]]
        code = (leg.get("code") or "").strip()

        if not code and mode in ("flight", "rail", "rail_hsr", "rail_conventional", "rail_ic", "rail_local", "bus"):
            leg["inferred_route"] = True

        # Build base waypoints
        if leg.get("waypoints_coords"):
            wps = [(float(p[0]), float(p[1])) for p in leg["waypoints_coords"]]
            explicit_via = True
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
            raw_via = leg.get("airway_waypoints") if (mode == "flight" and leg.get("airway_waypoints")) else (leg.get("via") or [])
            via_pts = resolve_via_list(raw_via, start_pt, end_pt)
            explicit_via = bool(via_pts)
            wps = [start_pt] + via_pts + [end_pt]

        source = "geodesic"
        coords = []
        dist_km = 0.0
        corridor_note = leg.get("corridor_label") or ""

        # --- FLIGHT ---
        if mode == "flight":
            print(f"[{idx+1}/{len(spec['legs'])}] Routing {leg_id} (flight: {leg['from']} -> {leg['to']})...", file=sys.stderr)
            pair_key = tuple(sorted([leg["from"], leg["to"]]))
            seen_n = flight_pair_counts.get(pair_key, 0)
            flight_pair_counts[pair_key] = seen_n + 1

            airway_pts = list(wps)
            used_corridor = explicit_via
            if not explicit_via and flight_precision == "airway":
                inf_pts, cor_name = hubs.infer_airway_waypoints(
                    st_a.get("iata"), st_b.get("iata"), wps[0], wps[-1], code=code
                )
                if inf_pts:
                    airway_pts = [wps[0]] + inf_pts + [wps[-1]]
                    used_corridor = True
                    if cor_name and not corridor_note:
                        corridor_note = cor_name

            # Zero fake bow on single flights! Only apply subtle visual separation when same pair repeats.
            if leg.get("flight_bend") is not None:
                bend = float(leg["flight_bend"])
            elif seen_n > 0:
                span = math.hypot(wps[-1][1] - wps[0][1], wps[-1][0] - wps[0][0])
                sign = 1.0 if seen_n % 2 == 1 else -1.0
                bend = sign * min(0.28, max(0.08, span * 0.028))
            else:
                bend = 0.0

            coords, dist_km = make_flight_airway(airway_pts, perp_bend_deg=bend)
            source = "airway_corridor" if used_corridor else "geodesic_airport"
            if not corridor_note and leg.get("inferred_route"):
                corridor_note = "常用航路" if lang == "zh" else "Typical airway"

        # --- RAIL (Europe Signal / China Strict HSR vs Conventional / Global Overpass) ---
        elif mode in ("rail", "rail_hsr", "rail_conventional", "rail_ic", "rail_local"):
            is_cn = in_china_bbox(wps) or (st_a.get("country") == "CN" and st_b.get("country") == "CN")
            rail_class = leg.get("rail_class")
            if rail_class in (None, "", "auto"):
                if mode == "rail_hsr":
                    rail_class = "hsr"
                elif mode == "rail_conventional":
                    rail_class = "conventional"
                elif is_cn and mode in ("rail_ic", "rail_local"):
                    rail_class = "conventional"
                else:
                    rail_class = None

            # Auto-resolve China rail class & station-aware trunk corridor when omitted
            rail_wps = list(wps)
            if is_cn and strict_cn_rail:
                hid_a, hub_a = hubs.match_china_hub(st_a)
                hid_b, hub_b = hubs.match_china_hub(st_b)

                if rail_class is None and auto_infer:
                    # Pick HSR if both hubs have connected HSR trunk; else conventional
                    if hid_a and hid_b and hubs.china_corridor_path(hid_a, hid_b, "hsr"):
                        rail_class = "hsr"
                        mode = "rail_hsr"
                        leg["mode"] = mode
                        leg["rail_class"] = "hsr"
                        if not corridor_note:
                            corridor_note = "参考高铁干线" if lang == "zh" else "Typical HSR trunk"
                    elif (hub_a and not hub_a.get("hsr")) or (hub_b and not hub_b.get("hsr")):
                        rail_class = "conventional"
                        mode = "rail_conventional"
                        leg["mode"] = mode
                        leg["rail_class"] = "conventional"
                        if not corridor_note:
                            corridor_note = "参考普速干线" if lang == "zh" else "Conventional trunk"
                    else:
                        rail_class = "hsr"
                        mode = "rail_hsr"
                        leg["mode"] = mode
                        leg["rail_class"] = "hsr"

                # Snap endpoints to HSR vs Conventional stations and insert trunk hubs for long legs
                kind = "hsr" if rail_class == "hsr" else "conv"
                if not leg.get("waypoints_coords"):
                    if hub_a and hub_a.get(kind):
                        rail_wps[0] = (hub_a[kind]["lat"], hub_a[kind]["lon"])
                    if hub_b and hub_b.get(kind):
                        rail_wps[-1] = (hub_b[kind]["lat"], hub_b[kind]["lon"])

                    if not explicit_via and auto_infer and hid_a and hid_b:
                        cor_path = hubs.china_corridor_path(hid_a, hid_b, rail_class)
                        if cor_path and len(cor_path) > 2:
                            inter_pts = []
                            for mh in cor_path[1:-1]:
                                stn = hubs.china_hubs[mh].get(kind)
                                if stn:
                                    inter_pts.append((stn["lat"], stn["lon"]))
                            if inter_pts:
                                rail_wps = [rail_wps[0]] + inter_pts + [rail_wps[-1]]

                if not corridor_note and leg.get("inferred_route"):
                    if rail_class == "hsr":
                        corridor_note = "参考高铁干线" if lang == "zh" else "Typical HSR line"
                    elif rail_class == "conventional":
                        corridor_note = "参考普速干线" if lang == "zh" else "Typical conventional line"

            print(
                f"[{idx+1}/{len(spec['legs'])}] Routing {leg_id} ({mode}, class={rail_class or 'auto'}, wps={len(rail_wps)}: {leg['from']} -> {leg['to']})...",
                file=sys.stderr,
            )

            fetched = False
            if in_europe_bbox(rail_wps):
                try:
                    coords, dist_km = route_signal_rail(rail_wps)
                    source = "signal_osm"
                    fetched = True
                except Exception as e:
                    print(f"  Signal EU failed ({e}); trying Overpass OSM rail...", file=sys.stderr)
            if not fetched:
                try:
                    coords, dist_km = route_overpass_rail(
                        rail_wps,
                        rail_class=rail_class,
                        strict_separation=(strict_cn_rail if is_cn else False),
                    )
                    source = f"overpass_osm_{rail_class}" if rail_class else "overpass_osm"
                    fetched = True
                except Exception as e:
                    print(f"  Overpass OSM rail unavailable ({e}); trying fast global OSM rail (BRouter/Signal)...", file=sys.stderr)
            if not fetched:
                try:
                    coords, dist_km = route_fast_osm_rail_chain(rail_wps)
                    source = f"osm_rail_{rail_class}" if rail_class else "osm_rail"
                    fetched = True
                except Exception as e:
                    print(f"  Fast global OSM rail failed ({e}); falling back to OSRM driving...", file=sys.stderr)
            if not fetched:
                try:
                    coords, dist_km = route_osrm(rail_wps, profile="driving", preference="fastest")
                    source = "osrm_fallback"
                    fetched = True
                except Exception as e:
                    print(f"  OSRM fallback failed ({e}); using smooth spline...", file=sys.stderr)
                    coords, dist_km = make_multi_geodesic(rail_wps, bend_ratio=0.04)
                    source = "geodesic_fallback"
            time.sleep(0.3)

        # --- BUS / CAR ---
        elif mode in ("bus", "car"):
            pref = leg.get("route_preference") or (default_car_pref if mode == "car" else "fastest")
            print(
                f"[{idx+1}/{len(spec['legs'])}] Routing {leg_id} ({mode}, pref={pref}, wps={len(wps)}: {leg['from']} -> {leg['to']})...",
                file=sys.stderr,
            )
            try:
                coords, dist_km = route_osrm(wps, profile="driving", preference=pref)
                if explicit_via or leg.get("trajectory_hint"):
                    source = "osrm_driving_custom"
                else:
                    source = "osrm_driving_trunk"
                    if not corridor_note and mode == "bus" and leg.get("inferred_route"):
                        corridor_note = "常用高速客运" if lang == "zh" else "Typical highway coach"
                    elif not corridor_note and mode == "car" and not leg.get("notes"):
                        corridor_note = "自动规划主干道" if lang == "zh" else "Auto arterial route"
            except Exception as e:
                print(f"  OSRM driving failed ({e}); using smooth spline...", file=sys.stderr)
                coords, dist_km = make_multi_geodesic(wps, bend_ratio=0.04)
                source = "geodesic_fallback"
            time.sleep(0.25)

        # --- BIKE / WALK ---
        elif mode in ("bike", "walk"):
            prof = "cycling" if mode == "bike" else "foot"
            print(f"[{idx+1}/{len(spec['legs'])}] Routing {leg_id} ({mode}: {leg['from']} -> {leg['to']})...", file=sys.stderr)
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

        # --- FERRY ---
        elif mode == "ferry":
            print(f"[{idx+1}/{len(spec['legs'])}] Routing {leg_id} (ferry: {leg['from']} -> {leg['to']})...", file=sys.stderr)
            coords, dist_km = make_multi_geodesic(wps, bend_ratio=0.07)
            source = "sea_arc"

        else:
            coords, dist_km = make_multi_geodesic(wps, bend_ratio=0.04)
            source = "geodesic_fallback"

        if corridor_note:
            leg["corridor_label"] = corridor_note

        coords = simplify_coords(coords, max_pts=800)
        print(f"  -> {source}: {len(coords)} pts, {dist_km:.1f} km", file=sys.stderr)

        features.append({
            "type": "Feature",
            "properties": {
                "id": leg_id,
                "from": leg["from"],
                "to": leg["to"],
                "mode": mode,
                "rail_class": leg.get("rail_class"),
                "mode_label": leg.get("mode_label"),
                "date": leg.get("date", ""),
                "day_label": leg.get("day_label", ""),
                "code": code,
                "time": leg.get("time", ""),
                "round_trip": bool(leg.get("round_trip", False)),
                "notes": leg.get("notes", ""),
                "inferred_route": bool(leg.get("inferred_route", False)),
                "corridor_label": corridor_note,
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
    parser = argparse.ArgumentParser(description="Resolve coordinates and fetch real routes for a TripSpec (v2.0).")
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
