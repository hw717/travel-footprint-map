---
name: travel-footprint-map
description: >-
  旅图 (LvTu · Travel Footprint Map) v3.0: Dual-mode AI Agent Skill for (1) Live-Schedule Trip Planning
  (accepting trip goals/drafts/tables, querying live rail/flight/road schedules & transfer buffers, and
  rendering a visual itinerary map + exportable booking timetable) and (2) Editorial Travel Footprint Replay
  (high-DPI PNG + interactive HTML + GeoJSON from tables, natural language, or ticket screenshots).
  Works with or without service numbers, strictly separates China HSR (高铁) vs Conventional Rail (普速列车),
  supports natural-language self-driving trajectories, and requires zero Python dependencies and zero API keys.
---

# 旅图 · Travel Footprint Map Skill (v3.0)

**旅图 (LvTu)** combines two seamless workflows into one magazine-grade cartographic engine — **zero unnecessary dialogue, zero Python third-party dependencies, and zero required API keys**:

1. **模式 A · 实时行程规划 (`trip_type: "plan"`)**：用户提出旅行需求（目的地、天数、日期、交通偏好、自然语言计划或待补全行程表）→ 联网接入实时班次与路网耗时数据，排定具体车次/航班号与起止时刻并校验换乘衔接 → 一键输出**可视化规划地图 + 可直接导出的 8 列行程表（CSV/XLSX/Markdown）**。
2. **模式 B · 旅游足迹复盘 (`trip_type: "footprint"`)**：用户提供已完成的旅行表格、备忘录、自然语言描述或票据截图（填或不填班次均可）→ 自动绘制真实铁路/公路/航路轨迹 → 输出 **2× 高清编辑级海报 + 交互 HTML + GeoJSON**。

---

## Step 0: Detect Mode (Planning vs. Footprint Replay)

- **Activate Planning Mode (`trip_type: "plan"`)** whenever the user asks to *plan*, *schedule*, *arrange*, or *check real-time trains/flights* for an upcoming trip (e.g. "用旅图帮我规划…", "查实时高铁/航班并安排时间画图", "帮我排一个5天行程表并出图", or provides a draft table with blank times/codes asking for schedule planning).
- **Activate Footprint Mode (`trip_type: "footprint"`)** whenever the user provides a completed trip log, table, story, or ticket screenshots to visualize their footprint.

---

## Core Principles

1. **Zero-Dialogue Execution**: Do **not** ask clarifying questions unless the input has zero identifiable places. Infer sensible defaults (e.g. daytime travel `08:30–20:30`, balanced pace, primary commercial airports/stations) and deliver a complete visual map + schedule immediately.
2. **Honest Live Data — Never Fabricate Service Codes**:
   - In **Planning Mode**, retrieve real operating train/flight numbers and actual `HH:MM–HH:MM` schedules via live APIs (`scripts/plan_schedules.py`) and the Agent's real-time web search (`search_web`), tagging each leg's `schedule_source` (`"live_api"`, `"live_web"`, `"osrm_estimated"`). If a specific service number cannot be verified live, leave `code: ""` and clearly mark the duration as estimated — **never invent fake train/flight numbers**.
   - In **Footprint Mode**, when the user omits flight/train/bus numbers, auto-select the most common commercial corridor (`inferred_route: true`) with subtle corridor labels (`参考高铁干线` / `常用航路`) instead of fabricating codes.
3. **Real Routing Everywhere (Zero API Keys)**:
   - **Flights**: 135+ built-in airport coordinates + real airway corridor waypoints (`airway_waypoints` / `via` / built-in corridors) rendered as smooth spherical splines (zero fake bow on single flights).
   - **China Rail Strict Separation**: Strictly separate **High-Speed Rail (`rail_hsr`, 高铁/动车)** vs **Conventional Rail (`rail_conventional`, 普速列车)** across both stations (`北京南`/`南京南`/`武汉`/`广州南` vs `北京西`/`南京`/`武昌`/`广州`) and OSM tracks — with per-segment geometric detour/hairpin protection and sub-second BRouter/Signal OSM rail failover.
   - **Self-Driving (`car`) & Coach (`bus`)**: Global OSRM road network (with FOSSGIS mirror failover), supporting natural-language driving trajectories (`via` / `trajectory_hint`) or automatic main-artery fastest planning.
4. **Zero Python Dependencies**: 100% Python 3.8+ standard library + local Chrome / Edge / Chromium for 2× CDP capture.

---

## Workflow A: Live-Schedule Trip Planning (`trip_type: "plan"`)

Follow this exact 4-step pipeline when planning a trip (see [references/planning-guide.md](./references/planning-guide.md)):

