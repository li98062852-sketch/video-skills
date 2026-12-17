---
name: video-pipeline
description: 制作或修改视频、分镜、配音、封面及横竖版成片时使用。按七阶段十六步完成策划、试片、制作、验收与归档。
---

# 视频制作产线 · 会话技能速查（v3.2 · 7 阶段 16 步）

任何视频任务（做片/改片/配音/封面/成片）开工先读本速查；细节与完整硬闸看 `PIPELINE.md`（唯一真相源）。工具文档：`tools/时间轴.py`（Python 单源时间轴工具，八子命令 plan/generate/check/merge/verify-docs/check-product/cache-key/affected，plan→merge 支撑「内容单→配音→时间轴」链路）、`tools/新片配音.py`（project.json 离线只复用句缓存/本地逐句音频、不联网不合成；联网合成需用户明确授权 `--online`；句 hash 缓存）、`tools/增量渲染.py`（timeline+scene.py 双版逐镜增量渲染，附逐帧 boxes jsonl）与 `tools/视觉验收.py`（timeline+boxes 像素级机械验收）、`tools/环境预检.py`（第 3 步前首跑、第 6 步按需复检）；命令与字段契约见 `tools/时间轴.md`、`tools/增量渲染.md`、`tools/视觉验收.md`、`配音与预检.md`。

## 硬性要求

1. **按 7 阶段 16 步顺序执行**，不跳步、不合并、不先出片后补定义。三步确认点缺一不可：**①第 3 步口播时长校准 ②第 7 步双版试片 ③第 11 步低清预览（仅复杂片必确认）**。
2. **双渠道是默认**：B站横版 1920×1080/30fps + 抖音竖版 1080×1920/30fps，共享同一旁白与逐句时间戳；画幅只有 1080P（默认）与 4K（横 3840×2160 / 竖 2160×3840，按需）两档；文字必须落在播放安全区（横 左4.7/上17.6/右4.7/下11.1，竖 左5.5/上14/右17.9/下22.8；1080P 字幕底边横 y≤959 / 竖 y≤1482，Y 轴向下，4K 等比）。**第 4/5 步是两步不许合并**：结构先进 `structure.md` 定死（剪辑思维六条 + 每镜功能标签 ≤12 字），第 5 步只把它落成可视化语义分镜（理解→目标→初态→触发→变化→结果，横竖独立布局）。
3. **第 2 步先问再做**：受众继承（沿用项/变更项逐项确认）、风格六选一（黑底大字快剪 / 奶油卡片 / 黑网格 AI工具教程 / 纸墨 / 炭黑 / 证据卡片流）、旁白来源二选一（A · TTS 云健 yunjian 默认 / B · 用户自录 self，只交无旁白成片 + 逐句编号旁白稿）、目标时长、CTA——缺项就停；TTS 联网合成需用户明确授权（缺句时 tools/新片配音.py 默认离线报缺，经授权才加 --online）。**成片不加 BGM**，配乐只交 `bgm-清单.md`。**第 1 步内容事实核验先行**：fact-check.md 落盘、封面构思 ≥2 方向。**进第 3 步前先跑环境预检**（`python3 tools/环境预检.py --mode tts|self --log env-check.log`，第 6 步按需复检）；**第 3 步口播时长校准**：3.8 字/秒 + 停顿四档 → `voice-calibration.md` → 确认点①。
4. **每步必须落盘产物**：fact-check.md、BRIEF.md、voice-calibration.md、structure.md、storyboard.md、env-check.log、pilot.mp4、旁白稿、timeline.json 精确版、视觉规范.md、preview-low、成片、qa/auto-check.md、qa/think-check.md、封面、metadata.md、cache-manifest.md。没有产物 = 这一步没做。
5. **交付前必须跑**：`bash verify.sh <mp4> <总时长> <尾卡起点|空串> <WxH> <tts|self>` —— **正式口径五参数**（旧四参调用仅限探查），输出 PASS/FAIL/SKIP，适用项全过才算完成；tts = TTS 交付音频硬闸全适用（实测 ≥250kbps/48kHz、音流≈总时长、RMS≤1dB），self = 自录无音轨、音频项自动 SKIP 并写明。**横竖正式交付五个参数都传**，确无尾卡第 3 参数传空串 `""`。外加第 13 步 qa/auto-check.md（逐帧/抽检口径跑全 + tools/视觉验收.py 横竖双版退出码 0）与第 14 步 qa/think-check.md（逐镜视听知识复核，只对账不改结构）。
6. **环境假设先自检（第 3 步前首跑、第 6 步按需复检）**：优先跑 `python3 tools/环境预检.py --mode tts|self --log env-check.log`（python≥3.8 / ffmpeg / ffprobe / Pillow / 字体 VP_FONT_FILE / 音频编码探测（aac_at 256k，无则原生 aac 320k 双声道）实测 ≥250kbps+48kHz / edge_tts，用不到 `--skip`）；中文字卡用 Pillow 出 PNG（不依赖 ffmpeg drawtext）；edge_tts 要装在你调用的 python 上（预检会报缺口，也可用 `EDGE_TTS_PYTHON` 指定）；只检本片用到的能力，用不到的不冒充检过，结果落盘 env-check.log。
7. **返工按 §1.5 口径**：字幕超界只修受影响版；单句变更重算受影响镜头与双版对应点（重走 8→9→12）；结构级变更退第 4 步同步第 5 步（重走 9→12）；任何返工后重跑 verify 全参数 + 第 13/14 步。
8. **独立执行**。由当前会话独立执行，默认串行。只使用本会话可用且获授权的工具，不向其他应用派工。缺少能力时说明影响，继续能做的步骤，未验证的结果不得标为通过。

