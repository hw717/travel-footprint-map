#!/usr/bin/env python3
"""
旅图 (LvTu) · Live Schedule Trip Planner & Timetable Exporter (Python stdlib only, v3.0).

Zero API keys required by default:
  1. Live Swiss & Alpine/Cross-Border European Rail via official SBB OpenData API
     (https://transport.opendata.ch/v1/connections — zero API key).
  2. Live global driving / coach / cycling / walking duration & distance via OSRM
     (primary + FOSSGIS mirror failover — zero API key).
  3. Optional live global flight schedules via Amadeus Self-Service API if user sets
     AMADEUS_CLIENT_ID & AMADEUS_CLIENT_SECRET environment variables.
  4. For legs requiring live web lookup (China 12306 HSR/Conventional rail, domestic &
     international flights without API keys, non-Swiss rail), emits exact structured
     `pending_live_lookup` search queries so AI Agents fetch real operating codes & times
     via live web search — NEVER fabricating fake train/flight numbers.
  5. Validates same-day transfer buffers (rail-to-rail, ground-to-flight) and exports
     ready-to-use 8-column CSV / XLSX / Markdown itinerary tables.
"""

import argparse
import csv
import datetime
import html
import json
import math
import os
import re
import sys
import urllib.parse
import urllib.request
import zipfile

from fetch_routes import Geocoder, HubRegistry, haversine_km, in_china_bbox
from parse_itinerary import parse_file

USER_AGENT = "LvTu-TravelFootprintMap/3.0 (https://github.com/hw717/travel-footprint-map; open-source)"


def http_json(url, data=None, headers=None, timeout=18):
    hdrs = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=data, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def parse_hhmm(text):
    m = re.match(r"^\s*(\d{1,2}):(\d{2})(?:\+(\d+))?\s*$", str(text or ""))
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    day_off = int(m.group(3)) if m.group(3) else 0
    return day_off * 1440 + h * 60 + mi


def parse_time_range(time_str):
    m = re.search(r"(\d{1,2}:\d{2})\s*[-–—~至到]\s*(\d{1,2}:\d{2}(?:\+\d+)?)", str(time_str or ""))
    if not m:
        return None, None
    s = parse_hhmm(m.group(1))
    e = parse_hhmm(m.group(2))
    if s is not None and e is not None and e < s and "+" not in m.group(2):
        e += 1440
    return s, e


def format_hhmm(total_min, allow_day_plus=True):
    total_min = int(round(total_min))
    day_off, rem = divmod(total_min, 1440)
    h, mi = divmod(rem, 60)
    if allow_day_plus and day_off > 0:
        return f"{h:02d}:{mi:02d}+{day_off}"
    return f"{h:02d}:{mi:02d}"


def format_time_range(start_min, end_min):
    return f"{format_hhmm(start_min, False)}–{format_hhmm(end_min, True)}"


def parse_iso_date(date_str):
    m = re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$", str(date_str or "").strip())
    if not m:
        return None
    try:
        return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def in_switzerland_or_border(lat, lon):
    return lat is not None and lon is not None and (45.75 <= lat <= 47.88 and 5.85 <= lon <= 10.60)


