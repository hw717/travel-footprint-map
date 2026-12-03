# Multi-Modal Input Conversion Examples

The skill accepts four input styles without back-and-forth questioning. All normalize into `TripSpec` JSON.

---

## 1. Default Table Format (Recommended)

Supported files: `.xlsx`, `.csv`, `.tsv`, `.md` (Markdown table), or pasted tab/comma rows.

```text
行程名称 | 时间 | 天数 | 出发地 | 到达地 | 交通方式 | 车次/航班号 | 途经点 / 备注
阿尔卑斯铁道环线 | 2026-06-12 | Day 1 | 巴黎 | 苏黎世 | 高铁 | TGV 9211 | 07:22-11:26；经巴塞尔
阿尔卑斯铁道环线 | 2026-06-13 | Day 2 | 苏黎世 | 卢塞恩 | 铁路 | IR 75 | 09:04-09:45
阿尔卑斯铁道环线 | 2026-06-14 | Day 3 | 卢塞恩 | 因特拉肯 | 铁路 | PE | 10:06-11:55；金色山口快线
阿尔卑斯铁道环线 | 2026-06-14 | Day 3 | 因特拉肯 | 格林德瓦 | 铁路 | BOB | 往返；少女峰区域
阿尔卑斯铁道环线 | 2026-06-15 | Day 4 | 因特拉肯 | 米兰 | 铁路 | EC 51 | 09:00-12:40；经施皮茨、布里格
阿尔卑斯铁道环线 | 2026-06-16 | Day 5 | | | | | 米兰停留
阿尔卑斯铁道环线 | 2026-06-17 | Day 6 | 米兰 | 尼斯 | 大巴 | FlixBus 412 | 08:30-13:45；经热那亚沿海公路
阿尔卑斯铁道环线 | 2026-06-18 | Day 7 | 尼斯(NCE) | 巴黎(ORY) | 飞机 | AF 7305 | 18:20-19:50
```

**Notes column automatic parsing** (`parse_itinerary.py`):
- Schedule ranges like `07:22-11:26` or `20:06–06:53+1` are extracted into `leg.time`.
- Keywords `往返` / `来回` / `round trip` set `leg.round_trip = true`.
- Phrases `经巴塞尔、施皮茨` / `途经 Wausau` / `via Basel, Brig` or bare lists `venlo, viersen` populate `leg.via`.
- Empty origin/destination rows with a `天数` or `备注` automatically become `stays` entries (e.g., `米兰停留`).
- Airport codes inside parentheses like `尼斯(NCE)` or `Nice (NCE)` populate `stop.iata = "NCE"`.

---

## 2. Semi-Structured Text / Notes

User pastes:
```text
2026年8月 青甘大环线自驾
D1 08.08 北京首都飞兰州 CA1221 07:45-10:15，兰州租车开到武威
D2 08.09 武威 -> 张掖
D3 08.10 张掖 -> 嘉峪关
D4 08.11 嘉峪关 -> 敦煌（经瓜州）
D5 08.12 敦煌翻阿尔金山当金山垭口（3648m）经大柴旦到察尔汗盐湖
D6 08.13 察尔汗盐湖 -> 茶卡盐湖（经大柴旦、德令哈）
D7 08.14 茶卡盐湖 -> 青海湖
D8 08.15 青海湖 -> 西宁还车，西宁飞回北京 MU2283 19:30-21:55
```

Agent converts directly to `TripSpec` JSON:
- `stops`: populates bilingual names, coordinates, `elevation_m`, and `role: "pass"` for `阿尔金山·当金山垭口`; marks `北京首都` as `off_map: true` (or lets `auto_clip_outliers` handle it!).
- `legs`: `flight` (`CA 1221`, `MU 2283`) + real OSRM `car` legs along the Hexi Corridor, Altun Mountains, Qaidam Basin, and Qinghai Lake!

---

## 3. Pure Natural Language

User writes:
> "帮我画一下去年五一的关西九州自由行：5月1日上海浦东飞大阪关西，住了两天去京都和奈良当日往返，5月4日坐新干线从新大阪去广岛，5月5日继续新干线到博多，5月7日从福冈飞回上海。"

Agent infers immediately without asking:
- Title: `关西九州之旅`, Subtitle: `2025年5月 · 5月1日—7日`, Language: `zh`.
- Legs: `PVG -> KIX` (`flight`, PVG auto-clipped as `off_map`), `大阪 <-> 京都` (`rail_local`, `round_trip: true`), `大阪 <-> 奈良` (`rail_local`, `round_trip: true`), `大阪 -> 广岛` (`rail_hsr`), `广岛 -> 福冈` (`rail_hsr`), `FUK -> PVG` (`flight`).
- Auto-triggers a Kansai inset map for the dense Osaka–Kyoto–Nara cluster!

---

## 4. Images & Screenshots

User uploads screenshots of:
- **Airline / 12306 / DB / Trainline / Trip.com booking lists**
- **航旅纵横 / Flighty trip cards**
- **Excel / Notion / Apple Notes itinerary screenshots**

Agent extracts every visible leg in chronological order:
- Transcribe exact flight/train numbers (e.g., `KL 1780`, `ICE 545`, `G1234`), departure & arrival times (`HH:MM–HH:MM`), airport IATA codes, and dates.
- Ignore unrelated UI chrome (prices, seat numbers, booking PNR codes, passenger names — **never include personal PNR/passport/booking numbers on the rendered map!**).
- Write `trip_spec.json` and run `build_map.py` immediately.
