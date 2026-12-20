# video-skills · 四个视频技能的合一源码库

四个技能合并在一个仓库，每个仍是独立技能（各目录有自己的 `SKILL.md`，frontmatter 已声明 `name`）。做片的输入是**两条彼此独立**的路径：**风格**（`creator-top10-download` 采集样本 → `video-style-analysis` 拆解并审核入库）与**内容**（`video-topic-planning` 选题与内容单）。两条备好后交汇到 `video-pipeline` 出片；风格入库一次可反复用于不同选题，只写内容时不需要先有风格。

| 技能目录 | 作用 | 交付物 | 脚本依赖 |
| --- | --- | --- | --- |
| `creator-top10-download` | 按平台热度取某博主 Top 10 并下载样本 | 私有 `样本清单.json` + 本地样本 | yt-dlp、ffmpeg |
| `video-style-analysis` | 从成片拆解视觉风格、跨片归纳、审核后登记入库 | 拆解报告、风格候选、入库收据 | Python 3.8+、ffmpeg、ffprobe，内容字卡试片另需 Pillow |
| `video-topic-planning` | 给主题出候选、起草八模块内容单并审核 | 确认稿内容单 | 无 |
| `video-pipeline` | 策划 → 试片 → 制作 → 验收 → 归档的 7 阶段 16 步产线 | 横竖双版成片与配套产物 | python3 ≥ 3.8、Pillow、ffmpeg、bash |

## 目录结构

```
video-skills/
├── README.md
├── 四个视频Skill使用指南.md      # 四技能怎么串起来、按手头材料从哪一步开始
├── scripts/manage.py            # 安装/校验/回滚（仅标准库，本地执行、不联网）
├── creator-top10-download/       # 技能 1：采集 Top 10 样本
├── video-style-analysis/         # 技能 2：拆解与风格入库
├── video-topic-planning/         # 技能 3：选题与内容单
└── video-pipeline/               # 技能 4：产线（本目录自身即产线根）
    ├── SKILL.md                  # 会话入口：16 步速查与硬闸
    ├── PIPELINE.md               # 主文档：每步输入 / 产物 / 判据，返工口径
    ├── INSTALL.md                # 依赖与定位约定
    ├── README.md / 配音与预检.md
    ├── verify.sh                 # 交付前五参数验收
    ├── video-pipeline.html       # 浏览器流程图（双击打开）
    ├── 分段制作规范.md / 视觉规范模板.md
    ├── 工具/                     # 时间轴、配音、预检、增量渲染、视觉验收、风格执行/验收、素材索引
    ├── 组件库/                   # comp_lib 组件库与登记表（registry/components.json）
    ├── styles/                   # 风格库：六套内置 + 收据校验通过的增量风格
    ├── tools -> 工具              # 兼容旧路径的相对符号链接
    └── components -> 组件库        # 同上
```

## 共用约定

1. **风格库只有一个**：`video-pipeline/styles/`，四技能共用。拆解登记与参考导出传 `--styles`，制作端列库、内容单绑定与逐镜方案传 `--styles-root`，指向同一个库根；只有一份，不做第二套副本。
2. **模板与脚本各一份**：内容单模板在 `video-topic-planning/assets/标准内容单模板.md`，产线脚本在 `video-pipeline/工具/`，组件库在 `video-pipeline/组件库/`；技能之间只按技能根相对路径互相引用，不各自复制。
3. **旧英文名已并入 slug**：`ink-paper.md` / `ink-dark.md` 并入 `styles/yeli-ink-paper.md` / `styles/yeli-ink-dark.md`，slug 不变；旧名 `ink-paper` / `ink-dark` 仍可作为迁移别名解析。
4. **旧路径已迁平**：`video-pipeline/tools`、`video-pipeline/components` 与 `video-pipeline/视频制作全流程/` 这层嵌套全部并入 `video-pipeline/` 根；`tools`、`components` 两个相对符号链接只为兼容旧命令保留。
5. **文档内路径一律相对本技能根目录**：装到技能目录后，命令照原样执行时的根目录就是该技能目录自身，不依赖具体工作台或当前工作目录。
6. **输出隔离**：成片只进使用者项目 `product/<YYYY-MM-DD>-<系列标题>/`，中间产物进项目 `remake/<系列名>/`；技能目录只读，不写产物、不存样本。

## 单独安装任意一个技能

将单个技能压缩包解压到工作台的技能目录，或从仓库复制完整的同名目录。目录应为 `<技能目录>/<技能名>/SKILL.md`。不要只复制入口文件。安装前先备份已有同名目录或链接，避免覆盖其他工作台共用的源码。刷新技能列表后单独调用即可。单独安装无需仓库管理脚本。

| 技能 | 独立使用时的输入 |
|---|---|
| creator-top10-download | 提供博主或有权下载的链接，按平台要求准备登录状态。可仅输出本地视频和清单。 |
| video-style-analysis | 可直接提供本地视频。私有工作目录和入库目录由使用者指定，无需先安装下载或制作技能。 |
| video-topic-planning | 提供主题与事实资料，按包内八模块模板交付。没有风格库时填待确认。 |
| video-pipeline | 提供内容单或主题和制作素材，可直接选择六种内置风格。项目输出请放到独立可写目录。 |

## 四个技能统一安装

```bash
git clone https://github.com/li98062852-sketch/video-skills.git
cd video-skills
```

安装交给仓库根的 `scripts/manage.py`（仅标准库、本机执行、不联网、不推送），先只读预览再落地：