## 十六步速查表

| 步 | 阶段 | 名称 | 硬/软 | 核心产物 | 关键硬闸 |
|---|---|---|---|---|---|
| 1 | ①策划 | 内容事实核验与封面构思 | 硬 | fact-check.md | 论断 100% 有结论；封面构思 ≥2 方向；AI 幻觉自查 |
| 2 | ①策划 | 交付定义 | 硬 | BRIEF.md | 受众继承+风格六选一+旁白 tts\|self+CTA 八项逐项确认，缺项就停 |
| 3 | ①策划 | 口播时长校准 **确认点①** | 硬 | voice-calibration.md | 样音实测；3.8 字/秒基准+停顿四档；用户确认后才进视觉 |
| 4 | ②视觉 | 结构 | 硬 | structure.md | 剪辑思维六条硬闸；功能标签 ≤12 字只写结构功能 |
| 5 | ②视觉 | 可视化语义分镜 | 硬 | storyboard.md | 语义六要素；横竖独立布局；估时秒数不定帧；画面可追溯功能标签 |
| 6 | ②视觉 | 素材组件复用与按需预检 | 硬 | env-check.log | 无断连卡；组件复用清单；第 3 步前已首跑、本步按需复检；本片用到的能力不许 SKIP |
| 7 | ③试片 | 双版试片 **确认点②** | 硬 | pilot.mp4 双版 | 覆盖开场/核心动画/密集画面三类；真实句长；用户确认；回写视觉规范.md |
| 8 | ④制作 | 全片配音 | 硬 | project.json + 句缓存 + sentences.json/voice_track | 内容单先 plan（句ID+源哈希，补 meta/shots）；新片配音.py 离线只复用句缓存/本地逐句音频（联网合成需用户明确授权 --online）；音色锁定；句 hash 缓存改句不重录；复用确认段 |
| 9 | ④制作 | 真实时间轴精确分镜 | 硬 | timeline.json（源）+ generated/ 五件 | merge 回填实测（ID/文字不符拒绝写盘；tts=measured）；帧边界 round(t×fps) 左闭右开禁逐镜 ceil；单向生成到 generated/ 禁反向；check 0 错误 + 交付 --approved 原稿比对 |
| 10 | ④制作 | 组件开发与场景 | 硬 | scene-*.tsx | 视觉规范闸先行；13 条场景硬闸（≤120 行/冒烟/终态帧/无旧段号…）；新组件登记 cache-manifest.md；帧区间只消费 generated/ |
| 11 | ④制作 | 双版全片低清预览 **复杂片确认点③** | 软 | preview-low | 自检 0 红；复杂片（超过 8 分钟/证据卡片流/经历过结构返工）必须用户确认 |
| 12 | ⑤渲染 | 高清渲染与尾卡封装 | 硬 | 成片双版 + 逐帧 boxes jsonl | 增量渲染.py（timeline+scene.py 双版增量）；CRF18+aac_at 256k/48k+bt709 三标签+faststart；尾卡 RMS≤1dB；无 BGM；verify 初验 |
| 13 | ⑥验收 | 技术内容自动验收 | 硬 | qa/auto-check.md + qa/视觉验收-*.json | verify 五参数双版全 PASS；视觉验收.py 横竖退出码 0；逐帧项+抽检项按 §0.7 跑全 |
| 14 | ⑥验收 | 逐镜视听知识复核 | 硬 | qa/think-check.md | 视觉/听觉/知识三问逐镜全覆盖；知识问以 fact-check.md 为基准 |
| 15 | ⑦发布 | 封面与元数据 | 软 | cover×2+metadata.md | 回看第 1 步构思；手动选帧非首帧；volumedetect 实测写音轨口径 |
| 16 | ⑦发布 | 归档沉淀 | 软 | cache-manifest.md | product/ 齐全；工程源默认保留（删需用户确认）；缓存登记；经验回写 |

