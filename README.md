# 旅图 · Travel Footprint Map (v3.0)

<p align="center">
  <img src="./assets/logo.svg" alt="旅图 Travel Footprint Map Logo" width="96" />
</p>

<p align="center">
  <strong>旅图 (LvTu)：零对话、零 API Key、零 Python 第三方依赖的「实时行程规划 + 旅游足迹制图」AI Agent Skill</strong><br/>
  兼容 <b>Claude Code · OpenAI Codex · Google Antigravity · WorkBuddy · DeepSeek（Agent 模式）· 纯命令行</b>
</p>

<p align="center">
  中文文档 · <a href="./README_en.md">English Documentation</a>
</p>

---

## v3.0 正式命名为「旅图」· 新增实时行程规划模式

- **正式品牌名「旅图 · Travel Footprint Map」**：保留底层仓库与插件路径 `travel-footprint-map`，老用户执行 `git pull` 即可无缝升级。
- **全新「实时行程规划」模式（`trip_type: "plan"`）**：
  - **像提需求一样规划行程**：支持自然语言需求、旅行草稿或待补全的 8 列行程表（只写日期、城市、天数与偏好即可）；
  - **接入实时数据排班次与时刻**（默认零 API Key）：
    - **自驾 / 大巴 / 骑行 / 徒步**：脚本直连全球 **OSRM** 实时计算真实道路耗时与休息缓冲，自动排定每日 `HH:MM–HH:MM` 时刻；
    - **瑞士及阿尔卑斯跨境欧铁**：脚本直连官方免费 **SBB OpenData API** 实时查询车次、车站与起止时间；
    - **中国 12306 高铁/普速、国内外航班及全球其余铁路**：由 Agent 自动调用**实时联网检索**查询目标日期真实在运车次/航班号与时刻（同时脚本预留 Amadeus 等可选航班 API 环境变量，按需开启），**绝不编造虚假班次**；
  - **自动校验换乘衔接**：同日多程自动检查铁路换乘（≥45 分钟）与机场值机（≥2.5 小时）余量，冲突或偏紧自动标注提醒；
  - **一图一表同步交付**：一键生成带「**旅图规划 · 实时参考时刻**」编辑徽章的 2× 高清规划地图，并自动导出标准 8 列 **Excel (`.xlsx`) / CSV / Markdown 行程规划表**——旅行结束后微调实际班次，直接即可切换为足迹复盘海报！
- **继承并强化 v2.0 全部精准路由能力**：
  - **无班次也能自动画详细路线**：不填航班号 / 车次 / 大巴班次也能自动匹配主力商业机场、直达干线或高速走廊；
  - **飞机航线精准化**：内置 135+ 全球及中国商业机场 WGS-84 坐标 + 真实航路走廊球面平滑样条；
  - **自驾智能规划**：支持自然语言轨迹描述（如「走 318 国道经康定、理塘、林芝」），不描述时自动沿高速主干道规划最快路线；
  - **中国铁路严格区分「高铁」与「普速列车」（不混线）**：内置 70+ 枢纽高铁站/普速站双站坐标与独立干线骨架、Overpass 高铁/普速隔离 + 亚秒级 BRouter/Signal OSM 铁路引擎补位 + 逐段几何防绕行拦截，彻底杜绝混线与异常折返。

---

## 效果预览

> 以下示例均为脱敏演示行程，由「旅图」内置脚本全自动路由与渲染生成（2× 高清 PNG + 可独立打开的 HTML + 真实路线 GeoJSON）。

| 横版布局（多交通方式 + 瑞士局部放大图 + 底部时刻表） | 竖版布局（青甘大环线自驾 + 垭口海拔 + 竖排标题侧栏） |
| :---: | :---: |
| ![阿尔卑斯铁道环线示例](./examples/alps_rail_loop/阿尔卑斯铁道环线.png) | ![青甘大环线示例](./examples/qinghai_gansu_loop/青甘大环线.png) |

---

## 双模式使用方式

### 模式一：实时行程规划（提出需求 → 查实时班次 → 出可视化规划图 + 行程表）

直接向 Agent 说出你的旅行计划，例如：
> 「用旅图帮我规划一趟 2026 年 12 月 20 日出发的 5 天川陕旅行：Day 1 北京坐高铁去西安，Day 2 西安游玩，Day 3 西安坐高铁去成都，Day 4 成都自驾去都江堰和青城山当日往返，Day 5 成都直飞回北京。请查实时班次安排好出发到达时间，并给出可视化地图和可导出的行程表。」

