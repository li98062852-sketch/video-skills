# video-pipeline · 视频产线技能（7 阶段 16 步）

> 版本：2026-12-20（v3.4.2）。内容单与风格绑定只做一次：第 2 步首次 `plan --style`（01 无风格行也接入已选风格）、第 8 步复用 `project.json` 不重跑；源稿变更重新确认后换新路径。v3.4.1 起 `工具/时间轴.py` 增 `styles` 列库与 `plan --style` 库校验写 `meta.style`，风格冲突/候选/库外一律报错不静默替换（PIPELINE.md §1.7）；v3.4 风格执行桥接见 §1.6。
> **本目录即产线根**：`SKILL.md`、`PIPELINE.md`、`工具/`、`组件库/`、`styles/`、验收脚本都在这一层，文档里的相对路径一律以本目录为根。

## 文件导览（按用途看）

| 想看什么 | 打开这个 | 说明 |
|---|---|---|
| **开工必读（会话入口）** | [SKILL.md](SKILL.md) | 一页速查：16 步表 + 硬性要求 + 导出规格 + 三个确认点 |
| **完整流程（最全）** | [PIPELINE.md](PIPELINE.md) | v3.4.2 主文档：7 阶段 16 步 + 硬闸 + 1.5 返工范围口径 + 0.7 逐帧/抽检验收口径 + 1.6 风格执行桥接 + 1.7 内容单衔接与风格行 |
| 交付前自动验收（五参数正式口径） | [verify.sh](verify.sh) | `bash verify.sh <mp4> <总时长> <尾卡起点或空串> <WxH> <tts或self>`；tts=音频硬闸全适用，self=无音轨音频项自动 SKIP；确无尾卡第 3 参数传空串占位 |
| 浏览器流程图（点节点看实现/来源/输入/输出/硬闸/提示词，16 步 + 风格库） | [video-pipeline.html](video-pipeline.html) | 静态页，双击打开即可 |
| 风格库：内置六套 + 已审核新增 | [styles/](styles/README.md) | 色板/字体/材质定义；增量目录可含 `style.json` 机器接口与 `examples/` 参考示例。选风格从 A 黑底大字快剪 / B 奶油卡片 / 黑网格 AI工具教程 / 纸墨 / 炭黑 / 证据卡片流 或收据校验通过的增量目录里挑，不许库外自创；选定增量风格先读完整包并落盘 `风格规则记录.md` |
| 时间轴工具与字段契约（Python 单源） | [工具/时间轴.py](工具/时间轴.py) · [工具/时间轴.md](工具/时间轴.md) | 九子命令 plan / styles / generate / check / merge / verify-docs / check-product / cache-key / affected；`styles` 列可加载风格（含拒绝原因），`plan` 可选 `--style <slug> [--styles-root <库>]` 库校验后写 `meta.style`；帧边界 round(t×fps) 左闭右开 |
| 可复用组件登记 | [组件库](组件库/README.md) | 组件名/参数/依赖场景/首次使用片；新组件在第 10 步开发后登记；增量风格逐镜匹配以 `组件库/registry/components.json` 为准（显式 component → bindings → keywords） |
| 中文卡/封面/音色工具脚本 | [工具/](工具/) | 新片配音.py（离线复用句缓存与本地音频，联网合成需授权 `--online`）· 环境预检.py · 增量渲染.py · 视觉验收.py · 风格执行.py · 风格验收.py · 风格场景.py · 素材索引.py · edge_tts_dub.py · edge_tts_samples.py · voice_clone_srt.py · make_covers.py |
| 模块说明（命令、环境变量与字段契约） | [配音与预检.md](配音与预检.md) · [工具/增量渲染.md](工具/增量渲染.md) · [工具/视觉验收.md](工具/视觉验收.md) · [工具/风格执行.md](工具/风格执行.md) · [工具/风格验收.md](工具/风格验收.md) | 配音/预检、增量渲染、像素级验收、增量风格执行与一致性验收 |
| 长片分段口径 | [分段制作规范.md](分段制作规范.md) · [视觉规范模板.md](视觉规范模板.md) | 超过单条时长的分段与合片规则；视觉规范模板复制到本期工程再填 |
| 依赖与安装细节 | [INSTALL.md](INSTALL.md) | 包结构、只读约定、系统依赖、自测清单 |

## 快速上手