def query_sbb_live_connection(from_name, to_name, date_str=None, time_str="09:00"):
    """Query live Swiss & cross-border European rail schedules via official SBB OpenData API (zero key)."""
    params = {"from": from_name, "to": to_name, "limit": "4"}
    if date_str:
        params["date"] = date_str
    if time_str:
        params["time"] = time_str
    url = "https://transport.opendata.ch/v1/connections?" + urllib.parse.urlencode(params)
    data = http_json(url, timeout=12)
    conns = data.get("connections") or []
    if not conns:
        return None

    # Prefer direct (0 transfers) or shortest duration connection
    def rank_conn(c):
        transfers = int(c.get("transfers") or 0)
        dur = str(c.get("duration") or "00d23:59:59")
        m = re.match(r"(\d+)d(\d+):(\d+):(\d+)", dur)
        dur_min = (int(m.group(1)) * 1440 + int(m.group(2)) * 60 + int(m.group(3))) if m else 9999
        return (transfers, dur_min)

    best = min(conns, key=rank_conn)
    dep_iso = (best.get("from") or {}).get("departure") or ""
    arr_iso = (best.get("to") or {}).get("arrival") or ""
    if len(dep_iso) < 16 or len(arr_iso) < 16:
        return None

    dep_hhmm = dep_iso[11:16]
    arr_hhmm = arr_iso[11:16]
    dep_day = dep_iso[:10]
    arr_day = arr_iso[:10]
    day_suffix = ""
    d1, d2 = parse_iso_date(dep_day), parse_iso_date(arr_day)
    if d1 and d2 and d2 > d1:
        day_suffix = f"+{(d2 - d1).days}"

    dur_str = str(best.get("duration") or "")
    m_dur = re.match(r"(\d+)d(\d+):(\d+)", dur_str)
    dur_min = (int(m_dur.group(1)) * 1440 + int(m_dur.group(2)) * 60 + int(m_dur.group(3))) if m_dur else None

    # Extract main train code from sections
    codes = []
    for sec in best.get("sections") or []:
        j = sec.get("journey")
        if not j:
            continue
        cat = (j.get("category") or "").strip()
        num = (j.get("number") or "").strip()
        nm = (j.get("name") or "").strip()
        if cat and num and not num.startswith(cat):
            codes.append(f"{cat} {num}")
        elif nm:
            codes.append(nm)
    code_str = " / ".join(dict.fromkeys(codes[:2]))

    return {
        "code": code_str,
        "time": f"{dep_hhmm}–{arr_hhmm}{day_suffix}",
        "duration_min": dur_min,
        "departure_station": ((best.get("from") or {}).get("station") or {}).get("name") or "",
        "arrival_station": ((best.get("to") or {}).get("station") or {}).get("name") or "",
        "transfers": int(best.get("transfers") or 0),
        "schedule_source": "live_api",
    }


def query_osrm_duration(waypoints, profile="driving"):
    """Query OSRM (with FOSSGIS mirror failover) for real road/trail duration (min) and distance (km)."""
    coord_str = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in waypoints)
    endpoints = [f"https://router.project-osrm.org/route/v1/{profile}/{coord_str}?overview=false"]
    if profile == "driving":
        endpoints.append(f"https://routing.openstreetmap.de/routed-car/route/v1/driving/{coord_str}?overview=false")
    elif profile == "cycling":
        endpoints.append(f"https://routing.openstreetmap.de/routed-bike/route/v1/driving/{coord_str}?overview=false")
    elif profile == "foot":
        endpoints.append(f"https://routing.openstreetmap.de/routed-foot/route/v1/driving/{coord_str}?overview=false")

    for url in endpoints:
        try:
            data = http_json(url, timeout=14)
            if data.get("code") == "Ok" and data.get("routes"):
                rt = data["routes"][0]
                return int(round(rt["duration"] / 60.0)), round(rt["distance"] / 1000.0, 1)
        except Exception:
            pass
    return None, None