也可以直接上传一份**只写了日期、城市和交通方式的 8 列规划草稿表**，让「旅图」自动联网查实时班次补全时刻表并出图。详见 [实时行程规划指南](./skills/travel-footprint-map/references/planning-guide.md)。

### 模式二：旅游足迹复盘（表格 / 文字 / 截图直出杂志级足迹海报）

#### 1. 默认推荐：8 列行程表格（支持 `.xlsx` / `.csv` / `.tsv` / Markdown 表格）

直接下载模板填写：[Excel 模板（含阿尔卑斯与中国高铁/普速/自驾双示例）](./skills/travel-footprint-map/templates/itinerary_template.xlsx) ｜ [中文 CSV 模板](./skills/travel-footprint-map/templates/itinerary_template_zh.csv) ｜ [English CSV](./skills/travel-footprint-map/templates/itinerary_template_en.csv)

> **中国铁路填写建议**：在中国境内乘坐火车时，因为**高铁线路与普速列车线路一般不混线运行**，如果未填写具体车次（如 `G1` / `K599`），**强烈建议在表格最后一列「途经点 / 备注」中注明 `高铁` 或 `普速列车`**（或直接在自然语言里说明），引擎即可自动匹配对应车站与专属铁路线，避免混线。
>
> **班次列为选填**：`车次/航班号` 留空完全不影响生成详细路线——飞机自动匹配主力机场与常用航路，火车自动匹配常见干线，大巴与自驾自动沿高速主干道规划。

| 行程名称 | 时间 | 天数 | 出发地 | 到达地 | 交通方式 | 车次/航班号（选填） | 途经点 / 备注（建议中国铁路注明高铁/普速） |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 华夏铁道与自驾漫游 | 2026-10-01 | Day 1 | 北京 | 南京 | 铁路 | | 高铁 |
| 华夏铁道与自驾漫游 | 2026-10-02 | Day 2 | 南京 | 郑州 | 铁路 | | 普速列车 |
| 华夏铁道与自驾漫游 | 2026-10-03 | Day 3 | 郑州 | 西安 | 铁路 | | 普速列车 |
| 华夏铁道与自驾漫游 | 2026-10-04 | Day 4 | 西安 | 成都 | 自驾 | | 走京昆高速经汉中、广元翻越秦岭 |
| 华夏铁道与自驾漫游 | 2026-10-06 | Day 6 | 成都 | 广州 | 飞机 | | |

#### 2. 结构化文字 / 纯自然语言 / 票据截图
- 直接粘贴备忘录、Notion/Obsidian 日程、大白话描述，或 12306 / 航旅纵横 / DB Navigator / Flighty / 机票订单截图（自动忽略订单号、座位号等隐私字段）。

---

## 各平台安装与升级方式

本仓库遵循开放 **Agent Skills (`SKILL.md`)** 标准，同时内置 Antigravity 与 Claude Code 插件清单：

### Google Antigravity
```bash
git clone https://github.com/hw717/travel-footprint-map.git ~/.gemini/config/plugins/travel-footprint-map
# 已安装用户一键升级至 旅图 v3.0：
git -C ~/.gemini/config/plugins/travel-footprint-map pull
```

### Claude Code
```bash
claude --plugin-dir ./travel-footprint-map
# 或安装为用户级 Skill：
cp -r travel-footprint-map/skills/travel-footprint-map ~/.claude/skills/travel-footprint-map
```

### OpenAI Codex CLI
```bash
npx skills add hw717/travel-footprint-map
```

### WorkBuddy（腾讯 WorkBuddy / Claw 生态）& DeepSeek
- 将 `skills/travel-footprint-map/` 导入 WorkBuddy、Cursor、Cline、Roo Code、OpenClaw 或 CherryStudio 即可直接使用「旅图」。
- 纯网页对话模式可让模型输出符合 [`trip_spec.schema.json`](./skills/travel-footprint-map/templates/trip_spec.schema.json) 的 JSON，再在本地运行下方单行命令出图。

### 纯命令行模式（无需任何 AI）
只需系统装有 **Python 3.8+** 和 **Chrome / Edge / Chromium**：
```bash
# 足迹复盘模式：从 Excel / CSV / TSV / Markdown 表格直接生成 2x 高清 PNG + HTML + GeoJSON
python3 skills/travel-footprint-map/scripts/build_map.py itinerary.xlsx -o ./output

# 实时行程规划模式（自动查 SBB 实时欧铁 + OSRM 真实路网耗时，校验换乘，并导出 .xlsx/.csv/.md 行程表）
python3 skills/travel-footprint-map/scripts/build_map.py draft_plan.csv --plan --start-date 2026-12-20 -o ./output

# 单独运行实时班次规划与衔接检查脚本
python3 skills/travel-footprint-map/scripts/plan_schedules.py draft_plan.json -o planned_spec.json --export-xlsx ./output/plan.xlsx

# 仅微调标签偏移并 3 秒内快速重绘（不重复请求路网）
python3 skills/travel-footprint-map/scripts/build_map.py ./output/行程_spec.json --skip-fetch --routes ./output/行程_routes.geojson -o ./output

# 环境与网络自检
python3 skills/travel-footprint-map/scripts/check_env.py --network
```
> Windows 用户如遇 `python3` 未配置，可使用 `py -3` 替代 `python3`。

