# 黑网格 · AI工具教程（grid-black-ai）

> 初始定义 2026-12-11（原风格库只存名字，本文件为首次锁定；如与你的预期不符，直接修订本文件即可）

## 定位

- 画面特征：深黑网格坐标底 + 等宽字体 + 终端绿/青强调，像在 IDE 里讲课。
- 适合选题：AI 工具实操、prompt 教学、命令行/配置演示。

## 色板 TOKENS

```json
{
  "page": "#0d0d12",
  "surface": "#16161d",
  "field": "#1e1e26",
  "text": "#e8e8ec",
  "muted": "#7a7a85",
  "accent": "#4ADE80",
  "border": "#2e2e38",
  "accent2": "#67E8F9"
}
```

语义：page=深黑底，surface=面板底，field=代码块底，text=正文，muted=注释灰，accent=终端绿（成功/命令），accent2=青（路径/参数），border=网格线与描边。

## 字体

```ts
export const SERIF = '"Noto Serif SC", serif'
export const SANS = '"Noto Sans SC", "PingFang SC", sans-serif'
export const MONO = '"JetBrains Mono", monospace'
```

标题/代码/命令全 MONO，讲解正文 SANS。

## 材质与纹理

- 网格坐标底：page 色 + border 色细网格（1px/40px，opacity 0.2），可加十字准星角标。
- 代码块：field 底 + MONO + 行号，语法高亮用 accent/accent2/muted 三色。
- 光标闪烁、终端打字机效果是本风格的标志性动效。

## 排版与卡型规格

- 大字卡 10–12% 画高（SANS 或 MONO），代码块占位 ≥ 40% 时正文卡缩小。
- 每步操作 = 一景：指令行 → 结果 → 说明，三拍节奏。
- 字幕带白字黑描边，与代码区不重叠。

## theme.ts 生成片段

```ts
export const THEME_NAME = 'grid-black-ai'
export const PAPER = '#0d0d12'
export const SURFACE = '#16161d'
export const FIELD = '#1e1e26'
export const INK = '#e8e8ec'
export const DUST = '#7a7a85'
export const STAMP = '#4ADE80'
export const CYAN = '#67E8F9'
export const BORDER = '#2e2e38'
```
