# video-skills · 视频选题与视频制作技能包

两个技能包：**选题与内容单**（`video-topic-planning`）、**七阶段 16 步视频产线**（`video-pipeline`）。各自可独立部署使用，也可串联成「选题 → 成片」一条链路。

适用于能加载 SKILL.md 的服务。制作视频还需要本地命令执行权限、独立的可写工作目录和下文列出的依赖。

## 目录结构

```
video-skills/
├── README.md
├── video-topic-planning/      # 技能 1：选题与内容单（纯文档，无脚本依赖）
│   ├── SKILL.md
│   └── assets/标准内容单模板.md
└── video-pipeline/            # 技能 2：视频制作全流程
    ├── SKILL.md               # 会话速查：7 阶段 16 步与三步确认点
    ├── PIPELINE.md            # 唯一真相源：每步输入 / 产物 / 判据
    ├── INSTALL.md             # 依赖与安装细节
    ├── verify.sh              # 交付前五参数自动验收
    ├── tools/                 # 时间轴、配音、环境预检、增量渲染、视觉验收、素材索引
    ├── components/            # comp_lib 组件库、预览生成脚本、示例
    └── styles/                 # 六套风格库
```

## 两个技能各管什么

| 技能 | 作用 | 交付物 | 脚本依赖 |
| --- | --- | --- | --- |
| `video-topic-planning` | 给主题出候选、起草八模块内容单（01–08）、审核后原文交接 | 一份自包含内容单（含逐句口播） | 无 |
| `video-pipeline` | 策划 → 试片 → 制作 → 验收 → 归档的 16 步产线，含双渠道成片、配音、封面、验收 | 横竖双版成片与配套产物 | python3、ffmpeg 等（见「环境依赖」） |

## 单独使用

- **只选题**：只装 `video-topic-planning`。说「给某某主题出 10 条候选」，选定后按模板起草内容单，审核通过即确认稿原文交接。整个过程在该技能内闭环，不依赖 `video-pipeline`。
- **只做片**：只装 `video-pipeline`。说「做一条某某视频」，按 7 阶段 16 步执行；也可以直接照 `PIPELINE.md` 手工执行。内容单可以是你自己写的，不必来自选题技能。

## 串联使用

选题技能的交付物是一份自包含内容单，制作技能凭它即可开工、改片，不需要选题技能同时在场。需要核对内容单与成片是否一致时，用制作技能自带的时间轴工具：

```bash
# 在仓库根目录执行，先将确认稿放入 work 目录
python3 video-pipeline/tools/时间轴.py plan work/内容单.md --out work/project.json
# 补齐镜头、完成配音与时间轴合并后再核对
python3 video-pipeline/tools/时间轴.py check work/timeline.json --approved work/内容单.md
```

正式交付前，用确认稿核对漏句、增句、错序、数字变化和片尾文案。详见 [时间轴说明](video-pipeline/tools/时间轴.md)。

## 部署安装

```bash
git clone https://github.com/li98062852-sketch/video-skills.git
cd video-skills
```

把**完整目录**复制到自己的技能目录（目录名即技能名，`SKILL.md` 的 frontmatter 已声明 `name:`）：

| 运行环境 | 目标目录 |
| --- | --- |
| DeepSeek Harness（DSH） | `~/.dsh/skills/` |
| Claude Code | `~/.claude/skills/` |
| Codex | `~/.codex/skills/` |
| 项目内私有 | `<项目>/.skills/` |

**安装示例（不嵌套、不覆写）**

```bash
mkdir -p ~/.dsh/skills
for d in video-topic-planning video-pipeline; do
  if [ -e ~/.dsh/skills/"$d" ]; then
    echo "已存在 ~/.dsh/skills/$d —— 先备份或改名，确认后可手动合并"
  else
    cp -R "$d" ~/.dsh/skills/
  fi
done
```

安装时请注意：

- **两个技能各是一个独立目录**直属技能目录；不要把其中一个放进另一个里面（例如 `video-pipeline/video-topic-planning`），也不要把技能塞进已有技能的目录内，嵌套会导致重复加载与相对路径错位。
- **目标目录已存在时不要直接覆盖**：已有技能可能被你改过，先备份或换名安装，再按需合并。
- **不要只拷贝 `SKILL.md`**：`tools/`、`components/`、`styles/` 都靠相对路径引用，缺一个就跑不起来。
- 若要改目录名，需同步修改 `SKILL.md` 的 `name` 字段，否则技能名与目录名不一致。
- Windows 下 `verify.sh` 与自测脚本需要 Git Bash 或 WSL。

## 环境依赖

