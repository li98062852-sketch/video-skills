# 组件库（进度驱动动画绘制组件）

v1.1 · 2026-12-17（升级 v3.1 · 复审问题 5）· 基于 `styles/` 色板、`视觉规范模板.md` 与本地 Pillow 实现。
八种可复用组件：**doc_split 文档切分 / vector_search 向量空间检索 / data_flow 数据流 /
subtitle 字幕（同句固定）/ title_card 标题章节 / keyword_highlight 关键词高亮 /
compare_card 对比卡片 / zoom_pan 局部推拉**。
外部数据驱动、主题色外部注入、progress 进度驱动，横竖独立布局，支持 1080P 与原生 4K。

- 运行环境：`/usr/bin/python3`（本机 Pillow 11.3.0），无网络、无额外依赖。
- 坐标体系：布局与字号一律写 1080P 逻辑像素，4K 由 scale=2 等比放大（无中间档位）。
- 安全区：横屏 左4.7/上17.6/右4.7/下11.1%，竖屏 左5.5/上14/右17.9/下22.8%（Agents.md 实测值）；
  1080P 字幕底边竖 y≤1482、横 y≤959，4K 等比。所有绘制 bbox 可经 `ctx.bounds` 取出自测。
- 字体跨平台：环境变量 `VP_FONT_FILE` 指定字体文件优先；未设置时按 macOS / Windows / Linux
  常见中文字体路径自动探测（`comp_lib/fonts.py`）；全部缺失报 `FontNotFoundError`。
  字体文件内容哈希参与缓存键（见下），换字体自动失效旧缓存。

## 目录

```
组件库/
├── comp_lib/                 # 核心包
│   ├── theme.py              # 主题 tokens（内置 6 套预设 = styles/ 全部定义，禁止库外自创）
│   ├── canvas.py             # Geo：画幅/分辨率/安全区几何
│   ├── fonts.py              # 字体解析（VP_FONT_FILE 优先 + 跨平台中文字体探测，缺失报错）
│   ├── easing.py             # S 型缓动（视觉规范 §7）
│   ├── drawing.py            # Ctx：逻辑坐标绘制 + bbox 记录 + 折行/量宽
│   ├── cache.py              # 帧缓存键（含字体内容哈希）与存取
│   ├── render.py             # render_frame / render_frames / CLI
│   └── components/           # base + 八组件 + 注册表
├── examples/                 # 最小示例（Python 3 个 + data/*.json 供 CLI）
├── tests/selftest.py         # 自测：安全区 / 动画变化 / 缓存增量复用 / 字体解析 / 字幕静态一致（8 组件）
├── preview/make_preview.py   # 双版三组件对照预览（原有）
├── preview/make_preview_new.py # 双版新增五组件对照预览
├── 预览/                     # 对照图输出目录（跑 preview/ 脚本按需生成，不随仓库分发）
└── tmp/                      # 运行产物：cache/ 帧缓存、keyframes/ 自测关键帧
```

另见 `../工具/素材索引.py`：跨项目本地素材与组件索引（命令见下文「素材索引」）。

## 调用方式

### Python API（推荐）

```python
import json
from comp_lib import render_frame, render_frames

data = json.loads(open("examples/data/doc_split.json").read())   # 外部数据

# 单帧（默认主题 a-black-boldcut）
png = render_frame("doc_split", data, aspect="h", resolution="1080p", progress=0.8)

# 多帧 + 指定 styles 预设主题 + 缓存统计
res = render_frames("subtitle", data, theme="grid-black-ai", aspect="v",
                    resolution="4k", progress_list=(0.2, 0.5, 0.9))
print(res["paths"], res["hits"], res["misses"])

# 自定义主题（键：page/surface/field/text/muted/accent/border）
from comp_lib import Theme
render_frame("data_flow", data, theme=Theme(name="自定义", tokens={...}))

# 字体：默认自动探测；也可显式指定
#   export VP_FONT_FILE=/path/to/中文字体.ttf   （然后正常调用即可）
```

### CLI

```bash
cd 组件库
/usr/bin/python3 -m comp_lib.render \
  --component doc_split --data examples/data/doc_split.json \
  --theme grid-black-ai --aspect v --resolution 4k --frames 0.3,0.9
```

## 布局（横竖独立）

