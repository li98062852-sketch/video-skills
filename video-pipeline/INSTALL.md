# video-pipeline 安装与使用说明

## 包结构（扁平布局：本目录即产线根）
- `SKILL.md`：会话技能入口，开工先读（七阶段十六步速查与硬闸）。
- `PIPELINE.md`：唯一主文档，每步输入 / 产物 / 判据与返工范围口径；`README.md` 是文件导览。
- `工具/`：命令行工具（时间轴、配音、环境预检、增量渲染、视觉验收、风格执行/验收、素材索引），字段契约见同名 `.md`。
- `组件库/`：可复用组件与登记表 `registry/components.json`，`comp_lib` 为绘制/主题/字体等基础库。
- `styles/`：内置六套风格规范 + 增量风格目录协议。
- `verify.sh`：交付前五参数验收；`分段制作规范.md`：长片分段口径；`视觉规范模板.md`：视觉规范模板。
- `video-pipeline.html`：浏览器流程图（双击打开）。
- `tools` → `工具`、`components` → `组件库`：仅为兼容旧路径保留的相对符号链接，实际文件在上述中文目录。

## 定位约定
1. **只读资源**：本包视为只读技能资源（内置六套规范与组件库随包分发，不就地修改、不覆盖）。
2. **产物与登记写使用者项目目录**：成片只放项目 `product/<日期-系列标题>/`；中间产物、自测落 `remake/`（含 `remake/_selftest/`）；
   素材登记表、素材索引、cache-manifest 均写使用者项目目录。唯一例外：新组件登记默认写包内 `组件库/registry/`
   （`assets.jsonl` 会按需创建；可设环境变量 `VP_COMPONENT_ASSETS` 指向项目内文件分流）。
3. **跨目录运行**：命令相对本包定位（如 `python3 <包>/工具/时间轴.py`），不绑定特定工作台或工作根。
4. **Python 子进程**：包内工具统一用 `sys.executable` 派生，跟随调用方解释器。

## 系统依赖
- python3 ≥ 3.8 + Pillow：渲染、字卡、视觉验收（macOS 常见为 /usr/bin/python3，Linux 视发行版）。
- ffmpeg + ffprobe（含 libx264）：增量渲染、verify.sh 交付验收。
- edge_tts：仅 TTS 配音需要；离线模式只复用句缓存，联网合成必须用户明确授权（`--online`）。
- 中文字体：设 `VP_FONT_FILE` 指向 .ttf/.ttc/.otf，或依赖组件库 `comp_lib/fonts.py` 平台自动探测。
不引入以上之外的第三方依赖。

## 自测
建议在可写的独立副本中运行。以下测试使用自建测试数据或包内示例。
`组件库/tests/selftest.py`、`工具/test_timeline.py`、`工具/test_visual.py`、`工具/test_incremental.py`、
`工具/test_素材索引.py`、`test_dub.sh`、`test_verify.sh`。

历史回归资料不随包公开。时间轴测试缺少 RAG_SOURCE 或 STYLE_FIXTURE_ROOT 时会跳过对应项。工具/test_style_exec.py 和工具/test_style_qa.py 是可选的历史联调测试，运行前须另备测试数据。常规出片不需要这些测试文件，可按《工具/增量渲染.md》的示例独立验收。