| 依赖 | 用途 | 自检 |
| --- | --- | --- |
| ffmpeg + ffprobe（带 libx264） | 合成转码、验收探测 | `ffmpeg -version` |
| python3 ≥ 3.8 | 全部工具与组件库 | `python3 --version` |
| Pillow（装在你调用的那个 python3 上） | 中文字卡、封面、组件渲染 | `python3 -c "import PIL,sys;print(PIL.__version__,sys.executable)"` |
| bash | `verify.sh` 与自测脚本 | `bash --version` |
| edge-tts（仅在线配音路径） | `tools/新片配音.py --online` | `python3 -c "import edge_tts"` |
| 可选 `VP_FONT_FILE` | 指定中文字体文件 | 不设时按 macOS / Windows / Linux 候选自动探测 |
| 可选 `GPT_SOVITS_CONFIG` / `GPT_SOVITS_API` | 仅音色克隆路径需要 | 走默认 TTS 时用不到 |

Linux 注意：`aac_at` 是 macOS 版 ffmpeg 独有编码器，缺失时预检自动回退 `-c:a aac -b:a 320k -ac 2` 双声道；交付判据始终是实测 ≥250kbps / 48kHz。

## 安装后先跑环境预检

```bash
# 在仓库根目录执行，按旁白方式任选一条预检命令
mkdir -p work
python3 video-pipeline/tools/环境预检.py --mode tts --log work/tts.log
python3 video-pipeline/tools/环境预检.py --mode self --log work/self.log
```

逐项打印 PASS / FAIL / SKIP；适用项全过退出码 0，有 FAIL 先补齐再开工。本片用不到的项用 `--skip 项名` 跳过并在日志里写明原因。该脚本不支持 `--help`，参数以显式给出的 `--mode` / `--log` / `--tmp-dir` / `--skip` 为准。

## 快速自测

| 命令 | 说明 |
| --- | --- |
| `bash verify.sh /nonexistent.mp4` | 验收入口自检：报 no such file 并退出码 2 |
| `bash test_verify.sh` | `verify.sh` 回归自测 |
| `python3 tools/test_timeline.py` | 时间轴工具自测 |
| `cd components && python3 -B tests/selftest.py` | 组件库自测（安全区 / 动画 / 缓存 / 字体 / 字幕） |
| `python3 tools/时间轴.py --help` | 查看时间轴八个子命令的用法 |

## 示例（流程示意）

1. **选题**：「给『纸飞机教程』出 10 条候选」→ 选一条 → 按 `assets/标准内容单模板.md` 起草 01–08 模块 → 审核通过即确认稿。
2. **制片**：装好 `video-pipeline` 并跑通预检 → 按 16 步执行，三步确认点不跳（第 3 步口播时长校准、第 7 步双版试片、第 11 步复杂片的低清预览）。
3. **验收**：`bash verify.sh <mp4> <总时长> <尾卡起点或空串> <WxH> <tts|self>` 适用项全过 → 再落盘 `qa/auto-check.md`（含 `python3 tools/视觉验收.py`，横竖双版退出码 0）与 `qa/think-check.md`。

具体产物与判据以 `PIPELINE.md` 为准。

## 配音：离线与在线

- **默认离线**：`python3 tools/新片配音.py <project.json|-> <work_dir>` 只复用句缓存与本地逐句音频，不联网、不合成；缺句逐条报缺、退出码 2。
- **在线合成**：加 `--online` 才调用 edge-tts，必须先取得用户明确授权；脚本不会自行联网。
- 默认音色 `zh-CN-YunjianNeural`、语速 `+0%`，可用 `--voice` / `--rate` 覆盖；这些参数参与缓存键。
- 缓存键 = 文本 + 音色 + 语速 + 格式，改一句只重合成一句；改语速会使整片缓存失效。
- **用户自录**：交付无旁白成片 + 逐句编号旁白稿，字幕按预估句长排期；验收第五参数传 `self`，音频项自动 SKIP。

## 工作目录隔离与数据安全

- 技能目录视为**只读安装区**：不要在 `video-pipeline/` 内生成成片、日志、缓存。
- 跑片前先 `cd` 到自己的项目目录；中间产物统一落 `remake/<系列名>/`，工具自测落 `remake/_selftest/`，成片只放 `product/<YYYY-MM-DD>-<系列标题>/`。
- 工具自带的临时目录也建在调用方工作区（`envcheck-tmp-*`、`tmp-incr-*`、`dub-test-tmp/`），成功即清理，失败时保留供排查，需要手动删除。
- **不要与个人数据混放**：不要把本技能目录放进存有私人素材、客户资料、密钥或含隐私的工程目录中，也不要在技能目录里直接跑片或写日志。建议把技能放在统一的公共技能目录，项目数据放在各自独立的工作目录；需要凭据时用环境变量注入，不要写进技能目录内的文件。

## 进一步阅读

- `video-pipeline/INSTALL.md`：依赖细节、安装位置与首次验证
- `video-pipeline/PIPELINE.md`：16 步完整口径与返工范围
- `video-pipeline/配音与预检.md`：环境变量约定与两条配音路径
- `video-pipeline/styles/README.md`：六套风格库的适用场景
