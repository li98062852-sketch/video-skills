---
name: video-style-analysis
description: 从成片反向拆解视觉风格、跨片归纳稳定特征，并在用户明确同意后登记为制作端可按名复用的风格。适用于「拆解/复用某片风格」「这个风格怎么做的」「把这套风格存起来下次用」等请求；纯概念咨询与单片拆解也能独立处理。做视频/改片/配音/封面等成片制作不走本 Skill。
---

# 视频风格拆解与入库（会话版）

在当前会话内完成风格拆解、证据填充、规则建议与原创迁移试片验证，最后按用户明确同意决定是否登记入库。本 Skill 自包含：通用流程文档、模板、命令行工具与示例都在本目录内，未安装其他 Skill 也能独立运行。当前会话直接执行全部步骤，独立完成，不依赖其他应用或 Agent。

> 一句话职责：机器只做结构、路径、解码、方向、算术与分档校验；语义判断、技术验收、评分与审核由人负责并留痕。工具不生成、不伪造任何人工报告或审批。

## 请求分流（先判断，再做）

| 用户请求 | 处理方式 |
|---|---|
| 单片拆解：「这片风格怎么拆」「给我拆解报告」 | 当前会话做五轮拆解、证据填充与规则建议，产出候选供参考；**单片不得宣称跨片稳定，不得登记入库**。 |
| 多片归纳：「这几片的共同风格」「提炼稳定特征」 | 逐片拆解后做跨片归纳，分母按实际样本数 n 记录，反例逐条列出；≥2 份内容不同的样本才可登记。 |
| 只下载博主 Top10 / 指定视频 | 不触发本 Skill；由 creator-top10-download 完成并汇报为止，**不要**自动建候选或跑拆解。 |
| 下载并拆解：「先下这个博主最火的几条，再拆风格」 | 先由下载端按平台热度下载到私有目录并产 `样本清单.json`；本 Skill 再用 `candidate init --from-manifest` 接续。只要求下载就停在下载端。 |
| 复用已入库风格 | 已在 `styles/<slug>/` 入库的风格直接按名复用五文件或 `style.json`；**不重新下载、不重跑拆解**。 |
| 证据档案：「保存证据/过程档案」 | 按同目录通用文档第 17 节模板，把逐秒表、关键帧表、跨片归纳表、评分表落到调用者工作目录；私有证据不入库。 |
| 仅概念分析：「什么叫视觉辨识」「风格拆分有哪些维度」 | 直接基于通用文档回答概念与方法，不建候选、不跑工具、不登记。 |
| 登记入库：「存起来下次用」「登记为可复用风格」 | 先确认候选已通过人工审核与评分门槛、≥2 真实样本、双版原创试片真实审核通过；**仅在用户明确同意后**执行登记，不自动提交外部、不代替人工审核。 |
| 做视频/改片/配音/封面/分镜 | 不触发本 Skill，交由视频产线处理。 |

## 开始前：能力与边界确认

1. **能力自检**：拆解需要 ffmpeg/ffprobe（探测、抽帧、试片解码校验），Python 3.8+ 运行 CLI。内容字卡试片另需 Pillow，用同一个解释器执行 `python3 -c "import PIL; print(PIL.__version__)"` 核验。缺 ffmpeg/ffprobe 时：仍可做纯文档拆解与概念分析，但所有实测项标「未验证」，不得写实测结论或登记；向用户说明缺失影响，给出「安装后重跑」的可执行下一步。
2. **人工审核与机器验收分开**：exit code 0 / REGISTER_OK 只表示结构与算术门禁通过，**不等于**人工审核通过。审核人、approved、技术验收、manual_review_note 必须由用户/审核人填写与确认；工具不代填、不伪造审批。
3. **不自动提交外部**：本 Skill 只在本机工作目录与用户指定的 styles 目录写文件，不联网、不上传、不提交任何外部系统。
4. **临时文件位置**：所有测试/演练临时文件跟随调用者工作目录（或环境变量 VSA_TEST_TMP 指定的隔离目录），不写入 Skill 安装目录。默认拒绝覆盖，需重建时显式 `--force`。

## 五文件协议（入库产物）

预演和登记前，在没有样本目录的环境下核对交付内容。把执行所需的参数、示例和验收条件直接写入规范，研究档案只用证据编号指代。工具会拦截常见的本机路径和外部文件引用，人工仍须核对正文里的间接依赖。

登记成功后，styles/<slug>/ 下生成制作端约定的五个文件，缺一不可：

| 文件 | 作用 | 选用 |
|---|---|---|
| `theme.json` | 七色 token（page/surface/field/text/muted/accent/border），制作端按 `Theme(tokens=...)` 动态读取 | 填入候选 tokens，与候选逐键一致 |
| `规范简版.md` | 一眼可执行的精简规范 | 从候选五轮/12维提炼要点 |
| `规范完整.md` | 含五轮、12 维、字体、14 项执行规范的完整规范 | 由候选 rules 逐项生成，每项含规则/适用条件/禁项/横版/竖版 |
| `组件动效清单.md` | 组件卡与动效复用说明 | 从候选 component_cards / animation_specs 生成 |
| `_registration.json` | 登记收据（schema/slug/审核状态/评分/版本） | 由候选审核字段生成，脱敏无本机路径 |