| 组件 | 横版 | 竖版 | 相位（progress） |
|---|---|---|---|
| doc_split 文档切分 | 文档卡在左，chunk 网格在右（≤3 列） | 文档卡在上，chunk 网格在下（≤2 列） | 0–0.15 文档入场 → 0.15–0.35 切分线 → 0.25–0.85 chunk 交错飞出 |
| vector_search 向量空间检索 | 标题+查询条占顶部 130 逻辑px，下方散点区 | 顶部 110 逻辑px，下方散点区 | 0.05–0.35 散点 → 0.3–0.42 查询条 → 0.5–0.88 搜索环 → 0.7–0.88 命中连线 → 0.86–0.95 命中高亮 |
| data_flow 数据流 | 节点卡 216×74，连线灰带方向箭头、单数据包 accent | 节点卡 200×72，流程沿上→下推进（坐标按 (y,x) 重映射），带方向箭头 | 0.05–0.4 节点交错 → 0.3–0.5 连线生长 → 0.55–0.9 数据包沿路径 → 0.85–0.95 终点高亮 |
| subtitle 字幕 | 居中胶囊贴安全区下缘，字号 37（规范上限内） | 同横版，字号 32，底边 ≤1482 | 无任何动效：`index` 指定句（实测句选择）或按 progress 均分选句；**同句任意 progress 帧像素完全一致** |
| title_card 标题/章节 | 章节号(accent mono) + 标题 + 下划线居中 | 字号与下划线按安全区宽收缩 | 0.05–0.28 上移淡入 → 0.30–0.50 下划线生长 → 0.42–0.58 副标题 → 静止 |
| keyword_highlight 关键词高亮 | 整段折行居中，关键词 accent 胶囊 | 同横版（自动缩字号防超高） | 0.05–0.30 全文淡入 → 0.35 起关键词按出现顺序逐个高亮（各 0.12 窗口） |
| compare_card 对比卡片 | 两卡左右 + 中间 VS 徽标 | 两卡上下 | 0.05–0.25 左卡 → 0.18–0.38 右卡 → 0.40–0.52 VS → 0.50–0.80 要点交错 → 0.85–0.95 胜出侧 accent 描边 |
| zoom_pan 局部推拉 | 场景框 + 取景框在右下 | 场景框 + 取景框居中下 | 0.05–0.25 场景元素 → 0.20–0.32 焦点标记 → 0.25–0.40 取景框弹出 → 0.40–0.65 推近到目标倍率 |

语义遵循视觉规范 §5：同一时刻全片只允许一条 accent 数据流（vector_search 命中连线、data_flow 数据包各只有一条）；
accent 静态强调（编号徽标/关键词胶囊/胜出描边/取景框）不属于数据流。

## 数据契约（外部数据接入）

```jsonc
// doc_split.json
{ "title": "长文档", "chunks": [{"label": "块 1 · 概念", "text": "摘要"}, ...] }

// vector_search.json   x/y 为绘图区比例 0..1；hit 可选，缺省按比例坐标自动选距查询点最近者（比例空间与画幅无关 → 双版同一语义）
{ "query": "打车费能报吗？", "title": "可选",
  "points": [{"label": "打车报销", "x": 0.55, "y": 0.55}, ...], "hit": "可选" }

// data_flow.json       x/y 为安全区内比例 0..1；path 可选，缺省按边链路推导
{ "nodes": [{"id": "in", "label": "输入", "x": 0.1, "y": 0.5}, ...],
  "edges": [["in", "chunk"], ...], "path": ["in", "chunk", ...] }

// subtitle.json        实测句选择："index"（0 基句号）优先，任意 progress 显示同一句；
//                       未传 index 时按 progress 均分（0.25 → 第 2 句句首）
{ "sentences": ["第一句", "第二句", ...], "index": 1 }

// title_card.json      chapter/subtitle 可选
{ "chapter": "02", "title": "章节标题", "subtitle": "可选" }

// keyword_highlight.json   keywords 按 text 中的出现顺序逐个高亮
{ "text": "正文内容", "keywords": ["词1", "词2"] }

// compare_card.json    highlight 可选："left" / "right"（高亮侧 accent 描边）
{ "left":  {"label": "旧方式", "points": ["要点", ...]},
  "right": {"label": "新方式", "points": ["要点", ...]}, "highlight": "right" }

// zoom_pan.json        elements x/y 为场景比例 0..1；zoom ≥1 缺省 2.0
{ "elements": [{"label": "金额栏", "x": 0.72, "y": 0.35}, ...],
  "focus": {"x": 0.72, "y": 0.35}, "zoom": 2.4 }
```

缺必填键或引用不存在节点/命中时直接抛 `ValueError`，不静默出图。

## 字体（跨平台）

解析顺序（`comp_lib/fonts.py`）：

1. 环境变量 `VP_FONT_FILE=字体文件路径`（优先；文件缺失或不可加载直接报错）；
2. 未设置时按平台探测：macOS（Hiragino/PingFang/STHeiti/Arial Unicode/Songti）、
   Windows（微软雅黑/黑体/宋体）、Linux（Noto CJK/WenQuanYi）；
3. 等宽字体（mono）缺失时回退中文字体；全部不可用 → `FontNotFoundError`，
   报错信息列出已尝试路径与设置 `VP_FONT_FILE` 的方法。

