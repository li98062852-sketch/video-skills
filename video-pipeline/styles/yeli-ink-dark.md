# 炭黑（yeli-ink-dark）

> v1.1 · 2026-12-20 · 标明色板已内置和旧名用途。
> 定稿 2026-12-11（色板回填自该风格首次成片，已内置）。slug 固定为 `yeli-ink-dark`，旧名称 `ink-dark` 仅作迁移别名。

## 定位

- 画面特征：炭黑底 + 大字白卡文案 + 品牌紫主强调 / 品牌橙次级强调，科技感暗色科普。
- 适合选题：架构/原理对比、论文解读、AI 工具科普等强信息密度选题。

## 色板 TOKENS

```json
{
  "page": "#1b1c21",
  "surface": "#18171c",
  "field": "#22222a",
  "text": "#ffffff",
  "muted": "#9a9aa5",
  "accent": "#743CD3",
  "border": "#3a3a45",
  "accent2": "#E6AD54"
}
```

语义：page=炭黑底 A，surface=炭黑底 B（卡面），field=卡内分区底，text=白字，muted=次级文字，accent=品牌紫（主强调/高亮/连线），accent2=品牌橙（次级强调/印章/计数），border=描边。

## 字体

```ts
export const SERIF = '"Noto Serif SC", "Songti SC", "Source Han Serif SC", serif'
export const SANS = '"Noto Sans SC", "PingFang SC", "Microsoft YaHei", sans-serif'
export const MONO = '"JetBrains Mono", monospace'
```

标题 SANS 加粗为主（暗底大字更清晰），引文/点缀可用 SERIF，数字/代码 MONO。

## 材质与纹理

- 炭黑底可叠极低对比网格或噪点（rgba 白 ≤ 0.13），保持暗部不死黑。
- 卡片：surface 底 + border 描边，玻璃拟态仅限数据面板，不做全屏毛玻璃。
- 紫/橙双色分工明确：紫=高亮与图形，橙=计数/印章/次级强调，不互换。

## 排版与卡型规格

- 大字卡 10–14% 画高、胶囊标题 5–6%、底部字幕带 66% 宽白字黑描边、章节 chip 左上。
- 每句口播 = 一景，硬切为主；图表承载所有数字证据。
- 图源标注：论文图标「图源 arXiv:xxxx」，产品截图标「图源 <产品名>」，产品只用文字不出现 Logo。

## theme.ts 生成片段

```ts
export const THEME_NAME = 'yeli-ink-dark'
export const PAPER = '#1b1c21'
export const SURFACE = '#18171c'
export const FIELD = '#22222a'
export const INK = '#ffffff'
export const DUST = '#9a9aa5'
export const STAMP = '#743CD3'
export const AMBER = '#E6AD54'
export const DEEP1 = '#1b1c21'
export const DEEP2 = '#18171c'
export const BORDER = '#3a3a45'
```