```bash
python3 scripts/manage.py plan                     # 只读：注册到哪些工作台、哪些目标已存在
backup="$HOME/video-skills-backup-$(date +%Y%m%d-%H%M%S)"
python3 scripts/manage.py install --backup "$backup"
python3 scripts/manage.py check --write-test       # 逐入口写入互见测试并清理
# 仅需撤销安装时执行，重新打开终端后请先将 backup 设为安装时打印的路径
# python3 scripts/manage.py restore --backup "$backup"
```

- 默认注册 macOS 三端技能目录 `~/.codex/skills`、`~/.workbuddy/skills`、`~/.dsh/skills`，每个目录下建 4 条指向本仓库同名目录的绝对符号链接：改一次仓库三端同时生效，**不要再手工 `cp -R`**。
- 全局选项写在子命令**之前**：`--home <主目录>`、`--extra <额外技能目录>`（可重复）、`--legacy-root <旧路径根>`（默认不碰旧路径），例如 `python3 scripts/manage.py --extra ~/proj/.skills install --backup ~/bk-20261220`。
- `install` 遇到同名目标不覆盖：必须给 `--backup` 一个**尚不存在**的新目录，脚本把原文件移进去并打印路径；**记住这个路径**，`restore --backup <同一目录>` 用它把原文件放回并清理本次新建的链接（退出码 1 表示有跳过项）。
- 只装一个技能也可以：四个目录相互独立，**不要把其中一个放进另一个里面**，嵌套会造成重复加载与相对路径错位。

| 运行环境 | 目标目录 |
| --- | --- |
| Codex | `~/.codex/skills/` |
| WorkBuddy | `~/.workbuddy/skills/` |
| DeepSeek Harness（DSH） | `~/.dsh/skills/` |
| 其他/项目内 | 用 `--extra <目录>` 追加 |

## 环境依赖

| 依赖 | 用途 | 自检 |
| --- | --- | --- |
| python3 ≥ 3.8 | 全部 Python 工具与组件库 | `python3 --version` |
| Pillow（装在被调用的那个 python3 上） | 中文字卡、封面、组件渲染、视觉验收 | `python3 -c "import PIL,sys;print(PIL.__version__,sys.executable)"` |
| ffmpeg + ffprobe（带 libx264） | 合成转码、验收探测 | `ffmpeg -version` |
| bash | `verify.sh` 与自测脚本 | `bash --version` |
| yt-dlp（仅采集技能） | 下载博主 Top 10 | `yt-dlp --version` |
| edge-tts（仅在线配音） | `工具/新片配音.py --online`，联网合成须用户明确授权 | `python3 -c "import edge_tts"` |
| 可选 `VP_FONT_FILE` | 指定中文字体文件 | 不设时按平台候选自动探测 |

不引入以上之外的第三方依赖。

## 跑通自检

```bash
python3 video-pipeline/工具/环境预检.py --mode tts --log work/tts.log   # 适用项全过退出码 0
python3 video-pipeline/工具/时间轴.py styles                            # 列可加载风格与拒绝原因
cd video-pipeline && bash test_verify.sh && python3 工具/test_timeline.py
```

需要私有夹具的两项（`工具/test_style_exec.py`、`工具/test_style_qa.py`）用环境变量指到只读夹具根，缺夹具时脚本明确报缺、不伪装跑过：

```bash
STYLE_BRIDGE_ROOT=<夹具根>/style-bridge python3 工具/test_style_exec.py --base <临时目录>
STYLE_BRIDGE_ROOT=<同上> python3 工具/test_style_qa.py --base <上一步输出>/test-run --work <临时目录>/qa
```

时间轴自测的外部原件同样只认环境变量：`RAG_SOURCE=<内容单.md>`、`STYLE_FIXTURE_ROOT=<夹具根>/D/official-styles`、`TIMELINE_SELFTEST_ROOT=<临时目录>`；未设置则以跳过并打印原因，不内置任何真实副本。

## 更新与发布

- 拉取只做快进，出现分叉直接失败，不产生自动合并：`git -C <仓库路径> pull --ff-only`；拉完执行 `python3 scripts/manage.py check --write-test` 确认三端链接指向新内容。
- 发布只提交审核过的文件，不对未审内容整仓 `git add -A`：

```bash
cd video-skills
git status --short                        # 逐项看过改动
git add README.md video-pipeline/工具/时间轴.py
git commit -m "时间轴：修正字幕越界判定"
git push origin main                      # 在 main 上手动发布已审核的提交
```

- 回退时用 `git revert <commit>` 生成反向提交并保留历史。合并前的两技能版本见 [before-four-skills-20261220](https://github.com/li98062852-sketch/video-skills/tree/before-four-skills-20261220)。如需查看旧版，请单独检出，避免影响当前四个技能的链接。

## 数据边界

- 样本、候选、拆解证据、预览图与成片只留使用者自己的私有工作目录，不随技能目录分发。
- 凭据用环境变量注入，不写进技能目录内文件。
- 不要把技能目录放进存有私人素材或客户资料的工程目录里跑片。

## 进一步阅读

- [四个视频Skill使用指南.md](四个视频Skill使用指南.md)：四技能协作、按手头材料选起点、两条交接。
- [video-pipeline/INSTALL.md](video-pipeline/INSTALL.md)：产线依赖细节与定位约定。
- [video-pipeline/PIPELINE.md](video-pipeline/PIPELINE.md)：16 步完整口径与返工范围。
- [video-pipeline/styles/README.md](video-pipeline/styles/README.md)：风格库规则、六套内置与增量风格协议。
- [video-pipeline/配音与预检.md](video-pipeline/配音与预检.md)：环境变量与两条配音路径。