class AmadeusFlightClient:
    """Optional live flight schedule client enabled only when AMADEUS_CLIENT_ID & AMADEUS_CLIENT_SECRET are set."""

    def __init__(self):
        self.client_id = os.environ.get("AMADEUS_CLIENT_ID", "").strip()
        self.client_secret = os.environ.get("AMADEUS_CLIENT_SECRET", "").strip()
        self.base_url = os.environ.get("AMADEUS_BASE_URL", "https://test.api.amadeus.com").rstrip("/")
        self._token = None

    @property
    def configured(self):
        return bool(self.client_id and self.client_secret)

    def _get_token(self):
        if self._token:
            return self._token
        body = urllib.parse.urlencode({
            "grant_type": "client_credentials",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
        }).encode("utf-8")
        data = http_json(
            f"{self.base_url}/v1/security/oauth2/token",
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=12,
        )
        self._token = data.get("access_token")
        return self._token

    def search_nonstop(self, orig_iata, dest_iata, date_str, preferred_min=570):
        if not self.configured or not orig_iata or not dest_iata or not date_str:
            return None
        tok = self._get_token()
        params = urllib.parse.urlencode({
            "originLocationCode": orig_iata.upper(),
            "destinationLocationCode": dest_iata.upper(),
            "departureDate": date_str,
            "adults": "1",
            "nonStop": "true",
            "max": "6",
        })
        data = http_json(
            f"{self.base_url}/v2/shopping/flight-offers?{params}",
            headers={"Authorization": f"Bearer {tok}"},
            timeout=15,
        )
        offers = data.get("data") or []
        best = None
        best_score = 1e12
        for off in offers:
            itins = off.get("itineraries") or []
            if not itins:
                continue
            segs = itins[0].get("segments") or []
            if len(segs) != 1:
                continue
            seg = segs[0]
            dep_at = (seg.get("departure") or {}).get("at") or ""
            arr_at = (seg.get("arrival") or {}).get("at") or ""
            if len(dep_at) < 16 or len(arr_at) < 16:
                continue
            dep_m = parse_hhmm(dep_at[11:16])
            if dep_m is None:
                continue
            # Prefer daytime flights closest to preferred departure minute
            penalty = 360 if (dep_m < 420 or dep_m > 1320) else 0
            score = abs(dep_m - preferred_min) + penalty
            if score < best_score:
                best_score = score
                d1, d2 = parse_iso_date(dep_at[:10]), parse_iso_date(arr_at[:10])
                plus = f"+{(d2 - d1).days}" if (d1 and d2 and d2 > d1) else ""
                dur_iso = seg.get("duration") or itins[0].get("duration") or ""
                mh = re.search(r"(\d+)H", dur_iso)
                mm = re.search(r"(\d+)M", dur_iso)
                dur_min = (int(mh.group(1)) * 60 if mh else 0) + (int(mm.group(1)) if mm else 0)
                code = f"{seg.get('carrierCode', '')} {seg.get('number', '')}".strip()
                dep_term = (seg.get("departure") or {}).get("terminal")
                arr_term = (seg.get("arrival") or {}).get("terminal")
                best = {
                    "code": code,
                    "time": f"{dep_at[11:16]}–{arr_at[11:16]}{plus}",
                    "duration_min": dur_min or None,
                    "departure_station": f"{orig_iata.upper()} T{dep_term}" if dep_term else orig_iata.upper(),
                    "arrival_station": f"{dest_iata.upper()} T{arr_term}" if arr_term else dest_iata.upper(),
                    "schedule_source": "live_api",
                }
        return best


def build_web_search_query(leg, st_a, st_b, date_str, lang):
    """Build a crisp real-time search query for AI Agents to look up live 12306/flight/rail schedules."""
    a_name = (st_a.get("name_zh") or st_a.get("name_local") or st_a["id"]) if lang == "zh" else (st_a.get("name_local") or st_a.get("name_zh") or st_a["id"])
    b_name = (st_b.get("name_zh") or st_b.get("name_local") or st_b["id"]) if lang == "zh" else (st_b.get("name_local") or st_b.get("name_zh") or st_b["id"])
    mode = leg.get("mode", "rail")
    dt = f"{date_str} " if date_str else ""

    if mode == "flight":
        ia = st_a.get("iata") or ""
        ib = st_b.get("iata") or ""
        if lang == "zh":
            return f"{dt}{a_name}({ia}) 飞 {b_name}({ib}) 直飞 航班号 时刻表"
        return f"{dt}direct flights {a_name} {ia} to {b_name} {ib} schedule times"
    if mode == "rail_hsr":
        if lang == "zh":
            return f"{dt}{a_name} 到 {b_name} 高铁 动车 车次 时刻表 12306"
        return f"{dt}{a_name} to {b_name} high speed train timetable"
    if mode == "rail_conventional":
        if lang == "zh":
            return f"{dt}{a_name} 到 {b_name} 普速列车 Z T K 车次 时刻表 12306"
        return f"{dt}{a_name} to {b_name} conventional overnight train timetable"
    if lang == "zh":
        return f"{dt}{a_name} 到 {b_name} 火车 时刻表"
    return f"{dt}{a_name} to {b_name} train schedule timetable"


