# 纸墨（yeli-ink-paper）

> 定稿 2026-12-11（色板回填自该风格首次成片的 theme.json）。slug 固定为 `yeli-ink-paper`，旧英文文件名 `ink-paper.md` 仅作迁移别名。

## 定位

- 画面特征：米黄纸面网格底 + 白色卡片承载内容 + 金色唯一强调，温和纸墨质感，适合慢讲型科普。
- 适合选题：单概念深度讲解、人物故事、需要长停留阅读的知识点。

## 色板 TOKENS

```json
{
  "page": "#F1EAD9",
  "surface": "#FFFFFF",
  "field": "#E4DED2",
  "text": "#1F1F1F",
  "muted": "#8A8070",
  "accent": "#C0942C",
  "border": "#E3D9C2"
}
```

语义：page=纸底，surface=白卡，field=卡内分区底，text=墨色正文，muted=次级文字，accent=金色强调（唯一强调色，不做第二强调），border=卡描边。

## 字体

```ts
export const SERIF = '"Noto Serif SC", "Songti SC", "Source Han Serif SC", serif'
export const SANS = '"Noto Sans SC", "PingFang SC", "Microsoft YaHei", sans-serif'
export const MONO = '"JetBrains Mono", monospace'
```

标题优先 SERIF（书卷感），正文 SANS，数字/代码 MONO。

## 材质与纹理

- 纸面网格底：page 色底 + 低对比网格线（border 色，opacity ≤ 0.15），可叠 builtin/paper.svg、builtin/grain.svg 纸纹。
- 卡片：surface 白卡 + border 描边 + 软阴影，不做玻璃拟态。
- 强调：金色仅用于数字、下划线、印章元素（STAMP 语义）。

## 排版与卡型规格

- 大字卡 10–14% 画高（SERIF），正文卡不小于 3.5%。
- 每句口播 = 一景，硬切为主；图表承载所有数字证据。
- 章节转场可用 print-texture / ink-bleed 类镜头卡。

## theme.ts 生成片段

```ts
export const THEME_NAME = 'yeli-ink-paper'
export const PAPER = '#F1EAD9'
export const SURFACE = '#FFFFFF'
export const FIELD = '#E4DED2'
export const INK = '#1F1F1F'
export const DUST = '#8A8070'
export const STAMP = '#C0942C'
export const BORDER = '#E3D9C2'
```
