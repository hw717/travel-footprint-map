# Travel Footprint Map · 编辑级旅游足迹地图 AI Agent Skill (v2.0)

<p align="center">
  <img src="./assets/logo.svg" alt="Travel Footprint Map Logo" width="96" />
</p>

<p align="center">
  <strong>零对话、零 API Key、零 Python 第三方依赖、多模态输入直出杂志级旅游足迹地图</strong><br/>
  兼容 <b>Claude Code · OpenAI Codex · Google Antigravity · WorkBuddy · DeepSeek（Agent 模式）· 纯命令行</b>
</p>

<p align="center">
  中文文档 · <a href="./README_en.md">English Documentation</a>
</p>

---

## v2.0 重点更新

- **不填班次也能自动画详细路线**：只提供出发地、到达地和交通方式（不填航班号 / 车次 / 大巴班次）时，自动匹配两地之间最常见的**主力商业机场 / 直达铁路干线 / 城际高速客运走廊**绘制真实轨迹，且**绝不编造虚假班次号**（仅轻标注如「参考高铁干线」「常用航路」「自动规划主干道」）。
- **飞机航线精准化（无需付费 API）**：内置全球及中国 **135+ 主要商业机场精准 WGS-84 坐标库**，自动连接真实机场而非市中心；支持真实航路走廊关键点（国内干线大通道、高原绕飞走廊、中欧南/北航路及自定义 `airway_waypoints` / `via`）与球面平滑样条插值，消除单程航线的人工虚假大弯曲。
- **自驾智能路线规划（无需 API Key）**：
  - **支持自然语言描述轨迹/途经地**：如「走 318 国道经雅安、康定、理塘、林芝」「走独库公路」「沿海岸线开」，Agent 自动拆解为有序公路途经点，沿目标国道/景观路贴合绘制；
  - **不描述途经地时自动规划主干道**：调用全球 OSRM（并内置免费 FOSSGIS 镜像容错），自动沿高速/主干道规划**最快时间（兼顾最短距离）**路线，原生 WGS-84 与底图零偏移。
- **中国铁路严格区分「高铁」与「普速列车」（不混线）**：
  - 内置中国 **70+ 主要铁路枢纽高铁站 / 普速站双站坐标与独立干线骨架**，长途铁路自动分段切片寻路（彻底解决长距离超时回退问题）；
  - 高铁锁定 `highspeed=yes` / `maxspeed>=200` / 客专线路并吸附高铁站（如北京南、上海虹桥、南京南、武汉、郑州东、广州南），普速列车在 OSM 路网层**严格屏蔽高铁线路**并吸附普速老站（如北京西、上海、南京、武昌、郑州、广州），图上独立配色、清晰呈现不混线。

---

## 效果预览

> 以下示例均为脱敏演示行程，由本仓库内置脚本全自动路由与渲染生成（2× 高清 PNG + 可独立打开的 HTML + 真实路线 GeoJSON）。

| 横版布局（多交通方式 + 瑞士局部放大图 + 底部时刻表） | 竖版布局（青甘大环线自驾 + 垭口海拔 + 竖排标题侧栏） |
| :---: | :---: |
| ![阿尔卑斯铁道环线示例](./examples/alps_rail_loop/阿尔卑斯铁道环线.png) | ![青甘大环线示例](./examples/qinghai_gansu_loop/青甘大环线.png) |

---

## 核心特性

- **无需与 AI 反复对话（Zero-Dialogue）**：直接丢入行程表格、一段大白话、备忘录笔记，或 12306 / 航旅纵横 / DB / 机票订单截图，无论是否填写具体车次/航班号，Agent 自动解析、联网抓取真实路网、渲染高清大图并自动做一轮视觉防重叠质检后直接交付成品。
- **全球真实交通轨迹（零 API Key）**：
  - **铁路**：欧洲段优先使用 `signal.eu.org` OSM 铁路路由；中国段自动执行**高铁 vs 普速列车分线与双站匹配** + 分段 Overpass OSM 铁路图 Dijkstra 寻路；全球其余地区自动走 Overpass OSM 铁路图。
  - **公路 / 大巴 / 自驾 / 骑行 / 徒步**：调用全球 OSRM 真实路网（含 FOSSGIS 免费镜像容错），支持自然语言轨迹引导与主干道最快自动规划。
  - **航班 / 轮渡**：机场级精准坐标 + 真实航路走廊球面平滑样条 + 方向箭头，远距出入境枢纽自动裁切并标注「自某地 / 至某地」。
- **出版级编辑制图美学**：
  - 精简低饱和度暖纸张 OpenFreeMap 矢量底图，叠加双层描边路线、矢量国旗、水域斜体标、底图主要参考城市与动态比例尺。
  - 自动切换 **横版（底部多栏时刻表）** 或 **竖版（右侧竖排宋体标题栏）**；站点密集区域自动生成**局部放大图（Inset Map）**。
  - 内置三套低饱和度主题：`editorial-warm`（默认，陶红航班 + 紫高铁 + 钢蓝普速 + 赭黄大巴 + 暖琥珀自驾）、`editorial-nordic`、`classic-atlas`。
