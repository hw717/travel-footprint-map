#!/usr/bin/env python3
"""
Zero-dependency itinerary table parser for travel-footprint-map.
Supports .xlsx (pure stdlib OOXML), .csv, .tsv, .md (Markdown tables), and .json.
Converts the default 8-column travel itinerary format into canonical TripSpec JSON.
"""

import argparse
import csv
import datetime
import html
import io
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile


HEADER_ALIASES = {
    "trip": {"行程名称", "行程", "旅行名称", "标题", "trip", "trip name", "title", "journey"},
    "date": {"时间", "日期", "出发日期", "date", "travel date"},
    "day": {"天数", "第几天", "日程", "day", "day_label", "day label"},
    "origin": {"出发地", "起点", "出发城市", "始发", "始发地", "origin", "from", "departure", "start"},
    "destination": {"到达地", "终点", "到达城市", "目的地", "终到", "destination", "to", "arrival", "end"},
    "mode": {"交通方式", "交通", "方式", "出行方式", "mode", "transport", "transportation", "type"},
    "code": {"车次/航班号", "车次", "航班号", "班次", "编号", "code", "flight", "train", "service", "number", "flight/train"},
    "notes": {"途经点 / 备注", "途经点/备注", "途经点", "备注", "说明", "经停", "via / notes", "via/notes", "via", "notes", "remarks", "comment"},
    "time": {"具体时间", "时刻", "起止时间", "发到时间", "schedule", "time", "times"},
}

MODE_KEYWORDS = [
    ("flight", ["飞机", "航班", "航空", "飞", "flight", "air", "plane", "fly"]),
    ("rail_hsr", ["高铁", "动车", "复兴号", "和谐号", "高速铁路", "客专", "新干线", "城际快车", "城际高铁", "hsr", "high-speed", "high speed", "bullet train", "shinkansen", "tgv", "ice", "ave", "frecciarossa", "eurostar", "thalys", "crh", "alvia", "rail_hsr"]),
    ("rail_conventional", ["普速列车", "普速", "普铁", "普通火车", "普通列车", "绿皮车", "绿皮", "普快", "直达特快", "特快", "快速列车", "硬卧", "软卧", "conventional rail", "conventional train", "conventional", "sleeper train", "overnight train", "rail_conventional"]),
    ("rail_ic", ["城际", "直达", "ic", "intercity", "ec", "eurocity", "ir", "rail_ic"]),
    ("rail_local", ["区域铁路", "市郊", "轻轨", "慢车", "小票车", "s-bahn", "re", "rb", "local", "regional", "suburban", "rail_local"]),
    ("rail", ["铁路", "火车", "列车", "轨交", "rail", "train", "railway", "amtrak", "jr", "ets", "ktm"]),
    ("bus", ["大巴", "巴士", "客车", "班车", "长途车", "公交", "bus", "coach", "flixbus", "alsa", "shuttle"]),
    ("car", ["自驾", "开车", "包车", "拼车", "租车", "乘车", "面包车", "汽车", "打车", "car", "drive", "driving", "roadtrip", "road trip", "van", "taxi"]),
    ("bike", ["骑行", "单车", "自行车", "摩旅", "bike", "cycling", "bicycle", "cycle"]),
    ("ferry", ["轮渡", "渡轮", "游轮", "邮轮", "船", "快艇", "摩托艇", "水路", "ferry", "boat", "ship", "cruise"]),
    ("walk", ["徒步", "步行", "登山", "健行", "walk", "hike", "hiking", "trek", "trekking"]),
]

HSR_NOTE_KWS = ("高铁", "动车", "复兴号", "和谐号", "高速铁路", "客专", "新干线", "high-speed", "high speed", "hsr", "bullet train", "shinkansen", "tgv", "ice")
CONV_NOTE_KWS = ("普速列车", "普速", "普铁", "普通火车", "普通列车", "绿皮车", "绿皮", "普快", "硬卧", "软卧", "动集", "conventional rail", "conventional train", "conventional", "sleeper train")
STANDALONE_RAIL_TAGS = {"高铁", "动车", "高速铁路", "普速", "普速列车", "普铁", "普通火车", "普通列车", "绿皮车", "绿皮", "hsr", "conventional", "conventional rail"}

