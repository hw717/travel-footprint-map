# 旅图 (LvTu) · Live-Schedule Trip Planning Guide (v3.0)

**旅图 v3.0** turns a travel wish list, natural-language plan, or partial 8-column draft table into a **schedule-checked, real-routed visual trip plan + exportable itinerary table** — with zero required API keys.

---

## Live Schedule Data Sources

| Region / Transport Mode | Primary Live Data Source | API Key Required? | `schedule_source` Tag |
| :--- | :--- | :--- | :--- |
| **Global Driving / Coach / Cycling / Walking** | `scripts/plan_schedules.py` -> Global OSRM (`router.project-osrm.org` + FOSSGIS mirror failover) for real road driving duration + rest buffers | **None** | `osrm_estimated` |
| **Switzerland & Cross-Border Alpine / EU Rail** | `scripts/plan_schedules.py` -> Official SBB OpenData API (`transport.opendata.ch/v1/connections`) for real-time train numbers, stations, platforms & transfers | **None** | `live_api` |
| **China 12306 Rail (高铁 / 普速) & Domestic/Global Flights** | AI Agent real-time **Web Search** (`search_web`) guided by `plan_schedules.py`'s `pending_live_lookup` queries -> fetches actual operating train/flight numbers & `HH:MM–HH:MM` schedules | **None** | `live_web` |
| **Optional Automated CLI Flight Lookup** | Amadeus Self-Service API (`AMADEUS_CLIENT_ID` + `AMADEUS_CLIENT_SECRET` env vars, free developer tier) inside `scripts/plan_schedules.py` | Optional env vars | `live_api` |

> **Data Integrity Rule**: 旅图 never invents fake flight or train numbers. Every scheduled leg carries a `schedule_source` tag, and the rendered planning map includes an editorial reminder (`旅图规划 · 实时参考时刻`, verify carrier schedules before booking).

---

## Transfer & Buffer Standards

`validate_connections()` in `scripts/plan_schedules.py` checks chronological same-day legs automatically:
- **Rail → Rail / Ground → Ground**: Recommended buffer `>= 45 min` (`planning.transfer_buffer_min`).
- **Ground → Flight**: Recommended airport check-in buffer `>= 150 min` (`planning.flight_checkin_min`).
- **Time Overlaps**: Immediately flagged in `leg.transfer_warning` and surfaced both in the JSON report and in the rendered timetable so the user or agent can pick a later connection before booking.

---

## End-to-End Agent Planning Workflow Example

### User Request
> 「用旅图帮我规划一趟 2026 年 12 月 20 日出发的 5 天川陕冬季旅行：Day 1 北京坐高铁去西安，Day 2 西安市内停留，Day 3 西安坐高铁去成都，Day 4 成都自驾去都江堰和青城山当日往返，Day 5 成都直飞回北京，请查实时班次安排好出发到达时间并画图。」

### Step 1: Draft `plan_draft.json` (`trip_type: "plan"`)
Populate `planning.start_date: "2026-12-20"`, stops, and legs (leaving `code: ""` and `time: ""` to be filled from live data).

### Step 2: Run `plan_schedules.py`
```bash
python3 skills/travel-footprint-map/scripts/plan_schedules.py plan_draft.json -o planned_spec.json --start-date 2026-12-20
```
- `Day 4 成都 ↔ 都江堰` (`car`): automatically scheduled via live OSRM road duration (`osrm_estimated`).
- `Day 1 北京 → 西安 (rail_hsr)`, `Day 3 西安 → 成都 (rail_hsr)`, `Day 5 成都 → 北京 (flight)`: emitted in `pending_live_lookup` with exact search queries.

### Step 3: Query Live Web Schedules & Update `planned_spec.json`
The Agent searches real-time 12306 HSR & airline schedules for those 3 legs, selects practical daytime services (e.g., `G655 09:05–13:21` 北京西→西安北, `D1917 09:30–13:20` 西安北→成都东, `CA4107 15:00–17:45` TFU→PEK), and writes them into `planned_spec.json` with `schedule_source: "live_web"`.

### Step 4: Render Visual Plan Map + Export Ready-to-Use Tables
```bash
python3 skills/travel-footprint-map/scripts/build_map.py planned_spec.json -o ./output
```
Outputs:
- `川陕冬季旅行规划.png` (2× high-DPI editorial planning poster with `旅图规划 · 实时参考时刻` badge)
- `川陕冬季旅行规划.html` (interactive standalone map)
- `川陕冬季旅行规划_routes.geojson` (real OSM HSR + highway + airway geometries)
- `川陕冬季旅行规划_plan.xlsx`, `川陕冬季旅行规划_plan.csv`, `川陕冬季旅行规划_plan.md` (exportable 8-column itinerary table — after the trip, simply edit any changed times and re-run without `--plan` to turn it into a footprint replay poster!)

---

## Optional: Configuring Amadeus Free Self-Service API for CLI Flight Planning

If you want pure-CLI `--plan` (without an AI Agent) to pull live flight numbers automatically:
```bash
export AMADEUS_CLIENT_ID="your_client_id"
export AMADEUS_CLIENT_SECRET="your_client_secret"
# Optional: switch to production host
# export AMADEUS_BASE_URL="https://api.amadeus.com"
python3 skills/travel-footprint-map/scripts/build_map.py draft_plan.csv --plan --start-date 2026-12-20 -o ./output
```