def validate_connections(spec):
    """Check chronological transfer buffers on same-day consecutive legs and attach warnings if tight/overlapping."""
    plan_cfg = spec.get("planning") or {}
    rail_buf = int(plan_cfg.get("transfer_buffer_min", 45))
    flight_buf = int(plan_cfg.get("flight_checkin_min", 150))
    lang = spec.get("language", "zh")

    warnings = []
    legs = spec.get("legs") or []
    prev_key = None
    prev_end = None
    prev_leg = None

    for leg in legs:
        leg.pop("transfer_warning", None)
        day_key = (leg.get("date") or "").strip() or (leg.get("day_label") or "").strip()
        s_min, e_min = parse_time_range(leg.get("time"))
        if s_min is None or e_min is None:
            prev_key, prev_end, prev_leg = day_key, None, leg
            continue

        if prev_leg is not None and day_key and day_key == prev_key and prev_end is not None:
            gap = s_min - prev_end
            req_buf = flight_buf if leg.get("mode") == "flight" else rail_buf
            if gap < 0:
                msg = (
                    f"时间重叠：前段到达晚于本段出发 {-gap} 分钟"
                    if lang == "zh"
                    else f"Overlap: arrives {-gap} min after next departure"
                )
                leg["transfer_warning"] = msg
                warnings.append({"leg_id": leg.get("id"), "type": "overlap", "gap_min": gap, "message": msg})
            elif gap < req_buf:
                msg = (
                    f"换乘偏紧：仅预留 {gap} 分钟（建议 ≥{req_buf} 分钟）"
                    if lang == "zh"
                    else f"Tight transfer: {gap} min buffer (recommended >= {req_buf} min)"
                )
                leg["transfer_warning"] = msg
                warnings.append({"leg_id": leg.get("id"), "type": "tight_transfer", "gap_min": gap, "message": msg})

        prev_key, prev_end, prev_leg = day_key, e_min, leg
    return warnings


