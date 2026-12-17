# video-pipeline · 视频制作全流程技能包（v3.2）

七阶段 16 步视频产线：策划 → 试片 → 制作 → 验收 → 归档。规则、硬闸与每步产物写在 `SKILL.md`（会话速查）与 `PIPELINE.md`（唯一真相源）。安装与依赖见 [INSTALL.md](INSTALL.md)，环境变量与配音路径见 [配音与预检.md](配音与预检.md)。

## 包里有什么

| 路径 | 作用 |
| --- | --- |
| `SKILL.md` | 会话技能速查（frontmatter `name: video-pipeline`）：7 阶段 16 步表、三步确认点、硬性要求 |
| `PIPELINE.md` | 唯一真相源：每步输入/产物/判据、坑位清单、返工范围口径（§1.5） |
| `verify.sh` | 交付前自动验收：`bash verify.sh <mp4> <总时长> <尾卡起点或空串> <WxH> <tts或self>` |
| `styles/` | 六套风格库：黑底大字快剪 / 奶油卡片动效 / 黑网格 AI 教程 / 纸墨 / 炭黑 / 证据卡片流 |
| `tools/` | 时间轴（plan/generate/check/merge…）、新片配音、增量渲染、视觉验收、环境预检、素材索引、旧片重配（`edge_tts_dub.py`、`voice_clone_srt.py`），契约见同名 `.md` |
| `components/` | 组件库 `comp_lib`：八种进度驱动动画组件（doc_split / vector_search / data_flow / subtitle / title_card / keyword_highlight / compare_card / zoom_pan）（预览图由 `preview/` 脚本运行时生成，不入库）+ examples |
| `配音与预检.md` | 环境变量约定、环境预检用法、新片配音与旧片重配两条路径 |
| `视觉规范模板.md` | 第 7 步双版试片前必须落盘成 `视觉规范.md` 的模板 |
| `test_verify.sh`、`test_dub.sh`、`tools/test_*.py`、`components/tests/selftest.py` | 流程回归自测；临时目录落 `remake/_selftest/`，不污染工程 |

## 快速上手

1. 把整个目录放进你的技能目录（见 `INSTALL.md`），之后说「做一条 XX 视频」，或直接按 `PIPELINE.md` 执行。
2. **开工先跑环境预检**：`python3 tools/环境预检.py --mode tts --log remake/<系列名>/env-check.log`（自录无旁白用 `--mode self`）。
3. 按 7 阶段 16 步走，**三步确认点不许跳**：①第 3 步口播时长校准 ②第 7 步双版试片 ③第 11 步低清预览（复杂片）。
4. 交付前跑 `bash verify.sh <mp4> <总时长> <尾卡起点或空串> <WxH> <tts或self>`，适用项全过；再写 `qa/auto-check.md`（含 `python3 tools/视觉验收.py` 横竖双版退出码 0）与 `qa/think-check.md`（逐镜视听知识复核）。

## 几条硬口径

- **双渠道默认**：B站横版 1920×1080/30fps + 抖音竖版 1080×1920/30fps，共享同一旁白与逐句时间戳；文字字幕落在播放安全区（`PIPELINE.md` §0.5）。
- **旁白**：默认 TTS 云健 `zh-CN-YunjianNeural`（语速 1.0）；也可自录（交付无旁白成片 + 逐句编号旁白稿）。**联网 TTS 合成必须先经用户明确授权**：`tools/新片配音.py` 默认离线只复用句缓存，缺失句逐条报缺并退出码 2，加 `--online` 才联网。
- **成片不加 BGM**：音轨只留旁白 + 音效，配乐另交 `bgm-清单.md`（3–5 首候选 + 适用段落）。
- **音频编码按探测走**：有 `aac_at` 用 `-c:a aac_at -b:a 256k`，没有则回退 `-c:a aac -b:a 320k -ac 2` 双声道；判据是实测 ≥250kbps / 48kHz，不达标即失败。
- **中间产物统一落 `remake/<系列名>/`**，交片后清空该子目录；工具自测落 `remake/_selftest/`。
- **成片只放 `product/<YYYY-MM-DD>-<系列标题>/`**，只放最终产物。

## 改流程

改 `PIPELINE.md` / `verify.sh` / `styles/` / `tools/` / `components/` 直接改本目录，并同步 `SKILL.md` 的对应条款、升版本号，然后跑：

```bash
bash test_verify.sh
python3 tools/test_timeline.py
cd components && python3 -B tests/selftest.py
```