预览脚本（`preview/*.py`）与组件绘制共用同一套字体解析，不再限定 macOS。

## 缓存与增量复用（tmp/cache/）

帧缓存键 = sha256(库版本 + **字体内容哈希(中文+等宽)** + 组件名 + **组件版本** + 数据 + 主题 tokens + 画幅像素尺寸 + 进度)。

- **全部相同** → 直接复用已渲染 PNG（同进程与跨进程都命中，`hits` 计数）。
- **内容变化**（data 任一字段）、**主题变化**（任一 token）、**画幅变化**（aspect/resolution）、
  **组件版本变化**（改绘制代码必须升 `VERSION`）、**库版本变化**、**字体变化**（VP_FONT_FILE 换字体或环境默认字体不同）
  → 新键重新渲染，旧键保留可回溯。
- 修改组件绘制代码后忘升 VERSION 会拿到旧缓存——这是设计行为，改代码务必同步升版本。

## 素材索引（../工具/素材索引.py）

跨项目本地素材与组件索引：登记根路径/相对路径/用途/来源/sha256，按关键词查找；无联网；
只扫描命令行**显式给定**的根目录（**一次可给多个根，跨项目建合一索引、跨根搜索**）；
自动跳过隐藏文件与缓存目录（tmp/cache/.git/__pycache__/node_modules/.out 等）、**软链接**（文件与目录都不跟随）、
**索引文件自身**（含 `--index` 自定义路径，按解析后绝对路径匹配）；
sha256 全局去重（跨根同内容只登记首次出现的一份）；重复执行 build = 增量更新（内容变更更新、文件消失移除、新文件登记）；
索引格式 version 2（条目标注所属根，旧 version 1 单根索引可读）。

```bash
# 生成/增量更新索引（索引默认写到第一个根下的 素材索引.json，--index 可另指定；可一次给多个根）
/usr/bin/python3 -B "工具/素材索引.py" build <根目录1> [<根目录2> ...]
# 可选：用 JSON 覆盖条目的用途/来源：--meta 用途.json，格式 {"相对路径": {"purpose": "...", "source": "..."}}

# 按关键词查找（匹配 名称/相对路径/用途/来源/根路径，不区分大小写，跨根合并；--kind 可过滤类型）
/usr/bin/python3 "工具/素材索引.py" search 关键词 [--index <索引.json>] [--kind 组件]

# 列出全部登记
/usr/bin/python3 "工具/素材索引.py" list [--index <索引.json>]

# 独立自测（增删改查/去重/跳过隐藏与缓存，临时目录自建自清）
/usr/bin/python3 "工具/test_素材索引.py"
```

组件识别：扫描范围内路径含 `comp_lib/components` 的 `.py` 登记为「组件」，用途取模块 docstring 首行。

## 自测与预览

```bash
cd 组件库
/usr/bin/python3 -B tests/selftest.py     # 8 组件：① 安全区（8 组件 × 横竖 × 1080P/4K 全 bbox 越界检查）
                                          # ② 动画变化（t=0.25 vs t=0.75 变化像素占比）
                                          # ③ 缓存复用（同键命中 + 内容/主题/画幅/版本/字体变化失效）
                                          # ④ 字体解析（VP_FONT_FILE 优先级 / 无候选报错 / 字体入缓存键）
                                          # ⑤ 字幕静态一致（同句不同帧像素 diff=0 / index 句选择 / 字号上限）
/usr/bin/python3 preview/make_preview.py      # 预览/双版三组件对照.png（横竖两行 × 三组件，t=0.85）
/usr/bin/python3 preview/make_preview_new.py  # 预览/新增五组件对照.png（横竖两行 × 五组件，t=0.85）
/usr/bin/python3 examples/example_doc_split.py       # 三个最小示例
```

自测关键帧运行时生成于 `tmp/keyframes/`（8 组件 × 横竖 × t=0.85，1080P）；正式保留物仅 `预览/` 两张对照图，其余缓存可随时清理重生成。

## 复用：新增组件

1. `comp_lib/components/` 下新建文件，继承 `base.Component`，设 `NAME` / `VERSION`，实现 `draw(ctx, data, progress)`；
2. 只用 `ctx.rect/line/dot/ring/text/text_fit/text_width/wrap`（逻辑坐标，自动缩放与 bbox 记录）与 `theme.c()` 取色，不新增语义色；
3. 字体一律走 `ctx`（内部经 `comp_lib/fonts.py`），不要直接 `ImageFont.truetype` 硬编码路径；
4. 登记进 `components/__init__.py` 的 `REGISTRY`，补一条 README 布局表与数据契约，并在 `examples/data/` 放同名词示例。
