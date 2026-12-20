# 证据卡片流（evidence-card-flow）

> v1.1 · 2026-12-12 · 新增素材登记表模板引用（完整规范 §7.3，主线第 6/13/14 步引用）。
> v1 · 2026-12-12 · 由逐秒拆解规范《证据卡片流风格体系规范.md》回填入库（v1.0）。
> 母模板 + 双子模板：A 型 单事件证据流（数据事件科普）/ B 型 流程成果流（个人成长·方法复现），按 PIPELINE 第 2 步选题路由定子模板。

## 定位

- 画面特征：黑底大数卡 + 紫色强调字 + 来源胶囊先于数据 + 组件随口播生长（行追加/窗补入/划线描边）+ 底部进度条跨镜头续填 + 全程硬切。
- 适合选题：A 型 = 单一数据事件/公共事实（有官方数字、新闻、报告可引）；B 型 = 个人方法/流程复现（有计时、外包、前后对比）。两者都不满足的选题不合本体系。
- 核心辨识特征（缺一即不是本风格）：黑底大数卡、紫强调、来源胶囊先于数据、组件随口播生长、进度条跨镜头续填、硬切。

## 色板 TOKENS

```json
{
  "page": "#1B1C21",
  "pageAlt": "#18171C",
  "surface": "#FFFFFF",
  "field": "#FFFCFF",
  "text": "#141414",
  "textOnDark": "#FFFFFF",
  "muted": "#96969E",
  "accent": "#7844E2",
  "accent2": "#E0A850",
  "danger": "#EB5757",
  "border": "#333333"
}
```

语义：page=近黑炭底（非纯黑）/ pageAlt=变体底；surface=白底卡；accent=品牌紫（结论/新值/金额，唯一语义强调色）；accent2=品牌橙（时间轴线/上涨标记，仅限这两处）；danger=红叉划线旧值；muted=灰（辅助字/人工待办）。紫色语义铁律：紫=结论/新值/金额，红叉=旧值划掉，灰=待办不可拖。

## 字体

```ts
export const SERIF = '"Noto Serif SC", "Songti SC", serif'
export const SANS = '"Hiragino Sans GB", "Noto Sans SC", "PingFang SC", "Microsoft YaHei", sans-serif'
export const MONO = '"JetBrains Mono", monospace'
```

主字体 SANS（bold）；大字卡 ≈ 画布高 10–14%，时间线卡主数 ≥64px，胶囊标题 ≈ 画布高 5–6%，来源日期小字 ≤14px（1080 基准）。

## 材质与纹理

- 深底页与白底卡交替；素材图统一圆角 24px + 投影。
- 动效 = 组件随口播生长：逐字打出/胶囊逐条入场/数字翻牌/行追加/窗补入/勾叉切换；缓动 ease-out cubic + overshoot(1.70158×1.2)。
- 转场默认硬切；模糊擦除/虚化保留场景连续性每片 ≤2 次。

## 排版与卡型规格

- 8 张组件卡（编号即资产名）：C1 开场时间线卡（0-3s，橙轴线，事件点 4-6 个）/ C2 来源黑卡（4-5s，来源胶囊先于数据 0.5s）/ C3 检查表白卡（逐秒生长）/ C4 S 曲线流程图（末 3s 画入）/ C5 计时时间轴卡（约 9s，计时值跳变驱动叙事）/ C6 对比划线卡（4-5s，红叉划线 0.3s 描边→紫新值）/ C7 外包白卡（约 7s，字段名灰/值黑粗/金额紫）/ C8 规则窗卡（收尾确认，✓ 在最后条目后 0.5s 出）。
- 节奏：A 型段均 6.1±1.5s，B 型 7.4±1.5s；每 4-6s 一次可见变化；钩子蒙太奇 0.5s/卡（0-11s）；结尾 recap 0.7s/卡闪切 → 品牌结尾卡静置。
- 金句三段式：灰字逐字进场 → 逐字变紫。章节 3-4 个（黑底白粗 01-04）。
- 右上 logo 边距 3-4% 画布宽；安全区：左右 ≥3% 宽、上 ≥8% 高、下 ≥12% 高（比 PIPELINE §0.5 播放安全区标准更严，以本定义为准）。

## theme.ts 生成片段

```ts
export const THEME_NAME = 'evidence-card-flow'
export const PAPER = '#1B1C21'
export const PAPER_ALT = '#18171C'
export const SURFACE = '#FFFFFF'
export const FIELD = '#FFFCFF'
export const INK = '#141414'
export const INK_ON_DARK = '#FFFFFF'
export const DUST = '#96969E'
export const STAMP = '#7844E2'   // 品牌紫：结论/新值/金额
export const ACCENT2 = '#E0A850' // 品牌橙：时间轴线/上涨标记
export const DANGER = '#EB5757'  // 红叉划线旧值
export const BORDER = '#333333'
```

## 画幅适配

- 渲染默认 1080P（横 1920×1080 / 竖 1080×1920，30fps CFR），文字与字幕落在播放安全区内；原拆解为 2556×1180 横屏，复刻时等比缩放坐标（x_active=(x−230)/2096）。
- 字幕：底部中央，带宽 ≈66% 画宽、高 ≈6-9%；深底页用黑底白字胶囊条；字幕只作画面文本线索，不得宣称口播逐字转写。
- 音频：混音响度 I=-8.5~-8 LUFS、LRA ≤2.2、无静音段；无声镜头也占位音轨保证音画等长；True Peak ≤ -0.5 dBTP。

## 附：完整执行规范

8 张组件卡判定参数、§3 选题路由决策树、§4 素材 A/B/C 三分口径与七类检索公式、§5 数值化节奏表、§6 文案公式、§7 两道验收门禁（§7.3 素材登记表模板——主线第 6/13/14 步引用）、数据模型与命名，见源规范全文（已随本定义复制入库）：
`styles/evidence-card-flow-spec.md`