## 剪辑思维六条（第 4 步进 structure.md）

1. **片形与刺激点**：短片三段式 / 长片时钟点位，刺激点写进结构；2. **切镜频率曲线**：段落级目标镜长，不许一句到底；3. **预期阶梯**：每段给观众一层新预期；4. **镜头时长以读懂画面与操作为准**；5. **每镜功能标签 ≤12 字**：只写结构功能（钩子/概念引入/证据/转折/递进/收束/CTA）不写画面，第 5 步每镜画面必须可追溯；6. **回放自检**：三问回放（15s 走不走/预期递进/曲线支撑片形）。

## 导出规格（第 12 步）

| 项 | 口径 |
|---|---|
| 帧率/画幅 | 30fps；1080P 横 1920×1080 竖 1080×1920（默认）；4K 按需 |
| 编码 | CRF 18 恒定质量；音频探测：aac_at → 256k，无 aac_at 回退原生 aac 320k 双声道；48kHz、实测 ≥250k 硬闸；bt709 三标签（colorspace+colortransfer+colorprimaries）；+faststart |
| 拼接 | 视频/音频分开拼再 mux；音频补长用 apad（tpad 只适用视频流）；多段合龙 = concat filter + 重编码（配方见 PIPELINE §1 第 12 步） |
| 音轨 | 旁白 + 音效，无 BGM；self 自录 = 导出无音轨 + 逐句编号旁白稿 |
| 尾卡 | RMS 与正片差 ≤1dB；文字落底部安全区；无尾卡 verify 第 3 参数传空串 |

## 交付目录（product/）

- `product/<YYYY-MM-DD>-<系列标题>/`：两版成片、两版封面、字幕 srt、内容单、口播稿、素材登记表、发布元数据、README、bgm-清单.md。
- 工程源默认保留在工程目录（删除前必须用户逐项确认）：structure.md、storyboard.md、scene-*.tsx、timeline.json、voice.script.md、BRIEF.md、fact-check.md、视觉规范.md、cache-manifest.md。
- 所有中间产物统一落 `remake/<系列名>/`（含 env-check.log、project.json、generated/、试片、预览、缓存、QA 日志），交片后清空该子目录；工具自测落 `remake/_selftest/`。

## 绝对不要

1. 不许跳步、合并第 4/5 步、先出片后补定义；确认点①②③缺一不可（③仅复杂片）。
2. 不许给成片加 BGM；不许 `concat -c copy` 拼视频（截断音频）；不许两版成片文案/时间点/尾卡不一致。
3. 不许用原生 aac 导 192k 冒充达标；不许只打 `-colorspace bt709` 就当色彩三标签打全。
4. 不许未告知用户就用 AI 生图 401 硬凑封面；不许凭印象写音轨口径（volumedetect 实测）。
5. 不许把旧四参 verify.sh 当正式交付口径；不许把第 5 步估时秒数或逐镜 ceil 当渲染依据（帧边界只认第 9 步时间轴工具 round(t×fps) 左闭右开推导）。
6. 不许工程内已有可复用组件还重复造轮（开工盘 cache-manifest.md 登记）；帧边界不许脱离 tools/时间轴.py 单源另写一套推导。
7. 成片按实际媒体参数验收，不凭导出设置判定通过。
8. 不许没有产物就声称步骤完成；不许把中间产物留在 product/ 里交付。
9. 不许越过确认点①②③直接推进；不许用户确认前换风格/换音色。
10. 不许改口径只改一处——PIPELINE.md / 本速查 / Agents 条款 / HTML 必须同步，改流程先升版本号。
11. 不许缺句时不经用户明确授权就 `--online` 联网传稿配音。
