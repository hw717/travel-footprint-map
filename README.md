# Travel Footprint Map · 编辑级旅游足迹地图 AI Agent Skill

<p align="center">
  <img src="./assets/logo.svg" alt="Travel Footprint Map Logo" width="96" />
</p>

<p align="center">
  <strong>零对话、零 Python 第三方依赖、多模态输入直出杂志级旅游足迹地图</strong><br/>
  兼容 <b>Claude Code · OpenAI Codex · Google Antigravity · WorkBuddy · DeepSeek（Agent 模式）· 纯命令行</b>
</p>

<p align="center">
  中文文档 · <a href="./README_en.md">English Documentation</a>
</p>

---

## 效果预览

> 以下示例均为脱敏演示行程，由本仓库内置脚本全自动路由与渲染生成（2× 高清 PNG + 可独立打开的 HTML + 真实路线 GeoJSON）。

| 横版布局（多交通方式 + 瑞士局部放大图 + 底部时刻表） | 竖版布局（青甘大环线自驾 + 垭口海拔 + 竖排标题侧栏） |
| :---: | :---: |
| ![阿尔卑斯铁道环线示例](./examples/alps_rail_loop/阿尔卑斯铁道环线.png) | ![青甘大环线示例](./examples/qinghai_gansu_loop/青甘大环线.png) |

---

## 核心特性

- **无需与 AI 反复对话（Zero-Dialogue）**：直接丢入行程表格、一段大白话、备忘录笔记，或 12306 / 航旅纵横 / DB / 机票订单截图，Agent 自动解析、联网抓取真实路网、渲染高清大图并自动做一轮视觉防重叠质检后直接交付成品。
- **真实交通轨迹（全球可用）**：
  - **铁路**：欧洲段优先使用 OpenStreetMap 铁路路由（`signal.eu.org`），全球范围（中国、日本、北美、东南亚等）自动切换 Overpass OSM 铁路图 + 纯 Python Dijkstra 寻路。
  - **公路 / 大巴 / 自驾 / 骑行 / 徒步**：调用全球 OSRM 真实路网。
  - **航班 / 轮渡**：大圆球面航线 + 自适应航路弧度与方向箭头，远距出入境枢纽自动裁切并标注「自某地 / 至某地」。
- **出版级编辑制图美学**：
  - 精简低饱和度暖纸张 OpenFreeMap 矢量底图（去除杂乱默认文字与建筑噪点），叠加清晰 SVG 路线双层描边、矢量国旗、水域斜体标、底图主要参考城市与动态比例尺。
  - 根据行程经纬度跨度自动切换 **横版（底部双栏/多栏时刻表）** 或 **竖版（右侧竖排宋体标题栏）**；站点密集区域自动生成**局部放大图（Inset Map）**。
  - 内置三套低饱和度主题：`editorial-warm`（默认，陶红航班 + 紫铁 + 赭黄大巴）、`editorial-nordic`（青绿航班 + 蓝/绿/紫铁路）、`classic-atlas`（复古印制风）。
- **零第三方依赖（Zero `pip install`）**：全部脚本仅依赖 **Python 3.8+ 标准库** + 本机已有的 Chrome / Edge / Chromium 浏览器（内建零依赖 CDP 协议截图），开箱即用，告别环境报错。
- **面向未来的解耦架构**：所有输入统一规范化为 [`TripSpec` JSON Schema](./skills/travel-footprint-map/templates/trip_spec.schema.json) + GeoJSON 路线 + 独立 HTML/MapLibre 渲染器，方便后续无缝演进为 **Web 网页应用或微信小程序**。

---

## 支持的输入形式

### 1. 默认推荐：8 列行程表格（支持 `.xlsx` / `.csv` / `.tsv` / Markdown 表格）

直接下载模板填写：[Excel 模板](./skills/travel-footprint-map/templates/itinerary_template.xlsx) ｜ [中文 CSV 模板](./skills/travel-footprint-map/templates/itinerary_template_zh.csv) ｜ [English CSV](./skills/travel-footprint-map/templates/itinerary_template_en.csv)

| 行程名称 | 时间 | 天数 | 出发地 | 到达地 | 交通方式 | 车次/航班号 | 途经点 / 备注 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 阿尔卑斯铁道环线 | 2026-06-12 | Day 1 | 巴黎 | 苏黎世 | 高铁 | TGV 9211 | 07:22-11:26；经巴塞尔 |
| 阿尔卑斯铁道环线 | 2026-06-13 | Day 2 | 苏黎世 | 卢塞恩 | 铁路 | IR 75 | 09:04-09:45 |
| 阿尔卑斯铁道环线 | 2026-06-14 | Day 3 | 卢塞恩 | 因特拉肯 | 铁路 | PE | 10:06-11:55；金色山口快线 |
| 阿尔卑斯铁道环线 | 2026-06-14 | Day 3 | 因特拉肯 | 格林德瓦 | 铁路 | BOB | 往返；少女峰区域 |
| 阿尔卑斯铁道环线 | 2026-06-16 | Day 5 | | | | | 米兰停留 |
| 阿尔卑斯铁道环线 | 2026-06-18 | Day 7 | 尼斯(NCE) | 巴黎(ORY) | 飞机 | AF 7305 | 18:20-19:50 |

> **备注栏智能识别**：自动解析起止时刻（如 `07:22-11:26`）、往返标记（`往返` / `round trip`）、途经点（`经巴塞尔、施皮茨` / `via Basel` / `venlo, viersen`），空出发地/到达地行自动归并为停留备注，城市括号内三字码如 `尼斯(NCE)` 自动识别机场坐标。一张工作簿内也可存放多趟旅行，用 `--trip "行程名"` 指定出图。