**选用原则**：单片参考只需候选 JSON + 证据表即可供制作参考；要按名复用才走五文件登记；登记前用 `register --rehearsal` 到独立临时 styles 目录演练，演练收据带 `rehearsal: true`，不得用于真实审核，制作端按名加载演练条目会直接拒绝。真实登记不带该标记。

**v0.5 扩展**：新可制作风格默认为 `schema_version=vsa-candidate-v0.3` 且携带 `implementation`（video-style/1 统一实现参数：layout/typography/animation/camera/rhythm + 可选 bindings），登记额外输出 `style.json` 与 `技术实现规范.md`，收据升为 `vsa-receipt-v0.4`（含 impl_schema 与 extras）。参数依据以组内 evidence_ref 指向候选 12 维实测项或特征 ID；strict 模式强制校验。未批准候选可用 `preview` 预演导出完整可读包到测试 styles 根：theme.json、规范简版/完整、组件动效清单、style.json、技术实现规范.md、_preview.json（无批准收据、拒绝写正式 styles 根；目录名必须等于候选 slug，可直接被制作端 `plan --rehearsal` 读取）。审核通过的候选在用户单独授权（显式 `--approve`）后，可用 `export-examples` 从其横竖试片导出 styles/<slug>/examples/ 参考示例（首/中/尾 PNG + 参考短片段 mp4 + manifest.json，schema=style-references/1；只接受候选相对路径，软链/绝对路径/越界拒绝，先暂存再原子改名防部分写入；目标 examples/ 已存在（含软链）一律拒绝：不做重导出、不删除任何已有文件，上级已登记（style.json 或登记收据存在）时首次创建 examples 也须与候选 slug/version/参数一致，防串风格）。旧候选（v0.2 或未声明 implementation）完全保持旧协议不变。

## 从下载端样本清单接续（可选入口）

当用户要求「先下载、再拆解」，或之后另行提供下载端清单要求接续时使用；不要求两件事在同一请求里。下载端（creator-top10-download）在清单模式产出 `样本清单.json`（schema=`creator-samples-v1`，平台 B 站按播放量 / 抖音按点赞数，失败也保留原排名），本 Skill 用下面一条命令接续初始化候选：

```bash
python3 tools/vsa.py candidate init "<私有工作目录>/candidate.json" \
  --slug <风格标识> --from-manifest "<私有工作目录>/样本清单.json"
```

- 只取 `status=ok`、正常相对路径（非链接/绝对路径/含 `..` 的非规范路径）、非软链、位于清单 `samples_dir` 内、可探测且首帧可解码的视频；`samples_dir` 可绝对/`../`/软链，但解析后必须仍在清单所在目录内。按文件内容 sha256 去重。
- 汇报「下载成功条数 / 入选（实际分母）/ 排除」；分母是去重、排坏后的入选数，不是下载成功条数。候选 `source_samples` 写成相对候选目录的项目路径，notes 记录口径、分母与排除原因，不写博主名、来源链接、本机绝对路径与 cookie。
- **0 份不产空候选**（返回 2）；**1 份只建单片候选**并明确提示，不得跨片归纳或入库；**≥2 份**才继续真实五轮拆解、双试片、人工审核与用户明确同意。
- 拆解端不负责下载，也不自动重复下载：没有清单时仍可用原 `candidate init` 接用户给定的本地样本。清单与候选只落私有工作目录，不把下载视频、博主隐私参数或本机路径写入 `styles/`。

## 当前会话主动做的事

1. **拆解与证据填充**：按同目录通用文档第 3–6 节，逐片完成五轮拆解、12 维记录、证据分级（A 画面可见/B 作者自述/C 后台不可证），每条实测项附证据 ID 与时码；样本按内容哈希去重，分母 n/n 与反例逐条落表。
2. **规则建议**：按第 7–9 节给出 14 项执行规范的建议值（每项含规则/适用条件/禁项/横版/竖版）、组件卡与动效复用建议；建议是给人审核的草稿，不代替人工定稿。
3. **原创迁移试片验证**：优先用现有工作区素材、在用户授权范围内制作原创跨题迁移试片做真实审核；`pilot` 不带 `--candidate` 生成横竖双版彩条小样（验证方向、解码与命令通路），带 `--candidate` 生成按 implementation 排版的静态中文字卡小样（静态排版卡，不含动效插值）；两者都不是实际试片，**不顶替原创试片的人工真实审核**。无授权或能力不足时明确报告具体限制，不把常规拆解与填表丢回给用户。
4. **门禁自检**：`candidate validate --mode draft` 做填写中结构检查；`score` 做算术校验；`candidate validate --mode strict` 做入库门禁；人工评分与技术验收由人填，工具不代填。