- **零第三方依赖（Zero `pip install`）**：全部脚本仅依赖 **Python 3.8+ 标准库** + 本机已有的 Chrome / Edge / Chromium 浏览器（内建零依赖 CDP 协议截图）。
- **面向未来的解耦架构**：所有输入统一规范化为 [`TripSpec` JSON Schema](./skills/travel-footprint-map/templates/trip_spec.schema.json) + GeoJSON 路线 + 独立 HTML/MapLibre 渲染器，方便后续演进为 **Web 网页应用或微信小程序**。

---

## 支持的输入形式

### 1. 默认推荐：8 列行程表格（支持 `.xlsx` / `.csv` / `.tsv` / Markdown 表格）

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

> **备注栏智能识别**：自动解析中国铁路类型（`高铁`/`动车`/`复兴号` vs `普速`/`普速列车`/`普铁`/`绿皮车`/`硬卧`）、自驾轨迹描述与偏好（`走318国道经康定、理塘`/`高速优先`/`最短距离`）、起止时刻（`07:22-11:26`）、往返标记（`往返`/`round trip`）、途经点（`经巴塞尔、施皮茨`/`via Basel`）；空出发地/到达地行自动归并为停留备注；城市括号内三字码如 `尼斯(NCE)` 自动定位指定机场。一张工作簿可存放多趟旅行，用 `--trip "行程名"` 指定出图。

### 2. 结构化 / 半结构化文字

直接粘贴备忘录、Notion / Obsidian 日程清单或 JSON / YAML，例如：
```text
2026年国庆 华夏铁道与自驾漫游
D1 北京坐高铁到南京（不记得车次）
D2 南京换普速列车经徐州到郑州
D3 郑州继续普速火车到西安
D4 西安租车自驾去成都，走京昆高速经汉中、广元翻越秦岭
D6 成都飞广州
```

### 3. 纯自然语言

> 「帮我画一张去年国庆的川藏+国内行程图：北京坐高铁去成都，然后从成都自驾走 318 国道经雅安、康定、理塘、林芝到拉萨，回程从拉萨坐青藏铁路普速列车到西宁，最后西宁飞回北京。」
>
> 自驾段如果不描述途经点（例如「上海自驾去黄山再开去景德镇」），也会自动沿高速/主干道规划最快路线。

### 4. 图片 / 截图输入

直接发送 **12306 订单、航旅纵横行程卡、DB Navigator、Trip.com、机票确认单、Excel 截图或手写行程照片**（需所用 Agent 支持多模态视觉），插件会自动识别班次、时间与站点并直接生成足迹图（自动忽略订单号、座位号等隐私字段）。

---

## 各平台安装方式

本仓库遵循开放 **Agent Skills (`SKILL.md`)** 标准，同时内置 Antigravity 与 Claude Code 插件清单：

### Google Antigravity
```bash
git clone https://github.com/hw717/travel-footprint-map.git ~/.gemini/config/plugins/travel-footprint-map
```
已安装用户升级至 v2.0：
```bash
git -C ~/.gemini/config/plugins/travel-footprint-map pull
```
或在单个项目中将 `skills/travel-footprint-map` 复制到项目的 `.agents/skills/travel-footprint-map/`。

### Claude Code
```bash
# 方式一：本地插件加载
claude --plugin-dir ./travel-footprint-map

# 方式二：安装为用户级 Skill
cp -r travel-footprint-map/skills/travel-footprint-map ~/.claude/skills/travel-footprint-map
```

### OpenAI Codex CLI
```bash
# 方式一：通过 skills CLI 安装
npx skills add hw717/travel-footprint-map

# 方式二：复制到 Codex Skills 目录
cp -r travel-footprint-map/skills/travel-footprint-map ~/.codex/skills/travel-footprint-map
```

### WorkBuddy（腾讯 WorkBuddy / Claw 生态）
1. 下载本仓库 ZIP 并解压（或仅打包 `skills/travel-footprint-map/` 目录）。
2. 在 WorkBuddy 的 **Skills 管理** 中选择导入本地技能文件夹 `skills/travel-footprint-map/`，即可直接发送行程表格、文字或截图出图。

### DeepSeek（及 Cursor / Cline / Roo Code / OpenClaw / CherryStudio）
- **Agent 客户端模式（推荐）**：在支持 Agent Skills 与本地工具执行的客户端（Cursor、OpenClaw、Cline、Roo Code、或配置 DeepSeek API 的 Claude Code / Codex）中载入 `skills/travel-footprint-map/`，即可直接输入行程直出成图。
- **纯网页 / App 对话模式**：可让 DeepSeek 将你的行程转换为符合 [`trip_spec.schema.json`](./skills/travel-footprint-map/templates/trip_spec.schema.json) 的 JSON，再在本地运行下方的单行命令出图。