1. **Structure the Draft `TripSpec` (`trip_type: "plan"`)**:
   - Parse user requirements (natural language, bullet outline, or 8-column draft table) into `draft_plan.json` with `trip_type: "plan"`, `planning: { enabled: true, start_date, daily_start_time, transfer_buffer_min: 45, flight_checkin_min: 150, preference }`, `stops`, `legs`, and `stays`.
   - For China rail legs, classify `rail_hsr` (高铁/动车) vs `rail_conventional` (普速列车) explicitly.
   - For self-driving legs with route descriptions ("走318国道经雅安、康定、理塘、林芝"), populate ordered highway `via` towns.
2. **Run `plan_schedules.py` for Live Zero-Key APIs & OSRM Durations**:
   ```bash
   python3 "<skill_dir>/scripts/plan_schedules.py" draft_plan.json -o planned_spec.json --start-date 2026-12-20
   ```
   - Automatically fills **live Swiss & Alpine/Cross-Border European rail** (official SBB OpenData API), **live global road durations** (OSRM driving/bus/bike/walk), and **live flights** if `AMADEUS_CLIENT_ID` / `AMADEUS_CLIENT_SECRET` are set.
   - Prints a JSON report including `pending_live_lookup` (legs needing live web lookup, e.g., China 12306 trains or flights) and `transfer_warnings`.
3. **Complete Live Web Lookup for `pending_live_lookup` Legs**:
   - For each leg listed in `pending_live_lookup`, call your real-time **Web Search** tool (`search_web`) using `suggested_search_query` (e.g., `"北京南 西安北 高铁 时刻表 12306"`, `"成都 广州 航班 时刻表"`).
   - Pick a real operating daytime train/flight matching `desired_depart_after` and connection buffers (≥45 min rail-to-rail, ≥150 min ground-to-flight).
   - Update `planned_spec.json` with the real `code`, `time` (`HH:MM–HH:MM`), `departure_station`, `arrival_station`, `duration_min`, and `schedule_source: "live_web"`.
4. **Build Visual Plan Map + Export 8-Column Booking Tables**:
   ```bash
   python3 "<skill_dir>/scripts/build_map.py" planned_spec.json -o ./output
   ```
   - Because `trip_type == "plan"`, `build_map.py` automatically validates connections, renders the **2× Visual Plan Map** (with the `旅图规划 · 实时参考时刻` editorial badge), and exports `<title>_plan.csv`, `<title>_plan.xlsx`, and `<title>_plan.md`!

---

## Workflow B: Travel Footprint Replay (`trip_type: "footprint"`)

| Input Type | Action |
| :--- | :--- |
| **Default 8-Column Table** (`.xlsx`, `.csv`, `.tsv`, `.md`) | Run [parse_itinerary.py](./scripts/parse_itinerary.py) (service codes optional; last-column remarks parsed for `高铁`/`普速列车`, via stops, driving hints), enrich `stops` if helpful, and run `build_map.py`. |
| **Structured / Semi-Structured Text** | Extract into `trip_spec.json` (`trip_type: "footprint"`) and run `build_map.py`. |
| **Pure Natural Language** | Extract origins, destinations, modes, China HSR vs conventional class, driving trajectory `via` stops, and run `build_map.py`. |
| **Images / Screenshots** (12306, 航旅纵横, DB, Flighty, confirmations) | Transcribe dates, cities, stations/IATA, service codes, and times into `trip_spec.json` (ignoring personal PNR/seat/ID numbers) and run `build_map.py`. |

```bash
python3 "<skill_dir>/scripts/build_map.py" trip_spec.json -o ./output
python3 "<skill_dir>/scripts/build_map.py" itinerary.xlsx --trip "华夏铁道与自驾漫游" -o ./output
```

---

## Visual Quality Check & Delivery (Mandatory for Both Modes)

1. **Read the generated `<title>.png`** before replying and check:
   - Zero text collisions or border clipping (city labels, IATA badges, route codes, flags, reference cities).
   - Real route fidelity: China HSR (`rail_hsr`) and conventional (`rail_conventional`) tracks stay strictly separated with zero abnormal hairpins; flights connect airport diamonds smoothly; driving follows highways/scenic corridors.
   - Footer/sidebar polish: title, date range, planning badge (if `plan` mode), legend, and timetable align cleanly with zero fabricated codes.
2. If any label needs nudging, edit `<title>_spec.json` (see [references/cartography-guide.md](./references/cartography-guide.md)) and re-render in ~3 seconds without re-fetching routes:
   ```bash
   python3 "<skill_dir>/scripts/build_map.py" ./output/<title>_spec.json --skip-fetch --routes ./output/<title>_routes.geojson -o ./output
   ```
3. **Deliver Cleanly**:
   - Provide clickable links to `<title>.png`, `<title>.html`, `<title>_routes.geojson` (and in **Planning Mode**, also link `<title>_plan.xlsx` / `<title>_plan.csv` / `<title>_plan.md` and present a concise chronological schedule table showing each leg's data source & any transfer reminders).