def plan_trip_schedules(spec, start_date=None, estimate_missing=False, cache_path=None):
    """
    Populate live schedules (SBB OpenData, OSRM durations, optional Amadeus flights),
    validate transfer buffers, and report any legs needing live web search lookup.
    """
    spec = json.loads(json.dumps(spec))
    spec["version"] = "3.0"
    spec["trip_type"] = "plan"

    plan_cfg = spec.setdefault("planning", {})
    plan_cfg["enabled"] = True
    if start_date:
        plan_cfg["start_date"] = start_date
    plan_cfg.setdefault("daily_start_time", "08:30")
    plan_cfg.setdefault("transfer_buffer_min", 45)
    plan_cfg.setdefault("flight_checkin_min", 150)
    plan_cfg.setdefault("preference", "balanced")
    plan_cfg["data_as_of"] = datetime.date.today().isoformat()

    daily_start_min = parse_hhmm(plan_cfg["daily_start_time"]) or 510
    rail_buf = int(plan_cfg["transfer_buffer_min"])
    flight_buf = int(plan_cfg["flight_checkin_min"])
    lang = spec.get("language", "zh")
    if lang == "auto":
        lang = "zh" if re.search(r"[\u4e00-\u9fff]", spec.get("title") or "") else "en"

    geocoder = Geocoder(cache_path=cache_path)
    hubs = HubRegistry()
    amadeus = AmadeusFlightClient()

    # Resolve stops & airports cleanly
    stops_by_id = {s["id"]: s for s in spec.get("stops", [])}

    def ensure_stop(ref):
        if ref in stops_by_id:
            return stops_by_id[ref]
        for s in stops_by_id.values():
            if ref.lower() in ((s.get("name_zh") or "").lower(), (s.get("name_local") or "").lower()):
                return s
        sid = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "_", ref.strip().lower()).strip("_") or "stop"
        has_zh = bool(re.search(r"[\u4e00-\u9fff]", ref))
        st = {"id": sid, "name_zh": ref if has_zh else "", "name_local": "" if has_zh else ref, "lat": None, "lon": None, "role": "visited", "off_map": False}
        stops_by_id[sid] = st
        spec.setdefault("stops", []).append(st)
        return st

    flight_stops = set()
    for leg in spec.get("legs", []):
        sa = ensure_stop(leg["from"])
        sb = ensure_stop(leg["to"])
        leg["from"], leg["to"] = sa["id"], sb["id"]
        if leg.get("mode") == "flight":
            flight_stops.add(sa["id"])
            flight_stops.add(sb["id"])

    for st in spec.get("stops", []):
        if st.get("lat") is None or st.get("lon") is None:
            _, chub = hubs.match_china_hub(st)
            if chub:
                ref = chub.get("hsr") or chub.get("conv")
                st["lat"], st["lon"] = ref["lat"], ref["lon"]
                st.setdefault("name_zh", chub["zh"])
                if not st.get("name_zh"):
                    st["name_zh"] = chub["zh"]
                if not st.get("name_local"):
                    st["name_local"] = chub["en"]
                if not st.get("country"):
                    st["country"] = "CN"
            else:
                q = st.get("name_local") or st.get("name_zh") or st["id"]
                info = geocoder.lookup(q)
                if info:
                    st["lat"], st["lon"] = info["lat"], info["lon"]
                    if not st.get("name_zh") and info.get("name_zh"):
                        st["name_zh"] = info["name_zh"]
                    if not st.get("name_local") and info.get("name_local"):
                        st["name_local"] = info["name_local"]
                    if not st.get("country") and info.get("country"):
                        st["country"] = info["country"]
        if st["id"] in flight_stops or st.get("iata"):
            ap = hubs.lookup_airport(st.get("iata"), st.get("name_zh", ""), st.get("name_local", ""), st.get("lat"), st.get("lon"))
            if ap:
                if not st.get("iata"):
                    st["iata"] = ap["iata"]
                if st.get("airport_lat") is None:
                    st["airport_lat"], st["airport_lon"] = ap["lat"], ap["lon"]

    # Fill missing ISO dates from planning.start_date + day_label
    base_dt = parse_iso_date(plan_cfg.get("start_date"))
    if base_dt:
        for idx, leg in enumerate(spec.get("legs", [])):
            if not leg.get("date"):
                m_day = re.search(r"(\d+)", str(leg.get("day_label") or ""))
                offset = (int(m_day.group(1)) - 1) if m_day else idx
                leg["date"] = (base_dt + datetime.timedelta(days=max(0, offset))).isoformat()

    pending_live_lookup = []
    live_filled = []
    day_cursor = {}  # day_key -> next earliest departure minute

    for idx, leg in enumerate(spec.get("legs", [])):
        leg_id = leg.get("id") or f"leg_{idx + 1}"
        leg["id"] = leg_id
        mode = leg.get("mode", "rail")
        st_a = stops_by_id[leg["from"]]
        st_b = stops_by_id[leg["to"]]
        date_str = (leg.get("date") or "").strip()
        day_key = date_str or (leg.get("day_label") or f"idx_{idx}")

        has_time = bool((leg.get("time") or "").strip())
        has_code = bool((leg.get("code") or "").strip())
        if has_time and (has_code or mode in ("car", "bike", "walk", "ferry")):
            if not leg.get("schedule_source"):
                leg["schedule_source"] = "user"
            _, e_min = parse_time_range(leg["time"])
            if e_min is not None:
                day_cursor[day_key] = max(day_cursor.get(day_key, daily_start_min), e_min + rail_buf)
            continue

        desired_dep = day_cursor.get(day_key, daily_start_min)
        if mode == "flight" and day_key in day_cursor:
            desired_dep = max(desired_dep, day_cursor[day_key] - rail_buf + flight_buf)
        dep_hhmm = format_hhmm(desired_dep, False)

        # 1. Driving / Bus / Cycling / Walking -> Live OSRM real duration
        if mode in ("car", "bus", "bike", "walk"):
            if st_a.get("lat") is not None and st_b.get("lat") is not None:
                prof = "cycling" if mode == "bike" else ("foot" if mode == "walk" else "driving")
                dur_min, dist_km = query_osrm_duration([(st_a["lat"], st_a["lon"]), (st_b["lat"], st_b["lon"])], profile=prof)
                if dur_min is None:
                    d_km = haversine_km(st_a["lon"], st_a["lat"], st_b["lon"], st_b["lat"]) * 1.25
                    spd = 72.0 if mode in ("car", "bus") else (18.0 if mode == "bike" else 4.5)
                    dur_min = int(round((d_km / spd) * 60.0))
                if mode == "bus":
                    dur_min = int(round(dur_min * 1.12)) + 15
                elif mode == "car" and dur_min > 180:
                    dur_min += 20 * (dur_min // 180)
                end_min = desired_dep + max(15, dur_min)
                if not has_time:
                    leg["time"] = format_time_range(desired_dep, end_min)
                leg["duration_min"] = dur_min
                leg["schedule_source"] = "osrm_estimated"
                day_cursor[day_key] = end_min + rail_buf
                live_filled.append({"leg_id": leg_id, "source": "osrm_estimated", "time": leg["time"], "duration_min": dur_min})
                continue

        # 2. Swiss & Cross-border Alpine/European Rail -> Live SBB OpenData API (zero key!)
        if mode.startswith("rail") and (
            in_switzerland_or_border(st_a.get("lat"), st_a.get("lon"))
            or in_switzerland_or_border(st_b.get("lat"), st_b.get("lon"))
            or st_a.get("country") == "CH"
            or st_b.get("country") == "CH"
        ):
            q_from = st_a.get("name_local") or st_a.get("name_zh") or st_a["id"]
            q_to = st_b.get("name_local") or st_b.get("name_zh") or st_b["id"]
            try:
                sbb = query_sbb_live_connection(q_from, q_to, date_str=date_str or None, time_str=dep_hhmm)
                if sbb:
                    if not has_code and sbb["code"]:
                        leg["code"] = sbb["code"]
                        leg["inferred_route"] = False
                    if not has_time:
                        leg["time"] = sbb["time"]
                    leg["duration_min"] = sbb["duration_min"]
                    if sbb.get("departure_station"):
                        leg["departure_station"] = sbb["departure_station"]
                    if sbb.get("arrival_station"):
                        leg["arrival_station"] = sbb["arrival_station"]
                    leg["schedule_source"] = "live_api"
                    _, e_min = parse_time_range(leg["time"])
                    if e_min is not None:
                        day_cursor[day_key] = e_min + rail_buf
                    live_filled.append({"leg_id": leg_id, "source": "sbb_opendata_live", "code": leg.get("code"), "time": leg["time"]})
                    continue
            except Exception as e:
                print(f"  [warn] SBB live lookup failed for {q_from}->{q_to}: {e}", file=sys.stderr)

        # 3. Flight with optional Amadeus API key
        if mode == "flight" and amadeus.configured and st_a.get("iata") and st_b.get("iata") and date_str:
            try:
                flt = amadeus.search_nonstop(st_a["iata"], st_b["iata"], date_str, preferred_min=desired_dep)
                if flt:
                    if not has_code:
                        leg["code"] = flt["code"]
                        leg["inferred_route"] = False
                    if not has_time:
                        leg["time"] = flt["time"]
                    leg["duration_min"] = flt["duration_min"]
                    leg["departure_station"] = flt["departure_station"]
                    leg["arrival_station"] = flt["arrival_station"]
                    leg["schedule_source"] = "live_api"
                    _, e_min = parse_time_range(leg["time"])
                    if e_min is not None:
                        day_cursor[day_key] = e_min + rail_buf
                    live_filled.append({"leg_id": leg_id, "source": "amadeus_live", "code": leg.get("code"), "time": leg["time"]})
                    continue
            except Exception as e:
                print(f"  [warn] Amadeus live lookup failed for {st_a.get('iata')}->{st_b.get('iata')}: {e}", file=sys.stderr)

        # 4. Otherwise flag for AI Agent live web search (China 12306 HSR/Conv, global flights, etc.)
        search_q = build_web_search_query(leg, st_a, st_b, date_str, lang)
        pending_live_lookup.append({
            "leg_id": leg_id,
            "date": date_str,
            "day_label": leg.get("day_label", ""),
            "from": st_a.get("name_zh") or st_a.get("name_local") or st_a["id"],
            "to": st_b.get("name_zh") or st_b.get("name_local") or st_b["id"],
            "mode": mode,
            "rail_class": leg.get("rail_class"),
            "desired_depart_after": dep_hhmm,
            "suggested_search_query": search_q,
        })

        # Optional CLI-only duration estimate when --estimate-missing is explicitly enabled (never fabricates code!)
        if estimate_missing and not has_time and st_a.get("lat") is not None and st_b.get("lat") is not None:
            d_km = haversine_km(st_a["lon"], st_a["lat"], st_b["lon"], st_b["lat"])
            if mode == "flight":
                dur_min = int(round((d_km / 780.0) * 60.0)) + 35
            elif mode == "rail_hsr":
                dur_min = int(round((d_km * 1.15 / 250.0) * 60.0)) + 15
            elif mode == "rail_conventional":
                dur_min = int(round((d_km * 1.22 / 95.0) * 60.0)) + 25
            else:
                dur_min = int(round((d_km * 1.20 / 120.0) * 60.0)) + 15
            end_min = desired_dep + max(25, dur_min)
            leg["time"] = format_time_range(desired_dep, end_min)
            leg["duration_min"] = dur_min
            leg["schedule_source"] = "estimated"
            day_cursor[day_key] = end_min + rail_buf

    warnings = validate_connections(spec)
    report = {
        "trip_type": "plan",
        "data_as_of": plan_cfg["data_as_of"],
        "live_filled_count": len(live_filled),
        "live_filled": live_filled,
        "pending_live_lookup_count": len(pending_live_lookup),
        "pending_live_lookup": pending_live_lookup,
        "transfer_warnings": warnings,
    }
    return spec, report


def _spec_to_8col_rows(spec):
    lang = spec.get("language", "zh")
    if lang == "auto":
        lang = "zh" if re.search(r"[\u4e00-\u9fff]", spec.get("title") or "") else "en"
    stops_by_id = {s["id"]: s for s in spec.get("stops", [])}
    mode_zh = {
        "flight": "飞机", "rail_hsr": "高铁", "rail_conventional": "普速列车",
        "rail_ic": "城际铁路", "rail_local": "区域铁路", "rail": "铁路",
        "bus": "大巴", "car": "自驾", "bike": "骑行", "ferry": "轮渡", "walk": "徒步",
    }
    mode_en = {
        "flight": "Flight", "rail_hsr": "HSR", "rail_conventional": "Conventional Rail",
        "rail_ic": "Intercity Rail", "rail_local": "Regional Rail", "rail": "Rail",
        "bus": "Bus", "car": "Car", "bike": "Bike", "ferry": "Ferry", "walk": "Walk",
    }
    src_zh = {"live_api": "实时API", "live_web": "实时检索", "osrm_estimated": "OSRM路网估算", "estimated": "参考估算"}
    src_en = {"live_api": "Live API", "live_web": "Live Web", "osrm_estimated": "OSRM est.", "estimated": "Est."}

    def fmt_stop(sid, is_flight):
        s = stops_by_id.get(sid, {})
        name = (s.get("name_zh") or s.get("name_local") or sid) if lang == "zh" else (s.get("name_local") or s.get("name_zh") or sid)
        if is_flight and s.get("iata"):
            return f"{name}({s['iata']})"
        return name

    header = (
        ["行程名称", "时间", "天数", "出发地", "到达地", "交通方式", "车次/航班号", "途经点 / 备注"]
        if lang == "zh"
        else ["Trip Name", "Date", "Day", "Origin", "Destination", "Mode", "Code", "Via / Notes"]
    )
    rows = [header]
    title = spec.get("title") or ("旅图规划" if lang == "zh" else "LvTu Plan")

    for leg in spec.get("legs", []):
        m = leg.get("mode", "rail")
        note_parts = []
        if leg.get("time"):
            note_parts.append(leg["time"])
        if leg.get("round_trip"):
            note_parts.append("往返" if lang == "zh" else "round trip")
        if leg.get("departure_station") and leg.get("arrival_station"):
            note_parts.append(f"{leg['departure_station']}→{leg['arrival_station']}")
        if leg.get("via"):
            v_str = "、".join(str(v) for v in leg["via"] if isinstance(v, str))
            if v_str:
                note_parts.append((f"经{v_str}" if lang == "zh" else f"via {v_str}"))
        if leg.get("notes"):
            note_parts.append(leg["notes"])
        elif leg.get("corridor_label"):
            note_parts.append(leg["corridor_label"])
        src = leg.get("schedule_source")
        if src in src_zh:
            tag = src_zh[src] if lang == "zh" else src_en[src]
            note_parts.append(f"[{tag}]")
        if leg.get("transfer_warning"):
            note_parts.append(f"⚠ {leg['transfer_warning']}")

        rows.append([
            title,
            leg.get("date", ""),
            leg.get("day_label", ""),
            fmt_stop(leg["from"], m == "flight"),
            fmt_stop(leg["to"], m == "flight"),
            (mode_zh if lang == "zh" else mode_en).get(m, m),
            leg.get("code", ""),
            "；".join(note_parts) if lang == "zh" else "; ".join(note_parts),
        ])

    for st in spec.get("stays", []):
        rows.append([title, st.get("date_range", ""), st.get("day_label", ""), "", "", "", "", st.get("note", "")])
    return rows


def export_spec_csv(spec, out_csv):
    rows = _spec_to_8col_rows(spec)
    os.makedirs(os.path.dirname(os.path.abspath(out_csv)), exist_ok=True)
    with open(out_csv, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerows(rows)
    return out_csv


def export_spec_markdown(spec, out_md):
    rows = _spec_to_8col_rows(spec)
    os.makedirs(os.path.dirname(os.path.abspath(out_md)), exist_ok=True)
    lines = [
        f"# {spec.get('title', '旅图行程规划')}",
        "",
        "| " + " | ".join(rows[0]) + " |",
        "| " + " | ".join([":---"] * len(rows[0])) + " |",
    ]
    for r in rows[1:]:
        lines.append("| " + " | ".join(str(c).replace("|", "\\|") for c in r) + " |")
    with open(out_md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return out_md


def export_spec_xlsx(spec, out_xlsx):
    """Export 8-column itinerary table to .xlsx using pure Python stdlib."""
    rows = _spec_to_8col_rows(spec)
    sheet_name = "旅图行程表" if spec.get("language", "zh") == "zh" else "LvTu_Plan"

    def col_letter(idx):
        s = ""
        idx += 1
        while idx:
            idx, r = divmod(idx - 1, 26)
            s = chr(65 + r) + s
        return s

    os.makedirs(os.path.dirname(os.path.abspath(out_xlsx)), exist_ok=True)
    with zipfile.ZipFile(out_xlsx, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            "</Types>",
        )
        z.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>",
        )
        z.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets><sheet name="{html.escape(sheet_name)}" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rIdStyle" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            "</Relationships>",
        )
        z.writestr(
            "xl/styles.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
            '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFEFECE4"/></patternFill></fill></fills>'
            '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="1" borderId="0" xfId="0" applyFont="1" applyFill="1"/></cellXfs>'
            "</styleSheet>",
        )
        xml = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
            '<cols><col min="1" max="1" width="18" customWidth="1"/><col min="2" max="2" width="13" customWidth="1"/><col min="3" max="3" width="9" customWidth="1"/><col min="4" max="5" width="18" customWidth="1"/><col min="6" max="6" width="12" customWidth="1"/><col min="7" max="7" width="15" customWidth="1"/><col min="8" max="8" width="42" customWidth="1"/></cols>',
            "<sheetData>",
        ]
        for r_idx, row in enumerate(rows, 1):
            xml.append(f'<row r="{r_idx}">')
            s_attr = ' s="1"' if r_idx == 1 else ""
            for c_idx, val in enumerate(row):
                if val == "" or val is None:
                    continue
                ref = f"{col_letter(c_idx)}{r_idx}"
                xml.append(f'<c r="{ref}" t="inlineStr"{s_attr}><is><t>{html.escape(str(val))}</t></is></c>')
            xml.append("</row>")
        xml.append("</sheetData></worksheet>")
        z.writestr("xl/worksheets/sheet1.xml", "".join(xml))
    return out_xlsx


