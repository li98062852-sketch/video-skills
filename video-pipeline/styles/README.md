# 风格定义库（styles/）

> v5 · 2026-12-20 · 新增「style.json 机器接口」与「参考示例目录」：增量风格目录可含 `style.json`（video-style/1：layout/typography/animation/camera/rhythm/bindings，键精确匹配）与 `examples/`（manifest.json，schema=style-references/1，横竖 × 首/中/尾 PNG + 参考短片段 mp4 共 8 项）；制作端链路见 `../PIPELINE.md` §1.6 与 `../工具/风格执行.md`、`../工具/风格验收.md`。内置六套与旧五件包不变（legacy：无 style.json 参数不生效，缺口表写明，不拿默认参数冒充）。
> v4 · 2026-12-18 · 新增「增量风格目录协议」：styles/<slug>/ 五件套经审核收据校验可按名加载（六选一+已审核新增），内置六套定义与规则不变。
> v3 · 2026-12-12 · 证据卡片流新增素材登记表模板（evidence-card-flow-spec.md §7.3）。
> v2 · 2026-12-12 · 新增「证据卡片流」（evidence-card-flow，含双子模板 A/B 与完整拆解规范）。
> v1 · 2026-12-11 · 把 PIPELINE 风格库从「名字」固化为「定义」。
> 背景：同一名义风格两期执行视觉走样（纸墨 vs 炭黑），根因是库条目只存名字不存色板。本目录为每套风格锁定色板 token、字体、材质、卡型。

## 规则（PIPELINE 第 2 步交付定义硬闸）

1. 风格从本目录选定，**选定后必须引用对应定义文件**，`theme.ts` 从定义文件的 TOKENS/字体段落生成，**禁止自由发挥、禁止改色**。
2. 同一风格的每一次执行，画面观感必须可追溯到同一份定义文件。
3. 修改定义 = 修订本目录对应文件并在文件头部记版本与日期；未修订前不许偏离。
4. 库外自创风格：不许。新增风格 = 新增定义文件并让用户确认；v4 起支持**增量风格目录**（见下方「增量风格目录协议」），未过校验的目录不参与风格选择。
5. 增量风格选定后**先读完整包再动手**：规范完整/组件动效清单/style.json/技术实现规范.md 全读，落盘 `风格执行方案.md`（实质规则与禁用项逐条人工对照 + style.json 真实参数 + bindings 映射），不许只记 sha 就开工（见 `../PIPELINE.md` §1.6）。

## 文件清单

内置风格的参考文件用相对当前文档的 Markdown 链接，资源随技能分发。发布前在干净检出中从仓库根运行 `python3 scripts/manage.py plan`，核对六套定义、完整规范及资源。证据卡片流的 §9 自带原创示意图，原片档案仅用于研究复核。

| 文件 | 风格名 | 来源 |
|---|---|---|
| `yeli-ink-paper.md` | 纸墨 | 实际色板回填（已脱敏）；旧文件名 ink-paper 仍作迁移别名 |
| `yeli-ink-dark.md` | 炭黑 | 实际色板回填（已脱敏）；旧文件名 ink-dark 仍作迁移别名 |
| `a-black-boldcut.md` | A · 黑底大字快剪型 | 初始定义（原库只有名字），可经用户修订 |
| `b-cream-cards.md` | B · 奶油卡片动效型 | 初始定义（原库只有名字），可经用户修订 |
| `grid-black-ai.md` | 黑网格 · AI工具教程 | 初始定义（原库只有名字），可经用户修订 |
| `evidence-card-flow.md` | 证据卡片流（母模板 + 双子模板 A 单事件证据流 / B 流程成果流） | 2026-12-12 逐秒拆解规范回填，完整执行规范见 `evidence-card-flow-spec.md` |

## 每份定义文件的结构

1. **定位**：一句话画面特征 + 适合选题（PIPELINE 第 2 步风格六选一+已审核新增时直接引用）
2. **色板 TOKENS**：JSON，键与 `theme.ts` 的 `TOKENS` 一致（page/surface/field/text/muted/accent/border，可加扩展键）
3. **字体**：SERIF / SANS / MONO
4. **材质与纹理**
5. **排版与卡型规格**
6. **theme.ts 生成片段**：可直接粘贴，不需另写
7. **画幅适配**：文字安全区引用 PIPELINE §0.5 播放安全区标准，不重复定义

## 增量风格目录协议（v4 · 六选一+已审核新增）

- 新增风格以独立目录 `styles/<slug>/` 入库，五件套：`theme.json`（扁平七色串 page/surface/field/text/muted/accent/border，值为 #RRGGBB）、`规范简版.md`、`规范完整.md`、`组件动效清单.md`、`_registration.json`（审核收据：approved 严格 true、slug 与目录名一致、style_name、version、score 为 90–100 数字）。
- 收据缺失或未批准、演练收据（rehearsal 为真）、文件不完整或规范文件为空、坏数据（含 JSON 顶层 null）、与内置六套同名、软链目录一律**不加载**，且不影响其余风格；只做 JSON/文本读取与存在性检查，**不执行任何外部代码**。
- 加载入口（制作端）：`组件库/comp_lib/theme.py` 的 `list_styles()` 返回可加载全集（内置六套+通过校验的增量），`Theme(name="<slug>")` 与 `render_frame(..., theme="<slug>")` 按名读取并按七色渲染。
- 增量风格同样受上方规则 1–3 与六套共同底线约束；已有风格直接使用。新增风格可选用独立的 video-style-analysis 生成，制作端按本节协议验收。
- **style.json（v5 · 可选机器接口）**：增量风格目录可含 `style.json`，顶层 `schema: video-style/1` + `slug`（与目录名一致）+ `version`，参数组 `layout`（cardRadius/cardPadding/cardGap）、`typography`（titleSize/bodySize）、`animation`（enterDuration/exitDuration/staggerDelay/easing，easing 白名单 linear/easeOutCubic/easeInOutCubic）、`camera`（zoomScale 1–1.3/zoomDuration）、`rhythm`（minShotDuration/maxShotDuration/informationInterval）、可选 `bindings`（非空字符串→组件卡名映射，允许空对象）；时长秒、字号与布局为 1080p 逻辑 px；键集合精确匹配，缺/多必拦。制作端按 bindings 逐镜匹配组件卡（显式 component → bindings 最长命中 → keywords，全不命中报错）。
- **examples/（参考示例目录）**：`styles/<slug>/examples/manifest.json`（schema=style-references/1）登记 8 项参考：`items: [{side: landscape|portrait, role: opening|key|end|motion, file}]`，file 为相对 examples 目录的文件名；`风格验收.py` 按它对照成片，缺文件时报告给出补齐建议。
- **legacy 兼容**：无 style.json 的目录（内置六套与旧五件包）参数不生效，执行时以缺口表写明，**不许静默以默认参数假装完整新风格**。