ROUND_TRIP_MARKERS = ("往返", "来回", "当天往返", "当日往返", "round trip", "round-trip", "roundtrip", "return trip")
TIME_RANGE_RE = re.compile(r"\b(\d{1,2}:\d{2})\s*[-–—~至到]\s*(\d{1,2}:\d{2}(?:\+\d)?)\b")
IATA_RE = re.compile(r"\(([A-Z]{3})\)|\[([A-Z]{3})\]")
PAREN_LOCAL_RE = re.compile(r"^(.+?)\s*[（(]([^()（）]+)[）)]$")


def slugify(text):
    text = text.strip().lower()
    text = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "_", text)
    return text.strip("_") or "stop"


def has_cjk(text):
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def excel_serial_to_date(val):
    try:
        num = float(val)
        if 20000 <= num <= 80000:
            base = datetime.date(1899, 12, 30)
            d = base + datetime.timedelta(days=int(round(num)))
            return d.isoformat()
    except Exception:
        pass
    return str(val).strip()


def read_xlsx_rows(path, sheet_name=None):
    """Pure stdlib .xlsx reader supporting sharedStrings, inlineStr, and date serials."""
    with zipfile.ZipFile(path, "r") as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.iter():
                if si.tag.endswith("}si") or si.tag == "si":
                    parts = []
                    for t in si.iter():
                        if t.tag.endswith("}t") or t.tag == "t":
                            if t.text:
                                parts.append(t.text)
                    shared.append("".join(parts))

        # Locate worksheet XML
        wb_xml = ET.fromstring(z.read("xl/workbook.xml"))
        rels_xml = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        rid_to_target = {}
        for rel in rels_xml:
            rid = rel.attrib.get("Id")
            target = rel.attrib.get("Target", "")
            if rid and target:
                rid_to_target[rid] = "xl/" + target.lstrip("/") if not target.startswith("xl/") else target

        sheets = []
        for el in wb_xml.iter():
            if el.tag.endswith("}sheet") or el.tag == "sheet":
                name = el.attrib.get("name", "")
                rid = None
                for k, v in el.attrib.items():
                    if k.endswith("}id") or k == "r:id":
                        rid = v
                if rid and rid in rid_to_target:
                    sheets.append((name, rid_to_target[rid]))

        if not sheets:
            raise ValueError("No worksheets found in xlsx file.")
        chosen_target = sheets[0][1]
        if sheet_name:
            for nm, tgt in sheets:
                if nm == sheet_name:
                    chosen_target = tgt
                    break

        # Detect date number format styles
        date_style_ids = set()
        if "xl/styles.xml" in z.namelist():
            st_xml = ET.fromstring(z.read("xl/styles.xml"))
            custom_numfmts = {}
            for nf in st_xml.iter():
                if nf.tag.endswith("}numFmt") or nf.tag == "numFmt":
                    fid = int(nf.attrib.get("numFmtId", -1))
                    code = nf.attrib.get("formatCode", "").lower()
                    if any(ch in code for ch in ("y", "m", "d")) and "h" not in code.replace("mm", ""):
                        custom_numfmts[fid] = True
            for xfs in st_xml.iter():
                if xfs.tag.endswith("}cellXfs") or xfs.tag == "cellXfs":
                    for idx, xf in enumerate(list(xfs)):
                        nfid = int(xf.attrib.get("numFmtId", 0))
                        if (14 <= nfid <= 22) or (27 <= nfid <= 36) or (45 <= nfid <= 47) or nfid in custom_numfmts:
                            date_style_ids.add(idx)
                    break

        ws_xml = ET.fromstring(z.read(chosen_target))

        def col_to_idx(ref):
            letters = "".join(ch for ch in ref if ch.isalpha()).upper()
            idx = 0
            for ch in letters:
                idx = idx * 26 + (ord(ch) - ord("A") + 1)
            return max(0, idx - 1)

        rows = []
        for row_el in ws_xml.iter():
            if not (row_el.tag.endswith("}row") or row_el.tag == "row"):
                continue
            row_map = {}
            max_c = -1
            for c in row_el:
                if not (c.tag.endswith("}c") or c.tag == "c"):
                    continue
                ref = c.attrib.get("r", "")
                c_idx = col_to_idx(ref) if ref else (max_c + 1)
                max_c = max(max_c, c_idx)
                ctype = c.attrib.get("t", "")
                s_idx = int(c.attrib.get("s", -1)) if c.attrib.get("s") else -1
                val = ""
                if ctype == "inlineStr":
                    parts = [t.text or "" for t in c.iter() if t.tag.endswith("}t") or t.tag == "t"]
                    val = "".join(parts)
                else:
                    v_el = None
                    for child in c:
                        if child.tag.endswith("}v") or child.tag == "v":
                            v_el = child
                            break
                    if v_el is not None and v_el.text is not None:
                        raw = v_el.text
                        if ctype == "s":
                            val = shared[int(raw)] if int(raw) < len(shared) else raw
                        elif ctype == "b":
                            val = "TRUE" if raw == "1" else "FALSE"
                        else:
                            if s_idx in date_style_ids:
                                val = excel_serial_to_date(raw)
                            else:
                                val = raw
                row_map[c_idx] = val.strip()
            if max_c >= 0:
                rows.append([row_map.get(i, "") for i in range(max_c + 1)])
        return rows