def main():
    parser = argparse.ArgumentParser(description="旅图 (LvTu) live-schedule trip planner & timetable exporter.")
    parser.add_argument("input", help="Input TripSpec JSON or itinerary table (.xlsx/.csv/.tsv/.md).")
    parser.add_argument("-o", "--output", help="Output planned TripSpec JSON path.")
    parser.add_argument("--trip", help="Filter specific trip name from multi-trip table.")
    parser.add_argument("--start-date", help="Override trip start date (YYYY-MM-DD).")
    parser.add_argument("--estimate-missing", action="store_true", help="Estimate duration-only times for legs without live APIs (never fabricates service codes).")
    parser.add_argument("--export-csv", help="Optional path to export 8-column CSV timetable.")
    parser.add_argument("--export-xlsx", help="Optional path to export 8-column Excel (.xlsx) timetable.")
    parser.add_argument("--export-md", help="Optional path to export Markdown timetable.")
    parser.add_argument("--cache", help="Optional geocode cache JSON path.")
    args = parser.parse_args()

    specs = parse_file(args.input, trip_filter=args.trip)
    spec = specs[0]
    planned_spec, report = plan_trip_schedules(
        spec,
        start_date=args.start_date,
        estimate_missing=args.estimate_missing,
        cache_path=args.cache,
    )

    if args.output:
        os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(planned_spec, f, ensure_ascii=False, indent=2)
    if args.export_csv:
        export_spec_csv(planned_spec, args.export_csv)
        report["exported_csv"] = args.export_csv
    if args.export_xlsx:
        export_spec_xlsx(planned_spec, args.export_xlsx)
        report["exported_xlsx"] = args.export_xlsx
    if args.export_md:
        export_spec_markdown(planned_spec, args.export_md)
        report["exported_md"] = args.export_md

    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
