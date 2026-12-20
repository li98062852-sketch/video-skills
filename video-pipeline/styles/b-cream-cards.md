# B · 奶油卡片动效型（b-cream-cards）

> 初始定义 2026-12-11（原风格库只存名字，本文件为首次锁定；如与你的预期不符，直接修订本文件即可）

## 定位

- 画面特征：奶油暖底 + 圆角卡片 + 柔和阴影 + 弹跳动效，治愈系手账感。
- 适合选题：生活化知识、方法论清单、亲和力强的入门科普。

## 色板 TOKENS

```json
{
  "page": "#FDF6EC",
  "surface": "#FFFFFF",
  "field": "#FFF3E0",
  "text": "#3E3A39",
  "muted": "#A89F94",
  "accent": "#FF8A65",
  "border": "#F0E4D5",
  "accent2": "#8BC34A"
}
```

语义：page=奶油底，surface=白卡，field=暖色分区底，text=深暖灰正文，muted=次级，accent=珊瑚橙主强调，accent2=抹茶绿次级强调（勾选/成功态），border=柔和描边。

## 字体

```ts
export const SERIF = '"Noto Serif SC", "Songti SC", serif'
export const SANS = '"Noto Sans SC", "PingFang SC", "Microsoft YaHei", sans-serif'
export const MONO = '"JetBrains Mono", monospace'
```

标题 SANS 圆体优先（无圆体回退 SANS 加粗），正文 SANS。

## 材质与纹理

- 可叠极淡纸纹/圆点纹（opacity ≤ 0.08），保持奶油感不脏底。
- 卡片：大圆角（≥ 24px）+ 柔和投影 + 微弹出入场（spring 曲线）。
- 强调：珊瑚橙做高亮贴纸/标签，抹茶绿做完成态，不做暗色元素。

## 排版与卡型规格

- 大字卡 10–12% 画高，卡片承载一切内容，禁全屏纯文字。
- 动效密度全库最高：入场弹跳、卡片呼吸、贴纸摇摆；单镜动效 ≥ 2 处。
- 切镜柔和：叠化/推出为主，禁闪切。

## theme.ts 生成片段

```ts
export const THEME_NAME = 'b-cream-cards'
export const PAPER = '#FDF6EC'
export const SURFACE = '#FFFFFF'
export const FIELD = '#FFF3E0'
export const INK = '#3E3A39'
export const DUST = '#A89F94'
export const STAMP = '#FF8A65'
export const LEAF = '#8BC34A'
export const BORDER = '#F0E4D5'
```