def read_delimited_rows(path, delimiter=None):
    with open(path, "r", encoding="utf-8-sig") as f:
        text = f.read()
    if delimiter is None:
        first_line = next((ln for ln in text.splitlines() if ln.strip()), "")
        delimiter = "\t" if first_line.count("\t") >= first_line.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    return [[cell.strip() for cell in row] for row in reader]


def read_markdown_table_rows(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        lines = [ln.strip() for ln in f.read().splitlines() if "|" in ln]
    rows = []
    for ln in lines:
        inner = ln.strip("|")
        cells = [c.strip() for c in inner.split("|")]
        if all(re.fullmatch(r"[:\-\s]+", c or "-") for c in cells):
            continue
        rows.append(cells)
    return rows


def normalize_header(cell):
    key = re.sub(r"\s+", " ", (cell or "").strip().lower())
    for canonical, aliases in HEADER_ALIASES.items():
        if key in aliases:
            return canonical
    # Partial matching fallback
    for canonical, aliases in HEADER_ALIASES.items():
        for a in aliases:
            if len(a) >= 2 and a in key:
                return canonical
    return None


def classify_mode(mode_text, code_text="", notes_text=""):
    """Classify canonical transport mode and rail_class ('hsr' | 'conventional' | 'auto' | None)."""
    combined_mode = (mode_text or "").strip().lower()
    combined_code = (code_text or "").strip().lower()
    combined_notes = (notes_text or "").strip().lower()

    is_rail_like = (
        not combined_mode
        or any(k in combined_mode for k in ("铁路", "火车", "列车", "高铁", "动车", "普速", "普铁", "绿皮", "新干线", "rail", "train", "hsr"))
    )

    # 1. Explicit non-rail modes in mode_text take precedence
    if combined_mode and not is_rail_like:
        for canonical, kws in MODE_KEYWORDS:
            if canonical.startswith("rail"):
                continue
            for kw in kws:
                if kw in combined_mode:
                    return canonical, None

    # 2. For rail-like or omitted mode, inspect remarks (最后一列备注) + mode + train code
    if is_rail_like:
        # Remove parenthetical help comments (e.g. "（建议注明...）") before scanning notes
        notes_core = re.sub(r"[（(][^()（）]*(?:建议|说明|note|hint|optional)[^()（）]*[）)]", "", combined_notes)
        has_conv_mode = any(kw in combined_mode for kw in CONV_NOTE_KWS)
        has_hsr_mode = any(kw in combined_mode for kw in HSR_NOTE_KWS)
        if has_conv_mode and not has_hsr_mode:
            return "rail_conventional", "conventional"
        if has_hsr_mode and not has_conv_mode:
            return "rail_hsr", "hsr"

        conv_pos = min((notes_core.find(kw) for kw in CONV_NOTE_KWS if kw in notes_core), default=-1)
        hsr_pos = min((notes_core.find(kw) for kw in HSR_NOTE_KWS if kw in notes_core), default=-1)
        if conv_pos >= 0 and (hsr_pos < 0 or conv_pos < hsr_pos or "动集" in notes_core):
            return "rail_conventional", "conventional"
        if hsr_pos >= 0:
            return "rail_hsr", "hsr"

        # Check train service code prefixes
        if re.search(r"\b(ice|tgv|ave|shinkansen|eurostar|thalys|alvia|frecciarossa|crh|g\d+|d\d+|c\d+)\b", combined_code):
            return "rail_hsr", "hsr"
        if re.search(r"\b(z\d+|t\d+|k\d+|y\d+|l\d+|[1-7]\d{3})\b", combined_code):
            return "rail_conventional", "conventional"
        if re.search(r"\b(ic|ec|ir|ets)\b", combined_code):
            return "rail_ic", None
        if re.search(r"\b(re|rb|s\d*|sneltrein|regional|bob|pe)\b", combined_code):
            return "rail_local", None

    for canonical, kws in MODE_KEYWORDS:
        for kw in kws:
            if kw in combined_mode:
                if canonical == "rail_hsr":
                    return canonical, "hsr"
                if canonical == "rail_conventional":
                    return canonical, "conventional"
                if canonical == "rail":
                    return canonical, "auto"
                return canonical, None

    # 3. Infer flight from airline code if mode column omitted
    if re.match(r"^[a-z]{2}\s*\d{2,4}$", combined_code) or re.match(r"^[a-z0-9]{2}\s*\d{3,4}$", combined_code):
        if not re.match(r"^(re|rb|ic|ec|ir|pe)\s*\d", combined_code):
            return "flight", None
    return "rail", "auto"


def parse_place_cell(text):
    """Extract display name, optional local/English name, and optional 3-letter IATA code."""
    raw = (text or "").strip()
    iata = None
    m_iata = IATA_RE.search(raw)
    if m_iata:
        iata = m_iata.group(1) or m_iata.group(2)
        raw_clean = IATA_RE.sub("", raw).strip()
    else:
        raw_clean = raw

    name_zh = ""
    name_local = ""
    m_par = PAREN_LOCAL_RE.match(raw_clean)
    if m_par:
        p1, p2 = m_par.group(1).strip(), m_par.group(2).strip()
        if has_cjk(p1):
            name_zh, name_local = p1, p2
        elif has_cjk(p2):
            name_zh, name_local = p2, p1
        else:
            name_local = p1
    else:
        if has_cjk(raw_clean):
            name_zh = raw_clean
        else:
            name_local = raw_clean

    display = name_zh or name_local or raw
    return {
        "raw": raw,
        "display": display,
        "name_zh": name_zh,
        "name_local": name_local,
        "iata": iata,
    }


def parse_notes_cell(notes_text, explicit_time="", mode="rail"):
    """Extract schedule time, round-trip flag, via stops, driving preference/hint, and clean remarks."""
    text = (notes_text or "").strip()
    time_str = (explicit_time or "").strip()

    if not time_str:
        m = TIME_RANGE_RE.search(text)
        if m:
            time_str = f"{m.group(1)}–{m.group(2)}"
            text = (text[:m.start()] + text[m.end():]).strip(" ;；,，·")

    lower = text.lower()
    round_trip = any(marker in lower for marker in ROUND_TRIP_MARKERS)

    route_preference = None
    trajectory_hint = None
    if mode in ("car", "bus"):
        if any(k in lower for k in ("最短距离", "最短", "shortest")):
            route_preference = "shortest"
        elif any(k in lower for k in ("高速优先", "走高速", "最快", "主干道", "fastest", "highway", "expressway")):
            route_preference = "fastest"
        elif any(k in lower for k in ("国道", "省道", "景观", "沿海", "盘山", "独库", "318", "219", "109", "一号公路", "scenic", "coast", "highway 1")):
            route_preference = "scenic"

    # Extract via list from phrases like "经巴塞尔、施皮茨", "途经 Wausau", "via Basel, Spiez", or bare city lists like "venlo, viersen"
    via = []
    remaining_parts = []
    chunks = [c.strip() for c in re.split(r"[;；\n]+", text) if c.strip()]
    for chunk in chunks:
        cl = chunk.lower()
        if any(cl == m or cl.startswith(m) for m in ROUND_TRIP_MARKERS):
            continue
        if cl in STANDALONE_RAIL_TAGS:
            continue
        m_via = re.match(r"^(?:途经|经停|经由|经|via)\s*[:：]?\s*(.+)$", chunk, flags=re.I)
        if m_via:
            items = [x.strip() for x in re.split(r"[,，、/→>-]+", m_via.group(1)) if x.strip()]
            via.extend(items)
        elif mode == "car" and re.search(r"(?:走|沿|翻|经|国道|高速|公路|海岸|route|highway|along)", chunk, flags=re.I):
            trajectory_hint = (trajectory_hint + "；" + chunk) if trajectory_hint else chunk
            m_inline_via = re.search(r"(?:途经|经停|经由|经|via)\s*[:：]?\s*([^，。;；]+)", chunk, flags=re.I)
            if m_inline_via:
                via_seg = re.split(r"(?:翻越|翻过|穿越|穿过|前往|开往|驶往|进入|到达|抵达|去|到|至|沿|走|towards?|to\b)", m_inline_via.group(1), maxsplit=1, flags=re.I)[0]
                items = [x.strip() for x in re.split(r"[,，、/→>-]+", via_seg) if x.strip()]
                via.extend(items)
            remaining_parts.append(chunk)
        elif re.match(r"^[A-Za-z\u4e00-\u9fff\s'-]+(?:[,，、]\s*[A-Za-z\u4e00-\u9fff\s'-]+)+$", chunk) and len(chunk) <= 45:
            # Bare comma-separated list like "venlo, viersen"
            items = [x.strip() for x in re.split(r"[,，、]+", chunk) if x.strip()]
            via.extend(items)
        else:
            remaining_parts.append(chunk)

    clean_notes = "；".join(remaining_parts)
    return time_str, round_trip, via, clean_notes, route_preference, trajectory_hint


def format_date_range(dates, lang):
    clean = [d for d in dates if d]
    if not clean:
        return ""
    parsed = []
    for d in clean:
        m = re.match(r"^(\d{4})[-/.](\d{1,2})(?:[-/.](\d{1,2}))?$", d.strip())
        if m:
            y, mo, dy = int(m.group(1)), int(m.group(2)), int(m.group(3)) if m.group(3) else None
            parsed.append((y, mo, dy))
    if not parsed:
        return f"{clean[0]} — {clean[-1]}" if clean[0] != clean[-1] else clean[0]

    y1, m1, d1 = parsed[0]
    y2, m2, d2 = parsed[-1]
    if lang == "zh":
        if d1 and d2:
            if y1 == y2 and m1 == m2:
                return f"{y1}年{m1}月 · {m1}月{d1}日—{d2}日" if d1 != d2 else f"{y1}年{m1}月{d1}日"
            elif y1 == y2:
                return f"{y1}年 · {m1}月{d1}日—{m2}月{d2}日"
            else:
                return f"{y1}年{m1}月{d1}日 — {y2}年{m2}月{d2}日"
        return f"{y1}年{m1}月"
    else:
        months = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        if d1 and d2:
            if y1 == y2 and m1 == m2:
                return f"{months[m1]} {d1}–{d2}, {y1}" if d1 != d2 else f"{months[m1]} {d1}, {y1}"
            elif y1 == y2:
                return f"{months[m1]} {d1} – {months[m2]} {d2}, {y1}"
            else:
                return f"{months[m1]} {d1}, {y1} – {months[m2]} {d2}, {y2}"
        return f"{months[m1]} {y1}"


def rows_to_tripspecs(rows, trip_filter=None, default_title="旅行足迹"):
    # Find header row
    header_idx = None
    col_map = {}
    for idx, row in enumerate(rows[:10]):
        mapped = {}
        for c_idx, cell in enumerate(row):
            canon = normalize_header(cell)
            if canon and canon not in mapped:
                mapped[canon] = c_idx
        if "origin" in mapped and "destination" in mapped:
            header_idx = idx
            col_map = mapped
            break

    if header_idx is None:
        raise ValueError(
            "Could not detect itinerary header row. Expected columns like: "
            "行程名称, 时间, 天数, 出发地, 到达地, 交通方式, 车次/航班号, 途经点 / 备注"
        )

    def get_cell(row, key):
        idx = col_map.get(key)
        if idx is None or idx >= len(row):
            return ""
        if key == "notes" and idx == max(col_map.values()) and len(row) > idx + 1:
            extra = [c.strip() for c in row[idx:] if c.strip()]
            return ", ".join(extra)
        return row[idx].strip()

    # Group rows by trip name
    trips_rows = {}
    trip_order = []
    current_trip = None
    for row in rows[header_idx + 1:]:
        if not any(c.strip() for c in row):
            continue
        tname = get_cell(row, "trip")
        if tname:
            current_trip = tname
        elif current_trip is None:
            current_trip = default_title
        if current_trip not in trips_rows:
            trips_rows[current_trip] = []
            trip_order.append(current_trip)
        trips_rows[current_trip].append(row)

    # Filter out placeholder trips with zero origin/destination rows
    valid_trips = [
        t for t in trip_order
        if any(get_cell(r, "origin") and get_cell(r, "destination") for r in trips_rows[t])
    ]
    if not valid_trips:
        raise ValueError("No rows with both Origin and Destination found in the table.")

    if trip_filter:
        matched = [t for t in valid_trips if trip_filter.lower() in t.lower()]
        if not matched:
            raise ValueError(f"Trip '{trip_filter}' not found. Available trips: {valid_trips}")
        selected = matched
    else:
        selected = valid_trips

    specs = []
    for tname in selected:
        trows = trips_rows[tname]
        sample_text = tname + " " + " ".join(get_cell(r, "origin") + get_cell(r, "destination") for r in trows)
        lang = "zh" if has_cjk(sample_text) else "en"

        stops_by_id = {}
        legs = []
        stays = []
        all_dates = []
        last_city = ""
        pending_stay_rows = []

        def ensure_stop(place_info, is_airport=False):
            sid = slugify(place_info["name_local"] or place_info["name_zh"] or place_info["raw"])
            if sid not in stops_by_id:
                stops_by_id[sid] = {
                    "id": sid,
                    "name_zh": place_info["name_zh"],
                    "name_local": place_info["name_local"],
                    "lat": None,
                    "lon": None,
                    "role": "visited",
                    "iata": place_info["iata"],
                    "off_map": False,
                }
            else:
                st = stops_by_id[sid]
                if place_info["name_zh"] and not st["name_zh"]:
                    st["name_zh"] = place_info["name_zh"]
                if place_info["name_local"] and not st["name_local"]:
                    st["name_local"] = place_info["name_local"]
                if place_info["iata"] and not st.get("iata"):
                    st["iata"] = place_info["iata"]
            return sid

        def flush_stays():
            if not pending_stay_rows:
                return
            d0 = pending_stay_rows[0]
            d1 = pending_stay_rows[-1]
            note_texts = [x["note"] for x in pending_stay_rows if x["note"]]
            if note_texts or len(pending_stay_rows) >= 2:
                day_lbl = d0["day"] if d0["day"] == d1["day"] else f"{d0['day']}–{d1['day']}"
                dt_rng = d0["date"] if d0["date"] == d1["date"] else f"{d0['date']}—{d1['date']}"
                city = d0["city"]
                note = " / ".join(dict.fromkeys(note_texts)) if note_texts else (f"{city}停留" if lang == "zh" else f"Stay in {city}")
                stays.append({
                    "day_label": day_lbl,
                    "date_range": dt_rng,
                    "city": city,
                    "note": note,
                })
            pending_stay_rows.clear()

        for row in trows:
            date_val = get_cell(row, "date")
            day_val = get_cell(row, "day")
            orig_val = get_cell(row, "origin")
            dest_val = get_cell(row, "destination")
            mode_val = get_cell(row, "mode")
            code_val = get_cell(row, "code")
            notes_val = get_cell(row, "notes")
            time_col = get_cell(row, "time")

            if date_val:
                all_dates.append(date_val)

            if not orig_val or not dest_val:
                if day_val or notes_val:
                    pending_stay_rows.append({
                        "day": day_val,
                        "date": date_val,
                        "city": last_city,
                        "note": notes_val,
                    })
                continue

            flush_stays()
            orig_info = parse_place_cell(orig_val)
            dest_info = parse_place_cell(dest_val)
            mode, rail_class = classify_mode(mode_val, code_val, notes_val)
            orig_id = ensure_stop(orig_info, is_airport=(mode == "flight"))
            dest_id = ensure_stop(dest_info, is_airport=(mode == "flight"))
            time_str, round_trip, via_list, clean_notes, route_pref, traj_hint = parse_notes_cell(notes_val, time_col, mode=mode)

            leg_id = f"leg_{len(legs) + 1}_{orig_id}_{dest_id}"
            inferred = (not code_val) and (mode in ("flight", "rail", "rail_hsr", "rail_conventional", "rail_ic", "rail_local", "bus"))
            leg_obj = {
                "id": leg_id,
                "date": date_val,
                "day_label": day_val,
                "from": orig_id,
                "to": dest_id,
                "via": via_list,
                "mode": mode,
                "code": code_val,
                "time": time_str,
                "round_trip": round_trip,
                "notes": clean_notes,
                "inferred_route": inferred,
            }
            if rail_class:
                leg_obj["rail_class"] = rail_class
            if route_pref:
                leg_obj["route_preference"] = route_pref
            if traj_hint:
                leg_obj["trajectory_hint"] = traj_hint
            legs.append(leg_obj)
            last_city = orig_info["display"] if round_trip else dest_info["display"]

        flush_stays()

        spec = {
            "version": "3.0",
            "trip_type": "footprint",
            "title": tname,
            "subtitle": format_date_range(all_dates, lang),
            "language": lang,
            "theme": "editorial-warm",
            "layout": "auto",
            "viewport": {
                "center": None,
                "zoom": None,
                "padding_ratio": 0.14,
                "auto_clip_outliers": True,
            },
            "options": {
                "show_reference_cities": True,
                "max_reference_cities": 16,
                "show_country_flags": True,
                "show_water_labels": True,
                "show_times": True,
                "show_route_codes": True,
                "show_attribution": True,
                "footer_columns": "auto",
                "relief_opacity": 0.25,
            },
            "routing": {
                "auto_infer_corridor": True,
                "flight_precision": "airway",
                "car_preference": "fastest",
                "china_rail_strict_separation": True,
            },
            "stops": list(stops_by_id.values()),
            "legs": legs,
            "stays": stays,
            "inset": {"enabled": "auto", "position": "auto"},
        }
        specs.append(spec)
    return specs


def parse_file(input_path, trip_filter=None, sheet_name=None):
    ext = os.path.splitext(input_path)[1].lower()
    if ext == ".json":
        with open(input_path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        return [data] if isinstance(data, dict) else data
    elif ext == ".xlsx":
        rows = read_xlsx_rows(input_path, sheet_name=sheet_name)
    elif ext in (".tsv", ".tab"):
        rows = read_delimited_rows(input_path, delimiter="\t")
    elif ext == ".csv":
        rows = read_delimited_rows(input_path, delimiter=",")
    elif ext in (".md", ".markdown", ".txt"):
        rows = read_markdown_table_rows(input_path)
    else:
        rows = read_delimited_rows(input_path)
    default_title = os.path.splitext(os.path.basename(input_path))[0]
    return rows_to_tripspecs(rows, trip_filter=trip_filter, default_title=default_title)


def write_template_xlsx(out_path):
    """Generate a ready-to-fill bilingual .xlsx template using pure stdlib."""
    zh_rows = [
        ["行程名称", "时间", "天数", "出发地", "到达地", "交通方式", "车次/航班号", "途经点 / 备注"],
        ["阿尔卑斯铁道环线", "2026-06-12", "Day 1", "巴黎", "苏黎世", "高铁", "TGV 9211", "07:22-11:26；经巴塞尔"],
        ["阿尔卑斯铁道环线", "2026-06-13", "Day 2", "苏黎世", "卢塞恩", "铁路", "IR 75", "09:04-09:45"],
        ["阿尔卑斯铁道环线", "2026-06-14", "Day 3", "卢塞恩", "因特拉肯", "铁路", "PE", "10:06-11:55；金色山口快线"],
        ["阿尔卑斯铁道环线", "2026-06-14", "Day 3", "因特拉肯", "格林德瓦", "铁路", "BOB", "往返；少女峰区域"],
        ["阿尔卑斯铁道环线", "2026-06-15", "Day 4", "因特拉肯", "米兰", "铁路", "EC 51", "09:00-12:40；经施皮茨、布里格"],
        ["阿尔卑斯铁道环线", "2026-06-16", "Day 5", "", "", "", "", "米兰停留"],
        ["阿尔卑斯铁道环线", "2026-06-17", "Day 6", "米兰", "尼斯", "大巴", "FlixBus 412", "08:30-13:45；经热那亚沿海公路"],
        ["阿尔卑斯铁道环线", "2026-06-18", "Day 7", "尼斯(NCE)", "巴黎(ORY)", "飞机", "AF 7305", "18:20-19:50"],
    ]
    cn_rows = [
        ["行程名称", "时间", "天数", "出发地", "到达地", "交通方式", "车次/航班号（选填）", "途经点 / 备注（建议中国铁路注明高铁或普速列车）"],
        ["华夏铁道与自驾漫游", "2026-10-01", "Day 1", "北京", "南京", "铁路", "", "高铁"],
        ["华夏铁道与自驾漫游", "2026-10-02", "Day 2", "南京", "郑州", "铁路", "", "普速列车；体验老陇海与京沪普速"],
        ["华夏铁道与自驾漫游", "2026-10-03", "Day 3", "郑州", "西安", "铁路", "", "普速列车"],
        ["华夏铁道与自驾漫游", "2026-10-04", "Day 4", "西安", "成都", "自驾", "", "走京昆高速经汉中、广元翻越秦岭"],
        ["华夏铁道与自驾漫游", "2026-10-06", "Day 6", "成都", "广州", "飞机", "", ""],
    ]
    en_rows = [
        ["Trip Name", "Date", "Day", "Origin", "Destination", "Mode", "Code (Optional)", "Via / Notes (HSR or Conventional Rail for China)"],
        ["Alps Rail Loop", "2026-06-12", "Day 1", "Paris", "Zurich", "HSR", "TGV 9211", "07:22-11:26; via Basel"],
        ["Alps Rail Loop", "2026-06-13", "Day 2", "Zurich", "Lucerne", "Rail", "IR 75", "09:04-09:45"],
        ["Alps Rail Loop", "2026-06-14", "Day 3", "Lucerne", "Interlaken", "Rail", "PE", "10:06-11:55; GoldenPass Express"],
        ["Alps Rail Loop", "2026-06-14", "Day 3", "Interlaken", "Grindelwald", "Rail", "BOB", "round trip"],
        ["Alps Rail Loop", "2026-06-15", "Day 4", "Interlaken", "Milan", "Rail", "EC 51", "09:00-12:40; via Spiez, Brig"],
        ["Alps Rail Loop", "2026-06-16", "Day 5", "", "", "", "", "Stay in Milan"],
        ["Alps Rail Loop", "2026-06-17", "Day 6", "Milan", "Nice", "Bus", "", "via Genoa coast"],
        ["Alps Rail Loop", "2026-06-18", "Day 7", "Nice (NCE)", "Paris (ORY)", "Flight", "AF 7305", "18:20-19:50"],
    ]
    sheets = [("行程模板", zh_rows), ("中国高铁普速与自驾示例", cn_rows), ("Template_EN", en_rows)]

    def col_letter(idx):
        s = ""
        idx += 1
        while idx:
            idx, r = divmod(idx - 1, 26)
            s = chr(65 + r) + s
        return s

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        ct = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
            '<Default Extension="xml" ContentType="application/xml"/>',
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
        ]
        for i in range(len(sheets)):
            ct.append(f'<Override PartName="/xl/worksheets/sheet{i+1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')
        ct.append("</Types>")
        z.writestr("[Content_Types].xml", "".join(ct))
        z.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>",
        )
        wb = ['<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>']
        rels = ['<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rIdStyle" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>']
        for i, (name, _) in enumerate(sheets):
            wb.append(f'<sheet name="{html.escape(name)}" sheetId="{i+1}" r:id="rId{i+1}"/>')
            rels.append(f'<Relationship Id="rId{i+1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i+1}.xml"/>')
        wb.append("</sheets></workbook>")
        rels.append("</Relationships>")
        z.writestr("xl/workbook.xml", "".join(wb))
        z.writestr("xl/_rels/workbook.xml.rels", "".join(rels))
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
        for i, (_, rows) in enumerate(sheets):
            xml = [
                '<?xml version="1.0" encoding="UTF-8"?>',
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
                '<cols><col min="1" max="1" width="18" customWidth="1"/><col min="2" max="2" width="14" customWidth="1"/><col min="3" max="3" width="10" customWidth="1"/><col min="4" max="5" width="18" customWidth="1"/><col min="6" max="6" width="12" customWidth="1"/><col min="7" max="7" width="16" customWidth="1"/><col min="8" max="8" width="34" customWidth="1"/></cols>',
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
            z.writestr(f"xl/worksheets/sheet{i+1}.xml", "".join(xml))


def main():
    parser = argparse.ArgumentParser(description="Parse travel itinerary table into TripSpec JSON.")
    parser.add_argument("input", nargs="?", help="Path to .xlsx / .csv / .tsv / .md / .json file.")
    parser.add_argument("-o", "--output", help="Output TripSpec JSON path (defaults to stdout).")
    parser.add_argument("--trip", help="Filter to a specific trip name in multi-trip tables.")
    parser.add_argument("--sheet", help="Worksheet name for .xlsx files.")
    parser.add_argument("--init-template", help="Write a ready-to-fill bilingual Excel template to this path and exit.")
    args = parser.parse_args()

    if args.init_template:
        write_template_xlsx(args.init_template)
        print(f"Wrote Excel template: {args.init_template}")
        return

    if not args.input:
        parser.error("Provide an input file path or --init-template.")

    specs = parse_file(args.input, trip_filter=args.trip, sheet_name=args.sheet)
    payload = specs[0] if len(specs) == 1 else specs
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.output:
        os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"Parsed {len(specs)} trip(s) -> {args.output}")
    else:
        print(text)


if __name__ == "__main__":
    main()