### 纯命令行模式（无需任何 AI）
只需系统装有 **Python 3.8+** 和 **Chrome / Edge / Chromium**：
```bash
# 直接从 Excel / CSV / TSV / Markdown 表格生成 2x 高清 PNG + HTML + GeoJSON
python3 skills/travel-footprint-map/scripts/build_map.py itinerary.xlsx -o ./output

# 指定工作簿中的某一趟行程、主题与版式
python3 skills/travel-footprint-map/scripts/build_map.py itinerary.csv --trip "华夏铁道与自驾漫游" --theme editorial-warm -o ./output

# 仅微调 TripSpec JSON 中的标签偏移并 3 秒内快速重绘（不重复请求路网）
python3 skills/travel-footprint-map/scripts/build_map.py ./output/华夏铁道与自驾漫游_spec.json --skip-fetch --routes ./output/华夏铁道与自驾漫游_routes.geojson -o ./output

# 环境自检（检查 Python、本机浏览器与 OSM 网络连通性）
python3 skills/travel-footprint-map/scripts/check_env.py --network
```
> Windows 用户如遇 `python3` 未配置，可使用 `py -3` 替代 `python3`。

---

## 仓库目录结构

```text
travel-footprint-map/
├── README.md                          # 中文说明文档
├── README_en.md                       # English documentation
├── LICENSE                            # MIT 开源协议
├── plugin.json                        # Google Antigravity 插件清单 (v2.0.0)
├── .claude-plugin/plugin.json         # Claude Code 插件清单 (v2.0.0)
├── assets/logo.svg                    # 插件图标
├── examples/                          # 脱敏示例（横版阿尔卑斯 + 竖版青甘大环线）
└── skills/travel-footprint-map/
    ├── SKILL.md                       # 跨平台核心 Agent Skill 指令 (v2.0)
    ├── scripts/                       # 100% Python 标准库制图引擎
    │   ├── build_map.py               # 端到端一键构建入口
    │   ├── parse_itinerary.py         # 零依赖 .xlsx/.csv/.tsv/.md 解析器（支持高铁/普速备注与无班次识别）
    │   ├── fetch_routes.py            # 全球机场/航路走廊 + 中国高铁/普速分线铁路 + OSRM 容错自驾路由
    │   ├── render_map.py              # MapLibre GL + 防重叠 SVG 编辑级渲染器 + CDP 2x 截图
    │   └── check_env.py               # Python / 浏览器 / 网络自检
    ├── assets/
    │   ├── editorial_style.json       # 精简编辑级 OpenFreeMap 矢量样式
    │   ├── themes.json                # 3 套低饱和度制图配色方案（含独立高铁与普速列车配色）
    │   ├── geo_context.json           # 离线全球参考城市、水域与矢量国旗数据包
    │   └── transport_hubs.json        # v2.0 全球/中国机场库、中国高铁/普速双站与干线骨架及航路走廊
    ├── templates/
    │   ├── trip_spec.schema.json      # 规范化 TripSpec v2.0 JSON Schema
    │   ├── itinerary_template.xlsx    # 默认中英双语 Excel 模板（含中国高铁/普速/自驾示例）
    │   ├── itinerary_template_zh.csv
    │   └── itinerary_template_en.csv
    └── references/
        ├── cartography-guide.md       # 视觉规范与标签/放大图微调手册
        ├── routing-guide.md           # v2.0 全球航路/铁路分线/自驾路由策略说明
        └── input-examples.md          # 多模态输入样例（含无班次、中国双铁与自然语言自驾）
```

---

## 路线图

- [x] **v1.0**：跨平台开源 AI Agent Skill（零依赖、多模态输入、全球真实路由、横/竖版自适应、自动局部放大图）
- [x] **v2.0**：无班次自动选路、机场与真实航路走廊精准化、自然语言自驾轨迹/主干道自动规划、中国高铁与普速列车严格分线
- [ ] **Phase 3**：基于同一套 `TripSpec` Schema 与 MapLibre+SVG 渲染内核，推出 **在线 Web 工具** 与 **微信小程序**

## 致谢与数据版权

- 地图底图与路网数据来自 [OpenStreetMap](https://www.openstreetmap.org/copyright) 贡献者
- 矢量瓦片服务由 [OpenFreeMap](https://openfreemap.org/) / OpenMapTiles / Natural Earth 提供
- 铁路与公路路由使用 [Signal EU OSM](https://signal.eu.org/)、Overpass API、[OSRM](https://project-osrm.org/) 与 FOSSGIS Routing
- 开源协议：MIT License
