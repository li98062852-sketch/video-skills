# 安装说明 · video-pipeline 技能包 v3.2

## 1. 依赖

| 依赖 | 用途 | 自检 |
| --- | --- | --- |
| ffmpeg + ffprobe（带 libx264） | 合成、转码、验收探测 | `ffmpeg -version`、`ffprobe -version` |
| python3 ≥ 3.8 | 全部工具与组件库 | `python3 --version` |
| Pillow（装在你调用的那个 python3 上） | 中文字卡、封面、组件库渲染 | `python3 -c "import PIL, sys; print(PIL.__version__, sys.executable)"` |
| edge-tts（仅 TTS 旁白路径） | `tools/新片配音.py --online` 合成 | `python3 -c "import edge_tts"`；也可用 `EDGE_TTS_PYTHON` 指定解释器 |
| bash | `verify.sh` 与两个自测脚本 | Windows 用 Git Bash 或 WSL |

可选：`VP_FONT_FILE` 指定中文字体文件（不设时按 macOS / Windows / Linux 候选自动探测，`components/comp_lib/fonts.py` 内置候选）；`GPT_SOVITS_CONFIG` / `GPT_SOVITS_API` 仅在走 GPT-SoVITS 音色克隆时才需要。

Linux 注意：`aac_at` 是 macOS 版 ffmpeg 独有编码器；缺失时环境预检会探测本机编码器并回退 `-c:a aac -b:a 320k -ac 2` 双声道，交付判据仍是实测 ≥250kbps / 48kHz。

## 2. 放哪里

| 使用方式 | 放哪 |
| --- | --- |
| Claude Code / Codex / 通用 agents 技能目录 | `~/.claude/skills/`、`~/.codex/skills/` 或项目内 `.skills/` |
| DeepSeek Harness（DSH） | `~/.dsh/skills/video-pipeline/`（目录名即技能名，frontmatter 已写 `name: video-pipeline`） |
| 手工挂载 | 任意目录整体复制；会话里读 `SKILL.md` 或按 `PIPELINE.md` 执行 |

放在别处也行：所有引用都是相对路径，整个文件夹一起搬即可。

## 3. 安装后第一件事

```bash
cd video-pipeline
python3 tools/环境预检.py --mode tts --log env-check.log   # 自录片用 --mode self
```

逐项打印 PASS / FAIL / SKIP，适用项全过退出码 0。缺字体报 FAIL（设 `VP_FONT_FILE` 或装一套中文字体）；缺 ffmpeg 报 FAIL（先装 ffmpeg 或把它的目录加进 PATH）。预检不通过就别往下走。

## 4. 第一次跑片的最小验证

```bash
bash verify.sh /nonexistent.mp4      # 应报 no such file 且退出码 2
bash test_verify.sh                  # verify.sh 自测
python3 tools/test_timeline.py       # 时间轴工具自测
cd components && python3 -B tests/selftest.py && cd ..   # 组件库自测
```

## 5. 环境边界

- 脚本从调用方 PATH 取工具，不写死路径；`ffprobe: not found` 时先装 ffmpeg 或把它的目录加进 PATH。
- 画面渲染走 `tools/增量渲染.py` + 场景 `scene.py`（Python + Pillow + ffmpeg），不依赖任何画布应用的专属工具；第 6 步「挑镜头卡」只是可选工作流。
- 播放安全区数值按 16:9 / 9:16 播放器遮挡实测，1080P 与 4K 按比例换算，别凭感觉留白。

> 本包不写死任何本机绝对路径或凭证；如某条规则与你本机冲突，以环境预检的实测结果为准。