---

## 仓库目录结构

```text
travel-footprint-map/
├── README.md                          # 中文说明文档（旅图 v3.0）
├── README_en.md                       # English documentation (LvTu v3.0)
├── LICENSE                            # MIT 开源协议
├── plugin.json                        # Google Antigravity 插件清单（旅图 v3.0.0）
├── .claude-plugin/plugin.json         # Claude Code 插件清单 (v3.0.0)
├── assets/logo.svg                    # 旅图插件图标
├── examples/                          # 脱敏示例（横版阿尔卑斯 + 竖版青甘大环线）
└── skills/travel-footprint-map/
    ├── SKILL.md                       # 跨平台核心 Agent Skill 指令（旅图双模式 v3.0）
    ├── scripts/                       # 100% Python 标准库引擎
    │   ├── build_map.py               # 足迹复盘 + 行程规划一键构建入口
    │   ├── plan_schedules.py          # v3.0 实时班次规划（SBB/OSRM/可选Amadeus）、换乘校验与表导出
    │   ├── parse_itinerary.py         # 零依赖 .xlsx/.csv/.tsv/.md 解析器
    │   ├── fetch_routes.py            # 全球机场/航路走廊 + 中国高铁/普速分线铁路 + OSRM 自驾路由
    │   ├── render_map.py              # MapLibre GL + 防重叠 SVG 编辑级渲染器（支持规划徽章）+ CDP 截图
    │   └── check_env.py               # Python / 浏览器 / 实时网络自检
    ├── assets/
    │   ├── editorial_style.json       # 精简编辑级 OpenFreeMap 矢量样式
    │   ├── themes.json                # 3 套低饱和度制图配色方案（含独立高铁与普速列车配色）
    │   ├── geo_context.json           # 离线全球参考城市、水域与矢量国旗数据包
    │   └── transport_hubs.json        # 全球/中国 135+ 机场库、中国 70+ 高铁/普速双站与干线骨架及航路走廊
    ├── templates/
    │   ├── trip_spec.schema.json      # 规范化 TripSpec v3.0 JSON Schema
    │   ├── itinerary_template.xlsx    # 默认中英双语 Excel 模板
    │   ├── itinerary_template_zh.csv
    │   └── itinerary_template_en.csv
    └── references/
        ├── planning-guide.md          # v3.0 实时行程规划、数据源与换乘缓冲指南
        ├── routing-guide.md           # 全球航路/铁路分线/自驾路由策略说明
        ├── cartography-guide.md       # 视觉规范与标签/放大图微调手册
        └── input-examples.md          # 多模态输入样例
```

---

## 路线图

- [x] **v1.0**：跨平台开源 AI Agent Skill（零依赖、多模态输入、全球真实路由、横/竖版自适应、自动局部放大图）
- [x] **v2.0**：无班次自动选路、机场与真实航路走廊精准化、自然语言自驾轨迹/主干道自动规划、中国高铁与普速列车严格分线与防绕行拦截
- [x] **v3.0（旅图）**：正式命名为「旅图」，新增实时数据行程规划模式（SBB/OSRM 实时接口 + Agent 实时检索 + 换乘衔接校验 + 可导出 8 列行程表 + 可视化规划地图）
- [ ] **Phase 4**：基于同一套 `TripSpec` Schema 与 MapLibre+SVG 渲染内核，推出 **「旅图」在线 Web 工具** 与 **微信小程序**

## 致谢与数据版权

- 地图底图与路网数据来自 [OpenStreetMap](https://www.openstreetmap.org/copyright) 贡献者
- 矢量瓦片服务由 [OpenFreeMap](https://openfreemap.org/) / OpenMapTiles / Natural Earth 提供
- 铁路、公路与实时时刻接口使用 [Signal EU OSM](https://signal.eu.org/)、[BRouter](https://brouter.de/)、Overpass API、[OSRM](https://project-osrm.org/)、FOSSGIS Routing 及 [Swiss OpenData Transport (SBB)](https://transport.opendata.ch/)
- 开源协议：MIT License