## 实操命令（相对本 Skill 根目录）

完整命令与字段契约见同目录 `视频风格拆解与入库全流程.md` 第 16–18 节。下面是从本 Skill 根目录直接可跑的最短路径（占位值按场景替换）：

```bash
VSA="tools/vsa.py"
FFPROBE="$(command -v ffprobe)"; FFMPEG="$(command -v ffmpeg)"

# 探测样本 / 抽帧 / 生成证据骨架
python3 "$VSA" probe "<样本视频>" --ffprobe "$FFPROBE"
python3 "$VSA" frames "<样本视频>" --dir "<工作目录>/frames" --fps 10 --scale --ffmpeg "$FFMPEG" --ffprobe "$FFPROBE"
python3 "$VSA" secondtable --manifest "<工作目录>/frames/manifest.json" --out "<工作目录>/evidence/secondtable.md"
python3 "$VSA" keyframes --manifest "<工作目录>/frames/manifest.json" --out "<工作目录>/evidence/keyframes.md" --every 5

# 建候选 / 填写 / 自检
python3 "$VSA" candidate init "<工作目录>/candidate.json" --slug example-flow
# 用户要求「下载后拆解」，或之后提供下载端清单接续时：初始化候选（0 份不落空候选，1 份单片）
python3 "$VSA" candidate init "<工作目录>/candidate.json" --slug example-flow \
  --from-manifest "<私有目录>/样本清单.json"
python3 "$VSA" status "<工作目录>/candidate.json"
python3 "$VSA" candidate validate "<工作目录>/candidate.json" --mode draft
python3 "$VSA" score "<工作目录>/candidate.json" --view both
python3 "$VSA" candidate validate "<工作目录>/candidate.json" --mode strict

# 原创迁移试片自检（双版小样，不顶替真实审核）
python3 "$VSA" pilot --dir "<工作目录>/pilots" --ffmpeg "$FFMPEG"

# v0.3+implementation 候选：内容卡小样（按 implementation 排版中文字卡，非彩条；仍不顶替真实审核）
python3 "$VSA" pilot --dir "<工作目录>/pilots-cards" --candidate "<工作目录>/candidate.json" --ffmpeg "$FFMPEG"

# 预演导出（未批准候选的完整可读包只落测试 styles 根，目录名=slug；无批准收据、不进正式 styles 根）
python3 "$VSA" preview "<工作目录>/candidate.json" --out "<测试styles根>/<slug>" --styles "<正式styles根>"

# 演练登记（隔离目录，收据被正式制作按名加载时直接拒绝）——仅在用户明确同意后做真实登记
python3 "$VSA" register "<工作目录>/candidate.json" --styles "<隔离目录>/styles" --approve --reviewer 审核人 --rehearsal
python3 "$VSA" rollback --styles "<隔离目录>/styles" --slug example-flow

# 参考示例导出（需候选 review_status=approved 且显式 --approve 单独授权；写 styles/<slug>/examples/，
# 目标已存在一律拒绝、不做重导出；附满 8 项参考后制作端才可正式制片）
python3 "$VSA" export-examples "<工作目录>/candidate.json" --styles "<正式styles根>" --approve --ffmpeg "$FFMPEG" --ffprobe "$FFPROBE"

# 命令顺序：preview（无需试片）→ 有 video-pipeline 对接时制作端 plan --rehearsal / render --pilot /
# 风格验收 --stage pilot → 审核/严格验证 → 用户同意后 register → export-examples → 全片 final；
# 无制作 Skill 时拆解端可独立完成（preview/register/export-examples 均不依赖制作端）。
```

**版本**：候选 schema_version=vsa-candidate-v0.2（旧协议）或 vsa-candidate-v0.3（可选 implementation 统一实现参数），CLI 为 v0.5。两者配套且向后兼容：v0.2 候选与未声明 implementation 的 v0.3 候选保持旧五文件协议、收据 vsa-receipt-v0.3；v0.3+implementation 登记（收据 vsa-receipt-v0.4）额外输出 style.json（video-style/1）与 技术实现规范.md。改动 schema 须同步模板与 CLI 并跑全回归。

## 验收与交付

- 回归测试：`python3 tools/test_vsa.py`（临时文件落在当前工作目录 .vsa-test-tmp/，或 VSA_TEST_TMP 指定目录；不写安装目录；需 ffmpeg/ffprobe）。
- 拆解交付：候选 JSON + 证据表 + 规则建议，落在调用者工作目录，不写安装目录。
- 入库交付：仅在用户明确同意后，写用户指定的 styles 目录五文件；演练用 `--rehearsal` 且写隔离目录。
- 任何步骤缺能力（ffmpeg/ffprobe/组件库）都说明影响并继续能做的部分，未验证的不得标为通过。
