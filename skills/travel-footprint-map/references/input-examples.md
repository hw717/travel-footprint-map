# Multi-Modal Input Conversion Examples (v2.0)

All four input formats work **even when flight, train, or bus service numbers are omitted**, with zero back-and-forth questioning.

---

## 1. Default Table Format (Recommended)

Supported files: `.xlsx`, `.csv`, `.tsv`, `.md` (Markdown table), or pasted rows.
The `车次/航班号` column is **optional** in v2.0. For China rail trips, **note `高铁` or `普速列车` in the last column (`途经点 / 备注`)** when train codes are omitted.

### Example A: China Mixed HSR + Conventional Rail + Self-Driving + Flight (Zero Service Codes!)

```text
行程名称 | 时间 | 天数 | 出发地 | 到达地 | 交通方式 | 车次/航班号 | 途经点 / 备注
华夏铁道与自驾漫游 | 2026-10-01 | Day 1 | 北京 | 南京 | 铁路 | | 高铁
华夏铁道与自驾漫游 | 2026-10-02 | Day 2 | 南京 | 郑州 | 铁路 | | 普速列车
华夏铁道与自驾漫游 | 2026-10-03 | Day 3 | 郑州 | 西安 | 铁路 | | 普速列车
华夏铁道与自驾漫游 | 2026-10-04 | Day 4 | 西安 | 成都 | 自驾 | | 走京昆高速经汉中、广元翻越秦岭
华夏铁道与自驾漫游 | 2026-10-06 | Day 6 | 成都 | 广州 | 飞机 | |
```

What v2.0 does automatically:
- `北京 -> 南京`: Detects `高铁` in last column -> `mode: "rail_hsr"`, snaps to 北京南 → 南京南 along 京沪高铁 (`overpass_osm_hsr`), notes `参考高铁干线` without inventing a fake `G` number.
- `南京 -> 郑州 -> 西安`: Detects `普速列车` in last column -> `mode: "rail_conventional"`, snaps to 南京站 → 郑州站 → 西安站 along 京沪普速 + 陇海普速老线 (`overpass_osm_conventional`), strictly avoiding HSR tracks!
- `西安 -> 成都`: Parses natural-language driving hint (`汉中`, `广元`) -> OSRM real highway track across the Qinling Mountains (`osrm_driving_custom`).
- `成都 -> 广州`: Auto-resolves primary airports (`TFU -> CAN`) + realistic southwest domestic airway corridor (`airway_corridor`) with smooth spherical spline!

### Example B: European Rail + Bus + Flight (With & Without Service Codes)

```text
行程名称 | 时间 | 天数 | 出发地 | 到达地 | 交通方式 | 车次/航班号 | 途经点 / 备注
阿尔卑斯铁道环线 | 2026-06-12 | Day 1 | 巴黎 | 苏黎世 | 高铁 | TGV 9211 | 07:22-11:26；经巴塞尔
阿尔卑斯铁道环线 | 2026-06-13 | Day 2 | 苏黎世 | 卢塞恩 | 铁路 | IR 75 | 09:04-09:45
阿尔卑斯铁道环线 | 2026-06-14 | Day 3 | 卢塞恩 | 因特拉肯 | 铁路 | PE | 10:06-11:55；金色山口快线
阿尔卑斯铁道环线 | 2026-06-14 | Day 3 | 因特拉肯 | 格林德瓦 | 铁路 | BOB | 往返；少女峰区域
阿尔卑斯铁道环线 | 2026-06-16 | Day 5 | | | | | 米兰停留
阿尔卑斯铁道环线 | 2026-06-17 | Day 6 | 米兰 | 尼斯 | 大巴 | | 经热那亚沿海公路
阿尔卑斯铁道环线 | 2026-06-18 | Day 7 | 尼斯(NCE) | 巴黎(ORY) | 飞机 | AF 7305 | 18:20-19:50
```

**Notes column automatic parsing (`parse_itinerary.py`)**:
- Rail class hints (`高铁`, `动车`, `复兴号` vs `普速`, `普速列车`, `普铁`, `绿皮车`, `硬卧`) automatically classify `rail_hsr` vs `rail_conventional`.
- Driving hints (`走318国道经康定、理塘`, `最快`/`高速优先`, `最短距离`) extract `via`, `route_preference`, and `trajectory_hint`.
- Schedule ranges (`07:22-11:26`), round-trip markers (`往返` / `round trip`), via lists (`经巴塞尔、施皮茨` / `via Basel`), and airport IATA codes (`尼斯(NCE)`) are all parsed automatically.

---

## 2. Natural-Language Self-Driving & Mixed-Mode Examples

### Example C: Natural-Language Scenic Driving Description
> 「今年暑假打算从成都自驾去拉萨，走 318 国道，大致经过雅安、康定、理塘、巴塘、左贡、波密、林芝，最后从拉萨飞回北京。」

Agent builds `TripSpec`:
- `car` legs along exact ordered G318 waypoints (`雅安`, `康定`, `理塘`, `巴塘`, `左贡`, `波密`, `林芝`), `route_preference: "scenic"`, `trajectory_hint: "沿318国道川藏南线"`.
- `flight` leg `拉萨(LXA) -> 北京(PEK)` (`inferred_route: true`, `code: ""`, exact airport coordinates + realistic corridor).

### Example D: Minimal Driving Input (No Waypoints Described)
> 「国庆从上海自驾去黄山，玩两天再开去景德镇，最后开回上海。」

Agent leaves `via: []` and `route_preference: "fastest"`; `fetch_routes.py` automatically plans the fastest main-artery expressway loop via OSRM (`osrm_driving_trunk`).

### Example E: Pure Natural Language (No Service Numbers Anywhere)
> 「五一从北京坐高铁去武汉玩两天，再坐绿皮普速卧铺去广州，最后飞回北京。」

Agent builds:
- `北京 -> 武汉`: `mode: "rail_hsr"`, `rail_class: "hsr"`, `inferred_route: true`, `code: ""` (routes on 京广高铁: 北京西/北京南 -> 石家庄 -> 郑州东 -> 武汉站).
- `武汉 -> 广州`: `mode: "rail_conventional"`, `rail_class: "conventional"`, `inferred_route: true`, `code: ""` (routes strictly on 京广普速老线: 武昌 -> 长沙 -> 株洲 -> 衡阳 -> 韶关东 -> 广州站).
- `广州 -> 北京`: `mode: "flight"`, `inferred_route: true`, `code: ""` (auto-resolves `CAN -> PEK` along 京广空中大通道 A461/W40).

---

## 3. Images & Screenshots

Upload 12306, 航旅纵横, DB Navigator, Trainline, Trip.com, Flighty, or table screenshots. The agent transcribes visible legs, times, and codes (ignoring PNR, seat, ID, and price fields) and renders immediately.