### 2. 结构化 / 半结构化文字

直接粘贴备忘录、Notion / Obsidian 日程清单或 JSON / YAML，例如：
```text
2026年8月 青甘大环线
D1 北京首都飞兰州 CA1221 07:45-10:15，兰州租车开到武威
D2 武威 -> 张掖
D3 张掖 -> 嘉峪关 -> 敦煌
D5 敦煌翻阿尔金山经大柴旦到察尔汗盐湖
D6 察尔汗盐湖 -> 茶卡盐湖 -> 青海湖 -> 西宁飞回北京
```

### 3. 纯自然语言

> 「帮我画一张去年国庆的关西九州足迹图：10月1日上海浦东飞大阪，住了两天顺便往返京都和奈良，4号坐新干线去广岛，5号去福冈，7号飞回上海。」

### 4. 图片 / 截图输入

直接发送 **12306 订单、航旅纵横行程卡、DB Navigator、Trip.com、机票确认单、Excel 截图或手写行程照片**（需所用 Agent 支持多模态视觉），插件会自动识别班次、时间与站点并直接生成足迹图（同时自动忽略订单号、座位号等隐私字段）。

---

## 各平台安装方式

本仓库遵循开放 **Agent Skills (`SKILL.md`)** 标准，同时内置 Antigravity 与 Claude Code 插件清单：

### Google Antigravity
```bash
git clone https://github.com/hw717/travel-footprint-map.git ~/.gemini/config/plugins/travel-footprint-map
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
- **纯网页 / App 对话模式**：由于纯对话网页无法直接运行本地浏览器截图，可让 DeepSeek 将你的行程转换为符合 [`trip_spec.schema.json`](./skills/travel-footprint-map/templates/trip_spec.schema.json) 的 JSON，再在本地运行下方的单行命令即可出图。

### 纯命令行模式（无需任何 AI）
只需系统装有 **Python 3.8+** 和 **Chrome / Edge / Chromium**：
```bash
# 直接从 Excel / CSV / TSV / Markdown 表格生成 2x 高清 PNG + HTML + GeoJSON
python3 skills/travel-footprint-map/scripts/build_map.py itinerary.xlsx -o ./output

# 指定工作簿中的某一趟行程、主题与版式
python3 skills/travel-footprint-map/scripts/build_map.py trips.xlsx --trip "阿尔卑斯铁道环线" --theme editorial-nordic --layout landscape -o ./output

# 仅微调 TripSpec JSON 中的标签偏移并 3 秒内快速重绘（不重复请求路网）
python3 skills/travel-footprint-map/scripts/build_map.py ./output/阿尔卑斯铁道环线_spec.json --skip-fetch --routes ./output/阿尔卑斯铁道环线_routes.geojson -o ./output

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
├── plugin.json                        # Google Antigravity 插件清单
├── .claude-plugin/plugin.json         # Claude Code 插件清单
├── assets/logo.svg                    # 插件图标
├── examples/                          # 脱敏示例（横版阿尔卑斯 + 竖版青甘大环线）
└── skills/travel-footprint-map/
    ├── SKILL.md                       # 跨平台核心 Agent Skill 指令
    ├── scripts/                       # 100% Python 标准库制图引擎
    │   ├── build_map.py               # 端到端一键构建入口
    │   ├── parse_itinerary.py         # 零依赖 .xlsx/.csv/.tsv/.md 解析器 & 模板生成器
    │   ├── fetch_routes.py            # 全球地理编码 + 真实铁路/公路/航班路由抓取
    │   ├── render_map.py              # MapLibre GL + 防重叠 SVG 编辑级渲染器 + CDP 2x 截图
    │   └── check_env.py               # Python / 浏览器 / 网络自检
    ├── assets/
    │   ├── editorial_style.json       # 22 KB 精简编辑级 OpenFreeMap 矢量样式
    │   ├── themes.json                # 3 套低饱和度制图配色方案
    │   └── geo_context.json           # 离线全球参考城市、水域与矢量国旗数据包
    ├── templates/
    │   ├── trip_spec.schema.json      # 规范化 TripSpec JSON Schema（也是未来网页/小程序接口）
    │   ├── itinerary_template.xlsx    # 默认中英双语 Excel 模板
    │   ├── itinerary_template_zh.csv
    │   └── itinerary_template_en.csv
    └── references/
        ├── cartography-guide.md       # 视觉规范与标签/放大图微调手册
        ├── routing-guide.md           # 全球铁路/公路/航线路由策略说明
        └── input-examples.md          # 表格/文本/自然语言/截图多模态输入样例
```

---

## 下一步路线图

- [x] **Phase 1**：跨平台开源 AI Agent Skill（零依赖、多模态输入、全球真实路由、横/竖版自适应、自动局部放大图）
- [ ] **Phase 2**：基于同一套 `TripSpec` Schema 与 MapLibre+SVG 渲染内核，推出 **在线 Web 工具** 与 **微信小程序**（支持上传表格/截图、拖拽微调地名标签、一键导出高清大图）

## 致谢与数据版权

- 地图底图与路网数据来自 [OpenStreetMap](https://www.openstreetmap.org/copyright) 贡献者
- 矢量瓦片服务由 [OpenFreeMap](https://openfreemap.org/) / OpenMapTiles / Natural Earth 提供
- 铁路与公路路由使用 [Signal EU OSM](https://signal.eu.org/)、Overpass API 与 [OSRM](https://project-osrm.org/)
- 开源协议：MIT License