从本目录试跑 [教学示例](工具/教学示例.json)。把输出目录改成自己的项目目录，避免覆盖已确认文稿。

```bash
python3 工具/时间轴.py generate 工具/教学示例.json --dir ../remake/_selftest/generated/demo
python3 工具/时间轴.py check 工具/教学示例.json --dir ../remake/_selftest/generated/demo
```

流程回归：`bash test_verify.sh`、`bash test_dub.sh`、`python3 工具/test_timeline.py`、`python3 工具/test_visual.py`、`python3 工具/test_incremental.py`、`cd 组件库 && python3 tests/selftest.py`。

只看风格库或绑定已有内容单时：

```bash
python3 工具/时间轴.py styles
python3 工具/时间轴.py plan <内容单.md> --out <项目>/remake/<系列名>/project.json --style a-black-boldcut
```

风格行写「待确认」且未拍板时不要加 `--style`（plan 旧用法照常可用）；冲突、候选、库外风格会直接报错，须先问用户（PIPELINE.md §1.7）。**绑定只做一次**：`project.json` 第 2 步首次生成，第 8 步复用、不重跑 plan；源稿变更重新确认后换新输出路径。增量风格第 2 步只落 `风格规则记录.md`，正式 plan/渲染须等分镜与时间轴就绪。

## 开工到交片（要点，细节看 PIPELINE.md）

1. **做一条新片**：读 [SKILL.md](SKILL.md) 或 [PIPELINE.md](PIPELINE.md)，按 7 阶段 16 步从第 1 步开始——先做内容事实核验（`fact-check.md`）与封面构思，再让用户完成交付定义（受众继承 + 从 [styles/](styles/README.md) 六套+已审核新增里选风格 + 旁白来源 tts/self + 时长 + CTA），第 3 步口播时长校准经用户确认（确认点①）后才进视觉阶段。已有确认内容单时先核验 01 风格行（`时间轴.py styles` 列库 → `plan --style` 绑定）。
2. **记住三件默认**：双渠道（B站横 1920×1080 + 抖音竖 1080×1920，30fps）、旁白音色云健 yunjian（tts 模式）、成片不加 BGM（只交 `bgm-清单.md`）。
3. **三个确认点**：①第 3 步口播时长校准 ②第 7 步双版试片（开场+核心动画+密集画面）③第 11 步低清预览（仅复杂片：≥8 分钟 / 证据卡片流 / 经历过结构返工）。
4. **交片前**：`bash verify.sh <mp4> <总时长> <尾卡起点或空串> <WxH> <tts或self>` 双版适用项全过（PASS/FAIL/SKIP），外加第 13 步 `qa/auto-check.md` 与第 14 步 `qa/think-check.md`（逐镜视听知识复核）。
5. **交片后**：按 PIPELINE §3 归档进 `product/<YYYY-MM-DD>-<系列标题>/`，落盘 `cache-manifest.md`（TTS 句缓存 + 渲染缓存 + 组件清单）；工程源默认保留、删除须经用户确认；新经验回写 PIPELINE.md。
6. **改流程**：改本目录对应文件（PIPELINE.md / verify.sh / styles / video-pipeline.html / 工具脚本 / SKILL.md）并升版本号；`tools`、`components` 只是兼容旧路径的相对符号链接，实际文件在 `工具/`、`组件库/`。

## 目录结构

```
video-pipeline/
├── SKILL.md  PIPELINE.md  INSTALL.md  README.md
├── 配音与预检.md  分段制作规范.md  视觉规范模板.md
├── verify.sh  test_verify.sh  test_dub.sh  video-pipeline.html
├── 工具/            # 时间轴、配音、预检、增量渲染、视觉验收、风格执行/验收、素材索引（说明见同名 .md）
├── 组件库/          # comp_lib 组件库、registry/components.json、preview/ 对照图生成、tests/ 自测、examples/
├── styles/          # 风格库：六套内置 + 增量风格目录协议
├── tools -> 工具      # 兼容旧路径的相对符号链接
└── components -> 组件库
```

## 只读约定

技能目录视为只读安装区：成片、日志、缓存、素材登记都写使用者项目目录（成片进 `product/<日期-系列标题>/`，中间产物进 `remake/`，自测进 `remake/_selftest/`）。唯一例外是新组件登记默认写 `组件库/registry/`（`assets.jsonl` 按需创建，可用 `VP_COMPONENT_ASSETS` 分流到项目内文件）。
